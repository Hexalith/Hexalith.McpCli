using System.Text.Json;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Sample.Contracts;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Checks the shared public discovery documents in offline mode.</summary>
public sealed class CatalogServiceTests
{
    /// <summary>Lists a declared module and applies the public read/write filter in offline mode.</summary>
    [Fact]
    public async Task ListsModuleAndFilteredOperationsAsync()
    {
        ICatalog catalog = CreateOffline(readOnly: false);

        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        modules.Modules.Count.ShouldBe(1);
        modules.Modules[0].Name.ShouldBe("sample");
        modules.Modules[0].OperationCount.ShouldBe(3);

        OperationsDocument reads = (await catalog.ListOperationsAsync("sample", "read", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        reads.Operations.Count.ShouldBe(1);
        reads.Operations[0].Name.ShouldBe("sample.get-item");
        reads.Operations[0].Kind.ShouldBe("read");
        reads.Operations[0].Executable.ShouldBeFalse();
        reads.Operations[0].NonExecutableReason.ShouldBe(NonExecutableReasons.Offline);

        OperationsDocument writes = (await catalog.ListOperationsAsync("sample", "write", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        writes.Operations.Count.ShouldBe(2);
        writes.Operations.ShouldAllBe(item => item.Kind == "write" && !item.Executable && item.NonExecutableReason == NonExecutableReasons.Offline);
    }

    /// <summary>A flagged, marked assembly with no operations remains visible beside a callable module in offline mode.</summary>
    [Fact]
    public async Task MarkedEmptyModuleRemainsDiscoverableAsync()
    {
        var provider = new CatalogProvider(
            () => [typeof(CreateItemCommand).Assembly, typeof(Manifest.MarkedEmpty.Contracts.Module).Assembly],
            new RecordingLogger<CatalogProvider>());
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, false), strict: false);

        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        ModuleSummary empty = modules.Modules.Single(item => item.OperationCount == 0);
        OperationsDocument operations = (await catalog.ListOperationsAsync(empty.Name, cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();

        operations.Operations.ShouldBeEmpty();
    }

    /// <summary>Unknown names have only the specified error fields and nearest suggestions.</summary>
    [Fact]
    public async Task UnknownNamesReturnCanonicalSuggestionsAsync()
    {
        ICatalog catalog = CreateOffline(readOnly: false);

        OperationError unknownModule = (await catalog.ListOperationsAsync("smple", cancellationToken: TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        JsonElement moduleJson = JsonSerializer.SerializeToElement(unknownModule, McpCliJson.Result);
        unknownModule.Code.ShouldBe("unknown_module");
        unknownModule.Suggestions.ShouldBe(["sample"]);
        moduleJson.EnumerateObject().Select(item => item.Name).ShouldBe(["code", "module", "suggestions"]);

        OperationError unknownOperation = (await catalog.DescribeAsync("sample.get-itm", TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        unknownOperation.Code.ShouldBe("unknown_operation");
        unknownOperation.Suggestions![0].ShouldBe("sample.get-item");
    }

    /// <summary>Offline inspection always marks operations non-executable with reason offline.</summary>
    [Fact]
    public async Task OfflineDescriptionsReportOfflineReasonAsync()
    {
        ICatalog catalog = CreateOffline(readOnly: true);

        OperationDescriptionDocument write = (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        write.Kind.ShouldBe("write");
        write.Executable.ShouldBeFalse();
        write.NonExecutableReason.ShouldBe(NonExecutableReasons.Offline);
        write.ServedEligibility.ShouldBeNull();
        write.ContractDigestMatch.ShouldBeNull();
        write.Envelope.ShouldNotBeNull().FixedTenant.ShouldBe("sample-tenant");
        write.Envelope.ShouldNotBeNull().Arguments.ShouldNotContain("tenant");
        write.Envelope.ShouldNotBeNull().Arguments.ShouldContain("idempotencyKey");

        OperationDescriptionDocument read = (await catalog.DescribeAsync("sample.get-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        read.Kind.ShouldBe("read");
        read.Executable.ShouldBeFalse();
        read.NonExecutableReason.ShouldBe(NonExecutableReasons.Offline);
        read.Envelope.ShouldNotBeNull().Arguments.ShouldContain("pageSize");
        read.Envelope.ShouldNotBeNull().Arguments.ShouldNotContain("idempotencyKey");
    }

    /// <summary>A nullable mapped key remains required when serializer metadata requires it.</summary>
    [Fact]
    public async Task RequiredNullableIdempotencyAppearsInDiscoveryAsync()
    {
        var provider = new CatalogProvider(() => [typeof(global::Catalog.Routing.Contracts.Module).Assembly],
            new RecordingLogger<CatalogProvider>());
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, false), strict: false);

        OperationDescriptionDocument description = (await catalog.DescribeAsync("routing-fixture.required-nullable-idempotency", TestContext.Current.CancellationToken))
            .Document.ShouldNotBeNull();
        description.Envelope.ShouldNotBeNull().IdempotencyKeyRequired.ShouldBeTrue();
        description.Schema["properties"]!["Idempotency"]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
    }

    /// <summary>Optional fields are absent, and payload schema casing stays unchanged.</summary>
    [Fact]
    public async Task DescriptionSerializationPreservesContractShapeAsync()
    {
        ICatalog catalog = CreateOffline(readOnly: false);
        OperationDescriptionDocument description = (await catalog.DescribeAsync("sample.get-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();

        JsonElement json = JsonSerializer.SerializeToElement(description, McpCliJson.Result);
        json.GetProperty("executable").GetBoolean().ShouldBeFalse();
        json.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.Offline);
        json.TryGetProperty("servedEligibility", out _).ShouldBeFalse();
        json.TryGetProperty("contractDigestMatch", out _).ShouldBeFalse();
        json.GetProperty("schema").GetProperty("properties").TryGetProperty("ItemId", out _).ShouldBeTrue();
        json.GetProperty("envelope").TryGetProperty("fixedTenant", out _).ShouldBeTrue();
        json.GetProperty("lintFindings").ValueKind.ShouldBe(JsonValueKind.Array);
    }

    private static ICatalog CreateOffline(bool readOnly)
    {
        var provider = new CatalogProvider(() => [typeof(CreateItemCommand).Assembly], new RecordingLogger<CatalogProvider>());
        return new CatalogService(provider, new ExecutionAvailability(readOnly, false), strict: true);
    }
}
