using System.Net;
using System.Reflection;
using System.Reflection.Emit;
using System.Text.Json.Serialization;
using Hexalith.EventStore.Contracts.Authorization;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Sample.Contracts;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

public sealed partial class ConnectedDiscoveryTests
{
    /// <summary>Gateway group names are stable and never reuse a disabled bundled module name.</summary>
    [Fact]
    public async Task GatewayGroupAvoidsLocalNamesEvenWhenTheyAreDisabledAsync()
    {
        const string reserved = "gateway-domain-sample";
        var disabled = new SyntheticContractsAssembly([typeof(DupFirstCommand)], [], reserved);
        RouteOperationContract first = CreateServedContract("sample-unknown", "query", "sample", "gateway-only");
        RouteOperationContract second = CreateServedContract("reserved-unknown", "query", "gateway-domain-sample", "other");
        RouteOperationContract[] inventory = [first];
        ICatalog catalog = CreateCatalog(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson(inventory))),
            readOnly: false, manifest: [typeof(CreateItemCommand).Assembly, disabled]);
        CancellationToken token = TestContext.Current.CancellationToken;

        string group = (await catalog.ListModulesAsync(token)).Document.ShouldNotBeNull().Modules.ShouldHaveSingleItem().Name;
        group.ShouldStartWith("gateway-domain-sample-wire-");
        (await catalog.ListOperationsAsync(reserved, cancellationToken: token)).Error.ShouldNotBeNull().Code.ShouldBe("unknown_module");
        (await catalog.DescribeAsync(reserved + ".dup-first", token)).Document.ShouldNotBeNull().NonExecutableReason.ShouldBe(NonExecutableReasons.NotServed);

        inventory = [second, first, SampleCatalogDeclarations.Operations[0]];
        ModulesDocument modules = (await catalog.ListModulesAsync(token)).Document.ShouldNotBeNull();
        modules.Modules.Select(module => module.Name).ShouldBe(["gateway-domain-gateway-domain-sample", group, "sample"]);
        string gatewayOnly = (await catalog.ListOperationsAsync(group, cancellationToken: token)).Document.ShouldNotBeNull()
            .Operations.ShouldHaveSingleItem().Name;
        (await catalog.DescribeAsync(gatewayOnly, token)).Document.ShouldNotBeNull()
            .NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
    }

}
