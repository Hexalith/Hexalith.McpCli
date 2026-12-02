using System.Buffers.Text;
using System.Reflection;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Cli;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Sample.Contracts;
using Json.Schema;
using Shouldly;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>
/// End-to-end CLI and stdio MCP parity tests for Story 3.8 Slice 1: connected execution gating against
/// <c>GET /api/v1/routing/catalog</c>, actor/surface override refusal, and JWT <c>sub</c> actor derivation.
/// </summary>
public sealed class CliMcpExecutionGatingParityTests
{
    private const string ItemId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";
    private const string CorrelationId = "01J9MZHXT3RKM0VWXRXGSJDATK";
    private const string IdempotencyKey = "01J9MZHXT3RKM0VWXRXGSJDATM";
    private const string LocalIssuer = "http://127.0.0.1:18080/realms/hexalith";
    private const string Audience = "hexalith-eventstore";
    private const string SecretToken = "s3cret-gating-parity-token";

    private static readonly Func<IReadOnlyList<Assembly>> SampleManifest = () => [typeof(CreateItemCommand).Assembly];
    private static readonly Func<IReadOnlyList<Assembly>> RoutingManifest = () => [typeof(global::Catalog.Routing.Contracts.Module).Assembly];
    private static readonly Func<IReadOnlyList<Assembly>> PartiesManifest = () =>
        [Assembly.Load(new AssemblyName("Hexalith.Parties.Contracts"))];

    /// <summary>Permitted agent-eligible commands and queries execute with identical canonical results across CLI and MCP.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task PermittedAgentEligibleOperationMatchesAcrossCliAndMcpAsync(bool command)
    {
        string directory = NewDirectory();
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(request => command
                ? ScriptedGateway.AcceptCommand(request)
                : ScriptedGateway.Response(200, "OK", "application/json",
                    """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{"title":"Permitted"},"success":true}""")));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = ConnectGlobals(gateway.Url, SecretToken);
            string operation = command ? "sample.create-item" : "sample.get-item";
            string payload = command
                ? $$"""{"ItemId":"{{ItemId}}","Title":"Permitted"}"""
                : $$"""{"ItemId":"{{ItemId}}"}""";

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, SampleManifest, new Dictionary<string, string?>(), globals, command, operation, payload,
                correlationId: command ? CorrelationId : null);

            string expected = command
                ? $$"""{"operation":"sample.create-item","messageId":"<generated>","correlationId":"{{CorrelationId}}","tenant":"sample-tenant","aggregateId":"{{ItemId}}","status":"accepted"}"""
                : """{"operation":"sample.get-item","tenant":"sample-tenant","document":{"title":"Permitted"}}""";
            Type resultType = command ? typeof(CommandResult) : typeof(QueryResult);

            foreach (HeadResult head in new[] { cli, mcp })
            {
                BothHeads.AssertDocument(head, expected, isError: false, command ? ["messageId"] : []);
                AssertMatchesResultSchema(head, resultType, mcp.OutputSchema);
                HeadDiagnostics.AssertGatewayOnly(head, gateway.Url, command ? "/api/v1/commands" : "/api/v1/queries", command ? 202 : 200);
                head.AllChannels.ShouldNotContain(SecretToken);
            }

            gateway.MetadataRequests.Count.ShouldBe(2);
            gateway.PostRequests.Count.ShouldBe(2);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Non-agent-eligible operations fail closed with eligibility_denied and zero POST across both heads.</summary>
    [Theory]
    [InlineData(true, ServedEligibilityKinds.UiOnly)]
    [InlineData(true, ServedEligibilityKinds.ConfirmationRequired)]
    [InlineData(true, ServedEligibilityKinds.StepUp)]
    [InlineData(false, ServedEligibilityKinds.UiOnly)]
    [InlineData(false, ServedEligibilityKinds.ConfirmationRequired)]
    [InlineData(false, ServedEligibilityKinds.StepUp)]
    public async Task NonAgentEligibleOperationRefusesWithoutPostAcrossCliAndMcpAsync(bool command, string eligibility)
    {
        string directory = NewDirectory();
        try
        {
            string catalogJson = ScriptedGateway.BuildCatalogJson(
                [typeof(CreateItemCommand).Assembly],
                contract =>
                {
                    RouteOperationContract updated = contract with { Eligibility = eligibility };
                    return updated with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(updated) };
                });
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand, catalogJson));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = ConnectGlobals(gateway.Url, SecretToken);
            string operation = command ? "sample.create-item" : "sample.get-item";
            string payload = command
                ? $$"""{"ItemId":"{{ItemId}}","Title":"Blocked"}"""
                : $$"""{"ItemId":"{{ItemId}}"}""";

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, SampleManifest, new Dictionary<string, string?>(), globals, command, operation, payload);

            Type resultType = command ? typeof(CommandResult) : typeof(QueryResult);
            AssertMatchingErrorHeads(cli, mcp, "eligibility_denied", resultType, gateway, SecretToken);
            gateway.MetadataRequests.Count.ShouldBe(2);
            gateway.PostRequests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Operations absent from the gateway routing catalog fail closed with not_served and zero POST.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DisabledModuleRefusesWithNotServedAndZeroPostAcrossCliAndMcpAsync(bool command)
    {
        string directory = NewDirectory();
        try
        {
            string emptyCatalog = ScriptedGateway.BuildCatalogJson([]);
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand, emptyCatalog));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = ConnectGlobals(gateway.Url, SecretToken);
            string operation = command ? "sample.create-item" : "sample.get-item";
            string payload = command
                ? $$"""{"ItemId":"{{ItemId}}","Title":"Missing"}"""
                : $$"""{"ItemId":"{{ItemId}}"}""";

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, SampleManifest, new Dictionary<string, string?>(), globals, command, operation, payload);

            Type resultType = command ? typeof(CommandResult) : typeof(QueryResult);
            AssertMatchingErrorHeads(cli, mcp, "not_served", resultType, gateway, SecretToken);
            gateway.MetadataRequests.Count.ShouldBe(2);
            gateway.PostRequests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Digest drift between local Contracts and gateway catalog fails closed with digest_mismatch and zero POST.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DigestMismatchRefusesWithZeroPostAcrossCliAndMcpAsync(bool command)
    {
        string directory = NewDirectory();
        try
        {
            string mismatchedCatalog = ScriptedGateway.BuildCatalogJson(
                [typeof(CreateItemCommand).Assembly],
                contract =>
                {
                    RouteOperationContract drifted = contract with { ContractVersion = "v2" };
                    return drifted with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(drifted) };
                });
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand, mismatchedCatalog));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = ConnectGlobals(gateway.Url, SecretToken);
            string operation = command ? "sample.create-item" : "sample.get-item";
            string payload = command
                ? $$"""{"ItemId":"{{ItemId}}","Title":"Drifted"}"""
                : $$"""{"ItemId":"{{ItemId}}"}""";

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, SampleManifest, new Dictionary<string, string?>(), globals, command, operation, payload);

            Type resultType = command ? typeof(CommandResult) : typeof(QueryResult);
            AssertMatchingErrorHeads(cli, mcp, "digest_mismatch", resultType, gateway, SecretToken);
            gateway.MetadataRequests.Count.ShouldBe(2);
            gateway.PostRequests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Metadata fetch failures fail closed before submission with zero POST and zero token leakage.</summary>
    [Theory]
    [InlineData(true, 401, "unauthorized")]
    [InlineData(false, 403, "unauthorized")]
    [InlineData(true, 503, "gateway_unavailable")]
    [InlineData(false, 200, "invalid_metadata")]
    public async Task MetadataFetchFailureRefusesWithZeroPostAcrossCliAndMcpAsync(bool command, int status, string expectedCode)
    {
        string directory = NewDirectory();
        try
        {
            await using var gateway = new ScriptedGateway(_ => status == 200
                ? ScriptedGateway.Response(200, "OK", "application/json", "{not-json-" + SecretToken)
                : ScriptedGateway.Response(status, status == 401 ? "Unauthorized" : status == 403 ? "Forbidden" : "Service Unavailable",
                    "text/plain", SecretToken));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = ConnectGlobals(gateway.Url, SecretToken);
            string operation = command ? "sample.create-item" : "sample.get-item";
            string payload = command
                ? $$"""{"ItemId":"{{ItemId}}","Title":"MetaFail"}"""
                : $$"""{"ItemId":"{{ItemId}}"}""";

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, SampleManifest, new Dictionary<string, string?>(), globals, command, operation, payload);

            Type resultType = command ? typeof(CommandResult) : typeof(QueryResult);
            AssertMatchingErrorHeads(cli, mcp, expectedCode, resultType, gateway, SecretToken, metadataStatus: status);
            gateway.MetadataRequests.Count.ShouldBe(2);
            gateway.PostRequests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Unauthorized submission after valid metadata returns identical gateway_error across both heads without leaking tokens.</summary>
    [Theory]
    [InlineData(true, 401)]
    [InlineData(true, 403)]
    [InlineData(false, 401)]
    [InlineData(false, 403)]
    public async Task UnauthorizedSubmissionReturnsIdenticalGatewayErrorAcrossCliAndMcpAsync(bool command, int status)
    {
        string directory = NewDirectory();
        try
        {
            string body = JsonSerializer.Serialize(new
            {
                status,
                detail = status == 401 ? "Authentication required." : "Forbidden for tenant.",
                reasonCode = status == 401 ? "authentication_required" : "principal_not_member",
            });
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(_ => ScriptedGateway.Response(
                status, status == 401 ? "Unauthorized" : "Forbidden", "application/problem+json", body)));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = ConnectGlobals(gateway.Url, SecretToken);
            string operation = command ? "sample.create-item" : "sample.get-item";
            string payload = command
                ? $$"""{"ItemId":"{{ItemId}}","Title":"Unauth"}"""
                : $$"""{"ItemId":"{{ItemId}}"}""";

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, SampleManifest, new Dictionary<string, string?>(), globals, command, operation, payload);

            Type resultType = command ? typeof(CommandResult) : typeof(QueryResult);
            BothHeads.AssertJson(cli.Document, mcp.Document);
            foreach (HeadResult head in new[] { cli, mcp })
            {
                AssertMatchesResultSchema(head, resultType, mcp.OutputSchema);
                JsonElement err = JsonDocument.Parse(head.Document).RootElement.GetProperty("error");
                err.GetProperty("code").GetString().ShouldBe("gateway_error");
                err.GetProperty("status").GetInt32().ShouldBe(status);
                HeadDiagnostics.AssertGatewayOnly(head, gateway.Url, command ? "/api/v1/commands" : "/api/v1/queries", status);
                head.AllChannels.ShouldNotContain(SecretToken);
            }

            gateway.MetadataRequests.Count.ShouldBe(2);
            gateway.PostRequests.Count.ShouldBe(2);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Actor and surface overrides via flags, environment, profiles, or config set fail closed with configuration_invalid across CLI and MCP startup.</summary>
    [Theory]
    [InlineData("flag-actor")]
    [InlineData("flag-surface")]
    [InlineData("env-actor")]
    [InlineData("env-surface")]
    [InlineData("profile-actor")]
    [InlineData("profile-surface")]
    public async Task ActorAndSurfaceOverridesRefuseAcrossCliAndMcpStartupWithoutGatewayContactAsync(string vector)
    {
        string directory = NewDirectory();
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand));
            string profilePath = Path.Combine(directory, "mcpcli.json");
            var store = new ProfileStore(profilePath);
            if (vector is "profile-actor" or "profile-surface")
            {
                string badField = vector == "profile-actor" ? "actor" : "surface";
                File.WriteAllText(profilePath, JsonSerializer.Serialize(new
                {
                    version = 2,
                    activeProfile = "dev",
                    profiles = new Dictionary<string, object>
                    {
                        ["dev"] = new Dictionary<string, object>
                        {
                            ["gateway"] = gateway.Url,
                            ["issuer"] = LocalIssuer,
                            ["audience"] = Audience,
                            ["tokenSource"] = TokenSourceKinds.LoopbackToken,
                            ["token"] = SecretToken,
                            [badField] = "forbidden-value",
                        },
                    },
                }));
            }
            else
            {
                store.Add("dev", new ConnectionProfile(gateway.Url, LocalIssuer, Audience, TokenSourceKinds.LoopbackToken, SecretToken));
                store.Use("dev");
            }

            byte[] originalProfileBytes = File.ReadAllBytes(profilePath);
            var env = new Dictionary<string, string?>();
            List<string> extraFlags = [];
            switch (vector)
            {
                case "flag-actor": extraFlags.AddRange(["--actor", "spoofed-actor"]); break;
                case "flag-surface": extraFlags.AddRange(["--surface", "ui"]); break;
                case "env-actor": env["EVENTSTORE_ACTOR"] = "spoofed-actor"; break;
                case "env-surface": env["EVENTSTORE_SURFACE"] = "ui"; break;
            }

            string[][] cliInvocations =
            [
                ["send", "sample.create-item", "--payload", $$"""{"ItemId":"{{ItemId}}","Title":"Spoof"}""", .. extraFlags],
                ["query", "sample.get-item", "--payload", $$"""{"ItemId":"{{ItemId}}"}""", .. extraFlags],
                ["modules", .. extraFlags],
                ["config", "current", .. extraFlags],
            ];

            foreach (string[] args in cliInvocations)
            {
                HeadResult cli = await BothHeads.InvokeCliAsync(store, SampleManifest, env, args);
                cli.Exit.ShouldBe(2, cli.AllChannels);
                cli.Error.ShouldBeEmpty();
                JsonElement error = JsonDocument.Parse(cli.Output).RootElement.GetProperty("error");
                error.GetProperty("code").GetString().ShouldBe("configuration_invalid");
                cli.AllChannels.ShouldNotContain(SecretToken);
            }

            // MCP startup also refuses actor/surface overrides with configuration_invalid on stderr and empty stdout.
            HeadResult mcpStartup = await BothHeads.InvokeCliAsync(store, SampleManifest, env, ["mcp", .. extraFlags]);
            mcpStartup.Exit.ShouldBe(2, mcpStartup.AllChannels);
            mcpStartup.Output.ShouldBeEmpty();
            JsonDocument.Parse(mcpStartup.Error).RootElement.GetProperty("error").GetProperty("code").GetString()
                .ShouldBe("configuration_invalid");
            mcpStartup.AllChannels.ShouldNotContain(SecretToken);

            gateway.Requests.ShouldBeEmpty();
            File.ReadAllBytes(profilePath).ShouldBe(originalProfileBytes);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>config set refuses actor and surface (including --clear) without mutating the profile.</summary>
    [Theory]
    [InlineData("actor", "alice")]
    [InlineData("actor", "--clear")]
    [InlineData("surface", "ui")]
    [InlineData("surface", "--clear")]
    public async Task ConfigSetRefusesActorAndSurfaceWithoutMutatingProfileAsync(string field, string value)
    {
        string directory = NewDirectory();
        try
        {
            string profilePath = Path.Combine(directory, "mcpcli.json");
            var store = new ProfileStore(profilePath);
            store.Add("dev", new ConnectionProfile("http://127.0.0.1:18170/", LocalIssuer, Audience, TokenSourceKinds.LoopbackToken, SecretToken));
            store.Use("dev");
            byte[] originalBytes = File.ReadAllBytes(profilePath);

            HeadResult cli = await BothHeads.InvokeCliAsync(store, SampleManifest, new Dictionary<string, string?>(),
                ["config", "set", "dev", field, value]);
            cli.Exit.ShouldBe(2, cli.AllChannels);
            cli.Error.ShouldBeEmpty();
            JsonDocument.Parse(cli.Output).RootElement.GetProperty("error").GetProperty("code").GetString()
                .ShouldBe("configuration_invalid");
            File.ReadAllBytes(profilePath).ShouldBe(originalBytes);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Actor-bearing operations derive actor from JWT sub, reject payload mismatch, and fail closed on non-JWT/missing-sub tokens across both heads.</summary>
    [Theory]
    [InlineData("omitted", "jwt-sub", true, null)]
    [InlineData("matching", "jwt-sub", true, null)]
    [InlineData("mismatched", "jwt-sub", false, "validation_failed")]
    [InlineData("omitted", "opaque", false, "unauthorized")]
    [InlineData("omitted", "jwt-no-sub", false, "unauthorized")]
    public async Task ActorBearingOperationUsesJwtSubAcrossCliAndMcpAsync(
        string payloadActorMode,
        string tokenMode,
        bool shouldSucceed,
        string? expectedErrorCode)
    {
        string directory = NewDirectory();
        try
        {
            const string subject = "alice-jwt-subject";
            string token = tokenMode switch
            {
                "jwt-sub" => ScriptedGateway.CreateTestJwt(subject),
                "jwt-no-sub" => CreateJwtWithoutSub(),
                _ => "opaque-secret-not-a-jwt",
            };
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = [.. ConnectGlobals(gateway.Url, token), "--tenant", "session-tenant"];
            string payload = payloadActorMode switch
            {
                "matching" => $$"""{"ItemId":"{{ItemId}}","Actor":"{{subject}}"}""",
                "mismatched" => $$"""{"ItemId":"{{ItemId}}","Actor":"spoofed-intruder"}""",
                _ => $$"""{"ItemId":"{{ItemId}}"}""",
            };

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, RoutingManifest, new Dictionary<string, string?>(), globals, command: true,
                operation: "routing-fixture.envelope-item", payload,
                correlationId: CorrelationId, idempotencyKey: IdempotencyKey);

            if (shouldSucceed)
            {
                string expected = $$"""{"operation":"routing-fixture.envelope-item","messageId":"<generated>","correlationId":"{{CorrelationId}}","idempotencyKey":"{{IdempotencyKey}}","tenant":"session-tenant","aggregateId":"{{ItemId}}","status":"accepted"}""";
                foreach (HeadResult head in new[] { cli, mcp })
                {
                    BothHeads.AssertDocument(head, expected, isError: false, ["messageId"]);
                    AssertMatchesResultSchema(head, typeof(CommandResult), mcp.OutputSchema);
                    head.AllChannels.ShouldNotContain(token);
                }

                gateway.PostRequests.Count.ShouldBe(2);
                foreach (GatewayRequest post in gateway.PostRequests)
                {
                    using JsonDocument sent = JsonDocument.Parse(post.Body);
                    sent.RootElement.GetProperty("payload").GetProperty("Actor").GetString().ShouldBe(subject);
                }
            }
            else
            {
                BothHeads.AssertJson(cli.Document, mcp.Document);
                foreach (HeadResult head in new[] { cli, mcp })
                {
                    AssertMatchesResultSchema(head, typeof(CommandResult), mcp.OutputSchema);
                    JsonDocument.Parse(head.Document).RootElement.GetProperty("error").GetProperty("code").GetString()
                        .ShouldBe(expectedErrorCode);
                    HeadDiagnostics.AssertMetadataOnly(head, gateway.Url, 200, catalogWarnings: 7);
                    head.AllChannels.ShouldNotContain(token);
                }

                gateway.PostRequests.ShouldBeEmpty();
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>clr-short-name-v1 owner commands (parties.deactivate-party) match in both connected discovery and connected execution across CLI and MCP.</summary>
    [Fact]
    public async Task PartiesShortNameCommandMatchesConnectedDiscoveryAndExecutionAcrossCliAndMcpAsync()
    {
        string directory = NewDirectory();
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] globals = [.. ConnectGlobals(gateway.Url, SecretToken), "--tenant", "tenant-a"];

            HeadResult opsCli = await BothHeads.InvokeCliAsync(store, PartiesManifest, new Dictionary<string, string?>(),
                ["operations", "parties", .. globals]);
            opsCli.Exit.ShouldBe(0, opsCli.AllChannels);
            JsonDocument.Parse(opsCli.Document).RootElement.GetProperty("operations").EnumerateArray()
                .ShouldContain(op => op.GetProperty("name").GetString() == "parties.deactivate-party"
                    && op.GetProperty("executable").GetBoolean());

            (HeadResult cli, HeadResult mcp) = await InvokeBothAsync(
                store, PartiesManifest, new Dictionary<string, string?>(), globals, command: true,
                operation: "parties.deactivate-party", payload: """{"PartyId":"party-short-name"}""",
                correlationId: CorrelationId);

            string expected = $$"""{"operation":"parties.deactivate-party","messageId":"<generated>","correlationId":"{{CorrelationId}}","tenant":"tenant-a","aggregateId":"party-short-name","status":"accepted"}""";
            BothHeads.AssertDocument(cli, expected, isError: false, ["messageId"]);
            BothHeads.AssertDocument(mcp, expected, isError: false, ["messageId"]);
            gateway.PostRequests.Count.ShouldBe(2);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>All six profile-management CLI verbs refuse actor and surface overrides without mutating profiles and read each env var at most once.</summary>
    [Theory]
    [InlineData("flag-actor")]
    [InlineData("flag-surface")]
    [InlineData("env-actor")]
    [InlineData("env-surface")]
    public async Task AllSixManagementVerbsRefuseActorAndSurfaceOverridesWithSingleEnvironmentReadAsync(string vector)
    {
        string directory = NewDirectory();
        try
        {
            string profilePath = Path.Combine(directory, "mcpcli.json");
            var store = new ProfileStore(profilePath);
            store.Add("dev", new ConnectionProfile("http://127.0.0.1:18170/", LocalIssuer, Audience, TokenSourceKinds.LoopbackToken, SecretToken));
            store.Use("dev");
            byte[] originalBytes = File.ReadAllBytes(profilePath);

            string[] extraFlags = vector switch
            {
                "flag-actor" => ["--actor", "spoofed-actor"],
                "flag-surface" => ["--surface", "ui"],
                _ => [],
            };
            var env = new Dictionary<string, string?>();
            if (vector == "env-actor") env["EVENTSTORE_ACTOR"] = "spoofed-actor";
            if (vector == "env-surface") env["EVENTSTORE_SURFACE"] = "ui";

            string[][] verbs =
            [
                ["config", "profile", "list", .. extraFlags],
                ["config", "profile", "add", "added", "--gateway", "http://127.0.0.1:18170/",
                    "--issuer", LocalIssuer, "--audience", Audience, "--token-source", TokenSourceKinds.BearerEnv, .. extraFlags],
                ["config", "profile", "rotate-token", "dev", "--token-input", "stdin", .. extraFlags],
                ["config", "profile", "remove", "dev", .. extraFlags],
                ["config", "use", "--clear", .. extraFlags],
                ["config", "set", "dev", "tenant", "acme", .. extraFlags],
            ];

            foreach (string[] args in verbs)
            {
                var reads = new Dictionary<string, int>(StringComparer.Ordinal);
                TextWriter originalOut = Console.Out;
                TextWriter originalErr = Console.Error;
                using var stdout = new StringWriter();
                using var stderr = new StringWriter();
                try
                {
                    Console.SetOut(stdout);
                    Console.SetError(stderr);
                    int exit = await new CliRunner(store, SampleManifest, name =>
                    {
                        reads[name] = reads.GetValueOrDefault(name) + 1;
                        return env.TryGetValue(name, out string? value) ? value : null;
                    }).InvokeAsync(args, TestContext.Current.CancellationToken);

                    exit.ShouldBe(2, string.Join(' ', args) + stdout + stderr);
                    stderr.ToString().ShouldBeEmpty();
                    JsonDocument.Parse(stdout.ToString()).RootElement.GetProperty("error").GetProperty("code").GetString()
                        .ShouldBe("configuration_invalid");
                    reads.Values.ShouldAllBe(count => count == 1);
                }
                finally
                {
                    Console.SetOut(originalOut);
                    Console.SetError(originalErr);
                }
            }

            // Also verify a succeeding management verb reads each EVENTSTORE_* variable at most once.
            var okReads = new Dictionary<string, int>(StringComparer.Ordinal);
            TextWriter origOut = Console.Out;
            TextWriter origErr = Console.Error;
            using (var stdout = new StringWriter())
            using (var stderr = new StringWriter())
            {
                try
                {
                    Console.SetOut(stdout);
                    Console.SetError(stderr);
                    int okExit = await new CliRunner(store, SampleManifest, name =>
                    {
                        okReads[name] = okReads.GetValueOrDefault(name) + 1;
                        return null;
                    }).InvokeAsync(["config", "profile", "list"], TestContext.Current.CancellationToken);
                    okExit.ShouldBe(0, stdout.ToString() + stderr.ToString());
                }
                finally
                {
                    Console.SetOut(origOut);
                    Console.SetError(origErr);
                }
            }

            okReads.Values.ShouldAllBe(count => count == 1);
            File.ReadAllBytes(profilePath).ShouldBe(originalBytes);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>bearer-env and bearer-stdin derive JWT sub for actor-bearing commands (reading stdin only once across metadata GET and POST).</summary>
    [Theory]
    [InlineData(TokenSourceKinds.BearerEnv)]
    [InlineData(TokenSourceKinds.BearerStdin)]
    public async Task BearerEnvAndBearerStdinDeriveJwtSubActorAndReadStdinOnceAsync(string tokenSourceKind)
    {
        string directory = NewDirectory();
        try
        {
            const string subject = "stream-jwt-subject";
            string jwt = ScriptedGateway.CreateTestJwt(subject);
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string payload = $$"""{"ItemId":"{{ItemId}}"}""";
            string[] args =
            [
                "send", "routing-fixture.envelope-item", "--payload", payload,
                "--correlation-id", CorrelationId, "--idempotency-key", IdempotencyKey,
                "--tenant", "session-tenant", "--gateway", gateway.Url,
                "--issuer", LocalIssuer, "--audience", Audience, "--token-source", tokenSourceKind,
            ];

            if (tokenSourceKind == TokenSourceKinds.BearerEnv)
            {
                var env = new Dictionary<string, string?> { ["EVENTSTORE_TOKEN"] = jwt };
                HeadResult cli = await BothHeads.InvokeCliAsync(store, RoutingManifest, env, args);
                cli.Exit.ShouldBe(0, cli.AllChannels);
                cli.AllChannels.ShouldNotContain(jwt);
            }
            else
            {
                int delegateReads = 0;
                var stdinSource = new BearerStdinTokenSource(_ =>
                {
                    delegateReads++;
                    return Task.FromResult(jwt);
                });
                (await stdinSource.AcquireTokenAsync(TestContext.Current.CancellationToken)).AccessToken.ShouldBe(jwt);
                (await stdinSource.AcquireTokenAsync(TestContext.Current.CancellationToken)).AccessToken.ShouldBe(jwt);
                delegateReads.ShouldBe(1);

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
                start.Environment["MCPCLI_STDIO_CATALOG"] = "routing";
                start.ArgumentList.Add(fixture);
                foreach (string arg in args)
                {
                    start.ArgumentList.Add(arg);
                }

                using System.Diagnostics.Process process = System.Diagnostics.Process.Start(start).ShouldNotBeNull();
                await process.StandardInput.WriteAsync(jwt + "\n");
                process.StandardInput.Close();
                string stdout = await process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
                string stderr = await process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
                await process.WaitForExitAsync(TestContext.Current.CancellationToken);

                process.ExitCode.ShouldBe(0, stdout + stderr);
                stdout.ShouldNotContain(jwt);
                stderr.ShouldNotContain(jwt);
            }

            gateway.MetadataRequests.ShouldHaveSingleItem().Headers["Authorization"].ShouldBe("Bearer " + jwt);
            GatewayRequest post = gateway.PostRequests.ShouldHaveSingleItem();
            post.Headers["Authorization"].ShouldBe("Bearer " + jwt);
            using JsonDocument sent = JsonDocument.Parse(post.Body);
            sent.RootElement.GetProperty("payload").GetProperty("Actor").GetString().ShouldBe(subject);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A rotating ITokenSource sends the exact JWT whose sub filled PropertyRole.Actor on the command POST.</summary>
    [Fact]
    public async Task RotatingTokenSourcePinsAcquiredTokenMatchingActorSubjectOnSubmissionAsync()
    {
        string jwtFirst = ScriptedGateway.CreateTestJwt("alice-rotated");
        string jwtSecond = ScriptedGateway.CreateTestJwt("bob-rotated");
        var rotating = new RotatingTokenSource(jwtFirst, jwtSecond);

        await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand));
        using var handler = new Hexalith.McpCli.Hosting.StaticBearerTokenHandler(rotating)
        {
            InnerHandler = new HttpClientHandler(),
        };
        using var http = new HttpClient(handler) { BaseAddress = new Uri(gateway.Url) };
        var gatewayClient = new Hexalith.EventStore.Client.Gateway.EventStoreGatewayClient(
            http, Microsoft.Extensions.Options.Options.Create(new Hexalith.EventStore.Client.Gateway.EventStoreGatewayClientOptions()));

        var provider = new CatalogProvider(RoutingManifest, Microsoft.Extensions.Logging.Abstractions.NullLogger<CatalogProvider>.Instance);
        GatewayCatalogMetadataResult parsedMetadata = GatewayCatalogMetadataClient.ParseAndValidate(
            System.Text.Encoding.UTF8.GetBytes(ScriptedGateway.DefaultCatalogJson));
        IGatewayCatalogMetadataClient metadata = new StaticMetadataClient(parsedMetadata);

        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gatewayClient, strict: false, metadata, rotating);
        OperationOutcome outcome = await executor.ExecuteAsync(
            new SendCommandArguments("routing-fixture.envelope-item", $$"""{"ItemId":"{{ItemId}}"}""",
                CorrelationId: CorrelationId, IdempotencyKey: IdempotencyKey),
            new EnvelopeContext("session-tenant", false, new HashSet<string>()),
            TestContext.Current.CancellationToken);

        outcome.Error.ShouldBeNull();
        GatewayRequest post = gateway.PostRequests.ShouldHaveSingleItem();
        post.Headers["Authorization"].ShouldBe("Bearer " + jwtFirst);
        using JsonDocument sent = JsonDocument.Parse(post.Body);
        sent.RootElement.GetProperty("payload").GetProperty("Actor").GetString().ShouldBe("alice-rotated");
        rotating.Acquisitions.ShouldBe(1);
    }

    private sealed class RotatingTokenSource(params string[] tokens) : ITokenSource
    {
        private int _index;

        public string Kind => TokenSourceKinds.BearerEnv;

        internal int Acquisitions => _index;

        public ValueTask<TokenAcquisitionResult> AcquireTokenAsync(CancellationToken cancellationToken)
        {
            int current = Interlocked.Increment(ref _index) - 1;
            string token = tokens[Math.Min(current, tokens.Length - 1)];
            return ValueTask.FromResult(new TokenAcquisitionResult(token, null));
        }
    }

    private sealed class StaticMetadataClient(GatewayCatalogMetadataResult result) : IGatewayCatalogMetadataClient
    {
        public Task<GatewayCatalogMetadataResult> FetchAsync(CancellationToken cancellationToken = default)
            => Task.FromResult(result);
    }

    private static string[] ConnectGlobals(string gatewayUrl, string token) =>
    [
        "--gateway", gatewayUrl,
        "--issuer", LocalIssuer,
        "--audience", Audience,
        "--token-source", TokenSourceKinds.LoopbackToken,
        "--token", token,
    ];

    private static async Task<(HeadResult Cli, HeadResult Mcp)> InvokeBothAsync(
        ProfileStore store,
        Func<IReadOnlyList<Assembly>> manifest,
        IReadOnlyDictionary<string, string?> environment,
        string[] globals,
        bool command,
        string operation,
        string payload,
        string? correlationId = null,
        string? idempotencyKey = null)
    {
        List<string> cliArgs = [command ? "send" : "query", operation, "--payload", payload];
        var mcpArgs = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = payload };
        if (correlationId is not null)
        {
            cliArgs.AddRange(["--correlation-id", correlationId]);
            mcpArgs["correlationId"] = correlationId;
        }

        if (idempotencyKey is not null)
        {
            cliArgs.AddRange(["--idempotency-key", idempotencyKey]);
            mcpArgs["idempotencyKey"] = idempotencyKey;
        }

        cliArgs.AddRange(globals);
        HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment, [.. cliArgs]);
        HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals,
            command ? "send_command" : "run_query", mcpArgs, captureOutputSchema: true);
        return (cli, mcp);
    }

    private static void AssertMatchingErrorHeads(
        HeadResult cli,
        HeadResult mcp,
        string expectedCode,
        Type resultType,
        ScriptedGateway gateway,
        string secret,
        int metadataStatus = 200)
    {
        cli.Exit.ShouldBe(2, cli.AllChannels);
        mcp.Tool.ShouldNotBeNull().IsError.ShouldBe(true);
        BothHeads.AssertJson(cli.Document, mcp.Document);
        foreach (HeadResult head in new[] { cli, mcp })
        {
            AssertMatchesResultSchema(head, resultType, mcp.OutputSchema);
            JsonElement error = JsonDocument.Parse(head.Document).RootElement.GetProperty("error");
            error.GetProperty("code").GetString().ShouldBe(expectedCode);
            error.GetProperty("message").GetString().ShouldNotBeNullOrWhiteSpace();
            HeadDiagnostics.AssertMetadataOnly(head, gateway.Url, metadataStatus);
            head.AllChannels.ShouldNotContain(secret);
        }
    }

    private static void AssertMatchesResultSchema(HeadResult head, Type resultType, JsonElement? mcpSchema)
    {
        using JsonDocument document = JsonDocument.Parse(head.Document);
        JsonSchema coreSchema = JsonSchema.FromText(ResultDocumentSchema.Create(resultType).GetRawText());
        coreSchema.Evaluate(document.RootElement).IsValid.ShouldBeTrue(head.Document);
        if (mcpSchema is not null)
        {
            JsonSchema.FromText(mcpSchema.Value.GetRawText()).Evaluate(document.RootElement).IsValid.ShouldBeTrue(head.Document);
        }
    }

    private static string CreateJwtWithoutSub()
    {
        string header = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { alg = "RS256", typ = "JWT" }));
        string payload = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { iss = LocalIssuer }));
        return $"{header}.{payload}.cli-test-sig";
    }

    private static string NewDirectory() => Directory.CreateTempSubdirectory("mcpcli-gating-parity-").FullName;
}
