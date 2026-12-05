using System.Security.Cryptography;
using System.Reflection;
using System.Text.Json;

using Aspire.Hosting;
using Aspire.Hosting.ApplicationModel;

using Hexalith.EventStore.Aspire;
using Hexalith.McpCli.AppHost;
using Hexalith.McpCli.TestFixtures;

namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Keeps SDK owner preparation off the sealed native launch resource.</summary>
public sealed class NativeCatalogRuntimeTests : IDisposable
{
    private readonly string _root = Path.Combine(PhysicalFixturePath.TemporaryDirectory,
        "mcpcli-catalog-prep-" + Guid.NewGuid().ToString("N"));

    /// <summary>Creates one inert project file used as both launched and preparation identities.</summary>
    public NativeCatalogRuntimeTests()
    {
        Directory.CreateDirectory(_root);
        File.WriteAllText(ProjectPath,
            "<Project Sdk=\"Microsoft.NET.Sdk\"><PropertyGroup><TargetFramework>net11.0</TargetFramework>"
            + "<EnableDefaultItems>false</EnableDefaultItems></PropertyGroup></Project>");
    }

    private string ProjectPath => Path.Combine(_root, "Hexalith.Tenants.csproj");

    /// <summary>A suppressed or argument-overridden launch cannot be the resource passed to PrepareAsync.</summary>
    [Theory]
    [InlineData("suppressed")]
    [InlineData("launch-override")]
    [InlineData("ordinary")]
    public void PreparationSourceUsesBuildCapableCloneOnlyWhenLaunchIsBlocked(string kind)
    {
        IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
            new DistributedApplicationOptions { DisableDashboard = true });
#pragma warning disable ASPIREPROJECTS001
        IResourceBuilder<ProjectResource> launched = builder.AddResource(new ProjectResource("tenants"))
            .WithAnnotation(new SelectedMetadata(ProjectPath, kind == "suppressed"))
            .WithProjectDefaults(new ProjectResourceOptions { ExcludeLaunchProfile = true });
#pragma warning restore ASPIREPROJECTS001
        if (kind == "launch-override") launched.WithAnnotation(new LaunchToolArgsCallbackAnnotation());
        IResourceBuilder<ProjectResource> source = NativeCatalogRuntime.PreparationSource(builder, launched);
        if (kind == "ordinary")
        {
            Assert.Same(launched.Resource, source.Resource);
            Assert.False(NativeCatalogRuntime.PreparationBlocked(launched.Resource));
            return;
        }
        Assert.NotSame(launched.Resource, source.Resource);
        Assert.Equal("tenants-catalog-source", source.Resource.Name);
        Assert.False(source.Resource.GetProjectMetadata().SuppressBuild);
        Assert.Equal(Path.GetFullPath(ProjectPath), Path.GetFullPath(source.Resource.GetProjectMetadata().ProjectPath));
        Assert.Contains(source.Resource.Annotations, annotation => annotation is ExplicitStartupAnnotation);
        Assert.True(NativeCatalogRuntime.PreparationBlocked(launched.Resource));
        Assert.False(NativeCatalogRuntime.PreparationBlocked(source.Resource));
    }

    /// <summary>Catalog composition must keep the launched receiver even when preparation used a clone.</summary>
    [Fact]
    public void BindOwnerKeepsLaunchedReceiverWhenPreparationUsedAClone()
    {
        IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
            new DistributedApplicationOptions { DisableDashboard = true });
#pragma warning disable ASPIREPROJECTS001
        IResourceBuilder<ProjectResource> launched = builder.AddResource(new ProjectResource("tenants"))
            .WithAnnotation(new SelectedMetadata(ProjectPath, true))
            .WithProjectDefaults(new ProjectResourceOptions { ExcludeLaunchProfile = true });
#pragma warning restore ASPIREPROJECTS001
        IResourceBuilder<ProjectResource> source = NativeCatalogRuntime.PreparationSource(builder, launched);
        var prepared = new DevelopmentRouteCatalogOwner(source, typeof(NativeCatalogRuntimeTests).Assembly,
            typeof(NativeCatalogRuntime).Assembly);
        DevelopmentRouteCatalogOwner bound = NativeCatalogRuntime.BindOwner(prepared, launched);
        Assert.Same(launched, bound.Project);
        Assert.Same(prepared.Contracts, bound.Contracts);
        Assert.Same(prepared.Adapters, bound.Adapters);
        var alreadyBound = new DevelopmentRouteCatalogOwner(launched, prepared.Contracts, prepared.Adapters);
        Assert.Same(alreadyBound, NativeCatalogRuntime.BindOwner(alreadyBound, launched));
    }

    /// <summary>The offline preparation path is selected only when both bundle settings are absent.</summary>
    [Theory]
    [InlineData(null, null)]
    [InlineData("/provided", null)]
    [InlineData(null, "provided")]
    [InlineData("", "")]
    public void PartialBundleConfigurationRefusesFallback(string? path, string? digest)
    {
        if (path is null && digest is null)
        {
            Assert.Null(NativeCatalogBundle.LoadConfigured(null!, null!, null, path, digest));
            return;
        }

        IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
            new DistributedApplicationOptions { DisableDashboard = true });
        IResourceBuilder<ProjectResource> project = builder.AddResource(new ProjectResource("projects"));
        InvalidDataException error = Assert.Throws<InvalidDataException>(() =>
            NativeCatalogBundle.LoadConfigured(null!, null!, project, path, digest));
        Assert.Contains("requires both path and SHA-256 settings", error.Message);
    }

    /// <summary>The sealed bundle authenticates every file and refuses unapproved entries before any code loads.</summary>
    [Theory]
    [InlineData("intact", null)]
    [InlineData("trailing-separators", null)]
    [InlineData("relative-location", "coordinates are invalid")]
    [InlineData("short-digest", "coordinates are invalid")]
    [InlineData("upper-digest", "coordinates are invalid")]
    [InlineData("missing-manifest", "manifest is missing or linked")]
    [InlineData("manifest-hash", "manifest SHA-256 differs")]
    [InlineData("empty-manifest", "manifest is empty or not a regular file")]
    [InlineData("oversized-manifest", "exceeds 4194304 bytes")]
    [InlineData("malformed-manifest", "manifest schema is invalid")]
    [InlineData("duplicate-manifest", "manifest schema is invalid")]
    [InlineData("extra-manifest-member", "manifest schema is invalid")]
    [InlineData("string-manifest-version", "manifest schema is invalid")]
    [InlineData("fractional-manifest-version", "manifest schema is invalid")]
    [InlineData("other-manifest-version", "manifest schema is invalid")]
    [InlineData("array-manifest-files", "manifest schema is invalid")]
    [InlineData("null-file-hash", "invalid file SHA-256")]
    [InlineData("malformed-file-hash", "invalid file SHA-256")]
    [InlineData("missing-owner", "missing required owners or evidence")]
    [InlineData("empty-file", "file 'tenants/owner.dll' is empty or not a regular file")]
    [InlineData("configured-file-hash", "file 'tenants/owner.dll' SHA-256 differs")]
    [InlineData("file-hash", "file 'tenants/owner.dll' SHA-256 differs")]
    [InlineData("extra-file", "contains an extra file")]
    [InlineData("missing-file", "missing files from its manifest")]
    [InlineData("empty-directory", "contains an unsealed empty directory")]
    [InlineData("linked-file", "contains a symbolic link")]
    [InlineData("linked-directory", "contains a symbolic link")]
    [InlineData("linked-root-trailing-separators", "existing, unlinked directories")]
    [InlineData("configured-linked-root-trailing-separators", "existing, unlinked directories")]
    [InlineData("configured-bad-evidence", "evidence schema is invalid")]
    [InlineData("configured-missing-preparations", "evidence schema is invalid")]
    [InlineData("configured-invalid-party-artifacts", "evidence schema is invalid")]
    public void BundleVerificationRequiresExactRegularFiles(string change, string? message)
    {
        string bundle = Path.Combine(_root, "bundle");
        Directory.CreateDirectory(bundle);
        var files = new Dictionary<string, string>();
        foreach (string name in new[] { "tenants/owner.dll", "parties/owner.dll", "projects/owner.dll", "evidence.json" })
        {
            string path = Path.Combine(bundle, name);
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            if (change == "empty-file" && name == "tenants/owner.dll")
                File.WriteAllBytes(path, []);
            else
                File.WriteAllText(path, name == "evidence.json" ? change switch
                {
                    "configured-bad-evidence" => "{",
                    "configured-missing-preparations" => """{"partyArtifacts":[],"other":{}}""",
                    "configured-invalid-party-artifacts" => """{"preparations":{},"partyArtifacts":{}}""",
                    _ => """{"preparations":{},"partyArtifacts":[]}""",
                } : name);
            files.Add(name, Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(path))));
        }
        string manifest = Path.Combine(bundle, "manifest.json");
        if (change == "null-file-hash") files["tenants/owner.dll"] = null!;
        if (change == "malformed-file-hash") files["tenants/owner.dll"] = new string('A', 64);
        if (change == "missing-owner") files.Remove("tenants/owner.dll");
        if (change == "oversized-manifest")
        {
            using FileStream stream = File.Create(manifest);
            stream.SetLength(4 * 1024 * 1024 + 1);
        }
        else if (change == "malformed-manifest") File.WriteAllText(manifest, "[]");
        else if (change == "duplicate-manifest") File.WriteAllText(manifest, """{"schemaVersion":1,"schemaVersion":1,"files":{}}""");
        else File.WriteAllText(manifest, change switch
        {
            "extra-manifest-member" => JsonSerializer.Serialize(new { schemaVersion = 1, files, extra = false }),
            "string-manifest-version" => JsonSerializer.Serialize(new { schemaVersion = "1", files }),
            "fractional-manifest-version" => JsonSerializer.Serialize(new { schemaVersion = 1.5, files }),
            "other-manifest-version" => JsonSerializer.Serialize(new { schemaVersion = 2, files }),
            "array-manifest-files" => """{"schemaVersion":1,"files":[]}""",
            _ => JsonSerializer.Serialize(new { schemaVersion = 1, files }),
        });
        string digest = NativeCatalogBundle.Digest(manifest);
        string tenant = Path.Combine(bundle, "tenants", "owner.dll");
        if (change == "missing-manifest") File.Delete(manifest);
        if (change == "manifest-hash") File.AppendAllText(manifest, " ");
        if (change == "empty-manifest")
        {
            File.WriteAllBytes(manifest, []);
            digest = Convert.ToHexStringLower(SHA256.HashData([]));
        }
        if (change is "file-hash" or "configured-file-hash") File.AppendAllText(tenant, "tampered");
        if (change == "extra-file") File.WriteAllText(Path.Combine(bundle, "unexpected"), "extra");
        if (change == "missing-file") Directory.Delete(Path.Combine(bundle, "tenants"), recursive: true);
        if (change == "empty-directory") Directory.CreateDirectory(Path.Combine(bundle, "extra"));
        if (change == "linked-file") File.CreateSymbolicLink(Path.Combine(bundle, "linked"), tenant);
        if (change == "linked-directory") Directory.CreateSymbolicLink(Path.Combine(bundle, "linked"), Path.GetDirectoryName(tenant)!);
        if (change.EndsWith("linked-root-trailing-separators", StringComparison.Ordinal))
        {
            string link = Path.Combine(_root, "bundle-link");
            Directory.CreateSymbolicLink(link, bundle);
            bundle = link;
        }
        if (change.EndsWith("trailing-separators", StringComparison.Ordinal))
            bundle += new string(Path.DirectorySeparatorChar, 2);
        if (change == "relative-location") bundle = "bundle";
        if (change == "short-digest") digest = digest[..^1];
        if (change == "upper-digest") digest = digest.ToUpperInvariant();

        if (change.StartsWith("configured-", StringComparison.Ordinal))
        {
            IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
                new DistributedApplicationOptions { DisableDashboard = true });
            var tenants = builder.AddResource(new ProjectResource("tenants"));
            var parties = builder.AddResource(new ProjectResource("parties"));
            var projects = builder.AddResource(new ProjectResource("projects"));
            InvalidDataException error = Assert.Throws<InvalidDataException>(() =>
                NativeCatalogBundle.LoadConfigured(tenants, parties, projects, bundle, digest));
            Assert.Contains(message!, error.Message);
        }
        else if (message is null) Assert.Equal(digest, NativeCatalogBundle.Verify(bundle, digest));
        else Assert.Contains(message, Assert.Throws<InvalidDataException>(() => NativeCatalogBundle.Verify(bundle, digest)).Message);
    }

    /// <summary>A failed write cannot publish a partial bundle or leave its private staging directory behind.</summary>
    [Fact]
    public async Task BundlePreparationOnlyPublishesAfterSuccess()
    {
        string target = Path.Combine(_root, "bundle") + Path.DirectorySeparatorChar;
        var partial = new IOException("Synthetic failure after the first artifact.");
        Assert.Same(partial, await Assert.ThrowsAsync<IOException>(() => NativeCatalogBundle.WritePreparedBundleAsync(target, stage =>
        {
            string artifact = Path.Combine(stage, "read-only.dll");
            File.WriteAllText(artifact, "partial");
            if (!OperatingSystem.IsWindows()) File.SetUnixFileMode(artifact, UnixFileMode.UserRead);
            Assert.False(Directory.Exists(target));
            throw partial;
        })));
        Assert.Equal([ProjectPath], Directory.EnumerateFileSystemEntries(_root));
        await NativeCatalogBundle.WritePreparedBundleAsync(target, stage => File.WriteAllTextAsync(
            Path.Combine(stage, "manifest.json"), "complete", TestContext.Current.CancellationToken));
        Assert.Equal("complete", File.ReadAllText(Path.Combine(target, "manifest.json")));
        var occupied = await Assert.ThrowsAsync<InvalidDataException>(() =>
            NativeCatalogBundle.WritePreparedBundleAsync(target, _ => throw new InvalidOperationException("must not write")));
        Assert.Contains("already occupied", occupied.Message);
        var filesystemRoot = await Assert.ThrowsAsync<InvalidDataException>(() => NativeCatalogBundle.WritePreparedBundleAsync(
            Path.GetPathRoot(_root)!, _ => throw new InvalidOperationException("must not write")));
        Assert.Contains("non-root output directory", filesystemRoot.Message);
    }

    /// <summary>A dangling entry still occupies the target and forbids starting a prepared bundle write.</summary>
    [Fact]
    public async Task BundlePreparationRefusesDanglingOutputLinkBeforeStarting()
    {
        string target = Path.Combine(_root, "bundle");
        Directory.CreateSymbolicLink(target, Path.Combine(_root, "nonexistent"));
        FileSystemInfo[] before = new DirectoryInfo(_root).GetFileSystemInfos();
        bool wrote = false;
        InvalidDataException failure = await Assert.ThrowsAsync<InvalidDataException>(() =>
            NativeCatalogBundle.WritePreparedBundleAsync(target + Path.DirectorySeparatorChar, _ =>
            {
                wrote = true;
                return Task.CompletedTask;
            }));
        Assert.False(wrote);
        Assert.Equal("A catalog preparation directory is already occupied.", failure.Message);
        Assert.Equal(Path.Combine(_root, "nonexistent"), new DirectoryInfo(target).LinkTarget);
        Assert.Equal(before.Select(entry => entry.Name).Order(),
            new DirectoryInfo(_root).GetFileSystemInfos().Select(entry => entry.Name).Order());
    }

    /// <summary>A prepared SDK owner requires each byte-identical JSON contract.</summary>
    [Fact]
    public void BundleLoaderRequiresAllSharedJsonContracts()
    {
        Assembly[] required = [typeof(JsonSerializerOptions).Assembly, typeof(System.Text.Encodings.Web.JavaScriptEncoder).Assembly,
            typeof(System.IO.Pipelines.PipeReader).Assembly];
        foreach (Assembly image in required)
            File.Copy(image.Location, Path.Combine(_root, Path.GetFileName(image.Location)));
        var context = new NativeCatalogBundleLoadContext(_root, requireJsonContracts: true);
        try
        {
            context.VerifySharedSdk();
            string missing = Path.Combine(_root, Path.GetFileName(required[1].Location));
            File.Delete(missing);
            Assert.Contains("System.Text.Encodings.Web", Assert.Throws<InvalidDataException>(context.VerifySharedSdk).Message);
        }
        finally { context.Unload(); }
    }

    /// <summary>Missing snapshot dependencies can only resolve from the shared framework, and listed images need exact identities.</summary>
    [Fact]
    public void BundleLoaderRejectsNonFrameworkFallbackAndSnapshotIdentityDrift()
    {
        var context = new NativeCatalogBundleLoadContext(_root, requireJsonContracts: false);
        try
        {
            Assembly framework = typeof(System.Xml.XmlDocument).Assembly;
            Assert.Same(framework, context.LoadFromAssemblyName(framework.GetName()));
            Assembly owner = typeof(NativeCatalogRuntimeTests).Assembly;
            AssemblyName identity = owner.GetName();
            var fallback = Assert.ThrowsAny<Exception>(() => context.LoadFromAssemblyName(identity)).GetBaseException();
            Assert.Contains("absent from its verified snapshot", Assert.IsType<InvalidDataException>(fallback).Message);
            File.Copy(owner.Location, Path.Combine(_root, identity.Name + ".dll"));
            identity.Version = new Version(41, 12, 0, 0);
            var drift = Assert.ThrowsAny<Exception>(() => context.LoadFromAssemblyName(identity)).GetBaseException();
            Assert.Contains("differs from its declared assembly identity", Assert.IsType<InvalidDataException>(drift).Message);
        }
        finally { context.Unload(); }
    }

    /// <summary>Even a correctly hashed DLL cannot substitute for byte-identical SDK images.</summary>
    [Fact]
    public void BundleLoaderChecksActualSharedSdkBytes()
    {
        string sdk = typeof(DevelopmentRouteCatalogOwner).Assembly.Location;
        string copy = Path.Combine(_root, Path.GetFileName(sdk));
        File.Copy(sdk, copy);
        var context = new NativeCatalogBundleLoadContext(_root, requireJsonContracts: false);
        try
        {
            Assert.True(context.IsCollectible);
            context.VerifySharedSdk();
            Assembly shared = typeof(DevelopmentRouteCatalogOwner).Assembly;
            Assert.Same(shared, context.LoadArtifact(shared.GetName().Name!));
            using (FileStream tamper = File.Open(copy, FileMode.Append))
                tamper.WriteByte(0x2a);
            Assert.Equal(shared.FullName, AssemblyName.GetAssemblyName(copy).FullName);
            Assert.Contains("differs from the actual AppHost SDK", Assert.Throws<InvalidDataException>(context.VerifySharedSdk).Message);
        }
        finally
        {
            context.Unload();
        }
    }

    /// <inheritdoc />
    public void Dispose() => Directory.Delete(_root, recursive: true);

    private sealed class SelectedMetadata(string path, bool suppressBuild) : IProjectMetadata
    {
        public string ProjectPath { get; } = path;
        public bool SuppressBuild { get; } = suppressBuild;
    }

    private sealed class LaunchToolArgsCallbackAnnotation : IResourceAnnotation;
}
