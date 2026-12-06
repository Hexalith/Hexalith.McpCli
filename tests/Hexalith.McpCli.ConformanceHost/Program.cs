using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using System.Runtime.InteropServices;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Settings;

namespace Hexalith.McpCli.Hosting;

/// <summary>Out-of-process adapter around the production or explicitly packaged fixture CLI and MCP heads.</summary>
internal static class Program
{
    private static (string PackageId, string AssemblyName)[] ManifestEntries()
    {
#if CONFORMANCE_PRODUCTION
        Type manifest = Assembly.Load("Hexalith.McpCli").GetType("Hexalith.McpCli.Hosting.ModuleAssemblyManifest", throwOnError: true)!;
        return ((string PackageId, string AssemblyName)[])manifest.GetField("Entries", BindingFlags.Static | BindingFlags.NonPublic)!.GetValue(null)!;
#else
        return ModuleAssemblyManifest.Entries;
#endif
    }

    private static IReadOnlyList<Assembly> ManifestAssemblies()
        => ManifestEntries().Select(entry => Assembly.Load(new AssemblyName(entry.AssemblyName))).ToArray();

    private static async Task<int> Main(string[] args)
    {
        _ = CatalogBuilder.Build([]);

        if (args is ["--assembly-references", .. var files])
        {
            return ReportAssemblyReferences(files);
        }

        if (args is ["--validate-vectors", .. var vectors])
        {
            return await VectorCompatibilityValidator.ValidateAsync(ManifestAssemblies(), vectors).ConfigureAwait(false);
        }

        if (args is ["--routing-catalog"])
        {
            Console.Out.WriteLine(BuildRoutingCatalogJson(ManifestAssemblies()));
            return 0;
        }

        if (args is ["--full-catalog"])
        {
            CatalogSnapshot snapshot = CatalogBuilder.Build(ManifestAssemblies());
            Console.Out.WriteLine(JsonSerializer.Serialize(snapshot, Hexalith.McpCli.Core.Serialization.McpCliJson.Result));
            return snapshot.Diagnostics.Count == 0 ? 0 : 1;
        }

        if (args is ["--inventory", string inventory])
        {
            var provider = new CatalogProvider(() => ManifestAssemblies(),
                Microsoft.Extensions.Logging.Abstractions.NullLogger<CatalogProvider>.Instance);
            var catalog = new CatalogService(provider, new ExecutionAvailability(false, false), strict: true);
            var reports = new List<string>();
            var findings = Hexalith.McpCli.Core.Tests.InventoryCoverageGate.CheckFile(inventory, catalog, provider, reports);
            // Reports never change the exit code; stdout stays the findings array.
            foreach (string report in reports)
            {
                Console.Error.WriteLine("reported: " + report);
            }

            Console.Out.WriteLine(JsonSerializer.Serialize(findings));
            return findings.Count == 0 ? 0 : 1;
        }

        if (args is ["--manifest-catalog"])
        {
            object[] packages = ManifestEntries().Select(entry => new
            {
                packageId = entry.PackageId,
                assemblyName = entry.AssemblyName,
                operations = CatalogBuilder.Build([Assembly.Load(new AssemblyName(entry.AssemblyName))])
                    .Modules.SelectMany(module => module.Operations.Select(operation => new
                    {
                        name = operation.Name,
                        kind = operation.Kind.ToString().ToLowerInvariant(),
                        shape = Hexalith.McpCli.Core.Tests.OperationShape.From(module, operation).Key,
                    }))
                    .ToArray(),
            }).Cast<object>().ToArray();
            Console.Out.WriteLine(JsonSerializer.Serialize(packages));
            return 0;
        }

        Type runnerType = Assembly.Load(new AssemblyName("Hexalith.McpCli"))
            .GetType("Hexalith.McpCli.Cli.CliRunner", throwOnError: true)!;
        ConstructorInfo constructor = runnerType.GetConstructor(BindingFlags.Instance | BindingFlags.NonPublic,
            binder: null, [typeof(ProfileStore), typeof(Func<IReadOnlyList<Assembly>>)], modifiers: null)!;
        Func<IReadOnlyList<Assembly>> manifest = ManifestAssemblies;
        string? profilePath = Environment.GetEnvironmentVariable("MCPCLI_CONFORMANCE_PROFILE_PATH");
        object runner = constructor.Invoke([new ProfileStore(profilePath), manifest]);
        MethodInfo invoke = runnerType.GetMethod("InvokeAsync", BindingFlags.Instance | BindingFlags.NonPublic,
            binder: null, [typeof(IReadOnlyList<string>), typeof(CancellationToken)], modifiers: null)!;
        return await ((Task<int>)invoke.Invoke(runner, [args, CancellationToken.None])!).ConfigureAwait(false);
    }

    private static int ReportAssemblyReferences(string[] files)
    {
        HashSet<string> framework = Directory.EnumerateFiles(RuntimeEnvironment.GetRuntimeDirectory(), "*.dll")
            .Select(Path.GetFileNameWithoutExtension)
            .OfType<string>()
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
        var result = new Dictionary<string, string[]>(StringComparer.OrdinalIgnoreCase);
        foreach (string file in files)
        {
            using FileStream stream = File.OpenRead(Path.Combine(AppContext.BaseDirectory, file));
            using var image = new PEReader(stream);
            MetadataReader metadata = image.GetMetadataReader();
            result.Add(file, metadata.AssemblyReferences
                .Select(handle => metadata.GetString(metadata.GetAssemblyReference(handle).Name))
                .Where(name => !framework.Contains(name))
                .Order(StringComparer.Ordinal)
                .ToArray());
        }

        string selected = AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES") as string
            ?? throw new InvalidOperationException("The .NET host did not report its selected runtime assemblies.");
        string[] selectedAssemblies = selected.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries);
        Console.Out.WriteLine(JsonSerializer.Serialize(new { references = result, selectedAssemblies }));
        return 0;
    }

    private static string BuildRoutingCatalogJson(IReadOnlyList<Assembly> assemblies)
    {
        var seenRouteIds = new HashSet<string>(StringComparer.Ordinal);
        var operations = new List<object>();
        foreach (Assembly assembly in assemblies)
        {
            foreach (RouteCatalogDeclarationSourceAttribute attribute in assembly
                .GetCustomAttributes(typeof(RouteCatalogDeclarationSourceAttribute), inherit: false)
                .OfType<RouteCatalogDeclarationSourceAttribute>())
            {
                if (attribute.SourceType?.GetProperty("Operations", BindingFlags.Public | BindingFlags.Static)?.GetValue(null)
                    is not IEnumerable<RouteOperationContract> contracts)
                {
                    continue;
                }

                foreach (RouteOperationContract contract in contracts)
                {
                    if (!string.Equals(contract.Ingress, "public", StringComparison.Ordinal)
                        || contract.Kind is not ("command" or "query")
                        || string.IsNullOrEmpty(contract.Domain)
                        || string.IsNullOrEmpty(contract.MessageType)
                        || !seenRouteIds.Add(contract.RouteId))
                    {
                        continue;
                    }

                    operations.Add(new
                    {
                        routeId = contract.RouteId,
                        contractVersion = contract.ContractVersion,
                        eligibility = contract.Eligibility,
                        digest = contract.Digest,
                        requestSchema = contract.RequestSchema,
                        resultSchema = contract.ResultSchema,
                        kind = contract.Kind,
                        domain = contract.Domain,
                        messageType = contract.MessageType,
                    });
                }
            }
        }

        return JsonSerializer.Serialize(new
        {
            schemaVersion = 3,
            generation = 1,
            rootDigest = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
            operations,
        });
    }
}
