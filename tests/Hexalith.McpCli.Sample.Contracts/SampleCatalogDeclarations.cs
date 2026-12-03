using System.Text.Json.Nodes;
using System.Text.Json.Schema;
using Hexalith.EventStore.Contracts.Authorization;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Routing;

namespace Hexalith.McpCli.Sample.Contracts;

/// <summary>Result shape for the sample item query.</summary>
/// <param name="ItemId">The sample item identifier.</param>
/// <param name="Title">The sample item title.</param>
public sealed record SampleItemResult(string ItemId, string Title);

/// <summary>Owner-style route and operation contract declarations for the synthetic sample module.</summary>
public static class SampleCatalogDeclarations
{
    private static readonly JsonSchemaExporterOptions SchemaOptions = new()
    {
        TransformSchemaNode = (context, node) => context.TypeInfo.Type == typeof(SampleItemId)
            ? new JsonObject { ["type"] = "string" }
            : node,
    };

    /// <summary>Gets the sample module's route declarations.</summary>
    public static IReadOnlyList<RouteContractDeclaration> Routes { get; } =
    [
        new("sample-create-item", "command", "sample", "create-item", null, "v1", 1,
            "workload", EventStoreOperationIdentifiers.DomainServiceProcess, new("platform:sample", "sample:create"), [],
            new(typeof(CreateItemCommand).FullName!, "exact", ["create-item"], "domain-service", null, [])),
        new("sample-rename-item-wire", "command", "sample", "rename-item-wire", null, "v1", 1,
            "workload", EventStoreOperationIdentifiers.DomainServiceProcess, new("platform:sample", "sample:rename"), [],
            new(typeof(RenameItemCommand).FullName!, "exact", ["rename-item-wire"], "domain-service", null, [])),
        new("sample-get-item", "query", "sample", "get-item", "sample-items", "v1", null,
            "workload", EventStoreOperationIdentifiers.DomainServiceQuery, null, [],
            new(typeof(GetItemQuery).FullName!, "exact", ["get-item"], "domain-service", "projection", [])),
    ];

    /// <summary>Gets the sample module's verified operation contracts with canonical SHA-256 digests.</summary>
    public static IReadOnlyList<RouteOperationContract> Operations { get; } =
    [
        CreateVerifiedOperation(Routes[0], typeof(CreateItemCommand), typeof(SubmitCommandResponse)),
        CreateVerifiedOperation(Routes[1], typeof(RenameItemCommand), typeof(SubmitCommandResponse)),
        CreateVerifiedOperation(Routes[2], typeof(GetItemQuery), typeof(SampleItemResult)),
    ];

    private static RouteOperationContract CreateVerifiedOperation(RouteContractDeclaration route, Type request, Type result)
    {
        RouteCatalogValidator.ValidateDeclaration(route);
        return RouteOperationSchema.Create(route, request, result,
            "public", "agent-eligible", SampleSerializerOptions.Options, SchemaOptions);
    }
}
