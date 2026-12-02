using System.Net;
using System.Text;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Sample.Contracts;
using Json.Schema;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Covers every row of the Story 3.7 Slice 1 connected discovery and metadata validation matrix.</summary>
public sealed class ConnectedDiscoveryTests
{
    private const string RootDigest = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    private const string DifferentDigest = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210";

    /// <summary>Connected eligible operations with matching verified local digests report executable true.</summary>
    [Fact]
    public async Task EligibleConnectedOperationsReportExecutableTrueAsync()
    {
        string payload = BuildMetadataJson(SampleCatalogDeclarations.Operations);
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, payload));
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(ModulesDocument), modules);
        modules.Modules.ShouldHaveSingleItem().Name.ShouldBe("sample");
        modules.Modules[0].OperationCount.ShouldBe(3);

        OperationsDocument ops = (await catalog.ListOperationsAsync("sample", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationsDocument), ops);
        ops.Operations.Count.ShouldBe(3);
        ops.Operations.ShouldAllBe(op => op.Executable
            && op.NonExecutableReason == null
            && op.ServedEligibility == ServedEligibilityKinds.AgentEligible
            && op.ContractDigestMatch == true);

        OperationDescriptionDocument desc = (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), desc);
        desc.Executable.ShouldBeTrue();
        desc.NonExecutableReason.ShouldBeNull();
        desc.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
        desc.ContractDigestMatch.ShouldBe(true);
    }

    /// <summary>Gateway-served non-agent eligibility overrides bundled agent-eligible metadata.</summary>
    [Theory]
    [InlineData("UI-only")]
    [InlineData("confirmation-required")]
    [InlineData("step-up")]
    public async Task ServedEligibilityOverridesBundledMetadataAsync(string servedEligibility)
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "create-item");
        RouteOperationContract overridden = create with { Eligibility = servedEligibility };
        overridden = overridden with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(overridden) };
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([overridden])));
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        OperationsDocument ops = (await catalog.ListOperationsAsync("sample", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationsDocument), ops);
        OperationSummary summary = ops.Operations.ShouldHaveSingleItem();
        summary.Executable.ShouldBeFalse();
        summary.NonExecutableReason.ShouldBe(NonExecutableReasons.EligibilityDenied);
        summary.ServedEligibility.ShouldBe(servedEligibility);

        OperationDescriptionDocument desc = (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), desc);
        desc.Executable.ShouldBeFalse();
        desc.NonExecutableReason.ShouldBe(NonExecutableReasons.EligibilityDenied);
        desc.ServedEligibility.ShouldBe(servedEligibility);
    }

    /// <summary>A served operation whose digest differs from the verified local digest reports digest_mismatch.</summary>
    [Fact]
    public async Task DigestMismatchReportsNonExecutableAsync()
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "create-item");
        RouteOperationContract mismatched = create with { Digest = DifferentDigest };
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([mismatched])));
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        OperationsDocument ops = (await catalog.ListOperationsAsync("sample", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationsDocument), ops);
        OperationSummary summary = ops.Operations.ShouldHaveSingleItem();
        summary.Executable.ShouldBeFalse();
        summary.NonExecutableReason.ShouldBe(NonExecutableReasons.DigestMismatch);
        summary.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
        summary.ContractDigestMatch.ShouldBe(false);

        OperationDescriptionDocument desc = (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), desc);
        desc.Executable.ShouldBeFalse();
        desc.NonExecutableReason.ShouldBe(NonExecutableReasons.DigestMismatch);
        desc.ContractDigestMatch.ShouldBe(false);
    }

    /// <summary>Read-only mode marks served eligible commands non-executable with read_only while queries stay executable.</summary>
    [Fact]
    public async Task ReadOnlyBlocksConnectedCommandsOnlyAsync()
    {
        string payload = BuildMetadataJson(SampleCatalogDeclarations.Operations);
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, payload));
        ICatalog catalog = CreateCatalog(handler, readOnly: true);

        OperationDescriptionDocument write = (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), write);
        write.Executable.ShouldBeFalse();
        write.NonExecutableReason.ShouldBe(NonExecutableReasons.ReadOnly);
        write.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
        write.ContractDigestMatch.ShouldBe(true);

        OperationDescriptionDocument read = (await catalog.DescribeAsync("sample.get-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), read);
        read.Executable.ShouldBeTrue();
        read.NonExecutableReason.ShouldBeNull();
    }

    /// <summary>Gateway-served operations absent from loaded Contracts appear with unknown_operation and contractDigestMatch false.</summary>
    [Fact]
    public async Task UnknownServedOperationAppearsAcrossDiscoveryWithUnknownOperationReasonAsync()
    {
        string json = """
            {
              "schemaVersion": 3,
              "generation": 1,
              "rootDigest": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
              "operations": [
                {
                  "routeId": "mystery-create-widget",
                  "contractVersion": "v1",
                  "eligibility": "agent-eligible",
                  "digest": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                  "requestSchema": { "type": "object", "properties": { "WidgetId": { "type": "string" } } },
                  "resultSchema": { "type": "object" },
                  "kind": "command",
                  "domain": "mystery",
                  "messageType": "create-widget"
                }
              ]
            }
            """;
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, json));
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(ModulesDocument), modules);
        modules.Modules.ShouldHaveSingleItem().Name.ShouldBe("mystery");
        modules.Modules[0].OperationCount.ShouldBe(1);

        OperationsDocument ops = (await catalog.ListOperationsAsync("mystery", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationsDocument), ops);
        OperationSummary op = ops.Operations.ShouldHaveSingleItem();
        op.Name.ShouldBe("mystery.create-widget");
        op.Kind.ShouldBe("write");
        op.Executable.ShouldBeFalse();
        op.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        op.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
        op.ContractDigestMatch.ShouldBe(false);

        OperationDescriptionDocument desc = (await catalog.DescribeAsync("mystery.create-widget", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), desc);
        desc.Executable.ShouldBeFalse();
        desc.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        desc.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
        desc.ContractDigestMatch.ShouldBe(false);
        desc.Schema["properties"]!["WidgetId"].ShouldNotBeNull();
    }

    /// <summary>Disabled bundled modules are omitted from connected lists and report not_served on describe.</summary>
    [Fact]
    public async Task DisabledModuleIsOmittedFromListsAndReportsNotServedOnDescribeAsync()
    {
        RouteOperationContract onlyGet = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "get-item");
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([onlyGet])));
        var provider = new CatalogProvider(
            () => [typeof(CreateItemCommand).Assembly, typeof(global::Catalog.Explicit.Contracts.Module).Assembly],
            new RecordingLogger<CatalogProvider>());
        var metadata = new GatewayCatalogMetadataClient(new HttpClient(handler) { BaseAddress = new Uri("http://127.0.0.1:18170/") });
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, true), strict: false, metadata);

        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        modules.Modules.Select(m => m.Name).ShouldBe(["sample"]);
        modules.Modules[0].OperationCount.ShouldBe(1);

        OperationError disabledListError = (await catalog.ListOperationsAsync("explicit-fixture", cancellationToken: TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        disabledListError.Code.ShouldBe("unknown_module");
        disabledListError.Suggestions.ShouldBe(["sample"]);

        OperationDescriptionDocument disabledDesc = (await catalog.DescribeAsync("explicit-fixture.valid", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), disabledDesc);
        disabledDesc.Executable.ShouldBeFalse();
        disabledDesc.NonExecutableReason.ShouldBe(NonExecutableReasons.NotServed);
        disabledDesc.ServedEligibility.ShouldBeNull();
        disabledDesc.ContractDigestMatch.ShouldBeNull();

        OperationDescriptionDocument unservedSample = (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), unservedSample);
        unservedSample.Executable.ShouldBeFalse();
        unservedSample.NonExecutableReason.ShouldBe(NonExecutableReasons.NotServed);
    }

    /// <summary>Metadata HTTP errors, malformed payloads, schemaVersion mismatches, extra fields, and >4 MiB responses fail closed with no offline fallback.</summary>
    [Theory]
    [InlineData(HttpStatusCode.Unauthorized, "secret-token-leak-check", "unauthorized")]
    [InlineData(HttpStatusCode.Forbidden, "secret-token-leak-check", "unauthorized")]
    [InlineData(HttpStatusCode.ServiceUnavailable, "backend down secret-token-leak-check", "gateway_unavailable")]
    [InlineData(HttpStatusCode.OK, "not-json secret-token-leak-check", "invalid_metadata")]
    [InlineData(HttpStatusCode.OK, """{"schemaVersion":2,"generation":1,"rootDigest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","operations":[]}""", "invalid_metadata")]
    [InlineData(HttpStatusCode.OK, """{"schemaVersion":3,"generation":1,"rootDigest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","operations":[],"extra":true}""", "invalid_metadata")]
    [InlineData(HttpStatusCode.OK, """{"schemaVersion":3,"generation":0,"rootDigest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","operations":[]}""", "invalid_metadata")]
    [InlineData(HttpStatusCode.OK, """{"schemaVersion":3,"generation":1,"rootDigest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","operations":[{"routeId":"r1","contractVersion":"v1","eligibility":"agent-eligible","digest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","requestSchema":{},"resultSchema":{},"kind":"command","domain":"sample","messageType":"create-item","extraField":1}]}""", "invalid_metadata")]
    [InlineData(HttpStatusCode.OK, """{"schemaVersion":3,"generation":1,"rootDigest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","operations":[{"routeId":"r1","contractVersion":"v1","eligibility":"unknown-surface","digest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","requestSchema":{},"resultSchema":{},"kind":"command","domain":"sample","messageType":"create-item"}]}""", "invalid_metadata")]
    public async Task MetadataErrorsFailClosedWithZeroFallbackOrLeakageAsync(HttpStatusCode status, string body, string expectedCode)
    {
        var handler = new StubHttpHandler(_ => JsonResponse(status, body));
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        foreach (OperationError? error in new[]
        {
            (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Error,
            (await catalog.ListOperationsAsync("sample", cancellationToken: TestContext.Current.CancellationToken)).Error,
            (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Error,
        })
        {
            OperationError actual = error.ShouldNotBeNull();
            actual.Code.ShouldBe(expectedCode);
            actual.Message.ShouldNotBeNullOrWhiteSpace();
            actual.Message.ShouldNotContain("secret-token-leak-check");
            AssertMatchesSchema(typeof(ModulesDocument), new { error = actual });
        }
    }

    /// <summary>Responses exceeding the 4 MiB byte cap fail closed with invalid_metadata.</summary>
    [Fact]
    public async Task MetadataExceedingFourMiBFailsClosedAsync()
    {
        byte[] oversized = new byte[GatewayCatalogMetadataClient.MaximumByteLength + 1];
        Array.Fill(oversized, (byte)' ');
        var handler = new StubHttpHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new ByteArrayContent(oversized),
        });
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        OperationError error = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        error.Code.ShouldBe("invalid_metadata");
    }

    /// <summary>Connected discovery fetches fresh metadata on every call with Cache-Control: no-store.</summary>
    [Fact]
    public async Task ConnectedDiscoveryDoesNotCacheAcrossCallsAsync()
    {
        int calls = 0;
        RouteOperationContract getOp = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "get-item");
        var handler = new StubHttpHandler(request =>
        {
            request.RequestUri!.PathAndQuery.ShouldBe("/api/v1/routing/catalog");
            request.Headers.CacheControl?.NoStore.ShouldBe(true);
            calls++;
            return calls == 1
                ? JsonResponse(HttpStatusCode.OK, BuildMetadataJson(SampleCatalogDeclarations.Operations, generation: 1))
                : JsonResponse(HttpStatusCode.OK, BuildMetadataJson([getOp], generation: 2));
        });
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        ModulesDocument first = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        first.Modules[0].OperationCount.ShouldBe(3);

        ModulesDocument second = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        second.Modules[0].OperationCount.ShouldBe(1);
        calls.ShouldBe(2);
    }

    /// <summary>Offline mode makes zero HTTP calls and marks every bundled operation offline.</summary>
    [Fact]
    public async Task OfflineDiscoveryMakesZeroHttpCallsAsync()
    {
        int calls = 0;
        var handler = new StubHttpHandler(_ => { calls++; return JsonResponse(HttpStatusCode.OK, "{}"); });
        var provider = new CatalogProvider(() => [typeof(CreateItemCommand).Assembly], new RecordingLogger<CatalogProvider>());
        var metadata = new GatewayCatalogMetadataClient(new HttpClient(handler) { BaseAddress = new Uri("http://127.0.0.1:18170/") });
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, HasGatewayUrl: false), strict: true, metadata);

        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        modules.Modules.ShouldHaveSingleItem().OperationCount.ShouldBe(3);
        OperationsDocument ops = (await catalog.ListOperationsAsync("sample", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        ops.Operations.ShouldAllBe(op => !op.Executable && op.NonExecutableReason == NonExecutableReasons.Offline);
        OperationDescriptionDocument desc = (await catalog.DescribeAsync("sample.create-item", TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        desc.Executable.ShouldBeFalse();
        desc.NonExecutableReason.ShouldBe(NonExecutableReasons.Offline);
        calls.ShouldBe(0);
    }

    private static ICatalog CreateCatalog(HttpMessageHandler handler, bool readOnly)
    {
        var provider = new CatalogProvider(() => [typeof(CreateItemCommand).Assembly], new RecordingLogger<CatalogProvider>());
        var metadata = new GatewayCatalogMetadataClient(new HttpClient(handler) { BaseAddress = new Uri("http://127.0.0.1:18170/") });
        return new CatalogService(provider, new ExecutionAvailability(readOnly, HasGatewayUrl: true), strict: true, metadata);
    }

    private static string BuildMetadataJson(IEnumerable<RouteOperationContract> operations, long generation = 1)
        => JsonSerializer.Serialize(new
        {
            schemaVersion = 3,
            generation,
            rootDigest = RootDigest,
            operations = operations.Select(op => new
            {
                routeId = op.RouteId,
                contractVersion = op.ContractVersion,
                eligibility = op.Eligibility,
                digest = op.Digest,
                requestSchema = op.RequestSchema,
                resultSchema = op.ResultSchema,
                kind = op.Kind,
                domain = op.Domain,
                messageType = op.MessageType,
            }).ToArray(),
        });

    private static HttpResponseMessage JsonResponse(HttpStatusCode status, string content)
        => new(status) { Content = new StringContent(content, Encoding.UTF8, "application/json") };

    private static void AssertMatchesSchema(Type successType, object value)
    {
        JsonSchema schema = JsonSchema.FromText(ResultDocumentSchema.Create(successType).GetRawText());
        JsonElement element = JsonSerializer.SerializeToElement(value, McpCliJson.Result);
        schema.Evaluate(element).IsValid.ShouldBeTrue(element.GetRawText());
    }

    private sealed class StubHttpHandler(Func<HttpRequestMessage, HttpResponseMessage> responder) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
            => Task.FromResult(responder(request));
    }
}
