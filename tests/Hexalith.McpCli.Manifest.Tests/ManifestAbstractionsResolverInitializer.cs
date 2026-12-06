using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using Hexalith.McpCli.Abstractions;

namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Binds published Contracts attributes in Manifest tests to the host Abstractions assembly.</summary>
internal static class ManifestAbstractionsResolverInitializer
{
    private static int _registered;

    [ModuleInitializer]
    internal static void Register()
    {
        if (Interlocked.Exchange(ref _registered, 1) == 1)
        {
            return;
        }

        AssemblyLoadContext.Default.Resolving += static (_, name) =>
            string.Equals(name.Name, "Hexalith.McpCli.Abstractions", StringComparison.Ordinal)
                ? typeof(HexalithModuleAttribute).Assembly
                : null;
    }
}
