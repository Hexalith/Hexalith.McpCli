namespace Hexalith.McpCli.Core.Catalog;

/// <summary>Provides the shared discovery documents used by both heads.</summary>
public interface ICatalog
{
    /// <summary>Lists declared (offline) or gateway-served (connected) modules.</summary>
    /// <param name="cancellationToken">Cancels connected metadata retrieval.</param>
    Task<CatalogLookupResult<ModulesDocument>> ListModulesAsync(CancellationToken cancellationToken = default);

    /// <summary>Lists the operations of one module.</summary>
    /// <param name="module">A non-empty module name, checked by the head.</param>
    /// <param name="kind">An optional public kind: <c>read</c> or <c>write</c>.</param>
    /// <param name="cancellationToken">Cancels connected metadata retrieval.</param>
    Task<CatalogLookupResult<OperationsDocument>> ListOperationsAsync(string module, string? kind = null, CancellationToken cancellationToken = default);

    /// <summary>Describes one operation and its connected or offline executability.</summary>
    /// <param name="operation">A non-empty operation name, checked by the head.</param>
    /// <param name="cancellationToken">Cancels connected metadata retrieval.</param>
    Task<CatalogLookupResult<OperationDescriptionDocument>> DescribeAsync(string operation, CancellationToken cancellationToken = default);
}
