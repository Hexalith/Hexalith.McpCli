using System.Text.Json;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Queries;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Schema;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using ModelContextProtocol;
using ModelContextProtocol.Protocol;
using ModelContextProtocol.Server;
using NSubstitute;
using Shouldly;
using static Hexalith.McpCli.Mcp.Tests.McpTestSession;

namespace Hexalith.McpCli.Mcp.Tests;

/// <summary>Proves execution arguments and complete documents survive the MCP boundary.</summary>
public sealed class McpExecutionTests
{
    [Fact]
    public async Task CallerCancellationLeavesTheToolInvocationCancelledAsync()
    {
        using var caller = new CancellationTokenSource();
        await using McpTestSession session = await CreateAsync("2026-07-28", configure: (_, gateway) =>
            gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
                .Returns(call =>
                {
                    caller.Cancel();
                    return Task.FromCanceled<SubmitCommandResponse>(call.Arg<CancellationToken>());
                }));
        McpServerTool tool = session.Provider.GetRequiredService<IOptions<McpServerOptions>>().Value.ToolCollection!
            .Single(tool => tool.ProtocolTool.Name == "send_command");
        var request = new RequestContext<CallToolRequestParams>(session.Server,
            new JsonRpcRequest { Method = "tools/call", Id = new RequestId(1) },
            new CallToolRequestParams
            {
                Name = "send_command",
                Arguments = new Dictionary<string, JsonElement>
                {
                    ["operation"] = JsonSerializer.SerializeToElement("sample.create-item"),
                    ["payload"] = JsonSerializer.SerializeToElement(CommandPayload),
                },
            });

        OperationCanceledException canceled = await Should.ThrowAsync<OperationCanceledException>(
            () => tool.InvokeAsync(request, caller.Token).AsTask());

        canceled.CancellationToken.ShouldBe(caller.Token);
        await session.Gateway.Received(1).SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), caller.Token);
    }

    /// <summary>Every advertised discovery tool forwards the caller token to the catalog and leaves cancellation unwrapped.</summary>
    [Theory]
    [InlineData("list_modules", null, null, nameof(ICatalog.ListModulesAsync))]
    [InlineData("list_operations", "module", "sample", nameof(ICatalog.ListOperationsAsync))]
    [InlineData("describe_operation", "operation", "sample.get-item", nameof(ICatalog.DescribeAsync))]
    public async Task DiscoveryCancellationReachesTheCatalogAsync(string toolName, string? argument, string? value, string catalogMethod)
    {
        using var caller = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        ICatalog catalog = Substitute.For<ICatalog>();
        catalog.ListModulesAsync(Arg.Any<CancellationToken>())
            .Returns(call => Cancel<ModulesDocument>(call.Arg<CancellationToken>()));
        catalog.ListOperationsAsync(Arg.Any<string>(), Arg.Any<string?>(), Arg.Any<CancellationToken>())
            .Returns(call => Cancel<OperationsDocument>(call.Arg<CancellationToken>()));
        catalog.DescribeAsync(Arg.Any<string>(), Arg.Any<CancellationToken>())
            .Returns(call => Cancel<OperationDescriptionDocument>(call.Arg<CancellationToken>()));
        await using McpTestSession session = await CreateAsync("2026-07-28", configure: (services, _) => services.AddSingleton(catalog));
        McpServerTool tool = session.Provider.GetRequiredService<IOptions<McpServerOptions>>().Value.ToolCollection!
            .Single(candidate => candidate.ProtocolTool.Name == toolName);
        var request = new RequestContext<CallToolRequestParams>(session.Server,
            new JsonRpcRequest { Method = "tools/call", Id = new RequestId(1) },
            new CallToolRequestParams
            {
                Name = toolName,
                Arguments = argument is null ? [] : new Dictionary<string, JsonElement>
                {
                    [argument] = JsonSerializer.SerializeToElement(value),
                },
            });

        OperationCanceledException canceled = await Should.ThrowAsync<OperationCanceledException>(
            () => tool.InvokeAsync(request, caller.Token).AsTask());

        canceled.CancellationToken.ShouldBe(caller.Token);
        var catalogCall = catalog.ReceivedCalls().ShouldHaveSingleItem();
        catalogCall.GetMethodInfo().Name.ShouldBe(catalogMethod);
        catalogCall.GetArguments()[^1].ShouldBe(caller.Token);

        Task<CatalogLookupResult<T>> Cancel<T>(CancellationToken token) where T : class
        {
            token.ShouldBe(caller.Token);
            caller.Cancel();
            return Task.FromCanceled<CatalogLookupResult<T>>(token);
        }
    }

    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task ClientCancellationReachesTheGatewayAndKeepsTheSessionOpenAsync(string version)
    {
        var dispatched = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var stopped = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        using var caller = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        await using McpTestSession session = await CreateAsync(version, configure: (_, gateway) =>
            gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
                .Returns(async call =>
                {
                    dispatched.TrySetResult();
                    try
                    {
                        await Task.Delay(Timeout.InfiniteTimeSpan, call.Arg<CancellationToken>());
                        return new SubmitCommandResponse(CorrelationId, MessageId: MessageId);
                    }
                    finally
                    {
                        stopped.TrySetResult();
                    }
                }));

        Task<CallToolResult> invocation = session.Client.CallToolAsync("send_command",
            new Dictionary<string, object?> { ["operation"] = "sample.create-item", ["payload"] = CommandPayload },
            cancellationToken: caller.Token).AsTask();
        await dispatched.Task.WaitAsync(session.Token);
        await caller.CancelAsync();
        _ = await Should.ThrowAsync<OperationCanceledException>(() => invocation);
        await stopped.Task.WaitAsync(session.Token);
        (await session.CallAsync("list_modules")).IsError.ShouldBe(false);
        await session.Gateway.Received(1).SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>());
    }

    /// <summary>All command envelope fields reach one Gateway call and both heads serialize the same result.</summary>
    [Theory]
    [InlineData("2025-06-18", false)]
    [InlineData("2025-06-18", true)]
    [InlineData("2026-07-28", false)]
    [InlineData("2026-07-28", true)]
    public async Task CommandArgumentsAndOptionalResultMatchCoreAsync(string version, bool withResult)
    {
        JsonElement? response = withResult ? JsonSerializer.SerializeToElement(new { accepted = true, extra = new[] { 1 } }) : null;
        await using McpTestSession session = await CreateAsync(version, configure: (_, gateway) =>
            gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
                .Returns(Task.FromResult(new SubmitCommandResponse(CorrelationId, response, MessageId))));
        var arguments = new SendCommandArguments("routing-fixture.envelope-item", QueryPayload,
            Tenant: "session-tenant", AggregateId: ItemId, CorrelationId: CorrelationId, IdempotencyKey: Key,
            Extensions: new Dictionary<string, string> { ["task-id"] = "work-42" });
        JsonElement actual = await session.AssertParityAsync(arguments);
        actual.TryGetProperty("result", out _).ShouldBe(withResult);
        var call = session.Gateway.ReceivedCalls().ShouldHaveSingleItem();
        call.GetMethodInfo().Name.ShouldBe(nameof(IEventStoreGatewayClient.SubmitCommandAsync));
        object?[] values = call.GetArguments();
        SubmitCommandRequest request = values[0].ShouldBeOfType<SubmitCommandRequest>();
        request.MessageId.ShouldMatch(SchemaDeriver.UlidPattern);
        request.MessageId.ShouldNotBe(CorrelationId);
        var expected = new SubmitCommandRequest(request.MessageId, "session-tenant", "routing", ItemId,
            "envelope-item", JsonSerializer.SerializeToElement(new Dictionary<string, string>
            {
                ["ItemId"] = ItemId, ["tenant/~"] = "session-tenant", ["Actor"] = "operator-1",
                ["Correlation"] = CorrelationId, ["Idempotency"] = Key,
            }), CorrelationId, new Dictionary<string, string> { ["task-id"] = "work-42" }, Key);
        JsonElement.DeepEquals(JsonSerializer.SerializeToElement(request, McpCliJson.Result),
            JsonSerializer.SerializeToElement(expected, McpCliJson.Result)).ShouldBeTrue();
        ((CancellationToken)values[1]!).CanBeCanceled.ShouldBeTrue();
    }

    /// <summary>Default correlation uses the generated attempt ID and optional command fields stay absent.</summary>
    [Theory]
    [InlineData("2025-06-18", false)]
    [InlineData("2025-06-18", true)]
    [InlineData("2026-07-28", false)]
    [InlineData("2026-07-28", true)]
    public async Task CommandDefaultsDoNotInventOptionalMembersAsync(string version, bool hasReturnedMessageId)
    {
        await using McpTestSession session = await CreateAsync(version, configure: (_, gateway) =>
            gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
                .Returns(Task.FromResult(new SubmitCommandResponse(CorrelationId, MessageId: hasReturnedMessageId ? MessageId : null))));
        CallToolResult result = await session.CallAsync("send_command", new SendCommandArguments("sample.create-item", CommandPayload));
        SubmitCommandRequest request = session.Gateway.ReceivedCalls().ShouldHaveSingleItem()
            .GetArguments()[0].ShouldBeOfType<SubmitCommandRequest>();
        request.CorrelationId.ShouldBe(request.MessageId);
        request.IdempotencyKey.ShouldBeNull();
        request.Extensions.ShouldBeNull();
        request.MessageId.ShouldMatch(SchemaDeriver.UlidPattern);
        AssertDocument(result, new CommandResult("sample.create-item", hasReturnedMessageId ? MessageId : request.MessageId, request.MessageId,
            "sample-tenant", ItemId, "accepted"));
    }

    /// <summary>Object, scalar, array, and null query documents and optional paging retain their JSON types.</summary>
    [Theory]
    [InlineData("2025-06-18", "{\"extra\":{\"values\":[1,true]}}", true)]
    [InlineData("2025-06-18", "42", false)]
    [InlineData("2025-06-18", "[1,\"two\",null]", true)]
    [InlineData("2025-06-18", "null", false)]
    [InlineData("2026-07-28", "{\"extra\":{\"values\":[1,true]}}", true)]
    [InlineData("2026-07-28", "42", false)]
    [InlineData("2026-07-28", "[1,\"two\",null]", true)]
    [InlineData("2026-07-28", "null", false)]
    public async Task QueryArgumentsAndValueTypesMatchCoreAsync(string version, string payload, bool withPaging)
    {
        JsonElement response = JsonSerializer.Deserialize<JsonElement>(payload);
        await using McpTestSession session = await CreateAsync(version, configure: (_, gateway) =>
            gateway.SubmitQueryAsync(Arg.Any<SubmitQueryRequest>(), Arg.Any<string?>(), Arg.Any<CancellationToken>())
                .Returns(Task.FromResult(new EventStoreQueryResult(CorrelationId,
                    response.ValueKind == JsonValueKind.Null ? null : response, false, null)
                {
                    Metadata = withPaging ? new QueryResponseMetadata(Paging: new QueryPagingMetadata(25, 0, "next", 0, false)) : null,
                })));
        var arguments = new RunQueryArguments("sample.get-item", QueryPayload, Tenant: "sample-tenant",
            AggregateId: ItemId, EntityId: "entity-42", PageSize: 25, Cursor: "opaque-cursor");
        JsonElement actual = await session.AssertParityAsync(arguments);
        actual.GetProperty("document").ValueKind.ShouldBe(response.ValueKind);
        actual.TryGetProperty("paging", out _).ShouldBe(withPaging);
        var call = session.Gateway.ReceivedCalls().ShouldHaveSingleItem();
        call.GetMethodInfo().Name.ShouldBe(nameof(IEventStoreGatewayClient.SubmitQueryAsync));
        object?[] values = call.GetArguments();
        var expected = new SubmitQueryRequest("sample-tenant", "sample", ItemId, "get-item", "sample-items",
            JsonSerializer.Deserialize<JsonElement>(QueryPayload), "entity-42")
        {
            Paging = new QueryPagingOptions(25, null, "opaque-cursor"),
        };
        JsonElement.DeepEquals(JsonSerializer.SerializeToElement(values[0], McpCliJson.Result),
            JsonSerializer.SerializeToElement(expected, McpCliJson.Result)).ShouldBeTrue();
        values[1].ShouldBeNull();
        ((CancellationToken)values[2]!).CanBeCanceled.ShouldBeTrue();
    }

    /// <summary>Omitted paging, zero offsets and empty cursors remain distinct on the query envelope.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task IndependentQueryPagingArgumentsMatchCoreAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version);
        foreach ((int? pageSize, int? offset, string? cursor) in new (int?, int?, string?)[]
        {
            (null, null, null), (25, 0, null), (null, null, ""), (null, null, " "), (null, 0, ""), (25, 0, " "),
        })
        {
            JsonElement result = await session.AssertParityAsync(new RunQueryArguments("sample.get-item", QueryPayload,
                PageSize: pageSize, Offset: offset, Cursor: cursor));
            result.TryGetProperty("paging", out _).ShouldBeFalse();
            var call = session.Gateway.ReceivedCalls().ShouldHaveSingleItem();
            var expected = new SubmitQueryRequest("sample-tenant", "sample", ItemId, "get-item", "sample-items",
                JsonSerializer.Deserialize<JsonElement>(QueryPayload))
            {
                Paging = pageSize is null && offset is null && cursor is null ? null : new QueryPagingOptions(pageSize, offset, cursor),
            };
            JsonElement.DeepEquals(JsonSerializer.SerializeToElement(call.GetArguments()[0], McpCliJson.Result),
                JsonSerializer.SerializeToElement(expected, McpCliJson.Result)).ShouldBeTrue();
        }
    }

    /// <summary>Fixed and session tenant policy remains in Core and refusals never reach the Gateway.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task TenantResolutionAndRefusalsMatchCoreAsync(string version)
    {
        foreach ((string operation, string? tenant, bool gate, string supplied, bool refused) in new[]
        {
            ("sample.get-item", "session-tenant", false, "sample-tenant", false),
            ("sample.get-item", "session-tenant", true, "other", true),
            ("routing-fixture.get-http2-status", "session-tenant", false, "other", true),
            ("routing-fixture.get-http2-status", "session-tenant", true, "other", false),
            ("routing-fixture.get-http2-status", (string?)null, false, "other", false),
        })
        {
            await using McpTestSession session = await CreateAsync(version, Settings(tenant, gate));
            JsonElement result = await session.AssertParityAsync(new RunQueryArguments(operation,
                operation.StartsWith("sample.", StringComparison.Ordinal) ? QueryPayload : "{}", Tenant: supplied, AggregateId: ItemId));
            if (refused)
            {
                result.GetProperty("error").GetProperty("code").GetString().ShouldBe("validation_failed");
                session.Gateway.ReceivedCalls().ShouldBeEmpty();
            }
            else
            {
                result.GetProperty("tenant").GetString().ShouldBe(supplied);
                session.Gateway.ReceivedCalls().ShouldHaveSingleItem();
            }
        }
    }

    /// <summary>Commands and queries inherit session tenants, and command overrides use the same Core operator gate.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task SessionTenantFallbackAndCommandOverrideMatchCoreAsync(string version)
    {
        foreach ((bool command, string? supplied, bool gate, bool refused) in new (bool, string?, bool, bool)[]
        {
            (false, null, false, false), (true, null, false, false),
            (true, "other", false, true), (true, "other", true, false),
        })
        {
            await using McpTestSession session = await CreateAsync(version, Settings(allowOverride: gate));
            OperationCall arguments = command
                ? new SendCommandArguments("routing-fixture.envelope-item", QueryPayload, Tenant: supplied,
                    AggregateId: ItemId, CorrelationId: CorrelationId, IdempotencyKey: Key)
                : new RunQueryArguments("routing-fixture.get-http2-status", "{}", Tenant: supplied, AggregateId: ItemId);
            JsonElement result = await session.AssertParityAsync(arguments);
            if (refused)
            {
                result.GetProperty("error").GetProperty("code").GetString().ShouldBe("validation_failed");
                session.Gateway.ReceivedCalls().ShouldBeEmpty();
                continue;
            }

            string tenant = supplied ?? "session-tenant";
            result.GetProperty("tenant").GetString().ShouldBe(tenant);
            object request = session.Gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]!;
            object expected = command
                ? new SubmitCommandRequest(((SubmitCommandRequest)request).MessageId, tenant, "routing", ItemId,
                    "envelope-item", JsonSerializer.SerializeToElement(new Dictionary<string, string>
                    {
                        ["ItemId"] = ItemId, ["tenant/~"] = tenant, ["Actor"] = "operator-1",
                        ["Correlation"] = CorrelationId, ["Idempotency"] = Key,
                    }), CorrelationId, IdempotencyKey: Key)
                : new SubmitQueryRequest(tenant, "routing", ItemId, "get-http2-status", "routing-items",
                    JsonSerializer.Deserialize<JsonElement>("{}"));
            JsonElement.DeepEquals(JsonSerializer.SerializeToElement(request, McpCliJson.Result),
                JsonSerializer.SerializeToElement(expected, McpCliJson.Result)).ShouldBeTrue();
        }
    }

    /// <summary>A missing or blank execution operation is a protocol argument error, never an executor internal error.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task BlankExecutionOperationsUseInvalidParametersAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version);
        foreach (string tool in new[] { "send_command", "run_query" })
        {
            foreach (Dictionary<string, object?> arguments in new[]
            {
                new Dictionary<string, object?> { ["payload"] = QueryPayload },
                new Dictionary<string, object?> { ["operation"] = "", ["payload"] = QueryPayload },
                new Dictionary<string, object?> { ["operation"] = " \t", ["payload"] = QueryPayload },
            })
            {
                McpProtocolException exception = await Should.ThrowAsync<McpProtocolException>(() => session.CallAsync(tool, arguments));
                exception.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
                exception.Message.ShouldBe("Request failed (remote): operation is required and must be non-empty.");
            }
        }

        session.Gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>JSON integer spellings that the SDK cannot bind to Int32 fail as protocol errors before execution.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task NonRepresentablePagingValuesUseInvalidParametersAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version);
        foreach (string field in new[] { "pageSize", "offset" })
        {
            foreach (string number in new[] { "2147483648", "-2147483649", "25.0", "1e20" })
            {
                var arguments = new Dictionary<string, object?>
                {
                    ["operation"] = "sample.get-item", ["payload"] = QueryPayload,
                    [field] = JsonSerializer.Deserialize<JsonElement>(number),
                };
                McpProtocolException exception = await Should.ThrowAsync<McpProtocolException>(() => session.CallAsync("run_query", arguments));
                exception.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
                exception.Message.ShouldBe($"Request failed (remote): {field} must be representable as an Int32 integer.");
                session.Gateway.ReceivedCalls().ShouldBeEmpty();
            }
        }
    }

    /// <summary>Paging arguments use the advertised property names, preventing casing aliases from bypassing validation.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task PagingArgumentAliasesUseInvalidParametersAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version);
        foreach (string field in new[] { "PageSize", "OFFSET" })
        {
            foreach (long number in new[] { 1L, (long)int.MaxValue + 1 })
            {
                var arguments = new Dictionary<string, object?>
                {
                    ["operation"] = "sample.get-item", ["payload"] = QueryPayload, [field] = number,
                };
                McpProtocolException exception = await Should.ThrowAsync<McpProtocolException>(
                    () => session.CallAsync("run_query", arguments));
                exception.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
                session.Gateway.ReceivedCalls().ShouldBeEmpty();
            }
        }

        McpProtocolException cursor = await Should.ThrowAsync<McpProtocolException>(() => session.CallAsync("run_query",
            new Dictionary<string, object?>
            {
                ["operation"] = "sample.get-item", ["payload"] = QueryPayload, ["Cursor"] = "next", ["offset"] = 0,
            }));
        cursor.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
        cursor.Message.ShouldBe("Request failed (remote): Use the exact paging argument name 'cursor'.");
        session.Gateway.ReceivedCalls().ShouldBeEmpty();

        McpProtocolException mixed = await Should.ThrowAsync<McpProtocolException>(() => session.CallAsync("run_query",
            new Dictionary<string, object?>
            {
                ["operation"] = "sample.get-item", ["payload"] = QueryPayload, ["pageSize"] = 25, ["PageSize"] = 1,
            }));
        mixed.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
        mixed.Message.ShouldBe("Request failed (remote): Use the exact paging argument name 'pageSize'.");
        session.Gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Wrong kinds, payloads, envelope arguments, offline calls and Gateway failures match Core documents.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task ExecutionRefusalsAndGatewayFailuresMatchCoreAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version);
        OperationCall[] invalid = [
            new SendCommandArguments("sample.get-item", QueryPayload),
            new RunQueryArguments("sample.create-item", CommandPayload),
            new SendCommandArguments("sample.create-item", "null"),
            new SendCommandArguments("sample.create-item", "{"),
            new SendCommandArguments("sample.create-item", CommandPayload, CorrelationId: CorrelationId.ToLowerInvariant()),
            new SendCommandArguments("sample.create-item", CommandPayload, IdempotencyKey: "invalid"),
            new SendCommandArguments("sample.create-item", CommandPayload, AggregateId: MessageId),
            new SendCommandArguments("sample.create-item", CommandPayload, Extensions: new Dictionary<string, string> { ["unknown"] = "value" }),
            new RunQueryArguments("sample.get-item", QueryPayload, PageSize: 0),
            new RunQueryArguments("sample.get-item", QueryPayload, Offset: 0, Cursor: "cursor"),
            new RunQueryArguments("sample.missing", QueryPayload),
        ];
        foreach (OperationCall arguments in invalid)
        {
            await session.AssertParityAsync(arguments);
            session.Gateway.ReceivedCalls().ShouldBeEmpty();
        }

        await using McpTestSession offline = await CreateAsync(version, Settings(hasUrl: false));
        await offline.AssertParityAsync(new SendCommandArguments("sample.create-item", CommandPayload));
        await offline.AssertParityAsync(new RunQueryArguments("sample.get-item", QueryPayload));
        offline.Gateway.ReceivedCalls().ShouldBeEmpty();
        (await offline.CallAsync("list_modules")).IsError.ShouldBe(false);

        var gatewayError = new EventStoreGatewayException(409, "Conflict", detail: "Rejected by Gateway.",
            reasonCode: "conflict", retryable: false, clientAction: "inspect", correlationId: CorrelationId, retryAfter: "30");
        session.Gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
            .Returns<Task<SubmitCommandResponse>>(_ => throw gatewayError);
        await session.AssertParityAsync(new SendCommandArguments("sample.create-item", CommandPayload, CorrelationId: CorrelationId));
        session.Gateway.ReceivedCalls().ShouldHaveSingleItem();
        session.Gateway.SubmitQueryAsync(Arg.Any<SubmitQueryRequest>(), Arg.Any<string?>(), Arg.Any<CancellationToken>())
            .Returns<Task<EventStoreQueryResult>>(_ => throw new EventStoreGatewayException(200, "Malformed response"));
        await session.AssertParityAsync(new RunQueryArguments("sample.get-item", QueryPayload));
        session.Gateway.ReceivedCalls().ShouldHaveSingleItem();
        (await session.CallAsync("list_operations", new { module = "sample" })).IsError.ShouldBe(false);
    }

    /// <summary>Read-only registration omits writes and the shared executor independently refuses direct writes.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task ReadOnlyDirectExecutionIsStillGuardedAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version, Settings(readOnly: true));
        (await session.Client.ListToolsAsync(cancellationToken: session.Token)).Select(tool => tool.Name)
            .ShouldBe(["list_modules", "list_operations", "describe_operation", "run_query"]);
        OperationOutcome result = await session.Provider.GetRequiredService<IOperationExecutor>().ExecuteAsync(
            new SendCommandArguments("sample.create-item", "{"), session.Provider.GetRequiredService<EnvelopeContext>(), session.Token);
        JsonSerializer.SerializeToElement(result.Error, McpCliJson.Result).GetRawText().ShouldBe(
            JsonSerializer.SerializeToElement(new OperationError("read_only", Message: "Command submission is disabled in read-only mode."), McpCliJson.Result).GetRawText());
        session.Gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Unexpected catalog and executor exceptions produce the exact sanitized tool document.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task BoundaryExceptionsAreSanitizedAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version, configure: (services, _) =>
        {
            ICatalog catalog = Substitute.For<ICatalog>();
            catalog.ListModulesAsync(Arg.Any<CancellationToken>()).Returns<Task<CatalogLookupResult<ModulesDocument>>>(_ => throw new InvalidOperationException("secret-token catalog"));
            catalog.ListOperationsAsync(Arg.Any<string>(), Arg.Any<string?>(), Arg.Any<CancellationToken>()).Returns<Task<CatalogLookupResult<OperationsDocument>>>(_ => throw new InvalidOperationException("secret-token catalog"));
            catalog.DescribeAsync(Arg.Any<string>(), Arg.Any<CancellationToken>()).Returns<Task<CatalogLookupResult<OperationDescriptionDocument>>>(_ => throw new InvalidOperationException("secret-token catalog"));
            services.AddSingleton(catalog);
            IOperationExecutor executor = Substitute.For<IOperationExecutor>();
            executor.ExecuteAsync(Arg.Any<OperationCall>(), Arg.Any<EnvelopeContext>(), Arg.Any<CancellationToken>(),
                Arg.Any<Func<CancellationToken, Task<OperationError?>>?>())
                .Returns<Task<OperationOutcome>>(_ => throw new InvalidOperationException("secret-token executor"));
            services.AddSingleton(executor);
        });
        foreach ((string tool, object arguments) in new (string, object)[]
        {
            ("list_modules", new { }), ("list_operations", new { module = "sample" }),
            ("describe_operation", new { operation = "sample.get-item" }),
            ("send_command", new SendCommandArguments("sample.create-item", CommandPayload)),
            ("run_query", new RunQueryArguments("sample.get-item", QueryPayload)),
        })
        {
            AssertDocument(await session.CallAsync(tool, arguments), new
            {
                error = new OperationError("internal_error", Message: "MCP tool invocation failed."),
            }, isError: true);
        }
        session.Gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Required arguments and malformed bound values fail at protocol binding before execution.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task BindingFailuresUseInvalidParametersAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(version);
        foreach ((string tool, object arguments) in new (string, object)[]
        {
            ("run_query", new { payload = QueryPayload }),
            ("send_command", new { operation = (string?)null, payload = CommandPayload }),
            ("list_operations", new { module = 1 }), ("describe_operation", new { operation = "" }),
            ("send_command", new { operation = "sample.create-item" }),
            ("run_query", new { operation = "sample.get-item", payload = new { ItemId } }),
            ("run_query", new { operation = "sample.get-item", payload = QueryPayload, pageSize = "25" }),
            ("run_query", new { operation = "sample.get-item", payload = QueryPayload, pageSize = 2.5 }),
            ("send_command", new { operation = "sample.create-item", payload = CommandPayload, extensions = new { task = 42 } }),
        })
        {
            McpProtocolException exception = await Should.ThrowAsync<McpProtocolException>(() => session.CallAsync(tool, arguments),
                $"{tool}: {JsonSerializer.Serialize(arguments)}");
            exception.ErrorCode.ShouldBe(McpErrorCode.InvalidParams);
            session.Gateway.ReceivedCalls().ShouldBeEmpty();
        }
    }

    /// <summary>
    /// Marked String identifiers enforce minLength: 1 across MCP describe, send_command, and run_query without
    /// altering envelope-bound roles or contacting the Gateway on empty values.
    /// </summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task MarkedStringIdentifierConstraintsAndEnvelopeExclusionsHoldThroughMcpAsync(string version)
    {
        await using McpTestSession session = await CreateAsync(
            version,
            configure: (services, _) => services.AddSingleton(MetadataClient(
                Hexalith.McpCli.Sample.Contracts.SampleCatalogDeclarations.Operations,
                global::Catalog.Routing.Contracts.RoutingCatalogDeclarations.Operations,
                global::Catalog.Lint.Contracts.LintCatalogDeclarations.Operations,
                global::Catalog.String.Contracts.StringCatalogDeclarations.Operations)),
            extraAssemblies: [typeof(global::Catalog.String.Contracts.Module).Assembly]);

        CallToolResult describedCommand = await session.CallAsync("describe_operation", new { operation = "string-fixture.assign-member" });
        describedCommand.IsError.ShouldBe(false);
        JsonElement commandProperties = describedCommand.StructuredContent.ShouldNotBeNull().GetProperty("schema").GetProperty("properties");
        commandProperties.GetProperty("MemberId").GetProperty("minLength").GetInt32().ShouldBe(1);
        commandProperties.GetProperty("MemberId").TryGetProperty("pattern", out _).ShouldBeFalse();
        commandProperties.GetProperty("ReferenceId").GetProperty("minLength").GetInt32().ShouldBe(1);
        commandProperties.GetProperty("ReferenceId").TryGetProperty("pattern", out _).ShouldBeFalse();
        commandProperties.GetProperty("Tenant").GetProperty("readOnly").GetBoolean().ShouldBeTrue();
        commandProperties.GetProperty("Tenant").TryGetProperty("minLength", out _).ShouldBeFalse();
        commandProperties.GetProperty("Tenant").TryGetProperty("pattern", out _).ShouldBeFalse();

        CallToolResult describedQuery = await session.CallAsync("describe_operation", new { operation = "string-fixture.required-subject" });
        describedQuery.IsError.ShouldBe(false);
        JsonElement querySchema = describedQuery.StructuredContent.ShouldNotBeNull().GetProperty("schema");
        querySchema.GetProperty("type").GetString().ShouldBe("object");
        JsonElement queryProperties = querySchema.GetProperty("properties");
        queryProperties.GetProperty("subject").GetProperty("minLength").GetInt32().ShouldBe(1);
        queryProperties.GetProperty("subject").TryGetProperty("pattern", out _).ShouldBeTrue();
        queryProperties.GetProperty("OptionalKey").GetProperty("minLength").GetInt32().ShouldBe(1);
        queryProperties.GetProperty("OptionalKey").TryGetProperty("pattern", out _).ShouldBeFalse();

        OperationCall[] emptyCalls =
        [
            new SendCommandArguments("string-fixture.assign-member", """{"GroupId":"group-1","MemberId":""}"""),
            new SendCommandArguments("string-fixture.assign-member", """{"GroupId":"group-1","MemberId":"member-1","ReferenceId":""}"""),
            new RunQueryArguments("string-fixture.required-subject", """{"subject":"subject-1","OptionalKey":""}"""),
            new RunQueryArguments("string-fixture.required-subject", """{"subject":""}"""),
        ];
        foreach (OperationCall call in emptyCalls)
        {
            JsonElement refusal = await session.AssertParityAsync(call);
            refusal.GetProperty("error").GetProperty("code").GetString().ShouldBe("validation_failed");
            session.Gateway.ReceivedCalls().ShouldBeEmpty();
        }

        JsonElement acceptedCommand = await session.AssertParityAsync(
            new SendCommandArguments("string-fixture.assign-member", """{"GroupId":"group-1","MemberId":" "}""", CorrelationId: CorrelationId));
        acceptedCommand.GetProperty("status").GetString().ShouldBe("accepted");
        session.Gateway.ReceivedCalls().ShouldHaveSingleItem();

        JsonElement acceptedQuery = await session.AssertParityAsync(
            new RunQueryArguments("string-fixture.required-subject", """{"subject":"subject-1","OptionalKey":null}"""));
        acceptedQuery.GetProperty("operation").GetString().ShouldBe("string-fixture.required-subject");
        session.Gateway.ReceivedCalls().ShouldHaveSingleItem();
    }
}
