using System.Net;
using System.Reflection;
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

    /// <summary>A served operation whose self-consistent digest differs from the verified local digest reports digest_mismatch.</summary>
    [Fact]
    public async Task DigestMismatchReportsNonExecutableAsync()
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "create-item");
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
    [Fact]
    public async Task UnknownServedOperationAppearsAcrossDiscoveryWithUnknownOperationReasonAsync()
    {
        RouteOperationContract mystery = CreateServedContract(
            "mystery-create-widget",
            "command",
            "mystery",
            "create-widget",
            requestSchemaJson: """{"type":"object","properties":{"WidgetId":{"type":"string"}}}""");
        string json = BuildMetadataJson([mystery]);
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

    /// <summary>Tampered served fields carrying a replayed digest fail closed with invalid_metadata.</summary>
    [Theory]
    [InlineData("eligibility")]
    [InlineData("contractVersion")]
    [InlineData("messageType")]
    [InlineData("requestSchema")]
    public async Task TamperedServedFieldsWithReplayedDigestFailClosedAsync(string field)
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "create-item");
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

    /// <summary>Path-prefixed gateway URLs preserve their prefix and normalize trailing slashes through DI.</summary>
    [Theory]
    [InlineData("https://gateway.example/edge/v1")]
    [InlineData("https://gateway.example/edge/v1/")]
    public async Task PathPrefixedGatewayUrlPreservesPrefixAndUsesFactoryClientAsync(string gatewayUrl)
    {
        Uri? capturedUri = null;
        string payload = BuildMetadataJson(SampleCatalogDeclarations.Operations);
        var services = new ServiceCollection();
        services.AddLogging();
        var settings = new ResolvedSettings(
            new Uri(gatewayUrl),
            new Uri("https://auth.example/realms/hexalith"),
            "hexalith-eventstore",
            TokenSourceKinds.BearerEnv,
            "env-token",
            null, null, false, new HashSet<string>(), "json", null, false, false, null,
            new Dictionary<string, string>());
        services.AddMcpCliCore(settings, () => [typeof(CreateItemCommand).Assembly], builder =>
        {
            builder.ConfigurePrimaryHttpMessageHandler(() => new StubHttpHandler(request =>
            {
                capturedUri = request.RequestUri;
                return JsonResponse(HttpStatusCode.OK, payload);
            }));
        });

        using ServiceProvider provider = services.BuildServiceProvider();
        ICatalog catalog = provider.GetRequiredService<ICatalog>();
        ModulesDocument modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        modules.Modules.ShouldHaveSingleItem().Name.ShouldBe("sample");
        capturedUri.ShouldBe(new Uri("https://gateway.example/edge/v1/api/v1/routing/catalog"));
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

    /// <summary>Unknown-ContentLength streaming responses exceeding 4 MiB hit ReadBoundedAsync and fail closed.</summary>
    [Fact]
    public async Task UnknownContentLengthStreamingOverFourMiBFailsClosedAsync()
    {
        var handler = new StubHttpHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StreamContent(new UnknownLengthStream(GatewayCatalogMetadataClient.MaximumByteLength + 1)),
        });
        ICatalog catalog = CreateCatalog(handler, readOnly: false);

        OperationError error = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
        error.Code.ShouldBe("invalid_metadata");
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

    /// <summary>DeriveUnknownOperationName sanitizes non-kebab types, suffixes collisions, and sorts deterministically by RouteId.</summary>
    [Fact]
    public async Task DeriveUnknownOperationNameSanitizesCollidesAndSortsDeterministicallyAsync()
    {
        RouteOperationContract opA = CreateServedContract("route-a", "command", "mystery", "Hexalith.Mystery.CreateWidgetV2Command");
        RouteOperationContract opB = CreateServedContract("route-b", "command", "mystery", "create_widget_v2");
        RouteOperationContract opC = CreateServedContract("route-c", "query", "mystery", "My.Widget__Status_2");

        ICatalog forward = CreateCatalog(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([opA, opB, opC]))), readOnly: false);
        ICatalog reversed = CreateCatalog(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([opC, opB, opA]))), readOnly: false);

        OperationsDocument forwardOps = (await forward.ListOperationsAsync("mystery", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        OperationsDocument reversedOps = (await reversed.ListOperationsAsync("mystery", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();

        string[] expectedNames = ["mystery.create-widget-v2", "mystery.create-widget-v2-2", "mystery.widget-status-2"];
        forwardOps.Operations.Select(o => o.Name).ShouldBe(expectedNames);
        reversedOps.Operations.Select(o => o.Name).ShouldBe(expectedNames);
        forwardOps.Operations.ShouldAllBe(o => !o.Executable && o.NonExecutableReason == NonExecutableReasons.UnknownOperation && o.ContractDigestMatch == false);
    }

    /// <summary>Duplicate local (kind, domain, wireType) route keys are treated as ambiguous and non-executable.</summary>
    [Fact]
    public async Task DuplicateLocalRouteKeysAreAmbiguousAndNonExecutableAsync()
    {
        RouteOperationContract served = CreateServedContract("dup-route", "command", "dup-domain", "same-wire");
        var assembly = new SyntheticContractsAssembly(
            [typeof(DupFirstCommand), typeof(DupSecondCommand)],
            declarationSources: []);
        var provider = new CatalogProvider(() => [assembly], new RecordingLogger<CatalogProvider>());
        var metadata = new GatewayCatalogMetadataClient(
            new HttpClient(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([served]))))
            {
                BaseAddress = new Uri("http://127.0.0.1:18170/"),
            });
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, true), strict: false, metadata);

        OperationsDocument ops = (await catalog.ListOperationsAsync("dup-domain", cancellationToken: TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
        OperationSummary summary = ops.Operations.ShouldHaveSingleItem();
        summary.Executable.ShouldBeFalse();
        summary.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        summary.ContractDigestMatch.ShouldBe(false);

        foreach (string localName in new[] { "dup-domain.dup-first", "dup-domain.dup-second" })
        {
            OperationDescriptionDocument desc = (await catalog.DescribeAsync(localName, TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
            desc.Executable.ShouldBeFalse();
            desc.NonExecutableReason.ShouldBe(NonExecutableReasons.NotServed);
        }
    }

    /// <summary>CatalogBuilder.ReadVerifiedOperationDigests rejects invalid declarations and filters non-public entries.</summary>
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
    public void ReadVerifiedOperationDigestsValidatesAllDeclarationBranches(string scenario, bool expectDiagnostic)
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
            _ => [new RouteCatalogDeclarationSourceAttribute(null!)],
        };
        var assembly = new SyntheticContractsAssembly([typeof(DupFirstCommand)], attrs);
        CatalogSnapshot snapshot = CatalogBuilder.Build([assembly]);

        if (expectDiagnostic)
        {
            snapshot.Diagnostics.ShouldContain(d => d.Category == "invalid_route_catalog_declaration");
            snapshot.Modules.Single().Operations.Single().ContractDigest.ShouldBeNull();
        }
        else
        {
            snapshot.Diagnostics.ShouldNotContain(d => d.Category == "invalid_route_catalog_declaration");
            snapshot.Modules.Single().Operations.Single().ContractDigest.ShouldBeNull();
        }
    }

    private static ICatalog CreateCatalog(HttpMessageHandler handler, bool readOnly)
    {
        var provider = new CatalogProvider(() => [typeof(CreateItemCommand).Assembly], new RecordingLogger<CatalogProvider>());
        var metadata = new GatewayCatalogMetadataClient(new HttpClient(handler) { BaseAddress = new Uri("http://127.0.0.1:18170/") });
        return new CatalogService(provider, new ExecutionAvailability(readOnly, HasGatewayUrl: true), strict: true, metadata);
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

    private sealed class UnknownLengthStream(int totalBytes) : Stream
    {
        private int _remaining = totalBytes;
        public override bool CanRead => true;
        public override bool CanSeek => false;
        public override bool CanWrite => false;
        public override long Length => throw new NotSupportedException();
        public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
        public override void Flush() { }
        public override int Read(byte[] buffer, int offset, int count)
        {
            int toCopy = Math.Min(count, _remaining);
            if (toCopy <= 0)
            {
                return 0;
            }

            Array.Fill(buffer, (byte)' ', offset, toCopy);
            _remaining -= toCopy;
            return toCopy;
        }
        public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
        {
            int toCopy = Math.Min(buffer.Length, _remaining);
            if (toCopy <= 0)
            {
                return ValueTask.FromResult(0);
            }

            buffer.Span[..toCopy].Fill((byte)' ');
            _remaining -= toCopy;
            return ValueTask.FromResult(toCopy);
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
        public static IReadOnlyList<RouteOperationContract> Operations => throw new InvalidOperationException("boom getter");
    }

    private static class ThrowingEnumeratorDeclarations
    {
        public static IEnumerable<RouteOperationContract> Operations
        {
            get
            {
                yield return CreateServedContract("r1", "command", "dup-domain", "same-wire");
                throw new InvalidOperationException("boom enumerator");
            }
        }
    }

    private sealed class SyntheticContractsAssembly(
        Type[] operationTypes,
        RouteCatalogDeclarationSourceAttribute[] declarationSources) : Assembly
    {
        private static readonly HexalithModuleAttribute ModuleAttr = new(
            "dup-domain",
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
                return new Attribute[] { ModuleAttr };
            }

            if (attributeType == typeof(RouteCatalogDeclarationSourceAttribute))
            {
                return declarationSources.Cast<Attribute>().ToArray();
            }

            return Array.Empty<Attribute>();
        }

        public override object[] GetCustomAttributes(bool inherit)
            => [ModuleAttr, .. declarationSources.Cast<Attribute>()];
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
