using System.Reflection;
using System.Reflection.Emit;
using System.Text.Json;
using System.Text.Json.Nodes;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Queries;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Execution;
using Json.Schema;
using Microsoft.Extensions.DependencyInjection;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;
using NSubstitute;
using Shouldly;
using static Hexalith.McpCli.Mcp.Tests.McpTestSession;

namespace Hexalith.McpCli.Mcp.Tests;

/// <summary>Checks canonical scope behavior and advertised result schemas through both MCP protocols.</summary>
public sealed class PlatformScopeProtocolTests
{
    /// <summary>Session and per-call reserved tenants return the complete public error through both protocols.</summary>
    [Theory]
    [InlineData("2025-06-18", false, false)]
    [InlineData("2025-06-18", false, true)]
    [InlineData("2025-06-18", true, false)]
    [InlineData("2025-06-18", true, true)]
    [InlineData("2026-07-28", false, false)]
    [InlineData("2026-07-28", false, true)]
    [InlineData("2026-07-28", true, false)]
    [InlineData("2026-07-28", true, true)]
    public async Task ReservedSystemTenantIsRefusedWithoutSubmissionAsync(string version, bool command, bool fromSession)
    {
        await using McpTestSession session = await CreateAsync(version, Settings(fromSession ? "SyStEm" : null));
        string operation = command ? "routing-fixture.envelope-item" : "routing-fixture.get-http2-status";
        string toolName = command ? "send_command" : "run_query";
        string? tenant = fromSession ? null : "SyStEm";
        OperationCall call = command
            ? new SendCommandArguments(operation, QueryPayload, Tenant: tenant, CorrelationId: CorrelationId, IdempotencyKey: Key)
            : new RunQueryArguments(operation, "{}", Tenant: tenant, AggregateId: ItemId);
        CallToolResult result = await session.CallAsync(toolName, call);
        AssertDocument(result, new
        {
            error = new
            {
                code = "validation_failed",
                operation,
                violations = new[] { new { path = "/tenant", message = "The public tenant 'system' is reserved." } },
            },
        }, isError: true);
        IList<McpClientTool> tools = await session.Client.ListToolsAsync(cancellationToken: session.Token);
        AssertSchema(result, tools.Single(tool => tool.Name == toolName), isError: true);
        session.Gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Describe and execution retain the declared scope over unrelated session tenants.</summary>
    [Theory]
    [InlineData("2025-06-18")]
    [InlineData("2026-07-28")]
    public async Task DescribeSendAndQueryPreserveDeclaredScopeAsync(string version)
    {
        Assembly commandFixture = CreatePlatformScopeCommandAssembly();
        await using McpTestSession session = await CreateAsync(version,
            configure: (services, _) => services.AddSingleton(MetadataClient(
                global::Catalog.Routing.Contracts.RoutingCatalogDeclarations.Operations,
                PlatformScopeCommandDeclarations.Operations)),
            extraAssemblies: [commandFixture]);
        IList<McpClientTool> tools = await session.Client.ListToolsAsync(cancellationToken: session.Token);
        foreach (bool command in new[] { false, true })
        {
            string operation = command ? "scope-probe.apply" : "routing-fixture.items-list";
            CallToolResult described = await session.CallAsync("describe_operation", new { operation });
            JsonElement description = AssertSchema(described, tools.Single(tool => tool.Name == "describe_operation"));
            JsonElement envelope = description.GetProperty("envelope");
            envelope.GetProperty("platformScope").GetString().ShouldBe("platform:routing");
            envelope.TryGetProperty("fixedTenant", out _).ShouldBeFalse();
            envelope.GetProperty("arguments").EnumerateArray().Select(item => item.GetString()).ShouldNotContain("tenant");
            JsonNode malformed = JsonNode.Parse(description.GetRawText())!;
            malformed["envelope"]!["platformScope"] = 42;
            JsonSchema.FromText(tools.Single(tool => tool.Name == "describe_operation").ProtocolTool.OutputSchema!.Value.GetRawText())
                .Evaluate(JsonSerializer.SerializeToElement(malformed)).IsValid.ShouldBeFalse();

            foreach (string? supplied in new string?[] { null, "platform:routing" })
            {
                session.Gateway.ClearReceivedCalls();
                string toolName = command ? "send_command" : "run_query";
                OperationCall call = command
                    ? new SendCommandArguments(operation, QueryPayload, Tenant: supplied)
                    : new RunQueryArguments(operation, "{}", Tenant: supplied, AggregateId: ItemId);
                CallToolResult result = await session.CallAsync(toolName, call);
                AssertSchema(result, tools.Single(tool => tool.Name == toolName)).GetProperty("tenant").GetString()
                    .ShouldBe("platform:routing");
                object request = session.Gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]!;
                if (command)
                {
                    SubmitCommandRequest sent = request.ShouldBeOfType<SubmitCommandRequest>();
                    sent.Tenant.ShouldBe("platform:routing");
                    sent.Domain.ShouldBe("routing");
                    sent.AggregateId.ShouldBe(ItemId);
                    sent.CommandType.ShouldBe("apply-scope");
                }
                else
                {
                    SubmitQueryRequest sent = request.ShouldBeOfType<SubmitQueryRequest>();
                    sent.Tenant.ShouldBe("platform:routing");
                    sent.Domain.ShouldBe("routing");
                    sent.AggregateId.ShouldBe(ItemId);
                    sent.QueryType.ShouldBe("list-items-wire");
                    sent.ProjectionType.ShouldBe("routing-items");
                }
            }
        }
    }

    /// <summary>Conflicting command and query scope input is rejected before gateway submission.</summary>
    [Theory]
    [InlineData("2025-06-18", false, "platform:other")]
    [InlineData("2025-06-18", true, "platform:other")]
    [InlineData("2026-07-28", false, "platform:other")]
    [InlineData("2026-07-28", true, "platform:other")]
    [InlineData("2025-06-18", false, "Platform:routing")]
    [InlineData("2025-06-18", true, "Platform:routing")]
    [InlineData("2026-07-28", false, "Platform:routing")]
    [InlineData("2026-07-28", true, "Platform:routing")]
    [InlineData("2025-06-18", false, "platform:Routing")]
    [InlineData("2025-06-18", true, "platform:Routing")]
    [InlineData("2026-07-28", false, "platform:Routing")]
    [InlineData("2026-07-28", true, "platform:Routing")]
    [InlineData("2025-06-18", false, "PLATFORM:ROUTING")]
    [InlineData("2025-06-18", true, "PLATFORM:ROUTING")]
    [InlineData("2026-07-28", false, "PLATFORM:ROUTING")]
    [InlineData("2026-07-28", true, "PLATFORM:ROUTING")]
    public async Task ConflictingPerCallScopeIsRefusedAsync(string version, bool command, string suppliedScope)
    {
        await using McpTestSession session = await CreateAsync(version);
        string toolName = command ? "send_command" : "run_query";
        string operation = command ? "routing-fixture.colon-wire" : "routing-fixture.items-list";
        OperationCall call = command
            ? new SendCommandArguments(operation, QueryPayload, Tenant: suppliedScope)
            : new RunQueryArguments(operation, "{}", Tenant: suppliedScope);
        IList<McpClientTool> tools = await session.Client.ListToolsAsync(cancellationToken: session.Token);
        CallToolResult result = await session.CallAsync(toolName, call);
        AssertDocument(result, new
        {
            error = new
            {
                code = "validation_failed",
                operation,
                violations = new[] { new { path = "/tenant", message = "The per-call tenant disagrees with the operation's platform scope." } },
            },
        }, isError: true);
        AssertSchema(result, tools.Single(tool => tool.Name == toolName), isError: true);
        session.Gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Mixed-case public tenant input works with a matching lowercase session or no session.</summary>
    [Theory]
    [InlineData("2025-06-18", "acme", false)]
    [InlineData("2025-06-18", "acme", true)]
    [InlineData("2025-06-18", null, false)]
    [InlineData("2025-06-18", null, true)]
    [InlineData("2026-07-28", "acme", false)]
    [InlineData("2026-07-28", "acme", true)]
    [InlineData("2026-07-28", null, false)]
    [InlineData("2026-07-28", null, true)]
    public async Task MixedCasePublicTenantIsForwardedCanonicallyAsync(string version, string? sessionTenant, bool command)
    {
        await using McpTestSession session = await CreateAsync(version, Settings(sessionTenant));
        OperationCall call = command
            ? new SendCommandArguments("routing-fixture.envelope-item", QueryPayload, Tenant: "AcMe",
                CorrelationId: CorrelationId, IdempotencyKey: Key)
            : new RunQueryArguments("routing-fixture.get-http2-status", "{}", Tenant: "AcMe", AggregateId: ItemId);
        string toolName = command ? "send_command" : "run_query";
        IList<McpClientTool> tools = await session.Client.ListToolsAsync(cancellationToken: session.Token);
        AssertSchema(await session.CallAsync(toolName, call), tools.Single(tool => tool.Name == toolName))
            .GetProperty("tenant").GetString().ShouldBe("acme");
        object request = session.Gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]!;
        if (command)
        {
            SubmitCommandRequest sent = request.ShouldBeOfType<SubmitCommandRequest>();
            sent.Tenant.ShouldBe("acme");
            sent.Payload.GetProperty("tenant/~").GetString().ShouldBe("acme");
        }
        else
        {
            request.ShouldBeOfType<SubmitQueryRequest>().Tenant.ShouldBe("acme");
        }
    }

    private static JsonElement AssertSchema(CallToolResult result, McpClientTool tool, bool isError = false)
    {
        result.IsError.ShouldBe(isError);
        JsonElement actual = result.StructuredContent.ShouldNotBeNull();
        JsonSchema schema = JsonSchema.FromText(tool.ProtocolTool.OutputSchema.ShouldNotBeNull().GetRawText());
        schema.Evaluate(actual).IsValid.ShouldBeTrue(actual.GetRawText());
        JsonNode extra = JsonNode.Parse(actual.GetRawText())!;
        extra["unexpectedDocumentMember"] = true;
        schema.Evaluate(JsonSerializer.SerializeToElement(extra)).IsValid.ShouldBeFalse();
        using JsonDocument text = JsonDocument.Parse(result.Content.ShouldHaveSingleItem().ShouldBeOfType<TextContentBlock>().Text);
        JsonElement.DeepEquals(text.RootElement, actual).ShouldBeTrue();
        return actual;
    }

    private static Assembly CreatePlatformScopeCommandAssembly()
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("McpPlatformScopeCommandProbe" + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        assembly.SetCustomAttribute(new CustomAttributeBuilder(typeof(HexalithModuleAttribute).GetConstructor(
            [typeof(string), typeof(string), typeof(IdentifierKind)])!,
            ["scope-probe", "Isolated platform-scope command fixture.", IdentifierKind.Ulid]));
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(RouteCatalogDeclarationSourceAttribute).GetConstructor([typeof(Type)])!,
            [typeof(PlatformScopeCommandDeclarations)]));
        TypeBuilder type = assembly.DefineDynamicModule("probe").DefineType("ApplyScopeCommand", TypeAttributes.Public);
        _ = type.DefineDefaultConstructor(MethodAttributes.Public);
        FieldBuilder field = type.DefineField("_itemId", typeof(string), FieldAttributes.Private);
        PropertyBuilder property = type.DefineProperty("ItemId", PropertyAttributes.None, typeof(string), null);
        MethodBuilder getter = type.DefineMethod("get_ItemId", MethodAttributes.Public | MethodAttributes.SpecialName,
            typeof(string), Type.EmptyTypes);
        ILGenerator get = getter.GetILGenerator();
        get.Emit(OpCodes.Ldarg_0);
        get.Emit(OpCodes.Ldfld, field);
        get.Emit(OpCodes.Ret);
        MethodBuilder setter = type.DefineMethod("set_ItemId", MethodAttributes.Public | MethodAttributes.SpecialName,
            typeof(void), [typeof(string)]);
        ILGenerator set = setter.GetILGenerator();
        set.Emit(OpCodes.Ldarg_0);
        set.Emit(OpCodes.Ldarg_1);
        set.Emit(OpCodes.Stfld, field);
        set.Emit(OpCodes.Ret);
        property.SetGetMethod(getter);
        property.SetSetMethod(setter);
        string[] names = ["Name", "Domain", "WireType", "AggregateIdProperty", "PlatformScope"];
        type.SetCustomAttribute(new CustomAttributeBuilder(typeof(HexalithCommandAttribute).GetConstructor([typeof(string)])!,
            ["Apply the isolated platform-scoped command."], names.Select(name => typeof(HexalithCommandAttribute).GetProperty(name)!).ToArray(),
            ["apply", "routing", "apply-scope", "ItemId", "platform:routing"]));
        _ = type.CreateType();
        return assembly;
    }

    private static class PlatformScopeCommandDeclarations
    {
        private static readonly JsonElement EmptyObject = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();

        public static IReadOnlyList<RouteOperationContract> Operations { get; } =
        [
            Create(),
        ];

        private static RouteOperationContract Create()
        {
            var raw = new RouteOperationContract("scope-probe-apply", "v1", "public", "agent-eligible",
                EmptyObject, EmptyObject, new string('0', 64), "command", "routing", "apply-scope");
            return raw with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(raw) };
        }
    }
}
