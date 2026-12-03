using System.IO.Pipelines;
using System.Reflection;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Cli;
using Hexalith.McpCli.Core;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Mcp;
using Hexalith.McpCli.Sample.Contracts;
using Json.Schema;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;
using ModelContextProtocol.Server;
using NSubstitute;
using Shouldly;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Compares both generic heads across offline and connected discovery against a real loopback gateway.</summary>
public sealed class CliMcpDiscoveryParityTests
{
    private const string RootDigest = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    private const string LocalIssuer = "http://127.0.0.1:18080/realms/hexalith";
    private const string Audience = "hexalith-eventstore";
    private const string SecretToken = "connected-parity-bearer-secret-token";

    /// <summary>The CLI and MCP protocol return equal offline discovery documents and lookup errors.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task OfflineDiscoveryDocumentsMatchAcrossHeadsAsync(string version)
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-parity-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Func<IReadOnlyList<System.Reflection.Assembly>> manifest = () =>
                [typeof(CreateItemCommand).Assembly, typeof(global::Catalog.Explicit.Contracts.Module).Assembly];
            ResolvedSettings settings = new(null, null, null, null, null, "sample-tenant",
                false, new HashSet<string>(), "json", null, false, false, null, new Dictionary<string, string>());
            var services = new ServiceCollection();
            services.AddLogging();
            services.AddMcpCliCore(settings, manifest, _ => { });
            services.AddMcpCliMcpServer(settings);
            using ServiceProvider provider = services.BuildServiceProvider();
            McpServerOptions options = provider.GetRequiredService<IOptions<McpServerOptions>>().Value;
            var clientToServer = new Pipe();
            var serverToClient = new Pipe();
            await using var serverTransport = new StreamServerTransport(
                clientToServer.Reader.AsStream(), serverToClient.Writer.AsStream(), "parity-server");
            var clientTransport = new StreamClientTransport(
                clientToServer.Writer.AsStream(), serverToClient.Reader.AsStream());
            await using McpServer server = McpServer.Create(serverTransport, options,
                provider.GetRequiredService<ILoggerFactory>(), provider);
            Task serverTask = server.RunAsync(timeout.Token);
            await using McpClient client = await McpClient.CreateAsync(clientTransport,
                new McpClientOptions { ProtocolVersion = version }, cancellationToken: timeout.Token);

            await CompareAsync(store, manifest, client, ["modules"], "list_modules", new Dictionary<string, object?>());
            await CompareAsync(store, manifest, client, ["operations", "sample"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "sample" });
            JsonElement ulid = await CompareAsync(store, manifest, client, ["describe", "sample.create-item"], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = "sample.create-item" });
            ulid.GetProperty("envelope").GetProperty("identifierKind").GetString().ShouldBe("ulid");
            ulid.GetProperty("executable").GetBoolean().ShouldBeFalse();
            ulid.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.Offline);
            JsonElement text = await CompareAsync(store, manifest, client, ["describe", "explicit-fixture.valid"], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = "explicit-fixture.valid" });
            JsonElement envelope = text.GetProperty("envelope");
            envelope.GetProperty("aggregateIdRequired").GetBoolean().ShouldBeTrue();
            envelope.GetProperty("identifierKind").GetString().ShouldBe("string");
            await CompareAsync(store, manifest, client, ["operations", "missing"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "missing" }, expectedError: true);

            timeout.Cancel();
            try
            {
                await serverTask;
            }
            catch (OperationCanceledException)
            {
            }
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>Connected CLI and stdio MCP return identical discovery documents across all Story 3.7 matrix scenarios without leaking tokens.</summary>
    [Fact]
    public async Task ConnectedDiscoveryMatchesAcrossCliAndMcpForFullMatrixAsync()
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.RouteId == "sample-create-item");
        RouteOperationContract rename = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "rename-item-wire");
        RouteOperationContract get = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "get-item");

        RouteOperationContract renameUiOnly = rename with { Eligibility = ServedEligibilityKinds.UiOnly };
        renameUiOnly = renameUiOnly with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(renameUiOnly) };
        RouteOperationContract getDigestMismatch = get with { ContractVersion = "v2" };
        getDigestMismatch = getDigestMismatch with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(getDigestMismatch) };
        RouteOperationContract mystery = new(
            "mystery-create-widget",
            "v1",
            "public",
            ServedEligibilityKinds.AgentEligible,
            JsonDocument.Parse("""{"type":"object","properties":{"WidgetId":{"type":"string"}}}""").RootElement.Clone(),
            JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone(),
            RootDigest,
            "command",
            "sample",
            "create-widget");
        mystery = mystery with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(mystery) };

        string metadataJson = JsonSerializer.Serialize(new
        {
            schemaVersion = 3,
            generation = 7,
            rootDigest = RootDigest,
            operations = new object[]
            {
                ToWire(create),
                ToWire(renameUiOnly),
                ToWire(getDigestMismatch),
                ToWire(mystery),
            },
        });

        await using var gateway = new ScriptedGateway(request =>
        {
            request.Method.ShouldBe("GET");
            request.Path.ShouldBe("/api/v1/routing/catalog");
            request.Headers["Authorization"].ShouldBe("Bearer " + SecretToken);
            return ScriptedGateway.Response(200, "OK", "application/json", metadataJson);
        });

        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-connected-parity-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.BearerEnv));
            store.Use("local");

            Func<IReadOnlyList<System.Reflection.Assembly>> manifest = () =>
                [typeof(CreateItemCommand).Assembly, typeof(global::Catalog.Explicit.Contracts.Module).Assembly];
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_TOKEN"] = SecretToken };

            // The unmatched row shares the sample wire domain but does not belong to the sample module.
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["modules"], "list_modules",
                new Dictionary<string, object?>(), typeof(ModulesDocument), doc =>
                {
                    doc.GetProperty("modules").EnumerateArray().Select(m => m.GetProperty("name").GetString())
                        .ShouldBe(["gateway-domain-sample", "sample"]);
                });

            // operations sample: eligible create, eligibility_denied rename, digest_mismatch get
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["operations", "sample"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "sample" }, typeof(OperationsDocument), doc =>
                {
                    JsonElement[] ops = doc.GetProperty("operations").EnumerateArray().ToArray();
                    ops.Length.ShouldBe(3);
                    ops.Single(o => o.GetProperty("name").GetString() == "sample.create-item")
                        .GetProperty("executable").GetBoolean().ShouldBeTrue();
                    ops.Single(o => o.GetProperty("name").GetString() == "sample.rename-item")
                        .GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.EligibilityDenied);
                    ops.Single(o => o.GetProperty("name").GetString() == "sample.get-item")
                        .GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.DigestMismatch);
                });

            // The verified canonical discriminator reconciles to the unchanged CLI/MCP name and local envelope.
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", "sample.create-item"], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = "sample.create-item" }, typeof(OperationDescriptionDocument), doc =>
                {
                    doc.GetProperty("name").GetString().ShouldBe("sample.create-item");
                    doc.GetProperty("executable").GetBoolean().ShouldBeTrue();
                    doc.GetProperty("contractDigestMatch").GetBoolean().ShouldBeTrue();
                    doc.GetProperty("servedEligibility").GetString().ShouldBe(ServedEligibilityKinds.AgentEligible);
                    doc.GetProperty("envelope").ValueKind.ShouldBe(JsonValueKind.Object);
                });

            // describe disabled module -> not_served
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", "explicit-fixture.valid"], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = "explicit-fixture.valid" }, typeof(OperationDescriptionDocument), doc =>
                {
                    doc.GetProperty("executable").GetBoolean().ShouldBeFalse();
                    doc.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.NotServed);
                });

            HeadResult table = await BothHeads.InvokeCliAsync(store, manifest, environment,
                ["operations", "sample", "--format", "table"]);
            table.Exit.ShouldBe(0);
            table.AllChannels.ShouldNotContain(SecretToken);
            string[] rows = table.Output.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
            rows[0].ShouldBe("NAME\tKIND\tEXECUTABLE\tREASON\tDESCRIPTION");
            rows.Single(row => row.StartsWith("sample.create-item\t", StringComparison.Ordinal))
                .ShouldBe("sample.create-item\twrite\ttrue\t\tCreate a synthetic item in the sample module.");

            // Gateway-only names come from list_operations; describe preserves the served schema with no envelope.
            string? gatewayOnlyName = null;
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["operations", "gateway-domain-sample"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "gateway-domain-sample" }, typeof(OperationsDocument), doc =>
                {
                    gatewayOnlyName = doc.GetProperty("operations").EnumerateArray().Single().GetProperty("name").GetString();
                    gatewayOnlyName.ShouldNotBeNull().ShouldStartWith("gateway-domain-sample.create-widget-route-");
                });
            string name = gatewayOnlyName.ShouldNotBeNull();
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", name], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = name }, typeof(OperationDescriptionDocument), doc =>
                {
                    doc.GetProperty("executable").GetBoolean().ShouldBeFalse();
                    doc.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.UnknownOperation);
                    doc.GetProperty("contractDigestMatch").GetBoolean().ShouldBeFalse();
                    doc.GetProperty("servedEligibility").GetString().ShouldBe(ServedEligibilityKinds.AgentEligible);
                    doc.GetProperty("schema").GetProperty("properties").GetProperty("WidgetId").GetProperty("type")
                        .GetString().ShouldBe("string");
                    doc.TryGetProperty("envelope", out _).ShouldBeFalse();
                });

            // operations on disabled module -> unknown_module error
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["operations", "explicit-fixture"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "explicit-fixture" }, typeof(OperationsDocument), doc =>
                {
                    doc.GetProperty("error").GetProperty("code").GetString().ShouldBe("unknown_module");
                }, expectedError: true);
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>Both heads distinguish a served ambiguous claim from a genuinely absent bundled operation.</summary>
    [Fact]
    public async Task AmbiguousDescriptionUsesClosedErrorAcrossHeadsAsync()
    {
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(op => op.RouteId == "sample-create-item");
        bool served = true;
        await using var gateway = new ScriptedGateway(request =>
        {
            request.Method.ShouldBe("GET");
            request.Path.ShouldBe("/api/v1/routing/catalog");
            request.Headers["Authorization"].ShouldBe("Bearer " + SecretToken);
            return ScriptedGateway.Response(200, "OK", "application/json", JsonSerializer.Serialize(new
            {
                schemaVersion = 3,
                generation = 1,
                rootDigest = RootDigest,
                operations = served ? new[] { ToWire(create) } : [],
            }));
        });

        string directory = Directory.CreateTempSubdirectory("mcpcli-ambiguous-parity-").FullName;
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.LoopbackToken, SecretToken));
            store.Use("local");
            var assembly = new DuplicateSampleRouteAssembly();
            CatalogSnapshot catalog = CatalogBuilder.Build([assembly]);
            catalog.Diagnostics.ShouldBeEmpty();
            IReadOnlyList<OperationDescriptor> localOperations = catalog.Modules.ShouldHaveSingleItem().Operations;
            localOperations.Count.ShouldBe(2);
            localOperations.ShouldAllBe(op => op.Routing.Domain == create.Domain && op.Routing.WireType == create.MessageType);
            Func<IReadOnlyList<Assembly>> manifest = () => [assembly];
            var environment = new Dictionary<string, string?>();
            foreach (string name in new[] { "sample.create-item", "sample.other-create-item" })
            {
                await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", name], "describe_operation",
                    new Dictionary<string, object?> { ["operation"] = name }, typeof(OperationDescriptionDocument),
                    doc => BothHeads.AssertJson(doc.GetRawText(),
                        """{"error":{"code":"catalog_invalid","message":"The bundled operation has an ambiguous gateway route binding."}}"""),
                    expectedError: true);
            }

            await AssertBothHeadsEqualAsync(store, manifest, environment, ["operations", "gateway-domain-sample"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "gateway-domain-sample" }, typeof(OperationsDocument), doc =>
                {
                    JsonElement row = doc.GetProperty("operations").EnumerateArray().ShouldHaveSingleItem();
                    row.GetProperty("executable").GetBoolean().ShouldBeFalse();
                    row.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.UnknownOperation);
                });

            served = false;
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", "sample.create-item"], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = "sample.create-item" }, typeof(OperationDescriptionDocument), doc =>
                {
                    doc.GetProperty("executable").GetBoolean().ShouldBeFalse();
                    doc.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.NotServed);
                });
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>CLI and MCP host startup allow a gateway-only catalog without local contracts, even in strict mode with no diagnostics.</summary>
    [Fact]
    public async Task GatewayOnlyDiscoveryWorksAcrossBothHeadsWithoutLocalContractsAsync()
    {
        string payload = JsonSerializer.Serialize(new
        {
            schemaVersion = 3,
            generation = 1,
            rootDigest = RootDigest,
            operations = SampleCatalogDeclarations.Operations.Select(ToWire).ToArray(),
        });
        await using var gateway = new ScriptedGateway(request =>
        {
            request.Method.ShouldBe("GET");
            request.Path.ShouldBe("/api/v1/routing/catalog");
            return ScriptedGateway.Response(200, "OK", "application/json", payload);
        });

        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-empty-local-parity-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.BearerEnv));
            store.Use("local");
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_TOKEN"] = SecretToken,
                ["EVENTSTORE_STRICT"] = "true",
            };

            await AssertBothHeadsEqualAsync(store, () => [], environment, ["modules"], "list_modules",
                new Dictionary<string, object?>(), typeof(ModulesDocument), doc =>
                {
                    JsonElement module = doc.GetProperty("modules").EnumerateArray().Single();
                    module.GetProperty("name").GetString().ShouldBe("gateway-domain-sample");
                    module.GetProperty("operationCount").GetInt32().ShouldBe(3);
                });
            gateway.Requests.Count.ShouldBe(2);
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>Both heads keep connected writes visible but non-executable in read-only mode while matched reads stay executable.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ConnectedReadOnlyDiscoveryMatchesAcrossCliAndMcpAsync(bool useEnvironment)
    {
        string metadataJson = JsonSerializer.Serialize(new
        {
            schemaVersion = 3,
            generation = 7,
            rootDigest = RootDigest,
            operations = SampleCatalogDeclarations.Operations
                .Where(o => o.RouteId == "sample-create-item" || o.MessageType == "get-item")
                .Select(ToWire),
        });
        await using var gateway = new ScriptedGateway(request =>
        {
            request.Method.ShouldBe("GET");
            request.Path.ShouldBe("/api/v1/routing/catalog");
            request.Headers["Authorization"].ShouldBe("Bearer " + SecretToken);
            return ScriptedGateway.Response(200, "OK", "application/json", metadataJson);
        });

        string directory = Directory.CreateTempSubdirectory("mcpcli-connected-read-only-").FullName;
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.BearerEnv));
            store.Use("local");
            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(CreateItemCommand).Assembly];
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_TOKEN"] = SecretToken };
            string[] globals = useEnvironment ? [] : ["--read-only"];
            if (useEnvironment)
            {
                environment["EVENTSTORE_READ_ONLY"] = "true";
            }

            static void AssertAvailability(JsonElement document, bool write)
            {
                document.GetProperty("executable").GetBoolean().ShouldBe(!write);
                document.GetProperty("contractDigestMatch").GetBoolean().ShouldBeTrue();
                document.GetProperty("servedEligibility").GetString().ShouldBe(ServedEligibilityKinds.AgentEligible);
                if (write)
                {
                    document.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.ReadOnly);
                }
                else
                {
                    document.TryGetProperty("nonExecutableReason", out _).ShouldBeFalse();
                }
            }

            await AssertBothHeadsEqualAsync(store, manifest, environment, ["modules"], "list_modules",
                new Dictionary<string, object?>(), typeof(ModulesDocument), doc =>
                {
                    JsonElement module = doc.GetProperty("modules").EnumerateArray().ShouldHaveSingleItem();
                    module.GetProperty("name").GetString().ShouldBe("sample");
                    module.GetProperty("operationCount").GetInt32().ShouldBe(2);
                }, globals: globals);

            await AssertBothHeadsEqualAsync(store, manifest, environment, ["operations", "sample"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "sample" }, typeof(OperationsDocument), doc =>
                {
                    JsonElement[] operations = doc.GetProperty("operations").EnumerateArray().ToArray();
                    operations.Length.ShouldBe(2);
                    AssertAvailability(operations.Single(op => op.GetProperty("name").GetString() == "sample.create-item"), write: true);
                    AssertAvailability(operations.Single(op => op.GetProperty("name").GetString() == "sample.get-item"), write: false);
                }, globals: globals);

            foreach ((string operation, bool write) in new[] { ("sample.create-item", true), ("sample.get-item", false) })
            {
                await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", operation], "describe_operation",
                    new Dictionary<string, object?> { ["operation"] = operation }, typeof(OperationDescriptionDocument),
                    doc => AssertAvailability(doc, write), globals: globals);
            }

            HeadResult table = await BothHeads.InvokeCliAsync(store, manifest, environment,
                ["operations", "sample", "--format", "table", .. globals]);
            table.Exit.ShouldBe(0);
            table.AllChannels.ShouldNotContain(SecretToken);
            string[] rows = table.Output.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
            rows[0].ShouldBe("NAME\tKIND\tEXECUTABLE\tREASON\tDESCRIPTION");
            rows.Single(row => row.StartsWith("sample.create-item\t", StringComparison.Ordinal))
                .ShouldStartWith("sample.create-item\twrite\tfalse\tread_only\t");
            rows.Single(row => row.StartsWith("sample.get-item\t", StringComparison.Ordinal))
                .ShouldStartWith("sample.get-item\tread\ttrue\t\t");
            gateway.Requests.Count.ShouldBe(9);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Host-wired CLI and MCP discovery handle bearer-env missing token, oidc refusal, metadata errors, and 3xx redirects identically without token leakage.</summary>
    [Theory]
    [InlineData("bearer-env-missing", "unauthorized", false)]
    [InlineData("oidc-refusal", "configuration_invalid", false)]
    [InlineData("http-401", "unauthorized", true)]
    [InlineData("http-403", "unauthorized", true)]
    [InlineData("http-503", "gateway_unavailable", true)]
    [InlineData("http-302", "gateway_unavailable", true)]
    [InlineData("malformed", "invalid_metadata", true)]
    [InlineData("invalid-unicode", "invalid_metadata", true)]
    public async Task HostWiredCliAndMcpDiscoveryFailClosedOnTokenSourceAndMetadataErrorsAsync(
        string scenario, string expectedCode, bool reachesGateway)
    {
        await using var redirectTarget = new ScriptedGateway(_ => ScriptedGateway.Response(200, "OK", "application/json", "{}"));
        await using var gateway = new ScriptedGateway(_ => scenario switch
        {
            "http-401" => ScriptedGateway.Response(401, "Unauthorized", "text/plain", SecretToken),
            "http-403" => ScriptedGateway.Response(403, "Forbidden", "text/plain", SecretToken),
            "http-503" => ScriptedGateway.Response(503, "Service Unavailable", "text/plain", SecretToken),
            "http-302" => System.Text.Encoding.ASCII.GetBytes(
                $"HTTP/1.1 302 Found\r\nLocation: {redirectTarget.Url}api/v1/routing/catalog\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"),
            "invalid-unicode" => ScriptedGateway.Response(200, "OK", "application/json",
                """{"schemaVersion":3,"generation":1,"rootDigest":"\uD800decoder-secret","operations":[]}"""),
            _ => ScriptedGateway.Response(200, "OK", "application/json", "{not-json-" + SecretToken),
        });

        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-host-wired-errors-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string tokenSource = scenario == "oidc-refusal" ? TokenSourceKinds.Oidc : TokenSourceKinds.BearerEnv;
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, tokenSource));
            store.Use("local");

            Func<IReadOnlyList<System.Reflection.Assembly>> manifest = () => [typeof(CreateItemCommand).Assembly];
            var environment = new Dictionary<string, string?>();
            if (reachesGateway)
            {
                environment["EVENTSTORE_TOKEN"] = SecretToken;
            }

            foreach ((string[] args, string tool, Dictionary<string, object?> arguments, Type documentType) in
                new (string[], string, Dictionary<string, object?>, Type)[]
                {
                    (["modules"], "list_modules", new(), typeof(ModulesDocument)),
                    (["operations", "sample"], "list_operations", new() { ["module"] = "sample" }, typeof(OperationsDocument)),
                    (["describe", "sample.create-item"], "describe_operation", new() { ["operation"] = "sample.create-item" },
                        typeof(OperationDescriptionDocument)),
                })
            {
                int requestsBefore = gateway.Requests.Count;
                await AssertBothHeadsEqualAsync(store, manifest, environment, args, tool, arguments, documentType,
                    doc => doc.GetProperty("error").GetProperty("code").GetString().ShouldBe(expectedCode),
                    expectedError: true, assertChannels: result =>
                    {
                        IReadOnlyList<GatewayRequest> requests = gateway.Requests;
                        if (reachesGateway)
                        {
                            GatewayRequest request = requests.Skip(requestsBefore).ShouldHaveSingleItem();
                            request.Method.ShouldBe("GET");
                            request.Path.ShouldBe("/api/v1/routing/catalog");
                            request.Headers.TryGetValue("Authorization", out string? authorization).ShouldBeTrue();
                            authorization.ShouldBe("Bearer " + SecretToken);
                        }
                        else
                        {
                            requests.Count.ShouldBe(requestsBefore);
                            HeadDiagnostics.AssertNoGateway(result);
                        }

                        requestsBefore = requests.Count;
                        if (scenario == "invalid-unicode")
                        {
                            result.AllChannels.ShouldNotContain("decoder-secret");
                        }
                    });
            }

            redirectTarget.Requests.ShouldBeEmpty();
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>Every connected discovery verb checks an unsafe output destination before contacting the gateway.</summary>
    [Theory]
    [InlineData("modules")]
    [InlineData("operations", "sample")]
    [InlineData("describe", "sample.get-item")]
    public async Task ConnectedDiscoveryPreflightPreventsGatewayRequestsAsync(string verb, string? name = null)
    {
        await using var gateway = new ScriptedGateway(_ => ScriptedGateway.Response(503, "Unavailable", "text/plain", ""));
        string directory = Directory.CreateTempSubdirectory("mcpcli-discovery-preflight-").FullName;
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.LoopbackToken, SecretToken));
            store.Use("local");
            byte[] originalProfile = File.ReadAllBytes(store.ProfilePath);
            string[] args = name is null ? [verb] : [verb, name];
            HeadResult result = await BothHeads.InvokeCliAsync(store, () => [typeof(CreateItemCommand).Assembly],
                new Dictionary<string, string?>(), [.. args, "--output", store.ProfilePath]);

            BothHeads.AssertDocument(result,
                """{"error":{"code":"internal_error","message":"The result destination cannot be written; no request was sent."}}""", isError: true);
            result.Error.ShouldBeEmpty();
            result.AllChannels.ShouldNotContain(SecretToken);
            gateway.Requests.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(originalProfile);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Stdin-backed tokens never share a payload stream, even through descriptor aliases or file identity.</summary>
    [Theory]
    [InlineData("send", "/dev/stdin")]
    [InlineData("query", "/proc/self/fd/0")]
    [InlineData("query", "/dev/null")]
    [InlineData("send", "symlink")]
    [InlineData("query", "same-file")]
    [InlineData("query", "hard-link-file")]
    [InlineData("query", "separate-file")]
    public async Task BearerStdinPayloadFileDoesNotReadFromStdinAliasesAsync(string verb, string scenario)
    {
        bool fileScenario = scenario is "same-file" or "separate-file";
        if (!OperatingSystem.IsLinux() && (!fileScenario || !(OperatingSystem.IsWindows() || OperatingSystem.IsMacOS())))
        {
            Assert.Skip("Descriptor aliases are Linux-only. Regular-file identity runs on Linux, macOS and Windows.");
        }

        await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(request =>
        {
            request.Headers["Authorization"].ShouldBe("Bearer " + SecretToken);
            return ScriptedGateway.Response(200, "OK", "application/json",
                """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{},"success":true}""");
        }));
        string directory = Directory.CreateTempSubdirectory("mcpcli-payload-stdin-").FullName;
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.BearerStdin));
            store.Use("local");

            string? inputFile = null;
            string payload = scenario;
            if (scenario == "symlink")
            {
                payload = Path.Combine(directory, "alias");
                File.CreateSymbolicLink(payload, "/proc/self/fd/0");
            }
            else if (fileScenario || scenario == "hard-link-file")
            {
                inputFile = Path.Combine(directory, "token.txt");
                await File.WriteAllTextAsync(inputFile, SecretToken + "\n", TestContext.Current.CancellationToken);
                payload = inputFile;
                if (scenario == "hard-link-file")
                {
                    payload = Path.Combine(directory, "hard-link");
                    var start = new System.Diagnostics.ProcessStartInfo("ln") { UseShellExecute = false };
                    start.ArgumentList.Add(inputFile);
                    start.ArgumentList.Add(payload);
                    using System.Diagnostics.Process link = System.Diagnostics.Process.Start(start).ShouldNotBeNull();
                    await link.WaitForExitAsync(TestContext.Current.CancellationToken);
                    link.ExitCode.ShouldBe(0);
                }
                else if (scenario == "separate-file")
                {
                    payload = Path.Combine(directory, "payload.json");
                    await File.WriteAllTextAsync(payload, """{"ItemId":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}""", TestContext.Current.CancellationToken);
                }
            }

            string[] args = [verb, verb == "send" ? "sample.create-item" : "sample.get-item", "--payload", "@" + payload,
                "--tenant", "sample-tenant"];
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
            timeout.CancelAfter(TimeSpan.FromSeconds(15));
            var environment = new Dictionary<string, string>();
            System.Diagnostics.Process process = inputFile is null
                ? McpStdioProcessTests.Start(directory, environment, args)
                : McpStdioProcessTests.StartWithInputFile(directory, environment, inputFile, args);
            try
            {
                // In the pipe cases don't close stdin: a mistaken payload read would block.
                Task<string> stdout = process.StandardOutput.ReadToEndAsync(timeout.Token);
                Task<string> stderr = process.StandardError.ReadToEndAsync(timeout.Token);
                await Task.WhenAll(stdout, stderr, process.WaitForExitAsync(timeout.Token));
                (await stdout).ShouldNotContain(SecretToken);
                (await stderr).ShouldNotContain(SecretToken);
                using JsonDocument document = JsonDocument.Parse(await stdout);
                if (scenario == "separate-file")
                {
                    gateway.Requests.Count.ShouldBe(2);
                    gateway.PostRequests.ShouldHaveSingleItem();
                    document.RootElement.TryGetProperty("error", out JsonElement error).ShouldBeFalse(error.ToString());
                    process.ExitCode.ShouldBe(0);
                }
                else
                {
                    gateway.Requests.ShouldBeEmpty();
                    BothHeads.AssertJson(await stdout, """{"error":{"code":"invalid_arguments","argument":"payload","message":"Unable to read the payload file."}}""");
                    (await stderr).ShouldBeEmpty();
                    process.ExitCode.ShouldBe(2);
                }
            }
            finally
            {
                await timeout.CancelAsync();
                await McpStdioProcessTests.StopAsync(process);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Host-wired CLI discovery works with bearer-stdin via redirected stdin without leaking the token.</summary>
    [Fact]
    public async Task HostWiredCliDiscoverySucceedsWithBearerStdinAsync()
    {
        string metadataJson = JsonSerializer.Serialize(new
        {
            schemaVersion = 3,
            generation = 1,
            rootDigest = RootDigest,
            operations = SampleCatalogDeclarations.Operations.Select(ToWire).ToArray(),
        });
        await using var gateway = new ScriptedGateway(request =>
        {
            request.Method.ShouldBe("GET");
            request.Path.ShouldBe("/api/v1/routing/catalog");
            request.Headers["Authorization"].ShouldBe("Bearer " + SecretToken);
            return ScriptedGateway.Response(200, "OK", "application/json", metadataJson);
        });

        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-bearer-stdin-cli-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.BearerStdin));
            store.Use("local");

            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
            timeout.CancelAfter(TimeSpan.FromSeconds(20));
            System.Diagnostics.Process process = McpStdioProcessTests.Start(directory, new Dictionary<string, string>(), "modules");
            string stdout;
            string stderr;
            try
            {
                Task<string> readStdout = process.StandardOutput.ReadToEndAsync(timeout.Token);
                Task<string> readStderr = process.StandardError.ReadToEndAsync(timeout.Token);
                await Task.WhenAll(readStdout, readStderr, WriteTokenAsync(), process.WaitForExitAsync(timeout.Token));
                stdout = await readStdout;
                stderr = await readStderr;
                process.ExitCode.ShouldBe(0, stdout + stderr);
            }
            finally
            {
                await timeout.CancelAsync();
                await McpStdioProcessTests.StopAsync(process);
            }

            async Task WriteTokenAsync()
            {
                try
                {
                    await process.StandardInput.WriteAsync((SecretToken + "\n").AsMemory(), timeout.Token);
                }
                finally
                {
                    process.StandardInput.Close();
                }
            }

            stdout.ShouldNotContain(SecretToken);
            stderr.ShouldNotContain(SecretToken);
            using JsonDocument doc = JsonDocument.Parse(stdout);
            doc.RootElement.GetProperty("modules").EnumerateArray().Single().GetProperty("name").GetString().ShouldBe("sample");
            gateway.Requests.Count.ShouldBe(1);
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>A flushed token line without EOF cannot overrun the Linux catalog request deadline.</summary>
    [Fact]
    public async Task LinuxBearerStdinOpenPipeStopsAtMetadataDeadlineWithoutDispatchAsync()
    {
        if (!OperatingSystem.IsLinux())
        {
            Assert.Skip("This regression exercises Linux redirected pipe reads.");
        }

        await using var gateway = new ScriptedGateway(_ => ScriptedGateway.Response(503, "Unavailable", "text/plain", ""));
        string directory = Directory.CreateTempSubdirectory("mcpcli-open-token-pipe-").FullName;
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("local", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.BearerStdin));
            store.Use("local");
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
            timeout.CancelAfter(TimeSpan.FromSeconds(42));
            System.Diagnostics.Process process = McpStdioProcessTests.Start(directory, new Dictionary<string, string>(), "modules");
            try
            {
                Task<string> stdout = process.StandardOutput.ReadToEndAsync(timeout.Token);
                Task<string> stderr = process.StandardError.ReadToEndAsync(timeout.Token);
                await process.StandardInput.WriteLineAsync(SecretToken.AsMemory(), timeout.Token);
                await process.StandardInput.FlushAsync(timeout.Token);
                // Intentionally keep the writer open through child exit.
                await Task.WhenAll(stdout, stderr, process.WaitForExitAsync(timeout.Token));
                process.ExitCode.ShouldBe(2);
                gateway.Requests.ShouldBeEmpty();
                (await stderr).ShouldNotContain(SecretToken);
                (await stderr).ShouldNotContain("Sending HTTP request");
                (await stdout).ShouldNotContain(SecretToken);
                BothHeads.AssertJson(await stdout,
                    """{"error":{"code":"gateway_unavailable","message":"The gateway routing catalog metadata endpoint could not be reached."}}""");
            }
            finally
            {
                await timeout.CancelAsync();
                await McpStdioProcessTests.StopAsync(process);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>StaticBearerTokenHandler rejects invalid bearer tokens cleanly instead of throwing FormatException.</summary>
    [Fact]
    public async Task StaticBearerTokenHandlerRejectsMalformedTokenFromCustomSourceAsync()
    {
        ITokenSource invalidSource = Substitute.For<ITokenSource>();
        invalidSource.Kind.Returns(TokenSourceKinds.LoopbackToken);
        invalidSource.AcquireTokenAsync(Arg.Any<CancellationToken>())
            .Returns(ValueTask.FromResult(new TokenAcquisitionResult("bad\r\ntoken")));

        var handler = new Hexalith.McpCli.Hosting.StaticBearerTokenHandler(invalidSource)
        {
            InnerHandler = new HttpClientHandler(),
        };
        using var client = new HttpClient(handler);
        TokenAcquisitionException ex = await Should.ThrowAsync<TokenAcquisitionException>(
            () => client.GetAsync("http://127.0.0.1:1/api/v1/routing/catalog", TestContext.Current.CancellationToken));
        ex.Error.Code.ShouldBe("unauthorized");
    }

    private sealed class DuplicateSampleRouteAssembly : Assembly
    {
        private readonly HexalithModuleAttribute _module = new("sample", "Synthetic ambiguous routes.", IdentifierKind.String);

        public override string FullName => "DuplicateSampleRoutes.Contracts";

        public override Module ManifestModule => typeof(CliMcpDiscoveryParityTests).Module;

        public override AssemblyName GetName() => new(FullName);

        public override Type[] GetTypes() => [typeof(FirstCreateItemCommand), typeof(OtherCreateItemCommand)];

        public override object[] GetCustomAttributes(Type attributeType, bool inherit)
            => attributeType == typeof(HexalithModuleAttribute) ? new Attribute[] { _module } : Array.Empty<Attribute>();

        public override object[] GetCustomAttributes(bool inherit) => new Attribute[] { _module };
    }

    [HexalithCommand("A synthetic command with an ambiguous route.", Name = "create-item")]
    private sealed record FirstCreateItemCommand([property: HexalithIdentifier] string Id) : ICommandContract
    {
        public static string CommandType => "create-item";

        public static string Domain => "sample";

        [System.Text.Json.Serialization.JsonIgnore]
        public string AggregateId => Id;
    }

    [HexalithCommand("Another synthetic command bound to the same route.", Name = "other-create-item")]
    private sealed record OtherCreateItemCommand([property: HexalithIdentifier] string Id) : ICommandContract
    {
        public static string CommandType => "create-item";

        public static string Domain => "sample";

        [System.Text.Json.Serialization.JsonIgnore]
        public string AggregateId => Id;
    }

    private static object ToWire(RouteOperationContract op) => new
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
    };

    private static async Task AssertBothHeadsEqualAsync(
        ProfileStore store,
        Func<IReadOnlyList<System.Reflection.Assembly>> manifest,
        IReadOnlyDictionary<string, string?> environment,
        string[] cliArgs,
        string tool,
        IReadOnlyDictionary<string, object?> mcpArgs,
        Type successType,
        Action<JsonElement> assertDocument,
        bool expectedError = false,
        string[]? globals = null,
        Action<HeadResult>? assertChannels = null)
    {
        globals ??= [];
        HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment, [.. cliArgs, .. globals]);
        assertChannels?.Invoke(cli);
        HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, tool, mcpArgs);
        assertChannels?.Invoke(mcp);

        cli.Exit.ShouldBe(expectedError ? 2 : 0, cli.Output + cli.Error);
        mcp.Exit.ShouldBe(0, mcp.Error);
        mcp.Output.ShouldBeEmpty();
        cli.AllChannels.ShouldNotContain(SecretToken);
        mcp.AllChannels.ShouldNotContain(SecretToken);
        mcp.Tool.ShouldNotBeNull().IsError.ShouldBe(expectedError);

        using JsonDocument cliDoc = JsonDocument.Parse(cli.Output);
        JsonElement mcpDoc = mcp.Tool.StructuredContent.ShouldNotBeNull();
        JsonElement.DeepEquals(cliDoc.RootElement, mcpDoc).ShouldBeTrue($"CLI:\n{cli.Output}\nMCP:\n{mcpDoc.GetRawText()}");
        BothHeads.AssertJson(mcp.Tool.Content.ShouldHaveSingleItem().ShouldBeOfType<TextContentBlock>().Text, cli.Output);

        JsonSchema schema = JsonSchema.FromText(Core.Serialization.ResultDocumentSchema.Create(successType).GetRawText());
        schema.Evaluate(cliDoc.RootElement).IsValid.ShouldBeTrue(cli.Output);
        assertDocument(cliDoc.RootElement);
    }

    private static async Task<JsonElement> CompareAsync(ProfileStore store, Func<IReadOnlyList<System.Reflection.Assembly>> manifest,
        McpClient client, string[] cliArgs, string tool, Dictionary<string, object?> arguments, bool expectedError = false)
    {
        TextWriter originalOut = Console.Out;
        using var output = new StringWriter();
        try
        {
            Console.SetOut(output);
            int exit = await new CliRunner(store, manifest)
                .InvokeAsync([.. cliArgs, "--tenant", "sample-tenant"]);
            exit.ShouldBe(expectedError ? 2 : 0);
        }
        finally
        {
            Console.SetOut(originalOut);
        }

        CallToolResult mcp = await client.CallToolAsync(tool, arguments);
        mcp.IsError.ShouldBe(expectedError);
        using JsonDocument cli = JsonDocument.Parse(output.ToString());
        JsonElement structured = mcp.StructuredContent.ShouldNotBeNull();
        JsonElement.DeepEquals(cli.RootElement, structured).ShouldBeTrue();
        return structured;
    }
}
