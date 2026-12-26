using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;

namespace Catalog.String.Contracts;

/// <summary>Route and operation contract declarations for the string-identifier test fixture.</summary>
public static class StringCatalogDeclarations
{
    private static readonly JsonElement EmptyObject = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();

    /// <summary>Gets the string fixture's verified public operation contracts.</summary>
    public static IReadOnlyList<RouteOperationContract> Operations { get; } =
    [
        Create("string-fixture-assign-member", "command", "string-fixture", typeof(AssignMemberCommand).FullName!),
        Create("string-fixture-escaped-key", "query", "string-fixture", typeof(EscapedKeyQuery).FullName!),
        Create("string-fixture-list-items", "query", "string-fixture", "list-items-wire"),
        Create("string-fixture-lookup", "query", "string-fixture", typeof(LookupQuery).FullName!),
        Create("string-fixture-required-subject", "query", "string-fixture", typeof(RequiredSubjectQuery).FullName!),
    ];

    private static RouteOperationContract Create(string routeId, string kind, string domain, string messageType)
    {
        var raw = new RouteOperationContract(routeId, "v1", "public", "agent-eligible",
            EmptyObject, EmptyObject, new string('0', 64), kind, domain, messageType);
        return raw with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(raw) };
    }
}
