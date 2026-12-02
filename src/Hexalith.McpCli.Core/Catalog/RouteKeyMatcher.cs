using Hexalith.EventStore.Contracts.Routing;

namespace Hexalith.McpCli.Core.Catalog;

/// <summary>
/// Matches local catalog operations to EventStore v3 routing-catalog keys, including the command-only
/// <c>clr-short-name-v1</c> compatibility key used by owner contracts whose wire type is a full CLR name while their
/// EventStore <c>RouteOperationContract.MessageType</c> is the short CLR name.
/// </summary>
internal static class RouteKeyMatcher
{
    /// <summary>Gets the primary exact <c>(kind, domain, messageType)</c> routing-catalog key for an operation.</summary>
    internal static (string Kind, string Domain, string MessageType) PrimaryKey(
        OperationKind kind,
        string domain,
        string wireType)
        => (kind == OperationKind.Command ? "command" : "query", domain, wireType);

    /// <summary>
    /// Gets the command-only <c>clr-short-name-v1</c> compatibility key when <paramref name="kind" /> is
    /// <see cref="OperationKind.Command" /> and <paramref name="wireType" /> equals <paramref name="contractType" />'s
    /// full CLR name with a distinct short name.
    /// </summary>
    internal static (string Kind, string Domain, string MessageType)? ShortNameFallbackKey(
        OperationKind kind,
        string domain,
        string wireType,
        Type contractType)
    {
        if (kind != OperationKind.Command
            || !string.Equals(wireType, contractType.FullName, StringComparison.Ordinal))
        {
            return null;
        }

        string shortName = CommandDiscriminatorCompatibility.LookupKey(wireType);
        return string.Equals(shortName, wireType, StringComparison.Ordinal)
            ? null
            : ("command", domain, shortName);
    }

    /// <summary>Finds the unique matching served operation for a local descriptor, or reports ambiguity.</summary>
    internal static (GatewayServedOperation? Served, bool Ambiguous) MatchServed(
        CatalogSnapshot catalog,
        OperationDescriptor operation,
        IReadOnlyList<GatewayServedOperation> servedOperations)
    {
        (string Kind, string Domain, string MessageType) primary = PrimaryKey(
            operation.Kind, operation.Routing.Domain, operation.Routing.WireType);
        GatewayServedOperation? exact = FindServed(servedOperations, primary);
        if (exact is not null)
        {
            return CountLocalPrimaryMatches(catalog, primary) > 1
                ? (null, true)
                : (exact, false);
        }

        (string Kind, string Domain, string MessageType)? fallback = ShortNameFallbackKey(
            operation.Kind, operation.Routing.Domain, operation.Routing.WireType, operation.ContractType);
        if (fallback is null)
        {
            return (null, false);
        }

        GatewayServedOperation? servedFallback = FindServed(servedOperations, fallback.Value);
        if (servedFallback is null)
        {
            return (null, false);
        }

        // Another local operation owns this key as its primary key; fallback does not match it.
        if (CountLocalPrimaryMatches(catalog, fallback.Value) > 0)
        {
            return (null, false);
        }

        return CountLocalFallbackMatches(catalog, fallback.Value) > 1
            ? (null, true)
            : (servedFallback, false);
    }

    private static GatewayServedOperation? FindServed(
        IReadOnlyList<GatewayServedOperation> servedOperations,
        (string Kind, string Domain, string MessageType) key)
        => servedOperations.FirstOrDefault(item =>
            string.Equals(item.Kind, key.Kind, StringComparison.Ordinal)
            && string.Equals(item.Domain, key.Domain, StringComparison.Ordinal)
            && string.Equals(item.MessageType, key.MessageType, StringComparison.Ordinal));

    private static int CountLocalPrimaryMatches(
        CatalogSnapshot catalog,
        (string Kind, string Domain, string MessageType) key)
    {
        int count = 0;
        foreach (ModuleDescriptor module in catalog.Modules)
        {
            foreach (OperationDescriptor op in module.Operations)
            {
                if (PrimaryKey(op.Kind, op.Routing.Domain, op.Routing.WireType) == key)
                {
                    count++;
                }
            }
        }

        return count;
    }

    private static int CountLocalFallbackMatches(
        CatalogSnapshot catalog,
        (string Kind, string Domain, string MessageType) key)
    {
        int count = 0;
        foreach (ModuleDescriptor module in catalog.Modules)
        {
            foreach (OperationDescriptor op in module.Operations)
            {
                if (ShortNameFallbackKey(op.Kind, op.Routing.Domain, op.Routing.WireType, op.ContractType) == key)
                {
                    count++;
                }
            }
        }

        return count;
    }
}
