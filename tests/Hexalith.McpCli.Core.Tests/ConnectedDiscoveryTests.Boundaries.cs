using System.Net;
using System.Text;
using System.Text.Json.Nodes;
using Hexalith.McpCli.Sample.Contracts;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using NSubstitute;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

public sealed partial class ConnectedDiscoveryTests
{
    /// <summary>Caller cancellation wins over lazy catalog loading or access errors for either discovery mode.</summary>
    [Theory]
    [InlineData(false, false)]
    [InlineData(false, true)]
    [InlineData(true, false)]
    [InlineData(true, true)]
    public async Task DiscoveryCancellationWinsAtCatalogLookupAsync(bool connected, bool preCanceled)
    {
        foreach (Func<ICatalog, CancellationToken, Task> discover in new Func<ICatalog, CancellationToken, Task>[]
        {
            (catalog, token) => catalog.ListModulesAsync(token),
            (catalog, token) => catalog.ListOperationsAsync("missing", cancellationToken: token),
            (catalog, token) => catalog.DescribeAsync("missing.operation", token),
        })
        {
            using var caller = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
            int loads = 0;
            var provider = new CatalogProvider(() =>
            {
                ++loads;
                caller.Cancel();
                return [];
            }, new RecordingLogger<CatalogProvider>());
            IGatewayCatalogMetadataClient metadata = Substitute.For<IGatewayCatalogMetadataClient>();
            var catalog = new CatalogService(provider, new ExecutionAvailability(false, connected), strict: true, metadata);
            if (preCanceled)
            {
                await caller.CancelAsync();
            }

            OperationCanceledException canceled = await Should.ThrowAsync<OperationCanceledException>(
                () => discover(catalog, caller.Token));

            canceled.CancellationToken.ShouldBe(caller.Token);
            loads.ShouldBe(preCanceled ? 0 : 1);
            metadata.ReceivedCalls().ShouldBeEmpty();
        }
    }

    /// <summary>The request deadline covers body reads after headers, while caller cancellation still propagates.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task StalledBodyUsesDeadlineAndPreservesCallerCancellationAsync(bool callerCancels)
    {
        using var stream = new StalledReadStream();
        using var client = CreateHttpClient(new StubHttpHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StreamContent(stream),
        }));
        client.Timeout = callerCancels ? TimeSpan.FromSeconds(10) : TimeSpan.FromMilliseconds(300);
        using var caller = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        caller.CancelAfter(TimeSpan.FromSeconds(5));

        Task<GatewayCatalogMetadataResult> pending = new GatewayCatalogMetadataClient(client).FetchAsync(caller.Token);
        await stream.ReadStarted.Task.WaitAsync(caller.Token);
        if (callerCancels)
        {
            await caller.CancelAsync();
            await Should.ThrowAsync<OperationCanceledException>(async () => await pending);
        }
        else
        {
            GatewayCatalogMetadataResult result = await pending;
            caller.IsCancellationRequested.ShouldBeFalse();
            result.Document.ShouldBeNull();
            result.Error.ShouldBe(new OperationError("gateway_unavailable", Message: "The gateway routing catalog metadata endpoint could not be reached."));
        }
    }

    /// <summary>An oversized Content-Length is rejected without opening the stream. Unannounced overflow reads only one extra byte.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task OversizedResponsesDoNotReadPastTheRequiredBytesAsync(bool knownLength)
    {
        int cap = GatewayCatalogMetadataClient.MaximumByteLength;
        using var content = new TrackingContent(cap * 2, knownLength);
        using var client = CreateHttpClient(new StubHttpHandler(_ => new HttpResponseMessage(HttpStatusCode.OK) { Content = content }));

        GatewayCatalogMetadataResult result = await new GatewayCatalogMetadataClient(client).FetchAsync(TestContext.Current.CancellationToken);

        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata exceeds the 4 MiB limit."));
        content.OpenCount.ShouldBe(knownLength ? 0 : 1);
        content.BytesRead.ShouldBe(knownLength ? 0 : cap + 1);
    }

    /// <summary>A valid body at the exact cap is accepted with or without a Content-Length.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task ValidMetadataAtExactByteCapIsAcceptedAsync(bool knownLength)
    {
        int cap = GatewayCatalogMetadataClient.MaximumByteLength;
        byte[] prefix = Encoding.UTF8.GetBytes(BuildMetadataJson(SampleCatalogDeclarations.Operations));
        using var content = new TrackingContent(cap, knownLength, prefix);
        using var client = CreateHttpClient(new StubHttpHandler(_ => new HttpResponseMessage(HttpStatusCode.OK) { Content = content }));

        GatewayCatalogMetadataResult result = await new GatewayCatalogMetadataClient(client).FetchAsync(TestContext.Current.CancellationToken);

        result.Error.ShouldBeNull();
        result.Document.ShouldNotBeNull().Operations.Count.ShouldBe(3);
        content.OpenCount.ShouldBe(1);
        content.BytesRead.ShouldBe(cap);
    }

    /// <summary>The closed row inventory rejects extra fields on an otherwise digest-valid response.</summary>
    [Fact]
    public async Task ExtraOperationFieldIsRejectedIndependentlyOfDigestAsync()
    {
        string json = BuildMetadataJson(SampleCatalogDeclarations.Operations.Take(1));
        GatewayCatalogMetadataClient.ParseAndValidate(Encoding.UTF8.GetBytes(json)).Document.ShouldNotBeNull();
        JsonNode node = JsonNode.Parse(json).ShouldNotBeNull();
        node["operations"]![0]!["extra"] = true;
        using var client = CreateHttpClient(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, node.ToJsonString())));

        GatewayCatalogMetadataResult result = await new GatewayCatalogMetadataClient(client).FetchAsync(TestContext.Current.CancellationToken);

        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata operation has an unexpected field inventory."));
    }

    /// <summary>Duplicate route IDs and reconciliation keys each invalidate the entire HTTP response.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DuplicateServedIdentitiesFailAtTheHttpBoundaryAsync(bool duplicateRouteId)
    {
        RouteOperationContract first = CreateServedContract("r1", "command", "sample", "a");
        RouteOperationContract second = duplicateRouteId
            ? CreateServedContract("r1", "command", "sample", "b")
            : CreateServedContract("r2", "command", "sample", "a");
        using var client = CreateHttpClient(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([first, second]))));

        GatewayCatalogMetadataResult result = await new GatewayCatalogMetadataClient(client).FetchAsync(TestContext.Current.CancellationToken);

        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata contains duplicate operation identities."));
    }

    /// <summary>Public commands and queries cannot share a domain and discriminator.</summary>
    [Fact]
    public async Task CrossKindDuplicateWireIdentityIsInvalidMetadataAsync()
    {
        RouteOperationContract command = CreateServedContract("r1", "command", "sample", "a");
        RouteOperationContract query = CreateServedContract("r2", "query", "sample", "a");
        string json = BuildMetadataJson([command, query]);
        GatewayCatalogMetadataClient.ParseAndValidate(System.Text.Encoding.UTF8.GetBytes(BuildMetadataJson([query])))
            .Document.ShouldNotBeNull();
        using var client = CreateHttpClient(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, json)));
        GatewayCatalogMetadataResult result = await new GatewayCatalogMetadataClient(client).FetchAsync(TestContext.Current.CancellationToken);

        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata contains duplicate operation identities."));
    }

    /// <summary>A well-formed response must have a hexadecimal catalog root digest.</summary>
    [Fact]
    public async Task NonHexadecimalRootDigestIsInvalidMetadataAsync()
    {
        RouteOperationContract operation = CreateServedContract("r1", "command", "sample", "a");
        string valid = BuildMetadataJson([operation]);
        GatewayCatalogMetadataClient.ParseAndValidate(System.Text.Encoding.UTF8.GetBytes(valid)).Document.ShouldNotBeNull();
        string malformed = valid.Replace(RootDigest, "g" + RootDigest[1..], StringComparison.Ordinal);
        using var client = CreateHttpClient(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, malformed)));
        GatewayCatalogMetadataResult result = await new GatewayCatalogMetadataClient(client).FetchAsync(TestContext.Current.CancellationToken);

        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata requires a valid SHA-256 rootDigest."));
    }

    /// <summary>The EventStore v3 generation limit is inclusive.</summary>
    [Theory]
    [InlineData(9_007_199_254_740_991L, true)]
    [InlineData(9_007_199_254_740_992L, false)]
    public void MetadataGenerationMustBeInTheV3Range(long generation, bool valid)
    {
        GatewayCatalogMetadataResult result = GatewayCatalogMetadataClient.ParseAndValidate(
            Encoding.UTF8.GetBytes(BuildMetadataJson([], generation)));
        if (valid)
        {
            result.Document.ShouldNotBeNull().Generation.ShouldBe(generation);
            result.Error.ShouldBeNull();
        }
        else
        {
            result.Document.ShouldBeNull();
            result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata requires a generation within the supported positive integer range."));
        }
    }

    /// <summary>The EventStore v3 operation count limit is inclusive and enforced before row validation.</summary>
    [Fact]
    public void MetadataOperationCountIsBoundedBeforeProcessingRows()
    {
        string maximum = BuildMetadataJson(Enumerable.Range(1, 4096)
            .Select(index => CreateServedContract($"r{index}", "command", "sample", $"message-{index}")));
        GatewayCatalogMetadataClient.ParseAndValidate(Encoding.UTF8.GetBytes(maximum))
            .Document.ShouldNotBeNull().Operations.Count.ShouldBe(4096);

        string oversized = maximum.Replace("\"operations\":[", "\"operations\":[null,", StringComparison.Ordinal);
        GatewayCatalogMetadataResult result = GatewayCatalogMetadataClient.ParseAndValidate(Encoding.UTF8.GetBytes(oversized));
        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata exceeds the maximum operation count."));
    }

    /// <summary>Invalid UTF-8 bytes and surrogate escapes in metadata or nested schemas are refused safely.</summary>
    [Theory]
    [InlineData("root-name")]
    [InlineData("operation-value")]
    [InlineData("schema-name")]
    [InlineData("schema-value")]
    [InlineData("utf8")]
    public async Task MalformedUnicodeReturnsInvalidMetadataAsync(string location)
    {
        RouteOperationContract operation = CreateServedContract("r1", "query", "sample", "find-item",
            requestSchemaJson: """{"properties":{"example":{"type":"string","description":"placeholder"}}}""");
        string valid = BuildMetadataJson([operation]);
        string json = location switch
        {
            "root-name" => valid.Replace("rootDigest", """root\uD800Digest""", StringComparison.Ordinal),
            "operation-value" => valid.Replace("find-item", """find-\uD800item""", StringComparison.Ordinal),
            "schema-name" => valid.Replace("example", """\uDC00example""", StringComparison.Ordinal),
            "schema-value" => valid.Replace("placeholder", """\uD800decoder-secret""", StringComparison.Ordinal),
            _ => valid,
        };
        byte[] bytes = Encoding.UTF8.GetBytes(json);
        if (location == "utf8")
        {
            int index = bytes.AsSpan().IndexOf("placeholder"u8);
            index.ShouldBeGreaterThanOrEqualTo(0);
            bytes[index] = 0xff;
        }

        using var client = CreateHttpClient(new StubHttpHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new ByteArrayContent(bytes),
        }));

        GatewayCatalogMetadataResult result = await new GatewayCatalogMetadataClient(client).FetchAsync(TestContext.Current.CancellationToken);

        result.Document.ShouldBeNull();
        result.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata is malformed JSON."));
    }

    /// <summary>Only connected discovery relaxes the empty-catalog check. Strict diagnostics still take precedence.</summary>
    [Fact]
    public async Task EmptyCatalogExceptionIsScopedToConnectedDiscoveryAsync()
    {
        int requests = 0;
        using var client = CreateHttpClient(new StubHttpHandler(_ =>
        {
            requests++;
            return JsonResponse(HttpStatusCode.OK, BuildMetadataJson([]));
        }));
        var metadata = new GatewayCatalogMetadataClient(client);
        var provider = new CatalogProvider(() => [], new RecordingLogger<CatalogProvider>());
        var invalid = new CatalogProvider(() => [new SyntheticContractsAssembly([], [])], new RecordingLogger<CatalogProvider>());
        CancellationToken token = TestContext.Current.CancellationToken;
        var connected = new ExecutionAvailability(false, true);

        (await new CatalogService(provider, connected, strict: true, metadata).ListModulesAsync(token))
            .Document.ShouldNotBeNull().Modules.ShouldBeEmpty();
        requests.ShouldBe(1);

        (await new CatalogService(provider, new ExecutionAvailability(false, false), strict: false, metadata).ListModulesAsync(token))
            .Error.ShouldBe(new OperationError("catalog_empty", Message: "The Catalog exposes no valid Operations."));
        (await new CatalogService(invalid, connected, strict: true, metadata).ListModulesAsync(token))
            .Error.ShouldBe(new OperationError("catalog_invalid", Message: "Strict mode rejects the Catalog because it has 1 diagnostic(s)."));

        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        (await new OperationExecutor(provider, connected, gateway, strict: false)
            .ExecuteAsync(new RunQueryArguments("sample.get", "{}"), new EnvelopeContext(null, false, new HashSet<string>()), token))
            .Error.ShouldBe(new OperationError("catalog_empty", Message: "The Catalog exposes no valid Operations."));
        gateway.ReceivedCalls().ShouldBeEmpty();
        requests.ShouldBe(1);
    }

    /// <summary>Gateway-only names continue to describe the same route when colliding routes come and go.</summary>
    [Fact]
    public async Task GatewayOnlyNamesAreStableAcrossMembershipAndOrderChangesAsync()
    {
        RouteOperationContract opA = CreateServedContract("route-a", "command", "mystery", "Hexalith.Mystery.CreateWidgetV2Command",
            requestSchemaJson: """{"title":"A"}""");
        RouteOperationContract opB = CreateServedContract("route-b", "command", "mystery", "create_widget_v2",
            requestSchemaJson: """{"title":"B"}""");
        RouteOperationContract opC = CreateServedContract("route-c", "query", "mystery", "My.Widget__Status_2");
        RouteOperationContract[] inventory = [opB];
        ICatalog catalog = CreateCatalog(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson(inventory))), readOnly: false);
        CancellationToken token = TestContext.Current.CancellationToken;

        string original = (await catalog.ListOperationsAsync("gateway-domain-mystery", cancellationToken: token))
            .Document.ShouldNotBeNull().Operations.ShouldHaveSingleItem().Name;
        original.ShouldStartWith("gateway-domain-mystery.create-widget-v2-route-");

        inventory = [opA, opB, opC];
        var all = (await catalog.ListOperationsAsync("gateway-domain-mystery", cancellationToken: token)).Document.ShouldNotBeNull();
        all.Operations.Count.ShouldBe(3);
        all.Operations.Select(operation => operation.Name).Distinct().Count().ShouldBe(3);
        all.Operations.ShouldContain(operation => operation.Name.StartsWith("gateway-domain-mystery.widget-status-2-route-", StringComparison.Ordinal));
        var described = (await catalog.DescribeAsync(original, token)).Document.ShouldNotBeNull();
        described.Schema["title"]!.GetValue<string>().ShouldBe("B");

        inventory = [opC, opB, opA];
        (await catalog.ListOperationsAsync("gateway-domain-mystery", cancellationToken: token)).Document.ShouldNotBeNull()
            .Operations.Select(operation => operation.Name).ShouldBe(all.Operations.Select(operation => operation.Name));

        // A newly served route that reuses the old ID and sanitizes to the same part
        // still cannot inherit the prior operation's name.
        RouteOperationContract reused = CreateServedContract("route-b", "command", "mystery", "CreateWidgetV2Command");
        inventory = [opA, reused];
        OperationError error = (await catalog.DescribeAsync(original, token)).Error.ShouldNotBeNull();
        error.Code.ShouldBe("unknown_operation");
        error.Suggestions.ShouldNotBeNull().ShouldNotContain(original);
    }

    /// <summary>EventStore-valid wire domains with repeated hyphens retain distinct canonical display names.</summary>
    [Fact]
    public async Task WireDomainGrammarIsIndependentFromDisplayNamingAsync()
    {
        RouteOperationContract canonical = CreateServedContract("r1", "query", "wire-domain", "find");
        RouteOperationContract otherwiseValid = CreateServedContract("r2", "query", "wire--domain", "find");
        string json = BuildMetadataJson([canonical, otherwiseValid]);
        ICatalog catalog = CreateCatalog(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, json)), readOnly: false);
        CancellationToken token = TestContext.Current.CancellationToken;

        ModulesDocument modules = (await catalog.ListModulesAsync(token)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(ModulesDocument), modules);
        modules.Modules.Count.ShouldBe(2);
        modules.Modules.ShouldContain(module => module.Name == "gateway-domain-wire-domain");
        string display = modules.Modules.Single(module => module.Name != "gateway-domain-wire-domain").Name;
        display.ShouldStartWith("gateway-domain-wire-domain-");
        OperationsDocument operations = (await catalog.ListOperationsAsync(display, cancellationToken: token)).Document.ShouldNotBeNull();
        AssertMatchesSchema(typeof(OperationsDocument), operations);
        operations.Operations.ShouldHaveSingleItem().NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);

        string invalid = json.Replace("wire--domain", "-wire-domain", StringComparison.Ordinal);
        GatewayCatalogMetadataResult rejected = GatewayCatalogMetadataClient.ParseAndValidate(Encoding.UTF8.GetBytes(invalid));
        rejected.Document.ShouldBeNull();
        rejected.Error.ShouldBe(new OperationError("invalid_metadata", Message: "Gateway routing catalog metadata operation failed contract validation."));
    }

    /// <summary>Suggest the ordinary nearest names but do not score excessive connected lookup input.</summary>
    [Fact]
    public async Task ConnectedSuggestionsDoNotScoreOversizedInputAsync()
    {
        RouteOperationContract operation = CreateServedContract("r1", "query", "mystery", "find");
        ICatalog catalog = CreateCatalog(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson([operation]))), readOnly: false);
        CancellationToken token = TestContext.Current.CancellationToken;
        OperationsDocument ordinary = (await catalog.ListOperationsAsync("gateway-domain-mystery", cancellationToken: token)).Document.ShouldNotBeNull();
        string candidate = ordinary.Operations.ShouldHaveSingleItem().Name;
        (await catalog.ListOperationsAsync("gateway-domain-mistery", cancellationToken: token)).Error.ShouldNotBeNull()
            .Suggestions.ShouldBe(["gateway-domain-mystery"]);
        (await catalog.DescribeAsync(candidate[..^1], token)).Error.ShouldNotBeNull()
            .Suggestions.ShouldNotBeNull()[0].ShouldBe(candidate);

        string oversized = new('x', 8192);
        OperationError missingModule = (await catalog.ListOperationsAsync(oversized, cancellationToken: token)).Error.ShouldNotBeNull();
        missingModule.Module.ShouldBe(oversized);
        missingModule.Suggestions.ShouldNotBeNull().ShouldBeEmpty();
        OperationError failure = (await catalog.DescribeAsync(oversized, token)).Error.ShouldNotBeNull();
        failure.Operation.ShouldBe(oversized);
        failure.Suggestions.ShouldNotBeNull().ShouldBeEmpty();
    }

    /// <summary>Connected lookups honor cancellation between fetching metadata and scoring suggestions.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task ConnectedSuggestionLookupHonorsCancellationAsync(bool module)
    {
        var provider = new CatalogProvider(() => [], new RecordingLogger<CatalogProvider>());
        using var cancellation = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        IGatewayCatalogMetadataClient metadata = Substitute.For<IGatewayCatalogMetadataClient>();
        metadata.FetchAsync(cancellation.Token).Returns(_ =>
        {
            cancellation.Cancel();
            return Task.FromResult(new GatewayCatalogMetadataResult(new GatewayCatalogMetadataDocument(3, 1, RootDigest, []), null));
        });
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, true), strict: true, metadata);

        if (module)
        {
            await Should.ThrowAsync<OperationCanceledException>(() => catalog.ListOperationsAsync("missing", cancellationToken: cancellation.Token));
        }
        else
        {
            await Should.ThrowAsync<OperationCanceledException>(() => catalog.DescribeAsync("missing.name", cancellation.Token));
        }
    }

    /// <summary>Cancellation after fetch never returns a connected success, even on an exact hit.</summary>
    [Theory]
    [InlineData("modules")]
    [InlineData("operations")]
    [InlineData("describe")]
    public async Task ConnectedSuccessHonorsCancellationAfterFetchAsync(string verb)
    {
        var provider = new CatalogProvider(() => [typeof(CreateItemCommand).Assembly], new RecordingLogger<CatalogProvider>());
        using var caller = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        IGatewayCatalogMetadataClient client = Substitute.For<IGatewayCatalogMetadataClient>();
        RouteOperationContract local = SampleCatalogDeclarations.Operations.Single(op => op.RouteId == "sample-create-item");
        GatewayCatalogMetadataResult metadata = GatewayCatalogMetadataClient.ParseAndValidate(
            System.Text.Encoding.UTF8.GetBytes(BuildMetadataJson([local])));
        metadata.Document.ShouldNotBeNull();
        client.FetchAsync(caller.Token).Returns(_ =>
        {
            caller.Cancel();
            return Task.FromResult(metadata);
        });
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, true), strict: false, client);

        OperationCanceledException cancelled = await Should.ThrowAsync<OperationCanceledException>(() => verb switch
        {
            "modules" => catalog.ListModulesAsync(caller.Token),
            "operations" => catalog.ListOperationsAsync("sample", cancellationToken: caller.Token),
            _ => catalog.DescribeAsync("sample.create-item", caller.Token),
        });
        cancelled.CancellationToken.ShouldBe(caller.Token);
    }

    /// <summary>Cancellation raised by a served-row enumerator prevents advancing to another row.</summary>
    [Fact]
    public async Task ReconciliationStopsEnumeratingServedRowsWhenCancelledAsync()
    {
        using var caller = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        RouteOperationContract first = CreateServedContract("first-cancel", "query", "sample", "first");
        RouteOperationContract second = CreateServedContract("second-cancel", "query", "sample", "second");
        GatewayCatalogMetadataDocument parsed = GatewayCatalogMetadataClient.ParseAndValidate(
            Encoding.UTF8.GetBytes(BuildMetadataJson([first, second]))).Document.ShouldNotBeNull();
        var rows = new CancellingOperations(parsed.Operations, caller);
        IGatewayCatalogMetadataClient client = Substitute.For<IGatewayCatalogMetadataClient>();
        client.FetchAsync(caller.Token).Returns(Task.FromResult(new GatewayCatalogMetadataResult(parsed with { Operations = rows }, null)));
        var provider = new CatalogProvider(() => [], new RecordingLogger<CatalogProvider>());
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, true), strict: false, client);

        OperationCanceledException cancelled = await Should.ThrowAsync<OperationCanceledException>(() => catalog.ListModulesAsync(caller.Token));
        cancelled.CancellationToken.ShouldBe(caller.Token);
        rows.Enumerated.ShouldBe(1);
    }

    private sealed class CancellingOperations(IReadOnlyList<GatewayServedOperation> rows, CancellationTokenSource caller)
        : IReadOnlyList<GatewayServedOperation>
    {
        public int Count => rows.Count;

        public int Enumerated { get; private set; }

        public GatewayServedOperation this[int index] => rows[index];

        public IEnumerator<GatewayServedOperation> GetEnumerator()
        {
            foreach (GatewayServedOperation row in rows)
            {
                Enumerated++;
                caller.Cancel();
                yield return row;
            }
        }

        System.Collections.IEnumerator System.Collections.IEnumerable.GetEnumerator() => GetEnumerator();
    }

    /// <summary>A gateway-only domain does not inherit the description of an unmatched bundled module.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task ConnectedModuleDescriptionRequiresAnActualLocalMatchAsync(bool matched)
    {
        RouteOperationContract unknown = CreateServedContract("r1", "query", "sample", "gateway-only");
        RouteOperationContract[] operations = matched ? [unknown, SampleCatalogDeclarations.Operations[0]] : [unknown];
        ICatalog catalog = CreateCatalog(new StubHttpHandler(_ => JsonResponse(HttpStatusCode.OK, BuildMetadataJson(operations))), readOnly: false);

        CancellationToken token = TestContext.Current.CancellationToken;
        ModulesDocument modules = (await catalog.ListModulesAsync(token)).Document.ShouldNotBeNull();
        modules.Modules.Select(module => module.Name).ShouldBe(matched ? ["gateway-domain-sample", "sample"] : ["gateway-domain-sample"]);
        ModuleSummary gatewayGroup = modules.Modules[0];
        gatewayGroup.Description.ShouldBe("Gateway routing domain for served operations without a matched local contract.");
        gatewayGroup.OperationCount.ShouldBe(1);

        OperationsDocument gatewayOperations = (await catalog.ListOperationsAsync(gatewayGroup.Name, cancellationToken: token))
            .Document.ShouldNotBeNull();
        OperationSummary unknownOperation = gatewayOperations.Operations.ShouldHaveSingleItem();
        unknownOperation.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
        (await catalog.DescribeAsync(unknownOperation.Name, token)).Document.ShouldNotBeNull().Envelope.ShouldBeNull();

        if (matched)
        {
            modules.Modules[1].Description.ShouldBe("Synthetic operations for testing module declarations.");
            modules.Modules[1].OperationCount.ShouldBe(1);
            (await catalog.ListOperationsAsync("sample", cancellationToken: token)).Document.ShouldNotBeNull()
                .Operations.ShouldHaveSingleItem().Name.ShouldBe("sample.create-item");
        }
        else
        {
            (await catalog.ListOperationsAsync("sample", cancellationToken: token)).Error.ShouldNotBeNull().Code.ShouldBe("unknown_module");
            (await catalog.DescribeAsync("sample.create-item", token)).Document.ShouldNotBeNull()
                .NonExecutableReason.ShouldBe(NonExecutableReasons.NotServed);
        }
    }

    private sealed class StalledReadStream : MemoryStream
    {
        public TaskCompletionSource ReadStarted { get; } = new(TaskCreationOptions.RunContinuationsAsynchronously);

        public override bool CanSeek => false;

        public override async ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
        {
            ReadStarted.TrySetResult();
            await Task.Delay(Timeout.InfiniteTimeSpan, cancellationToken);
            return 0;
        }
    }

    private sealed class TrackingContent(int length, bool reportLength, byte[]? prefix = null) : HttpContent
    {
        public int OpenCount { get; private set; }

        public int BytesRead { get; private set; }

        protected override Task<Stream> CreateContentReadStreamAsync(CancellationToken cancellationToken)
        {
            OpenCount++;
            return Task.FromResult<Stream>(new CountingStream(this, length, prefix ?? []));
        }

        protected override Task SerializeToStreamAsync(Stream target, TransportContext? context)
            => throw new InvalidOperationException("The response stream must not be buffered by HttpContent.");

        protected override bool TryComputeLength(out long contentLength)
        {
            contentLength = reportLength ? length : 0;
            return reportLength;
        }

        private sealed class CountingStream(TrackingContent content, int length, byte[] prefix) : MemoryStream
        {
            public override bool CanSeek => false;

            public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
            {
                int count = Math.Min(buffer.Length, length - content.BytesRead);
                Span<byte> bytes = buffer.Span[..count];
                bytes.Fill((byte)' ');
                if (content.BytesRead < prefix.Length)
                {
                    prefix.AsSpan(content.BytesRead, Math.Min(count, prefix.Length - content.BytesRead)).CopyTo(bytes);
                }

                content.BytesRead += count;
                return ValueTask.FromResult(count);
            }
        }
    }
}
