using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

using Aspire.Hosting;
using Aspire.Hosting.ApplicationModel;

using Hexalith.EventStore.Aspire;

namespace Hexalith.McpCli.AppHost;

/// <summary>Prepares and loads read-only catalog inputs while leaving activation and custody per run.</summary>
internal sealed class NativeCatalogBundle(
    IReadOnlyList<NativeCatalogBundleLoadContext> contexts,
    DevelopmentRouteCatalogOwner tenants, DevelopmentRouteCatalogOwner parties, DevelopmentRouteCatalogOwner? projects,
    JsonObject preparations, JsonElement partyArtifacts, string manifestSha256) : IAsyncDisposable
{
    private const string ManifestName = "manifest.json";
    private const string EvidenceName = "evidence.json";
    private const int JsonLimit = 4 * 1024 * 1024;
    private static readonly JsonDocumentOptions StrictJson = new() { AllowDuplicateProperties = false };

    /// <summary>The verified Tenant owner bound to the launched Aspire resource.</summary>
    internal DevelopmentRouteCatalogOwner Tenants => tenants;

    /// <summary>The verified Parties owner bound to the launched Aspire resource.</summary>
    internal DevelopmentRouteCatalogOwner Parties => parties;

    /// <summary>The verified Projects owner bound to the launched Aspire resource.</summary>
    internal DevelopmentRouteCatalogOwner? Projects => projects;

    /// <summary>The SHA-256 of the verified prepared manifest.</summary>
    internal string ManifestSha256 => manifestSha256;

    /// <summary>The sealed preparation provenance retained in each live result.</summary>
    internal JsonObject Preparations => preparations;

    /// <summary>The original separate-artifact Platform reader evidence.</summary>
    internal JsonElement PartyArtifacts => partyArtifacts;

    /// <summary>Uses the existing source and audit checks once before sealing the exact metadata files.</summary>
    internal static Task PrepareAsync(IDistributedApplicationBuilder builder, string path,
        Func<(IResourceBuilder<ProjectResource> Tenants, IResourceBuilder<ProjectResource> Projects)> prepareOwners) =>
        WritePreparedBundleAsync(path, async destination =>
    {
        var (tenants, projects) = prepareOwners();
        string owner = Guid.NewGuid().ToString("N");
        string reader = Path.Combine(Path.GetDirectoryName(destination)!, "native-catalog-reader-" + owner);
        using var deadline = new CancellationTokenSource(TimeSpan.FromMinutes(8));
        Exception? failure = null;
        try
        {
            await using NativeCatalogPreparation preparation = await NativeCatalogPreparation.CreateAsync(
                builder, tenants, projects, reader, owner, deadline.Token).ConfigureAwait(false);
            CopyTree(Path.Combine(preparation.Tenants.Directory, "metadata"), Path.Combine(destination, "tenants"));
            string parties = Path.Combine(destination, "parties");
            CopyTree(preparation.PartyOutput, parties);
            // CatalogBuilder can resolve these contracts directly from the framework.
            // Keep the actual images in the bundle so the isolated loader can verify them.
            foreach (string source in new[] { typeof(JsonSerializerOptions).Assembly.Location,
                typeof(System.Text.Encodings.Web.JavaScriptEncoder).Assembly.Location,
                typeof(System.IO.Pipelines.PipeReader).Assembly.Location })
            {
                string target = Path.Combine(parties, Path.GetFileName(source));
                if (!File.Exists(target))
                {
                    File.Copy(source, target);
                    FreezeFile(target);
                }
            }
            CopyTree(Path.Combine(preparation.Projects!.Directory, "metadata"), Path.Combine(destination, "projects"));
            string evidencePath = Path.Combine(destination, EvidenceName);
            File.WriteAllBytes(evidencePath, JsonSerializer.SerializeToUtf8Bytes(new
            {
                preparations = preparation.CaptureEvidence(),
                partyArtifacts = preparation.PartyArtifacts,
            }));
            FreezeFile(evidencePath);
            var files = new SortedDictionary<string, string>(StringComparer.Ordinal);
            VisitTree(destination, (relative, file) => files.Add(relative, Digest(file)));
            string manifest = Path.Combine(destination, ManifestName);
            File.WriteAllBytes(manifest, JsonSerializer.SerializeToUtf8Bytes(new { schemaVersion = 1, files }));
            FreezeFile(manifest);
        }
        catch (Exception error)
        {
            failure = error;
            throw;
        }
        finally
        {
            if (failure?.Data.Contains("CatalogOwnedProcessStillRunning") != true)
                await NativeCatalogCleanup.RunAsync(failure, () =>
                {
                    NativeCatalogTool.DeleteOwnedDirectory(reader, owner);
                    return ValueTask.CompletedTask;
                }).ConfigureAwait(false);
        }
    });

    /// <summary>Publishes the prepared directory only after all writes and preparation cleanup succeed.</summary>
    internal static async Task WritePreparedBundleAsync(string path, Func<string, Task> write)
    {
        if (!Path.IsPathFullyQualified(path))
            throw new InvalidDataException("Native catalog bundle preparation requires an absolute output directory.");
        path = Path.TrimEndingDirectorySeparator(Path.GetFullPath(path));
        if (Path.GetDirectoryName(path) is not string parent)
            throw new InvalidDataException("Native catalog bundle preparation requires a non-root output directory.");
        RequireUnlinkedAncestors(new DirectoryInfo(parent));
        if (Path.Exists(path) || new DirectoryInfo(path).LinkTarget is not null)
            throw new InvalidDataException("A catalog preparation directory is already occupied.");
        string staged = Path.Combine(parent, ".native-catalog-bundle-" + Guid.NewGuid().ToString("N"));
        NativeCatalogTool.CreatePrivateDirectory(staged);
        try
        {
            await write(staged).ConfigureAwait(false);
            Directory.Move(staged, path);
        }
        catch (Exception failure)
        {
            await NativeCatalogCleanup.RunAsync(failure, () =>
            {
                Directory.Delete(staged, recursive: true);
                return ValueTask.CompletedTask;
            }).ConfigureAwait(false);
            throw;
        }
    }

    /// <summary>Falls back only when both inputs are absent. Invalid supplied input never starts preparation.</summary>
    internal static NativeCatalogBundle? LoadConfigured(IResourceBuilder<ProjectResource> tenants,
        IResourceBuilder<ProjectResource> parties, IResourceBuilder<ProjectResource>? projects, string? path, string? digest)
    {
        if (path is null && digest is null) return null;
        if (string.IsNullOrWhiteSpace(path) || string.IsNullOrWhiteSpace(digest) || projects is null)
            throw new InvalidDataException("The current native catalog bundle requires both path and SHA-256 settings and all selected owners.");
        string verifiedDigest = Verify(path, digest, out string verifiedPath);
        path = verifiedPath;
        using JsonDocument evidence = ParseBundleJson(ReadJsonFile(Path.Combine(path, EvidenceName)), "evidence");
        JsonElement fields = evidence.RootElement;
        if (fields.ValueKind != JsonValueKind.Object || fields.EnumerateObject().Count() != 2
            || !fields.TryGetProperty("preparations", out JsonElement preparationFields) || preparationFields.ValueKind != JsonValueKind.Object
            || !fields.TryGetProperty("partyArtifacts", out JsonElement artifacts) || artifacts.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("The native catalog bundle evidence schema is invalid.");
        JsonObject evidencePreparations = JsonObject.Create(preparationFields.Clone())
            ?? throw new InvalidDataException("The native catalog bundle evidence schema is invalid.");
        var contexts = new List<NativeCatalogBundleLoadContext>();
        try
        {
            DevelopmentRouteCatalogOwner Load(IResourceBuilder<ProjectResource> resource,
                string directory, string contract, string adapter, bool requireJsonContracts)
            {
                var context = new NativeCatalogBundleLoadContext(Path.Combine(path, directory), requireJsonContracts);
                contexts.Add(context);
                context.VerifySharedSdk();
                return new(resource, context.LoadArtifact(contract), context.LoadArtifact(adapter));
            }
            return new(contexts,
                Load(tenants, "tenants", "Hexalith.Tenants.Contracts", "Hexalith.Tenants.Server", true),
                Load(parties, "parties", "Hexalith.Parties.Contracts", "Hexalith.Parties.EventStoreExtensions", true),
                Load(projects, "projects", "Hexalith.Projects.Contracts", "Hexalith.Projects.EventStoreExtensions", true),
                evidencePreparations, artifacts.Clone(), verifiedDigest);
        }
        catch
        {
            foreach (NativeCatalogBundleLoadContext context in contexts) context.Unload();
            throw;
        }
    }

    /// <summary>Verifies exact manifest bytes, a closed file tree, and every content digest before loading code.</summary>
    internal static string Verify(string path, string digest) => Verify(path, digest, out _);

    private static string Verify(string path, string digest, out string verifiedPath)
    {
        if (!Path.IsPathFullyQualified(path) || !IsManifestDigest(digest))
            throw new InvalidDataException("Native catalog bundle coordinates are invalid.");
        path = Path.TrimEndingDirectorySeparator(Path.GetFullPath(path));
        verifiedPath = path;
        RequireUnlinkedAncestors(new DirectoryInfo(path));
        string manifest = Path.Combine(path, ManifestName);
        var manifestFile = new FileInfo(manifest);
        if (!manifestFile.Exists || IsLinked(manifestFile))
            throw new InvalidDataException("The native catalog bundle manifest is missing or linked.");
        if (manifestFile.Length == 0)
            throw new InvalidDataException("The native catalog bundle manifest is empty or not a regular file.");
        byte[] bytes = ReadJsonFile(manifest);
        string actualDigest = Convert.ToHexStringLower(SHA256.HashData(bytes));
        if (actualDigest != digest)
            throw new InvalidDataException("The native catalog bundle manifest SHA-256 differs from the preparation receipt.");
        using JsonDocument document = ParseBundleJson(bytes, "manifest");
        JsonElement root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object || root.EnumerateObject().Count() != 2
            || !root.TryGetProperty("schemaVersion", out JsonElement schema) || schema.ValueKind != JsonValueKind.Number
            || !schema.TryGetInt32(out int version) || version != 1
            || !root.TryGetProperty("files", out JsonElement inventory) || inventory.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("The native catalog bundle manifest schema is invalid.");
        var files = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (JsonProperty file in inventory.EnumerateObject())
        {
            if (file.Value.ValueKind != JsonValueKind.String || file.Value.GetString() is not string hash || !IsManifestDigest(hash))
                throw new InvalidDataException("The native catalog bundle manifest contains an invalid file SHA-256.");
            files.Add(file.Name, hash);
        }
        if (!files.ContainsKey(EvidenceName) || !new[] { "tenants/", "parties/", "projects/" }.All(prefix =>
                files.Keys.Any(name => name.StartsWith(prefix, StringComparison.Ordinal))))
            throw new InvalidDataException("The native catalog bundle manifest is missing required owners or evidence.");
        VisitTree(path, (relative, file) =>
        {
            if (relative == ManifestName) return;
            if ((relative != EvidenceName && relative.Split('/')[0] is not ("tenants" or "parties" or "projects"))
                || !files.Remove(relative, out string? expected))
                throw new InvalidDataException($"The native catalog bundle contains an extra file '{relative}'.");
            if (new FileInfo(file).Length == 0)
                throw new InvalidDataException($"The native catalog bundle file '{relative}' is empty or not a regular file.");
            if (Digest(file) != expected)
                throw new InvalidDataException($"The native catalog bundle file '{relative}' SHA-256 differs from its manifest.");
        });
        if (files.Count != 0) throw new InvalidDataException("The native catalog bundle is missing files from its manifest.");
        return actualDigest;
    }

    private static bool IsManifestDigest(string digest) => digest.Length == 64
        && digest.All(value => value is >= '0' and <= '9' or >= 'a' and <= 'f');

    private static byte[] ReadJsonFile(string path)
    {
        var file = new FileInfo(path);
        if (file.Length is <= 0 or > JsonLimit)
            throw new InvalidDataException($"The native catalog bundle {file.Name} is empty, non-regular or exceeds {JsonLimit} bytes.");
        using FileStream stream = File.OpenRead(path);
        byte[] bytes = new byte[file.Length];
        stream.ReadExactly(bytes);
        if (stream.ReadByte() != -1)
            throw new InvalidDataException($"The native catalog bundle {file.Name} changed while being read.");
        return bytes;
    }

    private static JsonDocument ParseBundleJson(byte[] bytes, string kind)
    {
        try { return JsonDocument.Parse(bytes, StrictJson); }
        catch (JsonException error)
        {
            throw new InvalidDataException($"The native catalog bundle {kind} schema is invalid.", error);
        }
    }

    /// <inheritdoc />
    public ValueTask DisposeAsync()
    {
        foreach (NativeCatalogBundleLoadContext context in contexts) context.Unload();
        return ValueTask.CompletedTask;
    }

    /// <summary>Hashes the complete file without allocating a second assembly image.</summary>
    internal static string Digest(string path)
    {
        using FileStream file = File.OpenRead(path);
        return Convert.ToHexStringLower(SHA256.HashData(file));
    }

    private static void CopyTree(string source, string destination)
    {
        Directory.CreateDirectory(destination);
        VisitTree(source, (relative, file) =>
        {
            string target = Path.Combine(destination, relative);
            Directory.CreateDirectory(Path.GetDirectoryName(target)!);
            File.Copy(file, target);
            FreezeFile(target);
        });
    }

    private static void VisitTree(string path, Action<string, string> visit)
    {
        void Walk(DirectoryInfo directory)
        {
            FileSystemInfo[] entries = directory.GetFileSystemInfos();
            if (entries.Length == 0)
                throw new InvalidDataException("The native catalog bundle contains an unsealed empty directory.");
            foreach (FileSystemInfo entry in entries)
            {
                if (IsLinked(entry)) throw new InvalidDataException("The native catalog bundle contains a symbolic link.");
                if (entry is DirectoryInfo child) Walk(child);
                else visit(Path.GetRelativePath(path, entry.FullName).Replace(Path.DirectorySeparatorChar, '/'), entry.FullName);
            }
        }
        Walk(new DirectoryInfo(path));
    }

    private static void RequireUnlinkedAncestors(DirectoryInfo directory)
    {
        for (DirectoryInfo? parent = directory; parent is not null; parent = parent.Parent)
            if (!parent.Exists || IsLinked(parent))
                throw new InvalidDataException("The native catalog bundle must use existing, unlinked directories.");
    }

    private static bool IsLinked(FileSystemInfo entry) => entry.LinkTarget is not null
        || (entry.Attributes & FileAttributes.ReparsePoint) != 0;

    private static void FreezeFile(string path)
    {
        if (!OperatingSystem.IsWindows()) File.SetUnixFileMode(path, UnixFileMode.UserRead);
    }
}
