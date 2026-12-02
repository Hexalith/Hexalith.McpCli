using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;

namespace Catalog.Lint.Contracts;

/// <summary>Route and operation contract declarations for the lint test fixture.</summary>
public static class LintCatalogDeclarations
{
    private static readonly JsonElement EmptyObject = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();

    /// <summary>Gets the lint fixture's verified public operation contracts.</summary>
    public static IReadOnlyList<RouteOperationContract> Operations { get; } =
    [
        Create("lint-contract-source", "command", "lint-fixture", "contract-source"),
        Create("lint-inspect-hollow", "query", "lint-fixture", "inspect-hollow"),
        Create("lint-inspect-item", "query", "lint-fixture", "inspect-item"),
        Create("lint-move-item", "command", "lint-fixture", "move-item"),
    ];

    private static RouteOperationContract Create(string routeId, string kind, string domain, string messageType)
    {
        var raw = new RouteOperationContract(routeId, "v1", "public", "agent-eligible",
            EmptyObject, EmptyObject, new string('0', 64), kind, domain, messageType);
        return raw with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(raw) };
    }
}
