using System.IO.Pipelines;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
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
    private const string DifferentDigest = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210";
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
            ResolvedSettings settings = new(null, null, null, null, null, "sample-tenant", null,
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
        RouteOperationContract create = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "create-item");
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
            "mystery",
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

            // modules: omits disabled explicit-fixture, shows sample + mystery
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["modules"], "list_modules",
                new Dictionary<string, object?>(), typeof(ModulesDocument), doc =>
                {
                    doc.GetProperty("modules").EnumerateArray().Select(m => m.GetProperty("name").GetString())
                        .ShouldBe(["mystery", "sample"]);
                });

            // operations sample: eligible create, eligibility_denied rename, digest_mismatch get
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["operations", "sample"], "list_operations",
                new Dictionary<string, object?> { ["module"] = "sample" }, typeof(OperationsDocument), doc =>
                {
                    JsonElement[] ops = doc.GetProperty("operations").EnumerateArray().ToArray();
                    ops.Single(o => o.GetProperty("name").GetString() == "sample.create-item")
                        .GetProperty("executable").GetBoolean().ShouldBeTrue();
                    ops.Single(o => o.GetProperty("name").GetString() == "sample.rename-item")
                        .GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.EligibilityDenied);
                    ops.Single(o => o.GetProperty("name").GetString() == "sample.get-item")
                        .GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.DigestMismatch);
                });

            // describe disabled module -> not_served
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", "explicit-fixture.valid"], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = "explicit-fixture.valid" }, typeof(OperationDescriptionDocument), doc =>
                {
                    doc.GetProperty("executable").GetBoolean().ShouldBeFalse();
                    doc.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.NotServed);
                });

            // describe unknown served op -> unknown_operation
            await AssertBothHeadsEqualAsync(store, manifest, environment, ["describe", "mystery.create-widget"], "describe_operation",
                new Dictionary<string, object?> { ["operation"] = "mystery.create-widget" }, typeof(OperationDescriptionDocument), doc =>
                {
                    doc.GetProperty("executable").GetBoolean().ShouldBeFalse();
                    doc.GetProperty("nonExecutableReason").GetString().ShouldBe(NonExecutableReasons.UnknownOperation);
                    doc.GetProperty("contractDigestMatch").GetBoolean().ShouldBeFalse();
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

    /// <summary>Host-wired CLI and MCP discovery handle bearer-env missing token, oidc refusal, metadata errors, and 3xx redirects identically without token leakage.</summary>
    [Theory]
    [InlineData("bearer-env-missing", "unauthorized", 0)]
    [InlineData("oidc-refusal", "configuration_invalid", 0)]
    [InlineData("http-401", "unauthorized", 2)]
    [InlineData("http-403", "unauthorized", 2)]
    [InlineData("http-503", "gateway_unavailable", 2)]
    [InlineData("http-302", "gateway_unavailable", 2)]
    [InlineData("malformed", "invalid_metadata", 2)]
    public async Task HostWiredCliAndMcpDiscoveryFailClosedOnTokenSourceAndMetadataErrorsAsync(
        string scenario, string expectedCode, int expectedGatewayRequests)
    {
        await using var redirectTarget = new ScriptedGateway(_ => ScriptedGateway.Response(200, "OK", "application/json", "{}"));
        await using var gateway = new ScriptedGateway(_ => scenario switch
        {
            "http-401" => ScriptedGateway.Response(401, "Unauthorized", "text/plain", SecretToken),
            "http-403" => ScriptedGateway.Response(403, "Forbidden", "text/plain", SecretToken),
            "http-503" => ScriptedGateway.Response(503, "Service Unavailable", "text/plain", SecretToken),
            "http-302" => System.Text.Encoding.ASCII.GetBytes(
                $"HTTP/1.1 302 Found\r\nLocation: {redirectTarget.Url}api/v1/routing/catalog\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"),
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
            if (scenario is not ("bearer-env-missing" or "oidc-refusal"))
            {
                environment["EVENTSTORE_TOKEN"] = SecretToken;
            }

            await AssertBothHeadsEqualAsync(store, manifest, environment, ["modules"], "list_modules",
                new Dictionary<string, object?>(), typeof(ModulesDocument), doc =>
                {
                    doc.GetProperty("error").GetProperty("code").GetString().ShouldBe(expectedCode);
                }, expectedError: true);

            gateway.Requests.Count.ShouldBe(expectedGatewayRequests);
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

            var start = new System.Diagnostics.ProcessStartInfo
            {
                FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
            };
            foreach (string key in start.Environment.Keys.Where(k => k.StartsWith("EVENTSTORE_", StringComparison.Ordinal)).ToArray())
            {
                start.Environment.Remove(key);
            }

            string configuration = new DirectoryInfo(AppContext.BaseDirectory).Parent!.Name;
            string root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../../"));
            string fixture = Path.Combine(root, "tests", "fixtures", "StdioHost", "bin", configuration, "net11.0",
                "Hexalith.McpCli.StdioHost.dll");
            start.Environment["MCPCLI_HOME"] = directory;
            start.Environment["MCPCLI_STDIO_PROFILE_PATH"] = store.ProfilePath;
            start.ArgumentList.Add(fixture);
            start.ArgumentList.Add("modules");

            using System.Diagnostics.Process process = System.Diagnostics.Process.Start(start).ShouldNotBeNull();
            await process.StandardInput.WriteAsync(SecretToken + "\n");
            process.StandardInput.Close();
            string stdout = await process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
            string stderr = await process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
            await process.WaitForExitAsync(TestContext.Current.CancellationToken);

            process.ExitCode.ShouldBe(0, stdout + stderr);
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
        bool expectedError = false)
    {
        HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment, cliArgs);
        HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, [], tool, mcpArgs);

        cli.Exit.ShouldBe(expectedError ? 2 : 0, cli.Output + cli.Error);
        cli.AllChannels.ShouldNotContain(SecretToken);
        mcp.AllChannels.ShouldNotContain(SecretToken);
        mcp.Tool.ShouldNotBeNull().IsError.ShouldBe(expectedError);

        using JsonDocument cliDoc = JsonDocument.Parse(cli.Output);
        JsonElement mcpDoc = mcp.Tool.StructuredContent.ShouldNotBeNull();
        JsonElement.DeepEquals(cliDoc.RootElement, mcpDoc).ShouldBeTrue($"CLI:\n{cli.Output}\nMCP:\n{mcpDoc.GetRawText()}");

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
