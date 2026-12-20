using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Schema;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using ModelContextProtocol;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;
using Shouldly;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Exercises the built MCP host as a child process over its actual standard streams.</summary>
public sealed class McpStdioProcessTests
{
    private const string StdioToken = "stdio-test-token";

    /// <summary>Both SDK revisions discover and call the fixed tools with profile or offline environment settings.</summary>
    [Theory]
    [InlineData("2025-06-18", "initialize", true)]
    [InlineData("2025-06-18", "initialize", false)]
    [InlineData("2026-07-28", "server/discover", false)]
    public async Task SdkClientDiscoversOverCleanStdioAsync(string version, string firstMethod, bool useProfile)
    {
        string directory = TemporaryDirectory();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        Process? child = null;
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string>();
            if (useProfile)
            {
                store.Add("dev", new ConnectionProfile("https://profile.invalid", "https://auth.invalid/realms/hexalith",
                    "hexalith-eventstore", TokenSourceKinds.BearerEnv, Format: "table"));
                store.Use("dev");
                environment["MCPCLI_STDIO_GATEWAY"] = "substitute";
                environment["EVENTSTORE_TOKEN"] = StdioToken;
            }
            else
            {
                environment["EVENTSTORE_FORMAT"] = "table";
            }

            Process process = child = Start(directory, environment, "mcp", "--transport", "stdio");
            Task<string> standardError = process.StandardError.ReadToEndAsync(timeout.Token);
            var standardOutput = new RecordingReadStream(process.StandardOutput.BaseStream);
            var transport = new RecordingClientTransport(new StreamClientTransport(
                process.StandardInput.BaseStream, standardOutput));
            await using (McpClient client = await McpClient.CreateAsync(transport,
                PinnedVersion(version), cancellationToken: timeout.Token))
            {
                transport.Methods[0].ShouldBe(firstMethod);
                client.NegotiatedProtocolVersion.ShouldBe(version);
                IList<McpClientTool> tools = await client.ListToolsAsync(cancellationToken: timeout.Token);
                tools.Select(tool => tool.Name).ShouldBe([
                    "list_modules", "list_operations", "describe_operation", "send_command", "run_query",
                ]);

                CallToolResult modules = await client.CallToolAsync("list_modules", new Dictionary<string, object?>(),
                    cancellationToken: timeout.Token);
                modules.IsError.ShouldBe(false);
                modules.StructuredContent.ShouldNotBeNull().GetProperty("modules")[0]
                    .GetProperty("name").GetString().ShouldBe("sample");
                CallToolResult description = await client.CallToolAsync("describe_operation",
                    new Dictionary<string, object?> { ["operation"] = "sample.get-item" },
                    cancellationToken: timeout.Token);
                JsonElement operation = description.StructuredContent.ShouldNotBeNull();
                operation.GetProperty("executable").GetBoolean().ShouldBe(useProfile);
                if (useProfile)
                {
                    operation.TryGetProperty("nonExecutableReason", out _).ShouldBeFalse();
                    operation.GetProperty("contractDigestMatch").GetBoolean().ShouldBeTrue();
                }
                else
                {
                    operation.GetProperty("nonExecutableReason").GetString().ShouldBe("offline");
                    CallToolResult unavailable = await client.CallToolAsync("run_query", new Dictionary<string, object?>
                    {
                        ["operation"] = "sample.get-item",
                        ["payload"] = "{\"ItemId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}",
                    }, cancellationToken: timeout.Token);
                    AssertToolDocument(unavailable, new
                    {
                        error = new OperationError("configuration_invalid", Message: "Gateway URL is not configured."),
                    }, isError: true);
                }

                CallToolResult failure = await client.CallToolAsync("describe_operation",
                    new Dictionary<string, object?> { ["operation"] = "sample.missing" },
                    cancellationToken: timeout.Token);
                failure.IsError.ShouldBe(true);
                JsonElement error = failure.StructuredContent.ShouldNotBeNull();
                error.GetProperty("error").GetProperty("code").GetString().ShouldBe("unknown_operation");
                using JsonDocument text = JsonDocument.Parse(failure.Content.Single()
                    .ShouldBeOfType<TextContentBlock>().Text);
                JsonElement.DeepEquals(text.RootElement, error).ShouldBeTrue();

                CallToolResult afterFailure = await client.CallToolAsync("list_modules", new Dictionary<string, object?>(),
                    cancellationToken: timeout.Token);
                afterFailure.IsError.ShouldBe(false);
                JsonElement.DeepEquals(afterFailure.StructuredContent.ShouldNotBeNull(),
                    modules.StructuredContent.Value).ShouldBeTrue();
            }

            process.StandardInput.Close();
            await process.WaitForExitAsync(timeout.Token);
            process.ExitCode.ShouldBe(0);
            await standardOutput.CopyToAsync(Stream.Null, timeout.Token);
            AssertProtocolOutput(standardOutput.Transcript);
            standardOutput.Transcript.ShouldNotContain(StdioToken);
            string diagnostic = await standardError;
            diagnostic.ShouldNotContain(StdioToken);
            diagnostic.ShouldNotContain("\"error\": {");
            diagnostic.ShouldNotContain("unknown_operation");
            diagnostic.ShouldNotContain("MCP server failed.");
            diagnostic.ShouldNotContain("This result is emitted as JSON; no table view is defined.");
        }
        finally
        {
            await StopAsync(child);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Raw calls fail before binding and leave both stdio protocol flows usable.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task MalformedToolCallsReturnInvalidParamsAsync(bool discover)
    {
        const string collision = "Tool argument names must be unique ignoring case.";
        const string parameterCollision = "Tool call parameter names must be unique ignoring case.";
        const string argumentsNotObject = "Tool arguments must be an object.";
        const string metadata = """
            "_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}
            """;
        string prefix = discover ? metadata + "," : "";
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        string catalog = ScriptedGateway.BuildCatalogJson([typeof(Sample.Contracts.GetItemQuery).Assembly]);
        await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand, catalog));
        string directory = TemporaryDirectory();
        Process? child = null;
        try
        {
            Process process = child = Start(directory, new Dictionary<string, string>(), "mcp", "--transport", "stdio",
                "--gateway", gateway.Url, "--issuer", "http://127.0.0.1:18080/realms/hexalith", "--audience", "hexalith-eventstore",
                "--token-source", TokenSourceKinds.LoopbackToken, "--token", StdioToken);
            Task<string> standardError = process.StandardError.ReadToEndAsync(timeout.Token);
            int id = 0;
            async Task<JsonElement> SendRawAsync(string rawRequest, object expectedId, string? expectedError = null)
            {
                await process.StandardInput.WriteLineAsync(rawRequest.AsMemory(), timeout.Token);
                string line = (await process.StandardOutput.ReadLineAsync(timeout.Token)).ShouldNotBeNull();
                line.ShouldNotContain(StdioToken);
                JsonElement response = JsonElement.Parse(line);
                if (expectedId is int intId)
                {
                    response.GetProperty("id").GetInt32().ShouldBe(intId);
                }
                else
                {
                    response.GetProperty("id").GetString().ShouldBe((string)expectedId);
                }

                if (expectedError is not null)
                {
                    QueryCliHarness.AssertJson(line, JsonSerializer.Serialize(new
                    {
                        jsonrpc = "2.0", id = expectedId, error = new { code = -32602, message = expectedError },
                    }));
                    gateway.Requests.ShouldBeEmpty();
                }

                return response;
            }

            Task<JsonElement> RequestAsync(string method, string parameters, string? expectedError = null)
            {
                int currentId = ++id;
                string request = JsonSerializer.Serialize(new { jsonrpc = "2.0", id = currentId, method, @params = JsonElement.Parse(parameters) });
                return SendRawAsync(request, currentId, expectedError);
            }

            if (discover)
            {
                JsonElement discovery = await RequestAsync("server/discover", "{" + metadata + "}");
                discovery.GetProperty("result").GetProperty("supportedVersions")[0].GetString().ShouldBe("2026-07-28");
            }
            else
            {
                JsonElement initialization = await RequestAsync("initialize", """
                    {"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"stdio-test","version":"1"}}
                    """);
                initialization.GetProperty("result").GetProperty("protocolVersion").GetString().ShouldBe("2025-06-18");
                await process.StandardInput.WriteLineAsync("""{"jsonrpc":"2.0","method":"notifications/initialized"}""");
                foreach (string value in new[] { "[]", "42", "null", "false", "\"text\"" })
                {
                    await RequestAsync("tools/call", value, "Tool call parameters must be an object.");
                }

                await SendRawAsync("""{"jsonrpc":"2.0","id":"omitted-params","method":"tools/call"}""",
                    "omitted-params", "Tool call parameters must be an object.");
                // In initialized sessions (where the SDK does not read _meta before IncomingFilters),
                // exact duplicate keys on params itself also fail with InvalidParams instead of internal error.
                await RequestAsync("tools/call", """{"name":"list_modules","name":"list_modules","arguments":{}}""", parameterCollision);
                await RequestAsync("tools/call", """{"name":"list_modules","arguments":{},"arguments":{}}""", parameterCollision);
            }

            // Case-colliding keys on params itself fail with InvalidParams in both protocol flows.
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"list_modules","Name":"list_modules","arguments":{}}""", parameterCollision);
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"list_modules","arguments":{},"Arguments":{}}""", parameterCollision);

            // Explicit non-object arguments (including JSON null) fail with InvalidParams.
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"list_modules","arguments":null}""", argumentsNotObject);
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"list_modules","arguments":[]}""", argumentsNotObject);
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"run_query","arguments":"text"}""", argumentsNotObject);

            string Query(string extra, string operation = "sample.get-item") => $$$"""
                { {{{prefix}}}"name":"run_query","arguments":{"operation":"{{{operation}}}","payload":"{}",{{{extra}}}}}
                """;
            await RequestAsync("tools/call", Query("\"Operation\":\"sample.get-item\""), collision);
            await RequestAsync("tools/call", Query("\"Operation\":\"sample.missing\"", "sample.missing"), collision);
            await RequestAsync("tools/call", $$$"""
                { {{{prefix}}}"name":"run_query","arguments":{"operation":"sample.get-item","payload":"{\"ItemId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}","x":1,"X":2}}
                """, collision);
            await RequestAsync("tools/call", Query("\"x\":1,\"X\":2"), collision);
            await RequestAsync("tools/call", Query("\"X\":2,\"x\":1"), collision);
            await RequestAsync("tools/call", Query("\"x\":1,\"x\":2"), collision);
            await RequestAsync("tools/call", Query("\"é\":1,\"É\":2"), collision);
            await RequestAsync("tools/call", Query("\"pageSize\":25,\"PageSize\":25"), "Use the exact paging argument name 'pageSize'.");
            await RequestAsync("tools/call", Query("\"offset\":0,\"Offset\":0"), "Use the exact paging argument name 'offset'.");
            await RequestAsync("tools/call", Query("\"cursor\":\"c1\",\"Cursor\":\"c2\""), "Use the exact paging argument name 'cursor'.");
            await RequestAsync("tools/call", Query("\"aggregateId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\",\"AggregateId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\""),
                "Use the exact query argument name 'aggregateId'.");
            await RequestAsync("tools/call", Query("\"pageSize\":25,\"pageSize\":25"), collision);
            await RequestAsync("tools/call", Query("\"actor\":\"a\",\"Actor\":\"b\""),
                "Argument 'actor' is forbidden; actor and surface identity are derived from the authenticated caller and transport.");
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"list_modules","arguments":{"x":1,"X":2}}""", collision);
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"list_operations","arguments":{"module":"sample","Module":"sample"}}""", collision);
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"describe_operation","arguments":{"operation":"sample.get-item","Operation":"sample.get-item"}}""", collision);
            await RequestAsync("tools/call", $$$"""{ {{{prefix}}}"name":"send_command","arguments":{"operation":"sample.create-item","payload":"{}","x":1,"X":2}}""", collision);

            await RequestAsync("tools/call", Query("\"x\":1,\"X\":2", "sample.missing"), collision);
            JsonElement unknown = await RequestAsync("tools/call", Query("\"x\":1", "sample.missing"));
            OperationError expectedUnknown = new("unknown_operation", Operation: "sample.missing",
                Suggestions: ["sample.get-item", "sample.create-item", "sample.rename-item"]);
            AssertToolDocument(unknown.GetProperty("result").Deserialize<CallToolResult>(McpJsonUtilities.DefaultOptions)!, new
            {
                error = expectedUnknown,
            }, isError: true);

            // Explicit null paging fields and case-differing keys inside payload JSON text or extensions remain accepted by the filter.
            JsonElement nullablePaging = await RequestAsync("tools/call", $$$"""
                { {{{prefix}}}"name":"run_query","arguments":{"operation":"sample.missing","payload":"{\"x\":1,\"X\":2}","pageSize":null,"offset":null}}
                """);
            AssertToolDocument(nullablePaging.GetProperty("result").Deserialize<CallToolResult>(McpJsonUtilities.DefaultOptions)!, new
            {
                error = expectedUnknown,
            }, isError: true);
            JsonElement nestedExtensions = await RequestAsync("tools/call", $$$"""
                { {{{prefix}}}"name":"send_command","arguments":{"operation":"sample.missing","payload":"{\"x\":1,\"X\":2}","extensions":{"x":"1","X":"2"} } }
                """);
            AssertToolDocument(nestedExtensions.GetProperty("result").Deserialize<CallToolResult>(McpJsonUtilities.DefaultOptions)!, new
            {
                error = expectedUnknown,
            }, isError: true);
            gateway.Requests.ShouldBeEmpty();

            // Trigger one final InvalidParams rejection immediately before verifying session recovery via list_modules.
            await RequestAsync("tools/call", Query("\"x\":1,\"X\":2"), collision);

            JsonElement omittedArgumentsRecovery = await RequestAsync("tools/call", $$$"""
                { {{{prefix}}}"name":"list_modules"}
                """);
            JsonElement omittedResult = omittedArgumentsRecovery.GetProperty("result");
            omittedResult.GetProperty("isError").GetBoolean().ShouldBeFalse(omittedResult.GetRawText());
            omittedResult.GetProperty("structuredContent").GetProperty("modules").GetArrayLength().ShouldBeGreaterThan(0);
            if (discover)
            {
                omittedResult.GetProperty("resultType").GetString().ShouldBe("complete");
            }

            GatewayRequest firstRequest = gateway.Requests.ShouldHaveSingleItem();
            firstRequest.Method.ShouldBe("GET");
            firstRequest.Path.ShouldBe("/api/v1/routing/catalog");

            JsonElement recovery = await RequestAsync("tools/call", $$$"""
                { {{{prefix}}}"name":"list_modules","arguments":{"nested":{"x":1,"X":2} } }
                """);
            JsonElement result = recovery.GetProperty("result");
            result.GetProperty("isError").GetBoolean().ShouldBeFalse(result.GetRawText());
            result.GetProperty("structuredContent").GetProperty("modules").GetArrayLength().ShouldBeGreaterThan(0);
            if (discover)
            {
                result.GetProperty("resultType").GetString().ShouldBe("complete");
            }

            process.StandardInput.Close();
            (await process.StandardOutput.ReadToEndAsync(timeout.Token)).ShouldBeEmpty();
            await process.WaitForExitAsync(timeout.Token);
            string diagnostic = await standardError;
            process.ExitCode.ShouldBe(0, diagnostic);
            diagnostic.ShouldNotContain(StdioToken);
            diagnostic.ShouldNotContain("Exception");
            diagnostic.ShouldNotContain("   at ");
            gateway.Requests.Count.ShouldBe(2);
            gateway.Requests[1].Method.ShouldBe("GET");
            gateway.Requests[1].Path.ShouldBe("/api/v1/routing/catalog");
        }
        finally
        {
            await StopAsync(child);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Describe and query agree on the aggregate default, and invalid arguments never reach the Gateway.</summary>
    [Theory]
    [InlineData("2025-06-18", null, "01ARZ3NDEKTSV4RRFFQ69G5FAV")]
    [InlineData("2025-06-18", "01ARZ3NDEKTSV4RRFFQ69G5FAW", "01ARZ3NDEKTSV4RRFFQ69G5FAW")]
    [InlineData("2026-07-28", null, "01ARZ3NDEKTSV4RRFFQ69G5FAV")]
    [InlineData("2026-07-28", "01ARZ3NDEKTSV4RRFFQ69G5FAW", "01ARZ3NDEKTSV4RRFFQ69G5FAW")]
    public async Task QueryAggregateDefaultAndOverrideWorkOverStdioAsync(string version, string? explicitId, string expectedId)
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        await using var gateway = new QueryCliHarness(catalogToken: StdioToken);
        string directory = TemporaryDirectory();
        Process? child = null;
        try
        {
            Process process = child = Start(directory, new Dictionary<string, string>
            {
                ["MCPCLI_STDIO_CATALOG"] = "routing",
                ["EVENTSTORE_GATEWAY"] = gateway.Url,
                ["EVENTSTORE_ISSUER"] = "http://127.0.0.1:18080/realms/hexalith",
                ["EVENTSTORE_AUDIENCE"] = "hexalith-eventstore",
                ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.LoopbackToken,
                ["EVENTSTORE_TOKEN"] = StdioToken,
            }, "mcp", "--transport", "stdio");
            Task<string> standardError = process.StandardError.ReadToEndAsync(timeout.Token);
            var standardOutput = new RecordingReadStream(process.StandardOutput.BaseStream);
            var transport = new StreamClientTransport(process.StandardInput.BaseStream, standardOutput);
            await using (McpClient client = await McpClient.CreateAsync(transport,
                PinnedVersion(version), cancellationToken: timeout.Token))
            {
                client.NegotiatedProtocolVersion.ShouldBe(version);
                const string operation = "routing-fixture.items-list";
                foreach ((string name, bool required) in new[] { (operation, false), ("routing-fixture.get-http2-status", true) })
                {
                    CallToolResult description = await client.CallToolAsync("describe_operation",
                        new Dictionary<string, object?> { ["operation"] = name }, cancellationToken: timeout.Token);
                    description.IsError.ShouldBe(false);
                    description.StructuredContent.ShouldNotBeNull().GetProperty("envelope")
                        .GetProperty("aggregateIdRequired").GetBoolean().ShouldBe(required);
                }

                foreach ((Dictionary<string, object?> refusedArguments, string message) in new[]
                {
                    (new Dictionary<string, object?> { ["AggregateId"] = "01ARZ3NDEKTSV4RRFFQ69G5FAW" },
                        "Use the exact query argument name 'aggregateId'."),
                    (new Dictionary<string, object?> { ["Cursor"] = "next", ["offset"] = 0 },
                        "Use the exact paging argument name 'cursor'."),
                })
                {
                    refusedArguments["operation"] = operation;
                    refusedArguments["payload"] = "{}";
                    McpProtocolException exception = await Should.ThrowAsync<McpProtocolException>(() => client.CallToolAsync(
                        "run_query", refusedArguments, cancellationToken: timeout.Token).AsTask());
                    exception.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
                    exception.Message.ShouldBe($"Request failed (remote): {message}");
                    gateway.Calls.ShouldBe(0);
                }

                CallToolResult malformedId = await client.CallToolAsync("run_query", new Dictionary<string, object?>
                {
                    ["operation"] = operation, ["payload"] = "{}", ["aggregateId"] = "01arz3ndektsv4rrffq69g5fav",
                }, cancellationToken: timeout.Token);
                AssertToolDocument(malformedId, new
                {
                    error = new OperationError("validation_failed", Operation: operation, Violations:
                        [new PayloadViolation("/aggregateId", "The aggregate identifier does not match the module and Gateway rules.")]),
                }, isError: true);
                gateway.Calls.ShouldBe(0);

                var arguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = "{}" };
                if (explicitId is not null)
                {
                    arguments["aggregateId"] = explicitId;
                }

                CallToolResult result = await client.CallToolAsync("run_query", arguments, cancellationToken: timeout.Token);
                AssertToolDocument(result, new QueryResult(operation, "platform:routing", JsonSerializer.SerializeToElement(new { items = Array.Empty<string>() })));
                gateway.AssertRequest(JsonSerializer.Serialize(new
                {
                    tenant = "platform:routing",
                    domain = "routing",
                    aggregateId = expectedId,
                    queryType = "list-items-wire",
                    projectionType = "routing-items",
                    payload = new { },
                }));
            }

            process.StandardInput.Close();
            await Task.WhenAll(process.WaitForExitAsync(timeout.Token), standardOutput.CopyToAsync(Stream.Null, timeout.Token));
            standardOutput.Transcript.ShouldNotContain(StdioToken);
            string diagnostic = await standardError;
            process.ExitCode.ShouldBe(0, diagnostic);
            diagnostic.ShouldNotContain(StdioToken);
            diagnostic.ShouldNotContain("Use the exact");
            diagnostic.ShouldNotContain("The aggregate identifier does not match the module and Gateway rules.");
        }
        finally
        {
            await StopAsync(child);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Each advertised tool runs through the actual CLI host and both SDK flows with a substituted Gateway.</summary>
    [Theory]
    [InlineData("2025-06-18", "initialize", false)]
    [InlineData("2025-06-18", "initialize", true)]
    [InlineData("2026-07-28", "server/discover", false)]
    [InlineData("2026-07-28", "server/discover", true)]
    public async Task EveryAvailableToolExecutesOverCleanStdioAsync(string version, string firstMethod, bool readOnly)
    {
        const string itemId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";
        const string correlationId = "01J9MZHXT3RKM0VWXRXGSJDATK";
        const string messageId = "01J9MZHXT3RKM0VWXRXGSJDATM";
        const string key = "01J9MZHXT3RKM0VWXRXGSJDATN";
        string directory = TemporaryDirectory();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        Process? child = null;
        try
        {
            Process process = child = Start(directory, new Dictionary<string, string>
            {
                ["MCPCLI_STDIO_GATEWAY"] = "substitute",
                ["EVENTSTORE_GATEWAY"] = "https://gateway.invalid",
                ["EVENTSTORE_ISSUER"] = "https://auth.invalid/realms/hexalith",
                ["EVENTSTORE_AUDIENCE"] = "hexalith-eventstore",
                ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv,
                ["EVENTSTORE_TOKEN"] = StdioToken,
                ["EVENTSTORE_READ_ONLY"] = readOnly ? "true" : "false",
            }, "mcp", "--transport", "stdio");
            Task<string> standardError = process.StandardError.ReadToEndAsync(timeout.Token);
            var standardOutput = new RecordingReadStream(process.StandardOutput.BaseStream);
            var transport = new RecordingClientTransport(new StreamClientTransport(process.StandardInput.BaseStream, standardOutput));
            await using (McpClient client = await McpClient.CreateAsync(transport,
                PinnedVersion(version), cancellationToken: timeout.Token))
            {
                transport.Methods[0].ShouldBe(firstMethod);
                client.NegotiatedProtocolVersion.ShouldBe(version);
                IList<McpClientTool> tools = await client.ListToolsAsync(cancellationToken: timeout.Token);
                tools.Select(tool => tool.Name).ShouldBe(readOnly
                    ? ["list_modules", "list_operations", "describe_operation", "run_query"]
                    : ["list_modules", "list_operations", "describe_operation", "send_command", "run_query"]);
                foreach (McpClientTool tool in tools)
                {
                    Dictionary<string, object?> arguments = tool.Name switch
                    {
                        "list_modules" => [],
                        "list_operations" => new() { ["module"] = "sample" },
                        "describe_operation" => new() { ["operation"] = "sample.get-item" },
                        "send_command" => new()
                        {
                            ["operation"] = "sample.create-item", ["payload"] = $$"""{"ItemId":"{{itemId}}","Title":"Hello"}""",
                            ["aggregateId"] = itemId, ["correlationId"] = correlationId, ["idempotencyKey"] = key,
                        },
                        "run_query" => new()
                        {
                            ["operation"] = "sample.get-item", ["payload"] = $$"""{"ItemId":"{{itemId}}"}""",
                            ["aggregateId"] = itemId, ["entityId"] = "entity-42", ["pageSize"] = 25, ["offset"] = 0,
                        },
                        _ => throw new InvalidOperationException(tool.Name),
                    };
                    CallToolResult result = await client.CallToolAsync(tool.Name, arguments, cancellationToken: timeout.Token);
                    result.IsError.ShouldBe(false);
                    JsonElement document = result.StructuredContent.ShouldNotBeNull();
                    AssertToolDocument(result, document);
                    if (tool.Name == "send_command")
                    {
                        AssertToolDocument(result, new CommandResult("sample.create-item", messageId, correlationId,
                            "sample-tenant", itemId, "accepted", key, JsonSerializer.SerializeToElement(new { accepted = true })));
                    }
                    else if (tool.Name == "run_query")
                    {
                        AssertToolDocument(result, new QueryResult("sample.get-item", "sample-tenant",
                            JsonSerializer.SerializeToElement(new { items = Array.Empty<string>() }),
                            new QueryPagingDocument(25, 0, TotalCount: 0, HasMore: false)));
                    }
                }

                CallToolResult failure = await client.CallToolAsync("run_query", new Dictionary<string, object?>
                {
                    ["operation"] = "sample.get-item", ["payload"] = $$"""{"ItemId":"{{itemId}}"}""",
                    ["entityId"] = "gateway-error",
                }, cancellationToken: timeout.Token);
                AssertToolDocument(failure, new
                {
                    error = new OperationError("gateway_error", Status: 409, Detail: "Fixture Gateway refusal."),
                }, isError: true);
                foreach (string field in new[] { "pageSize", "offset" })
                {
                    foreach (string number in new[] { "2147483648", "-2147483649", "25.0", "1e20" })
                    {
                        McpProtocolException invalid = await Should.ThrowAsync<McpProtocolException>(() => client.CallToolAsync("run_query",
                            new Dictionary<string, object?>
                            {
                                ["operation"] = "sample.get-item", ["payload"] = $$"""{"ItemId":"{{itemId}}"}""",
                                [field] = JsonSerializer.Deserialize<JsonElement>(number),
                            }, cancellationToken: timeout.Token).AsTask());
                        invalid.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
                        invalid.Message.ShouldBe($"Request failed (remote): {field} must be representable as an Int32 integer.");
                    }
                }

                foreach ((string field, string expectedName) in new[] { ("PageSize", "pageSize"), ("OFFSET", "offset") })
                {
                    McpProtocolException invalid = await Should.ThrowAsync<McpProtocolException>(() => client.CallToolAsync("run_query",
                        new Dictionary<string, object?>
                        {
                            ["operation"] = "sample.get-item", ["payload"] = $$"""{"ItemId":"{{itemId}}"}""",
                            [field] = (long)int.MaxValue + 1,
                        }, cancellationToken: timeout.Token).AsTask());
                    invalid.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
                    invalid.Message.ShouldBe($"Request failed (remote): Use the exact paging argument name '{expectedName}'.");
                }

                (await client.CallToolAsync("list_modules", new Dictionary<string, object?>(), cancellationToken: timeout.Token))
                    .IsError.ShouldBe(false);
                (await client.ListToolsAsync(cancellationToken: timeout.Token)).Select(tool => tool.Name)
                    .ShouldBe(tools.Select(tool => tool.Name));
            }

            process.StandardInput.Close();
            await process.WaitForExitAsync(timeout.Token);
            process.ExitCode.ShouldBe(0);
            await standardOutput.CopyToAsync(Stream.Null, timeout.Token);
            AssertProtocolOutput(standardOutput.Transcript);
            standardOutput.Transcript.ShouldNotContain(StdioToken);
            string diagnostic = await standardError;
            diagnostic.ShouldNotContain(StdioToken);
            diagnostic.ShouldNotContain("\"error\": {");
            diagnostic.ShouldNotContain("Fixture Gateway refusal.");
            diagnostic.ShouldNotContain("gateway_error");
            diagnostic.ShouldNotContain("MCP server failed.");
            diagnostic.ShouldNotContain("MCP server stopped unexpectedly.");
            diagnostic.ShouldNotContain("JsonException");
            diagnostic.ShouldNotContain("Error invoking");
        }
        finally
        {
            await StopAsync(child);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Explicit JSON format overrides inherited table format while read-only mode narrows only the tool list.</summary>
    [Fact]
    public async Task ExplicitJsonAndReadOnlyEnvironmentKeepProtocolOutputAsync()
    {
        string directory = TemporaryDirectory();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        Process? child = null;
        try
        {
            Process process = child = Start(directory, new Dictionary<string, string>
            {
                ["EVENTSTORE_FORMAT"] = "table",
                ["EVENTSTORE_READ_ONLY"] = "true",
            }, "mcp", "--format", "json");
            Task<string> standardError = process.StandardError.ReadToEndAsync(timeout.Token);
            var standardOutput = new RecordingReadStream(process.StandardOutput.BaseStream);
            var transport = new StreamClientTransport(process.StandardInput.BaseStream, standardOutput);
            await using (McpClient client = await McpClient.CreateAsync(transport,
                PinnedVersion("2026-07-28"), cancellationToken: timeout.Token))
            {
                IList<McpClientTool> tools = await client.ListToolsAsync(cancellationToken: timeout.Token);
                tools.Select(tool => tool.Name).ShouldBe([
                    "list_modules", "list_operations", "describe_operation", "run_query",
                ]);
            }

            process.StandardInput.Close();
            await process.WaitForExitAsync(timeout.Token);
            process.ExitCode.ShouldBe(0);
            await standardOutput.CopyToAsync(Stream.Null, timeout.Token);
            AssertProtocolOutput(standardOutput.Transcript);
            string diagnostic = await standardError;
            diagnostic.ShouldNotContain("\"error\": {");
            diagnostic.ShouldNotContain("This result is emitted as JSON; no table view is defined.");
        }
        finally
        {
            await StopAsync(child);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Cleanup races, timeouts, and kill failures preserve the session exception and allow directory cleanup.</summary>
    [Theory]
    [InlineData("exited")]
    [InlineData("timeout")]
    [InlineData("kill")]
    public async Task CleanupFailurePreservesOriginalSessionFailureAsync(string scenario)
    {
        string directory = TemporaryDirectory();
        var sessionFailure = new FormatException("Original session failure.");
        Exception cleanupFailure = scenario switch
        {
            "exited" => new InvalidOperationException("Child already exited."),
            "timeout" => new OperationCanceledException("Cleanup timed out."),
            _ => new Win32Exception("Child could not be killed."),
        };
        using var child = new Process();
        async Task FailSessionAsync()
        {
            try
            {
                throw sessionFailure;
            }
            finally
            {
                await StopAsync(child, _ => Task.FromException(cleanupFailure));
                Directory.Delete(directory, recursive: true);
            }
        }

        try
        {
            FormatException actual = await Should.ThrowAsync<FormatException>(FailSessionAsync);
            actual.ShouldBeSameAs(sessionFailure);
            Directory.Exists(directory).ShouldBeFalse();
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>Presentation flags win before settings or manifest access and leave the requested path untouched.</summary>
    [Theory]
    [InlineData(true, true, "format")]
    [InlineData(true, false, "format")]
    [InlineData(false, true, "output")]
    public async Task InvalidPresentationOptionsStopBeforeCatalogAsync(bool includeTable, bool includeOutput, string argument)
    {
        string directory = TemporaryDirectory();
        try
        {
            string path = Path.Combine(directory, "untouched.json");
            await File.WriteAllTextAsync(path, "sentinel", TestContext.Current.CancellationToken);
            string[] arguments = (includeTable, includeOutput) switch
            {
                (true, true) => ["mcp", "--format", "table", "--output", path],
                (true, false) => ["mcp", "--format", "table"],
                _ => ["mcp", "--output", path],
            };
            (int exit, string output, string error) = await RunAsync(directory, new Dictionary<string, string>
            {
                ["EVENTSTORE_URL"] = "not-a-url",
                ["MCPCLI_STDIO_CATALOG"] = "empty",
            }, arguments);
            exit.ShouldBe(2);
            output.ShouldBeEmpty();
            AssertStartupError(error, "invalid_arguments", argument);
            (await File.ReadAllTextAsync(path, TestContext.Current.CancellationToken)).ShouldBe("sentinel");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Settings, empty Catalog, and strict diagnostics fail before serving with no stdout bytes.</summary>
    [Theory]
    [InlineData("settings", "configuration_invalid")]
    [InlineData("empty", "catalog_empty")]
    [InlineData("diagnostic", "catalog_invalid")]
    public async Task StartupFailuresWriteOneStructuredErrorAsync(string scenario, string code)
    {
        string directory = TemporaryDirectory();
        try
        {
            var environment = new Dictionary<string, string>();
            string[] arguments = ["mcp"];
            if (scenario == "settings")
            {
                environment["EVENTSTORE_URL"] = "not-a-url";
            }
            else
            {
                environment["MCPCLI_STDIO_CATALOG"] = scenario;
                if (scenario == "diagnostic")
                {
                    arguments = ["mcp", "--strict"];
                }
            }

            (int exit, string output, string error) = await RunAsync(directory, environment, arguments);
            exit.ShouldBe(2);
            output.ShouldBeEmpty();
            AssertStartupError(error, code);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Only the last framing newline may produce an empty split segment.</summary>
    [Fact]
    public void ProtocolTranscriptRejectsExtraBlankLines()
    {
        const string message = "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{}}\n";
        AssertProtocolOutput(message);
        Should.Throw<ShouldAssertException>(() => AssertProtocolOutput(message + "\n"));
    }

    /// <summary>A protocol version alone is not a JSON-RPC message.</summary>
    [Fact]
    public void ProtocolTranscriptRejectsVersionOnlyObject()
        => Should.Throw<JsonException>(() => AssertProtocolOutput("{\"jsonrpc\":\"2.0\"}\n"));

    /// <summary>
    /// The stdio server process ignores a hostile admin <c>profiles.json</c> beside its profile and a hostile
    /// <c>EVENTSTORE_ADMIN_*</c> environment: discovery stays offline and execution reports no Gateway URL.
    /// </summary>
    [Fact]
    public async Task HostileAdminStateIsIgnoredOverStdioAsync()
    {
        const string adminSecret = "admin-secret-value";
        string directory = TemporaryDirectory();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        Process? child = null;
        try
        {
            await using var adminGateway = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            Directory.CreateDirectory(Path.Combine(directory, ".eventstore"));
            File.WriteAllText(Path.Combine(directory, ".eventstore", "profiles.json"), JsonSerializer.Serialize(new
            {
                version = 1,
                activeProfile = "admin",
                profiles = new { admin = new { url = adminGateway.Url, token = adminSecret } },
            }));
            Process process = child = Start(directory, new Dictionary<string, string>
            {
                ["HOME"] = directory,
                ["MCPCLI_STDIO_PROFILE_PATH"] = Path.Combine(directory, ".eventstore", "mcpcli.json"),
                ["EVENTSTORE_ADMIN_URL"] = adminGateway.Url,
                ["EVENTSTORE_ADMIN_TOKEN"] = adminSecret,
                ["EVENTSTORE_ADMIN_PROFILE"] = "admin",
                ["EVENTSTORE_ADMIN_FORMAT"] = "table",
            }, "mcp", "--transport", "stdio");
            Task<string> standardError = process.StandardError.ReadToEndAsync(timeout.Token);
            var standardOutput = new RecordingReadStream(process.StandardOutput.BaseStream);
            await using (McpClient client = await McpClient.CreateAsync(
                new StreamClientTransport(process.StandardInput.BaseStream, standardOutput),
                PinnedVersion("2025-06-18"), cancellationToken: timeout.Token))
            {
                CallToolResult description = await client.CallToolAsync("describe_operation",
                    new Dictionary<string, object?> { ["operation"] = "sample.create-item" }, cancellationToken: timeout.Token);
                description.IsError.ShouldBe(false);
                JsonElement operation = description.StructuredContent.ShouldNotBeNull();
                operation.GetProperty("executable").GetBoolean().ShouldBeFalse();
                operation.GetProperty("nonExecutableReason").GetString().ShouldBe("offline");
                CallToolResult send = await client.CallToolAsync("send_command", new Dictionary<string, object?>
                {
                    ["operation"] = "sample.create-item",
                    ["payload"] = "{\"ItemId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\",\"Title\":\"Hello\"}",
                }, cancellationToken: timeout.Token);
                AssertToolDocument(send, new
                {
                    error = new OperationError("configuration_invalid", Message: "Gateway URL is not configured."),
                }, isError: true);
            }

            process.StandardInput.Close();
            await process.WaitForExitAsync(timeout.Token);
            process.ExitCode.ShouldBe(0);
            await standardOutput.CopyToAsync(Stream.Null, timeout.Token);
            AssertProtocolOutput(standardOutput.Transcript);
            standardOutput.Transcript.ShouldNotContain(adminSecret);
            standardOutput.Transcript.ShouldNotContain(adminGateway.Url);
            string diagnostic = await standardError;
            diagnostic.ShouldNotContain(adminSecret);
            diagnostic.ShouldNotContain(adminGateway.Url);
            adminGateway.Requests.ShouldBeEmpty();
            File.Exists(Path.Combine(directory, ".eventstore", "mcpcli.json")).ShouldBeFalse();
        }
        finally
        {
            await StopAsync(child);
            Directory.Delete(directory, recursive: true);
        }
    }

    // These fixture processes must negotiate the selected revision within the test's overall deadline.
    // The shorter discovery probe is for clients that can fall back to an older revision.
    private static McpClientOptions PinnedVersion(string version)
        => new() { ProtocolVersion = version, DiscoverProbeTimeout = Timeout.InfiniteTimeSpan };

    private static void AssertStartupError(string diagnostic, string code, string? argument = null)
    {
        string marker = "{\n  \"error\"";
        int start = diagnostic.IndexOf(marker, StringComparison.Ordinal);
        start.ShouldBeGreaterThanOrEqualTo(0);
        diagnostic.IndexOf(marker, start + marker.Length, StringComparison.Ordinal).ShouldBe(-1);
        using JsonDocument parsed = JsonDocument.Parse(diagnostic[start..]);
        JsonElement document = parsed.RootElement;
        document.EnumerateObject().Select(property => property.Name).ShouldBe(["error"]);
        JsonElement error = document.GetProperty("error");
        error.GetProperty("code").GetString().ShouldBe(code);
        if (argument is not null)
        {
            error.GetProperty("argument").GetString().ShouldBe(argument);
        }
    }

    private static void AssertToolDocument(CallToolResult result, object expected, bool isError = false)
    {
        result.IsError.ShouldBe(isError);
        JsonElement actual = result.StructuredContent.ShouldNotBeNull();
        JsonElement.DeepEquals(actual, JsonSerializer.SerializeToElement(expected, McpCliJson.Result)).ShouldBeTrue(actual.GetRawText());
        using JsonDocument text = JsonDocument.Parse(result.Content.ShouldHaveSingleItem().ShouldBeOfType<TextContentBlock>().Text);
        JsonElement.DeepEquals(text.RootElement, actual).ShouldBeTrue();
    }

    private static async Task<(int Exit, string Output, string Error)> RunAsync(
        string directory, IReadOnlyDictionary<string, string> environment, params string[] arguments)
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        Process? process = null;
        try
        {
            process = Start(directory, environment, arguments);
            process.StandardInput.Close();
            Task<string> output = process.StandardOutput.ReadToEndAsync(timeout.Token);
            Task<string> error = process.StandardError.ReadToEndAsync(timeout.Token);
            await process.WaitForExitAsync(timeout.Token);
            return (process.ExitCode, await output, await error);
        }
        finally
        {
            await StopAsync(process);
        }
    }

    private static void AssertProtocolOutput(string output)
    {
        output.ShouldNotBeEmpty();
        string messages = output.EndsWith('\n') ? output[..^1] : output;
        foreach (string line in messages.Split('\n'))
        {
            line.ShouldNotBeNullOrWhiteSpace();
            JsonRpcMessage message = JsonSerializer.Deserialize<JsonRpcMessage>(line, McpJsonUtilities.DefaultOptions)
                .ShouldNotBeNull();
            message.JsonRpc.ShouldBe("2.0");
        }
    }

    /// <summary>Terminates a fixture process and waits for exit with an independent cleanup deadline.</summary>
    /// <param name="process">The fixture process, if started.</param>
    /// <param name="stopProcess">An optional substitute used to test teardown failures.</param>
    /// <returns>A task that completes after bounded fixture cleanup.</returns>
    internal static async Task StopAsync(Process? process, Func<Process, Task>? stopProcess = null)
    {
        if (process is null)
        {
            return;
        }

        try
        {
            await (stopProcess ?? StopProcessAsync)(process);
        }
        catch (Exception exception) when (exception is InvalidOperationException or OperationCanceledException or Win32Exception)
        {
            // Best-effort cleanup must preserve the original session or assertion failure.
        }
        finally
        {
            process.Dispose();
        }

        static async Task StopProcessAsync(Process child)
        {
            if (!child.HasExited)
            {
                child.Kill(entireProcessTree: true);
            }

            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            await child.WaitForExitAsync(timeout.Token);
        }
    }

    /// <summary>Starts the CLI fixture with isolated settings and redirected streams.</summary>
    internal static Process Start(string directory, IReadOnlyDictionary<string, string> environment, params string[] arguments)
        => Process.Start(CreateStartInfo(directory, environment, arguments)).ShouldNotBeNull();

    /// <summary>Starts the fixture with a regular file as its operating-system stdin descriptor.</summary>
    internal static Process StartWithInputFile(string directory, IReadOnlyDictionary<string, string> environment,
        string inputFile, string[] arguments)
    {
        ProcessStartInfo start = CreateStartInfo(directory, environment, arguments);
        string executable = start.FileName;
        string[] original = start.ArgumentList.ToArray();
        start.RedirectStandardInput = false;
        start.ArgumentList.Clear();
        if (OperatingSystem.IsWindows())
        {
            // cmd performs real file redirection, so the child sees a disk handle, not a pipe.
            // Expand quoted arguments from environment variables to keep cmd metacharacters in paths literal.
            start.FileName = Path.Combine(Environment.SystemDirectory, "cmd.exe");
            string[] values = [executable, .. original, inputFile];
            string[] references = new string[values.Length];
            for (int index = 0; index < values.Length; index++)
            {
                string key = $"MCPCLI_TEST_REDIRECT_ARG_{index}";
                start.Environment[key] = values[index];
                references[index] = $"\"%{key}%\"";
            }

            start.Arguments = $"/d /v:off /s /c \"{string.Join(' ', references[..^1])} < {references[^1]}\"";
            return Process.Start(start).ShouldNotBeNull();
        }

        start.FileName = "/bin/sh";
        foreach (string value in new[] { "-c", "input=$1; shift; exec \"$@\" < \"$input\"", "fixture", inputFile, executable }.Concat(original))
        {
            start.ArgumentList.Add(value);
        }

        return Process.Start(start).ShouldNotBeNull();
    }

    private static ProcessStartInfo CreateStartInfo(string directory, IReadOnlyDictionary<string, string> environment, string[] arguments)
    {
        string configuration = new DirectoryInfo(AppContext.BaseDirectory).Parent!.Name;
        string root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../../"));
        string fixture = Path.Combine(root, "tests", "fixtures", "StdioHost", "bin", configuration, "net11.0",
            "Hexalith.McpCli.StdioHost.dll");
        File.Exists(fixture).ShouldBeTrue($"Missing fixture at {fixture}; base {AppContext.BaseDirectory}");
        var start = new ProcessStartInfo
        {
            FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        foreach (string name in start.Environment.Keys.Where(name => name.StartsWith("EVENTSTORE_", StringComparison.Ordinal)).ToArray())
        {
            start.Environment.Remove(name);
        }

        start.Environment.Remove("MCPCLI_STDIO_CATALOG");
        start.Environment.Remove("MCPCLI_STDIO_GATEWAY");
        start.Environment.Remove("MCPCLI_STDIO_CANCEL_ON_LOCK_RETRY");

        start.Environment["MCPCLI_HOME"] = directory;
        start.Environment["USERPROFILE"] = directory;
        start.Environment["MCPCLI_STDIO_PROFILE_PATH"] = Path.Combine(directory, "mcpcli.json");
        foreach ((string name, string value) in environment)
        {
            start.Environment[name] = value;
        }

        start.ArgumentList.Add(fixture);
        foreach (string argument in arguments)
        {
            start.ArgumentList.Add(argument);
        }

        return start;
    }

    private static string TemporaryDirectory()
    {
        string path = Path.Combine(Path.GetTempPath(), "mcpcli-stdio-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(path);
        return path;
    }
}
