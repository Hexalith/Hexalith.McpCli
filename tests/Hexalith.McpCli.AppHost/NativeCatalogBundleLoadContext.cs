using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using System.Runtime.Loader;

namespace Hexalith.McpCli.AppHost;

/// <summary>Reads one verified owner snapshot, sharing only byte-identical SDK contract images with the AppHost.</summary>
internal sealed class NativeCatalogBundleLoadContext(string directory, bool requireJsonContracts)
    : AssemblyLoadContext(isCollectible: true)
{
    private static readonly string SharedFrameworkRoot =
        Path.GetDirectoryName(Path.GetDirectoryName(Path.GetDirectoryName(typeof(object).Assembly.Location)))!
        + Path.DirectorySeparatorChar;

    /// <summary>Resolves the full identity of each sealed image before binding it into the owner context.</summary>
    internal Assembly LoadArtifact(string name)
    {
        string path = Path.Combine(directory, name + ".dll");
        AssemblyName? identity = File.Exists(path) ? AssemblyName.GetAssemblyName(path) : null;
        if (identity is null || identity.Name != name)
            throw new InvalidDataException($"The native catalog bundle is missing the exact owner image '{name}'.");
        return LoadFromAssemblyName(identity);
    }

    /// <summary>Checks every shared SDK copy before evaluating any owner metadata.</summary>
    internal void VerifySharedSdk()
    {
        foreach (Assembly assembly in Default.Assemblies
            .Append(typeof(System.Text.Json.JsonSerializerOptions).Assembly)
            .Append(typeof(System.Text.Encodings.Web.JavaScriptEncoder).Assembly)
            .Append(typeof(System.IO.Pipelines.PipeReader).Assembly).Distinct()
            .Where(assembly => IsSharedContract(assembly.GetName().Name)))
        {
            string? name = assembly.GetName().Name;
            string path = Path.Combine(directory, name + ".dll");
            if (File.Exists(path) || requireJsonContracts && IsJsonContract(name))
                VerifySharedImage(assembly.GetName(), path, assembly);
        }
    }

    /// <inheritdoc />
    protected override Assembly? Load(AssemblyName assemblyName)
    {
        string path = Path.Combine(directory, assemblyName.Name + ".dll");
        if (IsSharedContract(assemblyName.Name))
        {
            Assembly? shared = Default.Assemblies.SingleOrDefault(assembly => assembly.GetName().Name == assemblyName.Name);
            if (shared is null && File.Exists(Path.Combine(AppContext.BaseDirectory, assemblyName.Name + ".dll")))
                shared = Default.LoadFromAssemblyName(assemblyName);
            if (shared is not null)
            {
                VerifySharedImage(assemblyName, path, shared);
                return shared;
            }
        }

        if (File.Exists(path))
        {
            if (AssemblyName.GetAssemblyName(path).FullName != assemblyName.FullName)
                throw new InvalidDataException($"The native catalog dependency '{assemblyName.Name}' differs from its declared assembly identity.");
            return LoadFromAssemblyPath(path);
        }

        Assembly framework = Default.LoadFromAssemblyName(assemblyName);
        if (!framework.Location.StartsWith(SharedFrameworkRoot, StringComparison.Ordinal))
            throw new InvalidDataException($"The native catalog dependency '{assemblyName.Name}' is absent from its verified snapshot.");
        return framework;
    }

    private static bool IsJsonContract(string? name) => name is "System.Text.Json" or "System.Text.Encodings.Web" or "System.IO.Pipelines";

    private static bool IsSharedContract(string? name) =>
        IsJsonContract(name) || name?.StartsWith("Hexalith.EventStore.", StringComparison.Ordinal) == true;

    private static void VerifySharedImage(AssemblyName requested, string path, Assembly shared)
    {
        if (!File.Exists(path) || string.IsNullOrEmpty(shared.Location)
            || requested.FullName != shared.FullName || AssemblyName.GetAssemblyName(path).FullName != requested.FullName)
            throw new InvalidDataException($"The prepared native catalog SDK '{requested.Name}' differs from the actual AppHost SDK.");

        using FileStream source = File.OpenRead(shared.Location);
        using var image = new PEReader(source);
        MetadataReader metadata = image.GetMetadataReader();
        if (metadata.GetGuid(metadata.GetModuleDefinition().Mvid) != shared.ManifestModule.ModuleVersionId
            || NativeCatalogBundle.Digest(path) != NativeCatalogBundle.Digest(shared.Location))
            throw new InvalidDataException($"The prepared native catalog SDK '{requested.Name}' differs from the actual AppHost SDK.");
    }
}
