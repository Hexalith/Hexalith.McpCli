using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using Hexalith.McpCli.Abstractions;

namespace Hexalith.McpCli.TestFixtures;

/// <summary>Binds published Contracts attributes in test catalogs to the host Abstractions assembly.</summary>
internal static class AbstractionsResolverInitializer
{
    private static int _registered;

    /// <summary>Registers the binding before any test can inspect an enrolled assembly.</summary>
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
