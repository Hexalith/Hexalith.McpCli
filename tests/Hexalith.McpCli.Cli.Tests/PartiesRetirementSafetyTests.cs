using System.Reflection;
using System.Text.Json;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Hosting;
using Microsoft.Extensions.Logging.Abstractions;
using Shouldly;
using StringContracts = global::Catalog.String.Contracts;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Pins the public retirement safety boundary over the shipped Contracts manifest through both heads.</summary>
public sealed class PartiesRetirementSafetyTests
{
    private const string Correlation = "01J9MZHXT3RKM0VWXRXGSJDATK";
    private static readonly IReadOnlyDictionary<string, string?> EmptyEnvironment = new Dictionary<string, string?>();
    private static readonly Func<IReadOnlyList<Assembly>> Manifest = ManifestLoader.Load;

    /// <summary>Both call kinds preserve authentication and authorization failures without leaking the credential.</summary>
    /// <param name="command">Whether to submit a Command.</param>
    /// <param name="status">The refused Gateway status.</param>
    /// <param name="credential">The private credential, or null for a missing token.</param>
    [Theory]
    [InlineData(false, 401, null)]
    [InlineData(true, 401, null)]
    [InlineData(false, 401, "forged-secret-token")]
    [InlineData(true, 401, "forged-secret-token")]
    [InlineData(false, 403, "tenant-a-private-token")]
    [InlineData(true, 403, "tenant-a-private-token")]
    public async Task CredentialRefusalsPreserveTheCompleteGatewayErrorAsync(bool command, int status, string? credential)
    {
        string directory = TemporaryDirectory();
        try
        {
            string detail = status == 401 ? "Authentication is required." : "The principal cannot access this tenant.";
            string body = JsonSerializer.Serialize(new { status, detail, reasonCode = "access-denied", correlationId = Correlation });
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(_ => ScriptedGateway.Response(status,
                status == 401 ? "Unauthorized" : "Forbidden", "application/problem+json", body)));
            string expected = JsonSerializer.Serialize(new { error = new { code = "gateway_error", status, detail,
                reason = "access-denied", correlationId = Correlation } });
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_GATEWAY"] = gateway.Url,
                ["EVENTSTORE_ISSUER"] = "http://127.0.0.1:18080/realms/hexalith",
                ["EVENTSTORE_AUDIENCE"] = "hexalith-eventstore",
                ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv,
                ["EVENTSTORE_TOKEN"] = credential,
            };
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string operation = Operation(command);
            HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, environment,
                [command ? "send" : "query", operation, "--payload", Payload, "--tenant", "tenant-b"]);
            HeadResult mcp = await BothHeads.InvokeMcpAsync(store, Manifest, environment, ["--tenant", "tenant-b"],
                command ? "send_command" : "run_query", new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = Payload });
            if (credential is null)
            {
                foreach (HeadResult result in new[] { cli, mcp })
                {
                    BothHeads.AssertDocument(result,
                        """{"error":{"code":"unauthorized","message":"Token source bearer-env requires a non-empty EVENTSTORE_TOKEN environment variable."}}""",
                        isError: true);
                    HeadDiagnostics.AssertNoGateway(result);
                }

                gateway.Requests.ShouldBeEmpty();
                return;
            }

            foreach (HeadResult result in new[] { cli, mcp })
            {
                BothHeads.AssertDocument(result, expected, isError: true);
                HeadDiagnostics.AssertGatewayOnly(result, gateway.Url, command ? "/api/v1/commands" : "/api/v1/queries", status);
                (result.Output + result.Error + result.Tool?.StructuredContent + JsonSerializer.Serialize(result.Tool?.Content)).ShouldNotContain(credential);
            }
            gateway.PostRequests.Count.ShouldBe(2);
            foreach (GatewayRequest request in gateway.PostRequests)
            {
                request.Headers.TryGetValue("Authorization", out string? authorization).ShouldBeTrue();
                authorization.ShouldBe("Bearer " + credential);
                JsonDocument.Parse(request.Body).RootElement.GetProperty("tenant").GetString().ShouldBe("tenant-b");
            }
        }
        finally { Directory.Delete(directory, recursive: true); }
    }

    /// <summary>Invalid public tenant inputs fail before either call kind reaches the Gateway.</summary>
    /// <param name="tenant">The invalid tenant spelling.</param>
    /// <param name="command">Whether to submit a Command.</param>
    [Theory]
    [InlineData("platform:tenants", false)]
    [InlineData("platform:tenants", true)]
    [InlineData("system", false)]
    [InlineData("system", true)]
    [InlineData("SYSTEM", false)]
    [InlineData("SYSTEM", true)]
    [InlineData("tenant-\u0430", false)]
    [InlineData("tenant-\u0430", true)]
    [InlineData("\u0130", false)]
    [InlineData("\u0130", true)]
    [InlineData("\u00A0", false)]
    [InlineData("\u00A0", true)]
    [InlineData("\uff54\uff45\uff4e\uff41\uff4e\uff54", false)]
    [InlineData("\uff54\uff45\uff4e\uff41\uff4e\uff54", true)]
    public async Task PublicTenantNegativesHaveNoGatewayCallsAsync(string tenant, bool command)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            string operation = Operation(command);
            string message = tenant.Equals("system", StringComparison.OrdinalIgnoreCase)
                ? "The public tenant 'system' is reserved." : "The tenant does not match the Gateway tenant pattern.";
            string expected = TenantError(operation, message);
            HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment,
                [command ? "send" : "query", operation, "--payload", Payload, .. Connect(gateway.Url), "--tenant", tenant]);
            AssertRefused(cli, expected);
            foreach (bool perCall in new[] { false, true })
            {
                var arguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = Payload };
                if (perCall) arguments["tenant"] = tenant;
                HeadResult mcp = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment,
                    perCall ? [.. Connect(gateway.Url)] : [.. Connect(gateway.Url), "--tenant", tenant],
                    command ? "send_command" : "run_query", arguments);
                AssertRefused(mcp, expected);
            }
            gateway.Requests.ShouldBeEmpty();
        });
    }

    /// <summary>Local override permission never follows from an MCP per-call tenant argument.</summary>
    /// <param name="command">Whether to submit a Command.</param>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task DisabledMcpOverrideMakesNoGatewayCallsAsync(bool command)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            string operation = Operation(command);
            HeadResult result = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment,
                [.. Connect(gateway.Url), "--tenant", "tenant-a"], command ? "send_command" : "run_query",
                new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = Payload, ["tenant"] = "tenant-b" });
            AssertRefused(result, TenantError(operation, "Per-call tenant override is disabled."));
            gateway.Requests.ShouldBeEmpty();
        });
    }

    /// <summary>F7 item 9 rejects the Kelvin alias before normalization, matching Hexalith.EventStore main at cf79e5cc2bb695649fbd96f0bfc7bf0ff7ea801e.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task F7Item9KelvinAliasIsRefusedBeforeTheGatewayAsync(bool command)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            const string alias = "\u212Aelvin";
            string operation = Operation(command);
            string expected = TenantError(operation, "The tenant does not match the Gateway tenant pattern.");
            HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment,
                [command ? "send" : "query", operation, "--payload", Payload, .. Connect(gateway.Url), "--tenant", alias]);
            AssertRefused(cli, expected);

            (string? Session, string? PerCall, bool AllowOverride)[] cases =
            [
                (alias, null, false),
                (null, alias, false),
                ("kelvin", alias, false),
                ("acme", alias, false),
                ("acme", alias, true),
                (alias, "kelvin", false),
                (alias, "acme", false),
                (alias, "kelvin", true),
                (alias, "acme", true),
            ];
            foreach ((string? session, string? perCall, bool allowOverride) in cases)
            {
                string[] globals = session is null ? [.. Connect(gateway.Url)] : [.. Connect(gateway.Url), "--tenant", session];
                if (allowOverride)
                {
                    globals = [.. globals, "--allow-tenant-override"];
                }

                var arguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = Payload };
                if (perCall is not null)
                {
                    arguments["tenant"] = perCall;
                }

                HeadResult mcp = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment, globals,
                    command ? "send_command" : "run_query", arguments);
                AssertRefused(mcp, expected);
            }

            gateway.Requests.ShouldBeEmpty();
        });
    }

    /// <summary>Both heads reject non-ASCII whitespace selected from the environment, even with a valid MCP override.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task UnicodeWhitespaceEnvironmentTenantIsRefusedAsync(bool command)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            string operation = Operation(command);
            string expected = TenantError(operation, "The tenant does not match the Gateway tenant pattern.");
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_TENANT"] = "\u00A0" };
            HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, environment,
                [command ? "send" : "query", operation, "--payload", Payload, .. Connect(gateway.Url)]);
            AssertRefused(cli, expected);

            string tool = command ? "send_command" : "run_query";
            var arguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = Payload };
            HeadResult session = await BothHeads.InvokeMcpAsync(store, Manifest, environment, [.. Connect(gateway.Url)], tool, arguments);
            AssertRefused(session, expected);

            arguments["tenant"] = "acme";
            HeadResult overridden = await BothHeads.InvokeMcpAsync(store, Manifest, environment,
                [.. Connect(gateway.Url), "--allow-tenant-override"], tool, arguments);
            AssertRefused(overridden, expected);
            gateway.Requests.ShouldBeEmpty();
        });
    }

    /// <summary>Malformed payloads win over a non-ASCII tenant refusal on both heads, and CLI read-only mode refuses commands first.</summary>
    /// <param name="tenant">The non-ASCII tenant supplied as the session or MCP per-call value.</param>
    /// <param name="command">Whether to exercise a command instead of a query.</param>
    [Theory]
    [InlineData("\u212Aelvin", false)]
    [InlineData("\u212Aelvin", true)]
    [InlineData("\u00A0", false)]
    [InlineData("\u00A0", true)]
    public async Task EarlierFailuresPrecedeNonAsciiTenantRefusalAsync(string tenant, bool command)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            const string readOnly = """{"error":{"code":"read_only","message":"Command submission is disabled in read-only mode."}}""";
            string operation = Operation(command);
            string verb = command ? "send" : "query";
            string tool = command ? "send_command" : "run_query";
            string payloadError = JsonSerializer.Serialize(new
            {
                error = new
                {
                    code = "validation_failed",
                    operation,
                    violations = new[] { new { path = "/", message = "The payload must be valid JSON without duplicate properties." } },
                },
            });
            AssertRefused(await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment,
                [verb, operation, "--payload", "{", .. Connect(gateway.Url), "--tenant", tenant]), payloadError);
            if (command)
            {
                AssertRefused(await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment,
                    ["--read-only", verb, operation, "--payload", Payload, .. Connect(gateway.Url), "--tenant", tenant]), readOnly);
            }

            foreach ((string? session, string? perCall) in new (string?, string?)[] { (tenant, null), (null, tenant) })
            {
                string[] globals = session is null ? [.. Connect(gateway.Url)] : [.. Connect(gateway.Url), "--tenant", session];
                var arguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = "{" };
                if (perCall is not null)
                {
                    arguments["tenant"] = perCall;
                }

                AssertRefused(await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment, globals, tool, arguments), payloadError);
            }

            gateway.Requests.ShouldBeEmpty();
        });
    }

    /// <summary>CLI execution and MCP startup reject blank ASCII session tenants during settings resolution.</summary>
    /// <param name="tenant">The blank tenant text.</param>
    /// <param name="fromEnvironment">Whether to supply the tenant through the environment.</param>
    [Theory]
    [InlineData("", false)]
    [InlineData(" ", false)]
    [InlineData("", true)]
    [InlineData(" ", true)]
    public async Task AsciiBlankSessionTenantFailsSettingsResolutionAsync(string tenant, bool fromEnvironment)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            const string environmentVariable = "EVENTSTORE_TENANT";
            IReadOnlyDictionary<string, string?> environment = fromEnvironment
                ? new Dictionary<string, string?> { [environmentVariable] = tenant }
                : EmptyEnvironment;
            string[] globals = fromEnvironment ? [.. Connect(gateway.Url)] : [.. Connect(gateway.Url), "--tenant", tenant];
            string source = fromEnvironment ? environmentVariable : "flag";
            string expected = McpCliJson.SerializeText(new
            {
                error = new OperationError("configuration_invalid", Message: $"Invalid tenant from {source}; the value cannot be blank."),
            }) + "\n";

            foreach (bool command in new[] { false, true })
            {
                HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, environment,
                    [command ? "send" : "query", Operation(command), "--payload", Payload, .. globals]);
                (cli.Exit, cli.Output, cli.Error).ShouldBe((2, expected, string.Empty));
            }

            bool served = false;
            HeadResult mcp = await BothHeads.InvokeMcpAsync(store, Manifest, environment, globals,
                tool: null, inspect: _ => served = true);
            (mcp.Exit, mcp.Output, mcp.Error).ShouldBe((2, string.Empty, expected));
            served.ShouldBeFalse();
            gateway.Requests.ShouldBeEmpty();
        });
    }

    /// <summary>A selected legacy profile cannot route its Kelvin alias and works after an ASCII tenant repair.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task LegacyProfileTenantIsRefusedUntilRepairedAsync(bool command)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            const string alias = "\u212Aelvin";
            store.Add("legacy", new ConnectionProfile(gateway.Url, "http://127.0.0.1:18080/realms/hexalith",
                "hexalith-eventstore", TokenSourceKinds.LoopbackToken, Token: "safety-token", Tenant: "kelvin"));
            string legacy = File.ReadAllText(store.ProfilePath).Replace("kelvin", alias, StringComparison.Ordinal);
            File.WriteAllText(store.ProfilePath, legacy);
            store.Read().Profiles["legacy"].Tenant.ShouldBe(alias);
            byte[] before = File.ReadAllBytes(store.ProfilePath);

            string operation = Operation(command);
            string expected = TenantError(operation, "The tenant does not match the Gateway tenant pattern.");
            string[] cliArguments = [command ? "send" : "query", operation, "--payload", Payload, "--profile", "legacy"];
            string tool = command ? "send_command" : "run_query";
            var mcpArguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = Payload };
            if (command)
            {
                cliArguments = [.. cliArguments, "--correlation-id", Correlation];
                mcpArguments["correlationId"] = Correlation;
            }

            HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment, cliArguments);
            AssertRefused(cli, expected);
            HeadResult mcp = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment,
                ["--profile", "legacy"], tool, mcpArguments);
            AssertRefused(mcp, expected);
            gateway.Requests.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);

            HeadResult repair = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment,
                ["config", "set", "legacy", "tenant", "KeLvIn"]);
            BothHeads.AssertDocument(repair, """{"profile":"legacy","field":"tenant"}""", isError: false);
            HeadDiagnostics.AssertNoGateway(repair);
            store.Read().Profiles["legacy"].Tenant.ShouldBe("KeLvIn");
            gateway.Requests.ShouldBeEmpty();

            HeadResult repairedCli = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment, cliArguments);
            AssertSubmitted(repairedCli, gateway, command, operation, "kelvin", "safety-party");
            HeadResult repairedMcp = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment,
                ["--profile", "legacy"], tool, mcpArguments);
            AssertSubmitted(repairedMcp, gateway, command, operation, "kelvin", "safety-party");
            AssertRequestTenants(gateway, "kelvin", "kelvin");
        });
    }

    /// <summary>Both heads route ASCII case variants, and an enabled override selects the canonical per-call tenant.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task UppercaseAsciiPublicTenantKeepsSelectionRulesAsync(bool command)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            string operation = Operation(command);
            string[] cliArguments = [command ? "send" : "query", operation, "--payload", Payload, .. Connect(gateway.Url), "--tenant", "AcMe"];
            if (command)
            {
                cliArguments = [.. cliArguments, "--correlation-id", Correlation];
            }

            HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment, cliArguments);
            AssertSubmitted(cli, gateway, command, operation, "acme", "safety-party");

            var mcpArguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = Payload, ["tenant"] = "ACME" };
            if (command)
            {
                mcpArguments["correlationId"] = Correlation;
            }

            string tool = command ? "send_command" : "run_query";
            HeadResult matching = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment,
                [.. Connect(gateway.Url), "--tenant", "AcMe"], tool, mcpArguments);
            AssertSubmitted(matching, gateway, command, operation, "acme", "safety-party");

            mcpArguments["tenant"] = "OtHeR";
            HeadResult overridden = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment,
                [.. Connect(gateway.Url), "--tenant", "AcMe", "--allow-tenant-override"], tool, mcpArguments);
            AssertSubmitted(overridden, gateway, command, operation, "other", "safety-party");
            AssertRequestTenants(gateway, "acme", "acme", "other");
        });
    }

    /// <summary>Declared scopes ignore the session tenant and continue to compare per-call tenant input exactly.</summary>
    [Theory]
    [InlineData("tenants.create-tenant", true, "platform:tenants", "Platform:tenants", "\u212Aelvin")]
    [InlineData("tenants.list-tenants", false, "platform:tenants", "Platform:tenants", "\u212Aelvin")]
    [InlineData("tenants.list-tenants", false, "platform:tenants", "Platform:tenants", "\u00A0")]
    [InlineData("string-fixture.list-items", false, "fixed-tenant", "Fixed-tenant", "\u212Aelvin")]
    [InlineData("string-fixture.list-items", false, "fixed-tenant", "Fixed-tenant", "\u00A0")]
    public async Task DeclaredScopeIgnoresNonAsciiSessionAsync(string operation, bool command, string scope, string caseVariant,
        string sessionTenant)
    {
        await WithStoreAsync(async (store, gateway) =>
        {
            const string tenantId = "safety-tenant";
            string payload = command ? $$"""{"TenantId":"{{tenantId}}","Name":"Safety test tenant","Description":null}""" : "{}";
            bool platform = scope.StartsWith("platform:", StringComparison.Ordinal);
            Func<IReadOnlyList<Assembly>> manifest = platform ? Manifest : () => [typeof(StringContracts.Module).Assembly];
            string[] cliArguments = [command ? "send" : "query", operation, "--payload", payload, .. Connect(gateway.Url), "--tenant", sessionTenant];
            if (command)
            {
                cliArguments = [.. cliArguments, "--correlation-id", Correlation];
            }

            HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, EmptyEnvironment, cliArguments);
            AssertSubmitted(cli, gateway, command, operation, scope, tenantId);

            var mcpArguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = payload, ["tenant"] = scope };
            if (command)
            {
                mcpArguments["correlationId"] = Correlation;
            }

            string tool = command ? "send_command" : "run_query";
            string[] globals = [.. Connect(gateway.Url), "--allow-tenant-override"];
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_TENANT"] = sessionTenant };
            HeadResult matching = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, tool, mcpArguments);
            AssertSubmitted(matching, gateway, command, operation, scope, tenantId);

            string message = platform
                ? "The per-call tenant disagrees with the operation's platform scope."
                : "The per-call tenant disagrees with the module's fixed tenant.";
            foreach (string disagreement in new[] { caseVariant, sessionTenant })
            {
                mcpArguments["tenant"] = disagreement;
                HeadResult conflict = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, tool, mcpArguments);
                AssertRefused(conflict, TenantError(operation, message));
            }

            AssertRequestTenants(gateway, scope, scope);
        });
    }

    /// <summary>All inventoried Admin names and excluded Tenants names remain absent and uncallable even with confirmation.</summary>
    [Fact]
    public async Task RestrictedNamesCannotBeDiscoveredOrAuthorizedByConfirmAsync()
    {
        string root = FindRoot();
        string[] admin = File.ReadLines(Path.Combine(root, "_bmad-output/implementation-artifacts/eventstore-admin-migration-inventory-v1.md"))
            .Where(line => (line.StartsWith("| AC", StringComparison.Ordinal) || line.StartsWith("| AM", StringComparison.Ordinal))
                && line.Split('|')[2].Trim().StartsWith('`'))
            .Select(line => line.Split('|')[2].Trim().Trim('`')).Distinct(StringComparer.Ordinal).ToArray();
        using JsonDocument inventory = JsonDocument.Parse(File.ReadAllText(Path.Combine(root, "tools/inventory-coverage/v1/tenants-approved.json")));
        string[] excluded = inventory.RootElement.GetProperty("legacyRows").EnumerateArray()
            .Where(row => row.GetProperty("coverage").GetString() == "exclude")
            .SelectMany(row => row.GetProperty("targetIds").EnumerateArray().Select(id => id.GetString()))
            .Select(id => inventory.RootElement.GetProperty("targets").EnumerateArray().Single(target => target.GetProperty("id").GetString() == id)
                .GetProperty("name").GetString()!).ToArray();
        admin.ShouldNotBeEmpty();
        excluded.Length.ShouldBe(6);
        string[] restricted = [.. admin, .. excluded];
        var provider = new CatalogProvider(Manifest, NullLogger<CatalogProvider>.Instance);
        var catalog = new CatalogService(provider, new ExecutionAvailability(false, false), strict: true);
        string[] modules = (await catalog.ListModulesAsync(TestContext.Current.CancellationToken)).Document!.Modules.Select(module => module.Name).ToArray();
        await WithStoreAsync(async (store, gateway) =>
        {
            foreach (string module in modules)
            {
                HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment, ["operations", module]);
                HeadResult mcp = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment, [], "list_operations",
                    new Dictionary<string, object?> { ["module"] = module, ["confirm"] = true });
                string expected = McpCliJson.SerializeText((await catalog.ListOperationsAsync(module, cancellationToken: TestContext.Current.CancellationToken)).Document);
                BothHeads.AssertDocument(cli, expected, isError: false);
                BothHeads.AssertDocument(mcp, expected, isError: false);
                HeadDiagnostics.AssertNoGateway(cli);
                HeadDiagnostics.AssertNoGateway(mcp);
                foreach (string name in restricted)
                    JsonDocument.Parse(cli.Output).RootElement.GetProperty("operations").EnumerateArray()
                        .Select(operation => operation.GetProperty("name").GetString()).ShouldNotContain(name);
            }
            foreach (string name in restricted)
            {
                // Suggestions belong to discovery; the exact whole lookup error must be preserved by execution.
                OperationError lookup = (await catalog.DescribeAsync(name, TestContext.Current.CancellationToken)).Error.ShouldNotBeNull();
                lookup.Code.ShouldBe("unknown_operation");
                string expected = McpCliJson.SerializeText(new { error = lookup });
                foreach (bool confirm in new[] { false, true })
                {
                    string payload = confirm ? """{"confirm":true}""" : "{}";
                    foreach (bool command in new[] { false, true })
                    {
                        HeadResult cli = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment,
                            [command ? "send" : "query", name, "--payload", payload, .. Connect(gateway.Url), "--tenant", "tenant-a"]);
                        AssertRefused(cli, expected);
                        var arguments = new Dictionary<string, object?> { ["operation"] = name, ["payload"] = payload };
                        if (confirm) arguments["confirm"] = true;
                        HeadResult mcp = await BothHeads.InvokeMcpAsync(store, Manifest, EmptyEnvironment,
                            [.. Connect(gateway.Url), "--tenant", "tenant-a"], command ? "send_command" : "run_query", arguments);
                        AssertRefused(mcp, expected);
                    }
                }
            }
            // CLI confirmation is not a supported argument and cannot grant authority.
            HeadResult invalid = await BothHeads.InvokeCliAsync(store, Manifest, EmptyEnvironment,
                ["send", "projection-reset", "--payload", "{}", "--confirm", "true"]);
            AssertRefused(invalid, """{"error":{"code":"invalid_arguments","message":"The command contains an unknown or malformed option. Run with --help for usage.","argument":"arguments"}}""");
            gateway.Requests.ShouldBeEmpty();
        });
    }

    private static string[] Connect(string gatewayUrl) =>
        ["--gateway", gatewayUrl, "--issuer", "http://127.0.0.1:18080/realms/hexalith",
            "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken, "--token", "safety-token"];

    private const string Payload = """{"PartyId":"safety-party"}""";
    private static string Operation(bool command) => command ? "parties.deactivate-party" : "parties.get-party";
    private static string TenantError(string operation, string message) => JsonSerializer.Serialize(new
    { error = new { code = "validation_failed", operation, violations = new[] { new { path = "/tenant", message } } } });
    private static void AssertRefused(HeadResult result, string expected)
    {
        BothHeads.AssertDocument(result, expected, isError: true);
        HeadDiagnostics.AssertNoGateway(result);
    }

    private static void AssertSubmitted(HeadResult result, ScriptedGateway gateway, bool command, string operation, string tenant, string aggregateId)
    {
        string expected = command
            ? JsonSerializer.Serialize(new { operation, messageId = "generated", correlationId = Correlation, tenant, aggregateId, status = "accepted" })
            : JsonSerializer.Serialize(new { operation, tenant, document = new { items = Array.Empty<string>() } });
        BothHeads.AssertDocument(result, expected, isError: false, command ? ["messageId"] : []);
        HeadDiagnostics.AssertGatewayOnly(result, gateway.Url, command ? "/api/v1/commands" : "/api/v1/queries", command ? 202 : 200);
    }

    private static void AssertRequestTenants(ScriptedGateway gateway, params string[] expected)
    {
        gateway.PostRequests.Select(request =>
        {
            using JsonDocument body = JsonDocument.Parse(request.Body);
            return body.RootElement.GetProperty("tenant").GetString();
        }).ShouldBe(expected);
    }

    private static async Task WithStoreAsync(Func<ProfileStore, ScriptedGateway, Task> action)
    {
        string directory = TemporaryDirectory();
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(request => request.Path == "/api/v1/commands"
                ? ScriptedGateway.AcceptCommand(request)
                : ScriptedGateway.Response(200, "OK", "application/json",
                    """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{"items":[]},"success":true}""")));
            await action(new ProfileStore(Path.Combine(directory, "mcpcli.json")), gateway);
        }
        finally { Directory.Delete(directory, recursive: true); }
    }
    private static string TemporaryDirectory()
    {
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-retirement-safety-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        return directory;
    }
    private static string FindRoot()
    {
        for (DirectoryInfo? directory = new(AppContext.BaseDirectory); directory is not null; directory = directory.Parent)
            if (File.Exists(Path.Combine(directory.FullName, "Hexalith.McpCli.slnx"))) return directory.FullName;
        throw new InvalidOperationException("Repository root is missing.");
    }
}
