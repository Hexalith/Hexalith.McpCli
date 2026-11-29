using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

using Aspire.Hosting;
using Aspire.Hosting.ApplicationModel;

using Hexalith.EventStore.Aspire;

namespace Hexalith.McpCli.AppHost;

/// <summary>Owns the genuine SDK and Platform preparations used by the bundle producer and local fallback.</summary>
internal sealed class NativeCatalogPreparation(
    DevelopmentRouteCatalogPreparedOwner tenants,
    DevelopmentRouteCatalogPreparedOwner? projects,
    string readerDirectory,
    JsonElement partyArtifacts) : IAsyncDisposable
{
    /// <summary>The selected Tenant owner and its SDK metadata snapshot.</summary>
    internal DevelopmentRouteCatalogPreparedOwner Tenants => tenants;

    /// <summary>The selected Projects owner and its SDK metadata snapshot, when enrolled.</summary>
    internal DevelopmentRouteCatalogPreparedOwner? Projects => projects;

    /// <summary>The audited Platform reader's output and copied Parties owner dependencies.</summary>
    internal string PartyOutput => Path.Combine(readerDirectory, "output");

    /// <summary>The Platform reader's actual loaded Parties declaration and adapter artifacts.</summary>
    internal JsonElement PartyArtifacts => partyArtifacts;

    /// <summary>Retains the public identity and digest fields from the genuine preparation receipts.</summary>
    internal JsonObject CaptureEvidence() => NativeCatalogPreparationEvidence.Capture(
        Path.Combine(tenants.Directory, "preparation.json"), Path.Combine(readerDirectory, "preparation.json"),
        projects is null ? null : Path.Combine(projects.Directory, "preparation.json"));

    /// <summary>Prepares and validates all selected owners without building or starting a topology.</summary>
    internal static async Task<NativeCatalogPreparation> CreateAsync(IDistributedApplicationBuilder builder,
        IResourceBuilder<ProjectResource> tenants, IResourceBuilder<ProjectResource>? projects, string directory, string owner,
        CancellationToken token)
    {
        DevelopmentRouteCatalogPreparedOwner? tenantOwner = null;
        DevelopmentRouteCatalogPreparedOwner? projectsOwner = null;
        try
        {
            tenantOwner = await NativeCatalogRuntime.PreparationSource(builder, tenants)
                .PrepareEventStoreDevelopmentOwnerAsync("Hexalith.Tenants.Contracts.dll",
                    "Hexalith.Tenants.Server.dll", TimeSpan.FromMinutes(3), token).ConfigureAwait(false);
            string root = RepositoryProjectPaths.GetRepositoryRoot();
            string adapter = Path.Combine(NativeSourceFixtures.ModuleRoot(root, "Hexalith.Parties"), "src",
                "Hexalith.Parties.EventStoreExtensions", "bin", "Release", "net11.0", "Hexalith.Parties.EventStoreExtensions.dll");
            string contracts = Path.Combine(Path.GetDirectoryName(adapter)!, "Hexalith.Parties.Contracts.dll");
            // The Platform reader independently validates the actual separate adapter and compiled declarations.
            JsonElement artifacts = default;
            await NativeCatalogTool.RunOwnedPreparationAsync(directory, owner, async () =>
            {
                using JsonDocument receipt = await NativeCatalogTool.GenerateAsync(new DirectoryInfo(root), directory,
                    owner, "eventstore", "5.7.1", [(contracts, adapter, "parties")], token).ConfigureAwait(false);
                artifacts = receipt.RootElement.GetProperty("loadedArtifacts").Clone();
                foreach (JsonElement artifact in artifacts.EnumerateArray())
                {
                    string path = artifact.GetProperty("path").GetString()!;
                    if (artifact.GetProperty("sha256").GetString() != Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(path))))
                        throw new InvalidDataException("The Platform reader's actual loaded artifact changed after preparation.");
                }
            }).ConfigureAwait(false);
            string reader = Path.Combine(directory, "reader");
            string output = Path.Combine(reader, "output");
            foreach (Assembly shared in AppDomain.CurrentDomain.GetAssemblies().Where(assembly =>
                assembly.GetName().Name?.StartsWith("Hexalith.EventStore.", StringComparison.Ordinal) == true))
            {
                string path = Path.Combine(output, shared.GetName().Name + ".dll");
                if (File.Exists(path) && (!File.ReadAllBytes(path).AsSpan().SequenceEqual(File.ReadAllBytes(shared.Location))
                    || AssemblyName.GetAssemblyName(path).FullName != shared.FullName))
                    throw new InvalidDataException("The separately prepared reader SDK differs from the actual AppHost SDK.");
            }
            if (projects is not null)
                projectsOwner = await NativeCatalogRuntime.PreparationSource(builder, projects)
                    .PrepareEventStoreDevelopmentOwnerAsync("Hexalith.Projects.Contracts.dll",
                        "Hexalith.Projects.EventStoreExtensions.dll", TimeSpan.FromMinutes(3), token).ConfigureAwait(false);
            return new(tenantOwner, projectsOwner, reader, artifacts);
        }
        catch (Exception failure)
        {
            await NativeCatalogCleanup.RunAsync(failure,
                () => tenantOwner?.DisposeAsync() ?? ValueTask.CompletedTask,
                () => projectsOwner?.DisposeAsync() ?? ValueTask.CompletedTask).ConfigureAwait(false);
            throw;
        }
    }

    /// <inheritdoc />
    public async ValueTask DisposeAsync() => await NativeCatalogCleanup.RunAsync(null,
        tenants.DisposeAsync, () => projects?.DisposeAsync() ?? ValueTask.CompletedTask).ConfigureAwait(false);
}
