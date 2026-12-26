using System.Reflection;
using System.Text.Json;
using System.Text.Json.Nodes;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Sample.Contracts;
using Json.Schema;
using Shouldly;
using StringContracts = global::Catalog.String.Contracts;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Checks matching query execution through both heads and the HTTP gateway client.</summary>
public sealed class CliMcpQueryParityTests
{
    private const string ItemId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";
    private const string MinLengthFailure = "Value should be at least 1 characters";
    private const string SubjectPatternFailure = "The string value is not a match for the indicated regular expression";

    /// <summary>
    /// A payload tenant that disagrees with the envelope, or a tenant or actor member the query does not declare, fails
    /// with the same complete document through both heads before any Gateway call.
    /// </summary>
    /// <param name="module">The fixture module: the lint fixture declares a tenant member, Parties declares none.</param>
    /// <param name="member">The disagreeing or undeclared payload member.</param>
    [Theory]
    [InlineData("lint", "Tenant")]
    [InlineData("parties", "Tenant")]
    [InlineData("parties", "ActorId")]
    public async Task IdentityMismatchFailsInBothHeadsBeforeTheGatewayAsync(string module, string member)
    {
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-query-identity-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        try
        {
            await using var gateway = new ScriptedGateway(_ => ScriptedGateway.Response(200, "OK", "application/json",
                """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{},"success":true}"""));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            bool lint = module == "lint";
            string operation = lint ? "lint-fixture.inspect-item" : "parties.get-party";
            Func<IReadOnlyList<Assembly>> manifest = lint
                ? () => [typeof(global::Catalog.Lint.Contracts.Module).Assembly]
                : () => [Assembly.Load(new AssemblyName("Hexalith.Parties.Contracts"))];
            JsonObject payload = lint
                ? JsonNode.Parse(QueryCliHarness.InspectPayload)!.AsObject()
                : new JsonObject { ["PartyId"] = "party-identity" };
            payload[member] = "tenant-b";
            object[] violations = lint
                ? [new { path = "/Tenant", message = "The payload tenant disagrees with the resolved tenant." }]
                :
                [
                    new { path = "/", message = $"Some additional properties did not match the required schema: [\"{member}\"]" },
                    new { path = "/" + member, message = "All values fail against the false schema" },
                ];
            string expected = JsonSerializer.Serialize(new { error = new { code = "validation_failed", operation, violations } });
            string[] globals = ["--gateway", gateway.Url, "--issuer", "http://127.0.0.1:18080/realms/hexalith",
                "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken, "--token", "parity-token",
                "--tenant", "session-tenant"];
            IReadOnlyDictionary<string, string?> environment = new Dictionary<string, string?>();

            HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment,
                ["query", operation, "--payload", payload.ToJsonString(), .. globals]);
            HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, "run_query",
                new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = payload.ToJsonString() });

            BothHeads.AssertDocument(cli, expected, isError: true);
            BothHeads.AssertDocument(mcp, expected, isError: true);
            HeadDiagnostics.AssertNoGateway(cli);
            HeadDiagnostics.AssertNoGateway(mcp);
            gateway.Requests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Null, omitted, and blank required query identifiers fail in both heads before contacting the Gateway.</summary>
    [Theory]
    [InlineData("null", "/", "Value is \"null\" but should be \"object\"")]
    [InlineData("{}", "/", """Required properties ["subject"] are not present""")]
    [InlineData("""{"subject":null}""", "/subject", "Value is \"null\" but should be \"string\"")]
    [InlineData("""{"subject":""}""", "/subject", SubjectPatternFailure, true)]
    [InlineData("""{"subject":" \t\r\n"}""", "/subject", SubjectPatternFailure)]
    [InlineData("""{"subject":"\u0085\u00A0\u2028"}""", "/subject", SubjectPatternFailure)]
    public async Task RequiredStringIdentifierRefusalsMatchWithoutGatewayCallsAsync(
        string payload, string path, string message, bool includeMinLength = false)
    {
        const string operation = "string-fixture.required-subject";
        Assembly contracts = typeof(StringContracts.RequiredSubjectQuery).Assembly;
        object[] violations = path == "/"
            ? [new { path, message }]
            : includeMinLength
                ?
                [
                    new { path = "/", message = """Some properties did not match the required schema: ["subject"]""" },
                    new { path, message = MinLengthFailure },
                    new { path, message },
                ]
                :
                [
                    new { path = "/", message = """Some properties did not match the required schema: ["subject"]""" },
                    new { path, message },
                ];
        string expected = JsonSerializer.Serialize(new { error = new { code = "validation_failed", operation, violations } });

        string directory = Directory.CreateTempSubdirectory("mcpcli-query-subject-").FullName;
        try
        {
            await using var gateway = new ScriptedGateway(_ => ScriptedGateway.Response(200, "OK", "application/json",
                """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{},"success":true}"""));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Func<IReadOnlyList<Assembly>> manifest = () => [contracts];
            string[] globals = ["--gateway", gateway.Url, "--issuer", "http://127.0.0.1:18080/realms/hexalith",
                "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken, "--token", "parity-token"];
            IReadOnlyDictionary<string, string?> environment = new Dictionary<string, string?>();

            HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment,
                ["query", operation, "--payload", payload, .. globals]);
            HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, "run_query",
                new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = payload });

            BothHeads.AssertDocument(cli, expected, isError: true);
            BothHeads.AssertDocument(mcp, expected, isError: true);
            HeadDiagnostics.AssertNoGateway(cli);
            HeadDiagnostics.AssertNoGateway(mcp);
            gateway.Requests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An empty optional marked String query identifier fails identically in both heads before contacting the Gateway.</summary>
    [Fact]
    public async Task EmptyOptionalStringIdentifierRefusalsMatchWithoutGatewayCallsAsync()
    {
        const string operation = "string-fixture.required-subject";
        const string payload = """{"subject":"subject-1","OptionalKey":""}""";
        object[] violations =
        [
            new { path = "/", message = """Some properties did not match the required schema: ["OptionalKey"]""" },
            new { path = "/OptionalKey", message = MinLengthFailure },
        ];
        string expected = JsonSerializer.Serialize(new { error = new { code = "validation_failed", operation, violations } });

        string directory = Directory.CreateTempSubdirectory("mcpcli-query-optional-id-").FullName;
        try
        {
            await using var gateway = new ScriptedGateway(_ => ScriptedGateway.Response(200, "OK", "application/json",
                """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{},"success":true}"""));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(StringContracts.RequiredSubjectQuery).Assembly];
            string[] globals = ["--gateway", gateway.Url, "--issuer", "http://127.0.0.1:18080/realms/hexalith",
                "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken, "--token", "parity-token"];
            IReadOnlyDictionary<string, string?> environment = new Dictionary<string, string?>();

            HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment,
                ["query", operation, "--payload", payload, .. globals]);
            HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, "run_query",
                new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = payload });

            BothHeads.AssertDocument(cli, expected, isError: true);
            BothHeads.AssertDocument(mcp, expected, isError: true);
            HeadDiagnostics.AssertNoGateway(cli);
            HeadDiagnostics.AssertNoGateway(mcp);
            gateway.Requests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Returned paging follows the advertised schema after the Gateway client's typed decoding.</summary>
    [Theory]
    [InlineData(200, "", null, null)]
    [InlineData(202, ",\"metadata\":null", null, null)]
    [InlineData(200, ",\"metadata\":{\"paging\":null}", null, null)]
    [InlineData(200, ",\"metadata\":{\"paging\":{\"pageSize\":\"+0201\",\"offset\":\"-0\",\"totalCount\":0,\"hasMore\":false,\"nextCursor\":null}}",
        "{\"pageSize\":201,\"offset\":0,\"totalCount\":0,\"hasMore\":false}", null)]
    [InlineData(200, ",\"metadata\":{\"paging\":{}}", null, "The Gateway returned invalid query paging metadata.")]
    [InlineData(202, ",\"metadata\":{\"paging\":{\"offset\":0}}", null, "The Gateway returned invalid query paging metadata.")]
    [InlineData(200, ",\"metadata\":{\"paging\":{\"pageSize\":0}}", null, "The Gateway returned invalid query paging metadata.")]
    [InlineData(202, ",\"metadata\":{\"paging\":{\"pageSize\":-1}}", null, "The Gateway returned invalid query paging metadata.")]
    [InlineData(200, ",\"metadata\":{\"paging\":{\"pageSize\":1,\"offset\":-1}}", null, "The Gateway returned invalid query paging metadata.")]
    [InlineData(200, ",\"metadata\":{\"paging\":{\"pageSize\":1,\"totalCount\":-1}}", null, "The Gateway returned invalid query paging metadata.")]
    [InlineData(200, ",\"metadata\":{\"paging\":{\"pageSize\":1,\"nextCursor\":\"\"}}", null, "The Gateway returned invalid query paging metadata.")]
    [InlineData(202, ",\"metadata\":{\"paging\":{\"pageSize\":1,\"hasMore\":\"false\"}}", null, "Query response body could not be parsed.")]
    [InlineData(202, ",\"metadata\":{\"paging\":{\"pageSize\":1}}", null, "The Gateway response charset is invalid.", "application/json; charset=unknown-charset")]
    public async Task ReturnedPagingMatchesAdvertisedSchemaAsync(int status, string metadata, string? paging, string? detail,
        string contentType = "application/json")
    {
        string directory = Directory.CreateTempSubdirectory("mcpcli-query-response-").FullName;
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(_ => ScriptedGateway.Response(status,
                status == 202 ? "Accepted" : "OK", contentType,
                $$"""{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{},"success":true{{metadata}}}""")));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(GetItemQuery).Assembly];
            IReadOnlyDictionary<string, string?> environment = new Dictionary<string, string?>();
            string[] globals = ["--gateway", gateway.Url, "--issuer", "http://127.0.0.1:18080/realms/hexalith",
                "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken, "--token", "parity-token"];
            string payload = $$"""{"ItemId":"{{ItemId}}"}""";
            HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment,
                ["query", "sample.get-item", "--payload", payload, .. globals]);
            gateway.PostRequests.Count.ShouldBe(1);
            string pagingMember = paging is null ? "" : $$""","paging":{{paging}}""";
            string expected = detail is null
                ? $$"""{"operation":"sample.get-item","tenant":"sample-tenant","document":{}{{pagingMember}}}"""
                : JsonSerializer.Serialize(new { error = new { code = "gateway_error", status, detail } });
            int requests = 1;
            foreach (string version in new[] { "2025-06-18", "2026-07-28" })
            {
                HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, "run_query",
                    new Dictionary<string, object?> { ["operation"] = "sample.get-item", ["payload"] = payload },
                    captureOutputSchema: true, protocolVersion: version);
                gateway.PostRequests.Count.ShouldBe(++requests);
                JsonSchema schema = JsonSchema.FromText(mcp.OutputSchema.ShouldNotBeNull().GetRawText());
                foreach (HeadResult head in new[] { cli, mcp })
                {
                    BothHeads.AssertDocument(head, expected, isError: detail is not null);
                    HeadDiagnostics.AssertGatewayOnly(head, gateway.Url, "/api/v1/queries", status);
                    using JsonDocument document = JsonDocument.Parse(head.Document);
                    schema.Evaluate(document.RootElement).IsValid.ShouldBeTrue(head.Document);
                }
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Both heads send the same query and expose only the paging metadata returned by the Gateway.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task QueryDocumentsAndGatewayRequestsMatchAsync(bool returnsPaging)
    {
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-query-parity-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        try
        {
            const string paging = """{"pageSize":10,"nextCursor":"next+/=42","hasMore":true}""";
            string metadata = returnsPaging ? $$""","metadata":{"paging":{{paging}}}""" : "";
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(_ => ScriptedGateway.Response(200, "OK", "application/json",
                $$"""{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{"title":"Hello"},"success":true{{metadata}}}""")));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(GetItemQuery).Assembly];
            IReadOnlyDictionary<string, string?> environment = new Dictionary<string, string?>();
            string[] globals = ["--gateway", gateway.Url, "--issuer", "http://127.0.0.1:18080/realms/hexalith",
                "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken, "--token", "parity-token"];
            string payload = $$"""{"ItemId":"{{ItemId}}"}""";
            HeadResult cli = await BothHeads.InvokeCliAsync(store, manifest, environment,
                ["query", "sample.get-item", "--payload", payload, "--page-size", "25", .. globals]);
            HeadResult mcp = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, "run_query",
                new Dictionary<string, object?> { ["operation"] = "sample.get-item", ["payload"] = payload, ["pageSize"] = 25 });

            string resultPaging = returnsPaging ? $$""","paging":{{paging}}""" : "";
            string expected = $$"""{"operation":"sample.get-item","tenant":"sample-tenant","document":{"title":"Hello"}{{resultPaging}}}""";
            BothHeads.AssertDocument(cli, expected, isError: false);
            BothHeads.AssertDocument(mcp, expected, isError: false);
            IReadOnlyList<GatewayRequest> requests = gateway.PostRequests;
            requests.Count.ShouldBe(2);
            requests.ShouldAllBe(request => request.Method == "POST" && request.Path == "/api/v1/queries");
            BothHeads.AssertJson(requests[0].Body, requests[1].Body);
            using JsonDocument sent = JsonDocument.Parse(requests[0].Body);
            sent.RootElement.GetProperty("tenant").GetString().ShouldBe("sample-tenant");
            sent.RootElement.GetProperty("domain").GetString().ShouldBe("sample");
            sent.RootElement.GetProperty("paging").GetProperty("pageSize").GetInt32().ShouldBe(25);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }
}
