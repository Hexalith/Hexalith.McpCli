using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;

namespace Catalog.Routing.Contracts;

/// <summary>Route and operation contract declarations for the routing test fixture.</summary>
public static class RoutingCatalogDeclarations
{
    private static readonly JsonElement EmptyObject = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();

    /// <summary>Gets the routing fixture's verified public operation contracts.</summary>
    public static IReadOnlyList<RouteOperationContract> Operations { get; } =
    [
        Create("routing-competing-route", "command", "routing", "interface-wire"),
        Create("routing-computed-envelope", "command", "routing", "computed-envelope"),
        Create("routing-computed-status", "query", "routing", "computed-status"),
        Create("routing-envelope-item", "command", "routing", "envelope-item"),
        Create("routing-get-http2-status", "query", "routing", "get-http2-status"),
        Create("routing-interface-item", "query", "routing", "interface-item-wire"),
        Create("routing-list-items", "query", "routing", "list-items-wire"),
        Create("routing-nullable-idempotency", "command", "routing", "nullable-idempotency"),
        Create("routing-redundant-convention", "query", "routing", "redundant-convention"),
        Create("routing-redundant-interface", "command", "routing", "redundant-interface-wire"),
        Create("routing-renamed-aggregate", "command", "routing", "renamed-aggregate"),
        Create("routing-required-nullable-idempotency", "command", "routing", "required-nullable-idempotency"),
    ];

    private static RouteOperationContract Create(string routeId, string kind, string domain, string messageType)
    {
        var raw = new RouteOperationContract(routeId, "v1", "public", "agent-eligible",
            EmptyObject, EmptyObject, new string('0', 64), kind, domain, messageType);
        return raw with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(raw) };
    }
}
