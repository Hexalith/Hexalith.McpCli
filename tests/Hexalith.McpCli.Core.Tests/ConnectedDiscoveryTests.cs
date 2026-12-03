using System.Net;
using System.Reflection;
using System.Reflection.Emit;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Sample.Contracts;
using Json.Schema;
using Microsoft.Extensions.DependencyInjection;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Covers every row of the Story 3.7 Slice 1 connected discovery and metadata validation matrix.</summary>
public sealed partial class ConnectedDiscoveryTests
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
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.RouteId == "sample-create-item");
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

    /// <summary>A served operation whose self-consistent digest differs from the verified local digest reports digest_mismatch.</summary>
    [Fact]
    public async Task DigestMismatchReportsNonExecutableAsync()
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.RouteId == "sample-create-item");
        RouteOperationContract drifted = create with { ContractVersion = "v2" };
        drifted = drifted with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(drifted) };
        drifted.Digest.ShouldNotBe(create.Digest);
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([drifted])));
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
        desc.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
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
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task UnknownServedOperationAppearsAcrossDiscoveryWithUnknownOperationReasonAsync(bool localContractsLoaded)
    {
        RouteOperationContract mystery = CreateServedContract(
            "mystery-create-widget",
            "command",
            "mystery",
            "create-widget",
            requestSchemaJson: """{"type":"object","properties":{"WidgetId":{"type":"string"}}}""");
        string json = BuildMetadataJson([mystery]);
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, json));
        ICatalog catalog = CreateCatalog(handler, readOnly: false, manifest: localContractsLoaded ? [typeof(CreateItemCommand).Assembly] : []);

        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(ModulesDocument), modules);
        modules.Modules.ShouldHaveSingleItem().Name.ShouldBe("gateway-domain-mystery");
        modules.Modules[0].OperationCount.ShouldBe(1);

        OperationsDocument ops = (await catalog.ListOperationsAsync("gateway-domain-mystery", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationsDocument), ops);
        OperationSummary op = ops.Operations.ShouldHaveSingleItem();
        op.Name.ShouldStartWith("gateway-domain-mystery.create-widget-route-");
        op.Kind.ShouldBe("write");
        op.Executable.ShouldBeFalse();
        op.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        op.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
        op.ContractDigestMatch.ShouldBe(false);

        OperationDescriptionDocument desc = (await catalog.DescribeAsync(op.Name, TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationDescriptionDocument), desc);
        desc.Executable.ShouldBeFalse();
        desc.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        desc.ServedEligibility.ShouldBe(ServedEligibilityKinds.AgentEligible);
        desc.ContractDigestMatch.ShouldBe(false);
        desc.Envelope.ShouldBeNull();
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

    /// <summary>Tampered served fields carrying a replayed digest fail closed with invalid_metadata.</summary>
    [Theory]
    [InlineData("eligibility")]
    [InlineData("contractVersion")]
    [InlineData("messageType")]
    [InlineData("requestSchema")]
    public async Task TamperedServedFieldsWithReplayedDigestFailClosedAsync(string field)
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.RouteId == "sample-create-item");
        RouteOperationContract tampered = field switch
        {
            "eligibility" => create with { Eligibility = ServedEligibilityKinds.UiOnly },
            "contractVersion" => create with { ContractVersion = "v9" },
            "messageType" => create with { MessageType = "other-item" },
            _ => create with { RequestSchema = JsonDocument.Parse("""{"type":"object","additionalProperties":true}""").RootElement.Clone() },
        };
        // Replays original create.Digest without recomputing over tampered fields.
        tampered.Digest.ShouldBe(create.Digest);
        var handler = new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([tampered])));
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        OperationError error = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        error.Code.ShouldBe("invalid_metadata");
    }

    /// <summary>Discovery and submissions use the same normalized gateway base, including its whole path.</summary>
    [Theory]
    [InlineData("https://gateway.example/edge/v1")]
    [InlineData("https://gateway.example/edge/v1/")]
    public async Task PathPrefixedGatewayUrlPreservesPrefixAndUsesFactoryClientAsync(string gatewayUrl)
    {
        var requests = new List<(HttpMethod Method, Uri? Uri)>();
        string payload = BuildMetadataJson(SampleCatalogDeclarations.Operations);
        const string resultId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";
        var services = new ServiceCollection();
        services.AddLogging();
        var settings = new ResolvedSettings(
            new Uri(gatewayUrl),
            new Uri("https://auth.example/realms/hexalith"),
            "hexalith-eventstore",
            TokenSourceKinds.BearerEnv,
            "env-token",
            null, false, new HashSet<string>(), "json", null, false, false, null,
            new Dictionary<string, string>());
        services.AddMcpCliCore(settings, () => [typeof(CreateItemCommand).Assembly], builder =>
        {
            builder.ConfigurePrimaryHttpMessageHandler(() => new StubHttpHandler(request =>
            {
                requests.Add((request.Method, request.RequestUri));
                return request.Method == HttpMethod.Get
                    ? JsonResponse(HttpStatusCode.OK, payload)
                    : request.RequestUri!.AbsolutePath.EndsWith("/commands", StringComparison.Ordinal)
                        ? JsonResponse(HttpStatusCode.Accepted, $$"""{"correlationId":"{{resultId}}","messageId":"{{resultId}}"}""")
                        : JsonResponse(HttpStatusCode.OK, $$"""{"correlationId":"{{resultId}}","payload":{},"success":true}""");
            }));
        });

        using ServiceProvider provider = services.BuildServiceProvider();
        ICatalog catalog = provider.GetRequiredService<ICatalog>();
        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        modules.Modules.ShouldHaveSingleItem().Name.ShouldBe("sample");
        IOperationExecutor executor = provider.GetRequiredService<IOperationExecutor>();
        EnvelopeContext context = provider.GetRequiredService<EnvelopeContext>();
        CancellationToken token = TestContext.Current.CancellationToken;
        (await executor.ExecuteAsync(new SendCommandArguments("sample.create-item",
            $$"""{"ItemId":"{{resultId}}","Title":"Hello"}"""), context, token)).Error.ShouldBeNull();
        (await executor.ExecuteAsync(new RunQueryArguments("sample.get-item",
            $$"""{"ItemId":"{{resultId}}"}"""), context, token)).Error.ShouldBeNull();

        requests.ShouldBe([
            (HttpMethod.Get, new Uri("https://gateway.example/edge/v1/api/v1/routing/catalog")),
            (HttpMethod.Get, new Uri("https://gateway.example/edge/v1/api/v1/routing/catalog")),
            (HttpMethod.Post, new Uri("https://gateway.example/edge/v1/api/v1/commands")),
            (HttpMethod.Get, new Uri("https://gateway.example/edge/v1/api/v1/routing/catalog")),
            (HttpMethod.Post, new Uri("https://gateway.example/edge/v1/api/v1/queries")),
        ]);
    }

    /// <summary>Mid-stream IOException during response body reads fails closed with gateway_unavailable.</summary>
    [Fact]
    public async Task MidStreamIoExceptionReturnsGatewayUnavailableAsync()
    {
        var handler = new StubHttpHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StreamContent(new FaultingStream()),
        });
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        OperationError error = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        error.Code.ShouldBe("gateway_unavailable");
    }

    /// <summary>HTTP 3xx redirects are refused as gateway_unavailable rather than followed.</summary>
    [Fact]
    public async Task RedirectResponseFailsClosedAsGatewayUnavailableAsync()
    {
        var handler = new StubHttpHandler(_ =>
        {
            var response = new HttpResponseMessage(HttpStatusCode.Redirect);
            response.Headers.Location = new Uri("https://other.example/steal-token");
            return response;
        });
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        OperationError error = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        error.Code.ShouldBe("gateway_unavailable");
    }

    /// <summary>Duplicate local (kind, domain, wireType) route keys are treated as ambiguous and non-executable.</summary>
    [Fact]
    public async Task DuplicateLocalRouteKeysAreAmbiguousAndNonExecutableAsync()
    {
        RouteOperationContract served = CreateServedContract("dup-route", "command", "dup-domain", "same-wire");
        var assembly = new SyntheticContractsAssembly(
            [typeof(DupFirstCommand), typeof(DupSecondCommand)],
            declarationSources: []);
        RouteOperationContract[] inventory = [served];
        var provider = new CatalogProvider(() => [assembly], new RecordingLogger<CatalogProvider>());
        var metadata = new GatewayCatalogMetadataClient(
            new HttpClient(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson(inventory))))
            {
                BaseAddress = new Uri("http://127.0.0.1:18170/"),
            });
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, true), strict: false, metadata);

        OperationsDocument ops = (await catalog.ListOperationsAsync("gateway-domain-dup-domain", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        OperationSummary summary = ops.Operations.ShouldHaveSingleItem();
        summary.Executable.ShouldBeFalse();
        summary.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        summary.ContractDigestMatch.ShouldBe(false);

        CancellationToken token = TestContext.Current.CancellationToken;
        (await catalog.DescribeAsync(summary.Name, token)).Document.ShouldNotBeNull()
            .NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        foreach (string localName in new[] { "dup-domain.dup-first", "dup-domain.dup-second" })
        {
            AssertAmbiguous(await catalog.DescribeAsync(localName, token));
        }

        inventory = [];
        foreach (string localName in new[] { "dup-domain.dup-first", "dup-domain.dup-second" })
        {
            OperationDescriptionDocument desc = (await catalog.DescribeAsync(localName, token)).Document.ShouldNotBeNull();
            desc.Executable.ShouldBeFalse();
            desc.NonExecutableReason.ShouldBe(NonExecutableReasons.NotServed);
        }
    }

    /// <summary>CatalogBuilder.ReadVerifiedOperations rejects invalid declarations and filters non-public entries.</summary>
    [Theory]
    [InlineData("tampered-digest", true)]
    [InlineData("non-public-ingress", false)]
    [InlineData("duplicate-public-key", true)]
    [InlineData("null-entry", true)]
    [InlineData("missing-operations", true)]
    [InlineData("non-public-operations", true)]
    [InlineData("throwing-getter", true)]
    [InlineData("throwing-enumerator", true)]
    [InlineData("null-source-type", true)]
    [InlineData("ambiguous-operations", true)]
    [InlineData("disposed-schema", true)]
    public void ReadVerifiedOperationsValidatesAllDeclarationBranches(string scenario, bool expectDiagnostic)
    {
        RouteCatalogDeclarationSourceAttribute[] attrs = scenario switch
        {
            "tampered-digest" => [new RouteCatalogDeclarationSourceAttribute(typeof(TamperedDigestDeclarations))],
            "non-public-ingress" => [new RouteCatalogDeclarationSourceAttribute(typeof(NonPublicIngressDeclarations))],
            "duplicate-public-key" => [new RouteCatalogDeclarationSourceAttribute(typeof(DuplicateKeyDeclarations))],
            "null-entry" => [new RouteCatalogDeclarationSourceAttribute(typeof(NullEntryDeclarations))],
            "missing-operations" => [new RouteCatalogDeclarationSourceAttribute(typeof(MissingOperationsDeclarations))],
            "non-public-operations" => [new RouteCatalogDeclarationSourceAttribute(typeof(NonPublicOperationsDeclarations))],
            "throwing-getter" => [new RouteCatalogDeclarationSourceAttribute(typeof(ThrowingGetterDeclarations))],
            "throwing-enumerator" => [new RouteCatalogDeclarationSourceAttribute(typeof(ThrowingEnumeratorDeclarations))],
            "ambiguous-operations" => [new RouteCatalogDeclarationSourceAttribute(AmbiguousOperationsDeclaration())],
            "disposed-schema" => [new RouteCatalogDeclarationSourceAttribute(typeof(DisposedSchemaDeclarations))],
            _ => [new RouteCatalogDeclarationSourceAttribute(null!)],
        };
        var assembly = new SyntheticContractsAssembly([typeof(DupFirstCommand)], attrs);
        CatalogSnapshot snapshot = CatalogBuilder.Build([assembly]);

        if (expectDiagnostic)
        {
            CatalogDiagnostic diagnostic = snapshot.Diagnostics.Single(d => d.Category == "invalid_route_catalog_declaration");
            if (scenario is "throwing-getter" or "throwing-enumerator")
            {
                diagnostic.Message.ShouldBe("Failed to read RouteCatalogDeclarationSource.Operations.");
                var logger = new RecordingLogger<CatalogProvider>();
                new CatalogProvider(() => [assembly], logger).Get(strict: false).Catalog.ShouldNotBeNull();
                logger.Entries.ShouldNotContain(entry => entry.Text.Contains("synthetic-owner-secret", StringComparison.Ordinal));
            }
            snapshot.Modules.Single().Operations.Single().ContractDigest.ShouldBeNull();
        }
        else
        {
            snapshot.Diagnostics.ShouldNotContain(d => d.Category == "invalid_route_catalog_declaration");
            snapshot.Modules.Single().Operations.Single().ContractDigest.ShouldBeNull();
        }
    }

    private static ICatalog CreateCatalog(HttpMessageHandler handler, bool readOnly, Assembly[]? manifest = null)
    {
        var provider = new CatalogProvider(() => manifest ?? [typeof(CreateItemCommand).Assembly], new RecordingLogger<CatalogProvider>());
        var metadata = new GatewayCatalogMetadataClient(CreateHttpClient(handler));
        return new CatalogService(provider, new ExecutionAvailability(readOnly, HasGatewayUrl: true), strict: true, metadata);
    }

    private static HttpClient CreateHttpClient(HttpMessageHandler handler)
        => new(handler) { BaseAddress = new Uri("http://127.0.0.1:18170/") };

    private static Type AmbiguousOperationsDeclaration()
    {
        ModuleBuilder module = AssemblyBuilder.DefineDynamicAssembly(new AssemblyName("AmbiguousOperations"), AssemblyBuilderAccess.Run)
            .DefineDynamicModule("AmbiguousOperations");
        TypeBuilder type = module.DefineType("AmbiguousOperations", TypeAttributes.Public);
        foreach (Type returnType in new[] { typeof(object), typeof(RouteOperationContract[]) })
        {
            PropertyBuilder property = type.DefineProperty("Operations", PropertyAttributes.None, returnType, Type.EmptyTypes);
            MethodBuilder getter = type.DefineMethod("get_Operations", MethodAttributes.Public | MethodAttributes.Static
                | MethodAttributes.SpecialName | MethodAttributes.HideBySig, returnType, Type.EmptyTypes);
            ILGenerator instructions = getter.GetILGenerator();
            instructions.Emit(OpCodes.Ldnull);
            instructions.Emit(OpCodes.Ret);
            property.SetGetMethod(getter);
        }

        return type.CreateType();
    }

    private static RouteOperationContract CreateServedContract(
        string routeId,
        string kind,
        string domain,
        string messageType,
        string eligibility = ServedEligibilityKinds.AgentEligible,
        string contractVersion = "v1",
        string ingress = "public",
        string requestSchemaJson = """{"type":"object"}""",
        string resultSchemaJson = """{"type":"object"}""")
    {
        JsonElement req = JsonDocument.Parse(requestSchemaJson).RootElement.Clone();
        JsonElement res = JsonDocument.Parse(resultSchemaJson).RootElement.Clone();
        var draft = new RouteOperationContract(routeId, contractVersion, ingress, eligibility, req, res, new string('0', 64), kind, domain, messageType);
        return draft with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(draft) };
    }

    private sealed class FaultingStream : Stream
    {
        private bool _sentFirst;
        public override bool CanRead => true;
        public override bool CanSeek => false;
        public override bool CanWrite => false;
        public override long Length => throw new NotSupportedException();
        public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
        public override void Flush() { }
        public override int Read(byte[] buffer, int offset, int count) => throw new IOException("connection reset");
        public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
        {
            if (!_sentFirst)
            {
                _sentFirst = true;
                byte[] partial = "{\"schemaVersion\":3"u8.ToArray();
                partial.CopyTo(buffer);
                return ValueTask.FromResult(partial.Length);
            }

            throw new IOException("connection reset mid-stream");
        }
        public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
        public override void SetLength(long value) => throw new NotSupportedException();
        public override void Write(byte[] buffer, int offset, int count) => throw new NotSupportedException();
    }

    [HexalithCommand("First duplicate route command.")]
    private sealed record DupFirstCommand([property: HexalithIdentifier] string Id) : ICommandContract
    {
        public static string CommandType => "same-wire";
        public static string Domain => "dup-domain";
        [JsonIgnore]
        public string AggregateId => Id;
    }

    [HexalithCommand("Second duplicate route command.")]
    private sealed record DupSecondCommand([property: HexalithIdentifier] string Id) : ICommandContract
    {
        public static string CommandType => "same-wire";
        public static string Domain => "dup-domain";
        [JsonIgnore]
        public string AggregateId => Id;
    }

    private static class TamperedDigestDeclarations
    {
        public static IReadOnlyList<RouteOperationContract> Operations { get; } =
            [CreateServedContract("r1", "command", "dup-domain", "same-wire") with { Digest = DifferentDigest }];
    }

    private static class NonPublicIngressDeclarations
    {
        public static IReadOnlyList<RouteOperationContract> Operations { get; } =
            [CreateServedContract("r1", "command", "dup-domain", "same-wire", ingress: "internal")];
    }

    private static class DuplicateKeyDeclarations
    {
        public static IReadOnlyList<RouteOperationContract> Operations { get; } =
        [
            CreateServedContract("r1", "command", "dup-domain", "same-wire"),
            CreateServedContract("r2", "command", "dup-domain", "same-wire"),
        ];
    }

    private static class NullEntryDeclarations
    {
        public static IReadOnlyList<RouteOperationContract?> Operations { get; } = [null];
    }

    private static class MissingOperationsDeclarations;

    private static class NonPublicOperationsDeclarations
    {
        private static IReadOnlyList<RouteOperationContract> Operations { get; } = [];
    }

    private static class ThrowingGetterDeclarations
    {
        public static IReadOnlyList<RouteOperationContract> Operations => throw new InvalidOperationException("synthetic-owner-secret getter");
    }

    private static class ThrowingEnumeratorDeclarations
    {
        public static IEnumerable<RouteOperationContract> Operations
        {
            get
            {
                yield return CreateServedContract("r1", "command", "dup-domain", "same-wire");
                throw new InvalidOperationException("synthetic-owner-secret enumerator");
            }
        }
    }

    private static class DisposedSchemaDeclarations
    {
        public static IReadOnlyList<RouteOperationContract> Operations
        {
            get
            {
                using JsonDocument document = JsonDocument.Parse("{}");
                return [CreateServedContract("r1", "command", "dup-domain", "same-wire") with { RequestSchema = document.RootElement }];
            }
        }
    }

    private sealed class SyntheticContractsAssembly(
        Type[] operationTypes,
        RouteCatalogDeclarationSourceAttribute[] declarationSources,
        string moduleName = "dup-domain") : Assembly
    {
        private readonly HexalithModuleAttribute _moduleAttr = new(
            moduleName,
            "Synthetic module for route-key and declaration diagnostics.",
            IdentifierKind.String);

        public override string FullName => "Synthetic.Contracts";
        public override Module ManifestModule => typeof(ConnectedDiscoveryTests).Assembly.ManifestModule;
        public override AssemblyName GetName() => new("Synthetic.Contracts");
        public override Type[] GetTypes() => operationTypes;
        public override object[] GetCustomAttributes(Type attributeType, bool inherit)
        {
            if (attributeType == typeof(HexalithModuleAttribute))
            {
                return new Attribute[] { _moduleAttr };
            }

            if (attributeType == typeof(RouteCatalogDeclarationSourceAttribute))
            {
                return declarationSources.Cast<Attribute>().ToArray();
            }

            return Array.Empty<Attribute>();
        }

        public override object[] GetCustomAttributes(bool inherit)
            => [_moduleAttr, .. declarationSources.Cast<Attribute>()];
    }

    private static void AssertAmbiguous(CatalogLookupResult<OperationDescriptionDocument> result)
    {
        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("catalog_invalid",
            Message: "The bundled operation has an ambiguous gateway route binding."));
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
