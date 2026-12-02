using System.Reflection;
using System.Reflection.Emit;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Settings;
using Shouldly;
using static Hexalith.McpCli.Cli.Tests.QueryCliHarness;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Exercises declared platform scopes through the built CLI verbs.</summary>
public sealed class PlatformScopeCommandTests
{
    private const string ItemId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";

    /// <summary>Reserved public tenant input returns the full CLI refusal without submitting either operation.</summary>
    [Theory]
    [InlineData(false, "system")]
    [InlineData(false, "SyStEm")]
    [InlineData(true, "system")]
    [InlineData(true, "SyStEm")]
    public async Task ReservedSystemTenantExitsTwoWithoutRequestsAsync(bool command, string tenant)
    {
        await using var harness = new QueryCliHarness(commandResponse: command);
        string operation = command ? "routing-fixture.envelope-item" : "routing-fixture.get-http2-status";
        string[] arguments = command
            ? ["send", operation, "--payload", JsonSerializer.Serialize(new { ItemId }), "--tenant", tenant,
                "--correlation-id", "01J9MZHXT3RKM0VWXRXGSJDATK",
                "--idempotency-key", "01J9MZHXT3RKM0VWXRXGSJDATN"]
            : ["query", operation, "--payload", "{}", "--aggregate-id", ItemId, "--tenant", tenant];
        (int exit, string output, string error) = await harness.InvokeAsync(arguments);

        exit.ShouldBe(2, output + error);
        AssertJson(output, JsonSerializer.Serialize(new
        {
            error = new
            {
                code = "validation_failed",
                operation,
                violations = new[] { new { path = "/tenant", message = "The public tenant 'system' is reserved." } },
            },
        }));
        AssertDiagnostics(error);
        error.ShouldNotContain("System.Net.Http");
        harness.Calls.ShouldBe(0);
    }

    /// <summary>Describe shows the fixed scope and omits the tenant argument.</summary>
    [Fact]
    public async Task DescribeReportsPlatformScopeAsync()
    {
        await using var harness = new QueryCliHarness();
        (int exit, string output, string error) = await harness.InvokeAsync(
            ["describe", "routing-fixture.items-list"], withUrl: false);

        exit.ShouldBe(0, output + error);
        using JsonDocument document = JsonDocument.Parse(output);
        JsonElement envelope = document.RootElement.GetProperty("envelope");
        envelope.GetProperty("platformScope").GetString().ShouldBe("platform:routing");
        envelope.GetProperty("aggregateIdRequired").GetBoolean().ShouldBeFalse();
        envelope.GetProperty("arguments").EnumerateArray().Select(item => item.GetString()).ShouldNotContain("tenant");
        harness.Calls.ShouldBe(0);
    }

    /// <summary>Query uses its declared scope and default aggregate, and accepts a valid explicit aggregate.</summary>
    [Theory]
    [InlineData(null, ItemId)]
    [InlineData("01ARZ3NDEKTSV4RRFFQ69G5FAW", "01ARZ3NDEKTSV4RRFFQ69G5FAW")]
    public async Task QueryUsesDeclaredPlatformScopeAsync(string? explicitId, string expectedId)
    {
        await using var harness = new QueryCliHarness();
        string[] arguments = ["query", "routing-fixture.items-list", "--payload", "{}", "--tenant", "session-tenant"];
        if (explicitId is not null)
        {
            arguments = [.. arguments, "--aggregate-id", explicitId];
        }

        (int exit, string output, string error) = await harness.InvokeAsync(arguments);

        exit.ShouldBe(0, output + error);
        harness.AssertRequest(JsonSerializer.Serialize(new
        {
            tenant = "platform:routing",
            domain = "routing",
            aggregateId = expectedId,
            queryType = "list-items-wire",
            projectionType = "routing-items",
            payload = new { },
        }));
        AssertJson(output, """{"operation":"routing-fixture.items-list","tenant":"platform:routing","document":{"items":[]}}""");
    }

    /// <summary>A malformed explicit ID fails before the Gateway even when a valid default exists.</summary>
    [Fact]
    public async Task InvalidExplicitIdDoesNotFallBackToDefaultAsync()
    {
        await using var harness = new QueryCliHarness();
        const string operation = "routing-fixture.items-list";
        (int exit, string output, string error) = await harness.InvokeAsync(
            ["query", operation, "--payload", "{}", "--aggregate-id", "01arz3ndektsv4rrffq69g5fav"]);

        exit.ShouldBe(2, output + error);
        AssertJson(output, JsonSerializer.Serialize(new
        {
            error = new
            {
                code = "validation_failed",
                operation,
                violations = new[] { new { path = "/aggregateId", message = "The aggregate identifier does not match the module and Gateway rules." } },
            },
        }));
        AssertDiagnostics(error);
        error.ShouldNotContain("System.Net.Http");
        harness.Calls.ShouldBe(0);
    }

    /// <summary>Send uses its declared scope despite an unrelated session tenant.</summary>
    [Fact]
    public async Task SendUsesDeclaredPlatformScopeAsync()
    {
        Assembly assembly = BuildPlatformScopeCommandAssembly();
        string catalogJson = ScriptedGateway.BuildCatalogJson([assembly]);
        string directory = Directory.CreateTempSubdirectory("mcpcli-scope-send-").FullName;
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand, catalogJson));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            HeadResult cli = await BothHeads.InvokeCliAsync(
                store,
                () => [assembly],
                new Dictionary<string, string?>(),
                ["send", "scope-probe.apply", "--payload", JsonSerializer.Serialize(new { ItemId }),
                    "--tenant", "session-tenant", "--gateway", gateway.Url,
                    "--issuer", "http://127.0.0.1:18080/realms/hexalith", "--audience", "hexalith-eventstore",
                    "--token-source", TokenSourceKinds.LoopbackToken, "--token", "scope-token"]);

            cli.Exit.ShouldBe(0, cli.AllChannels);
            using JsonDocument document = JsonDocument.Parse(cli.Document);
            document.RootElement.GetProperty("tenant").GetString().ShouldBe("platform:routing");
            document.RootElement.GetProperty("status").GetString().ShouldBe("accepted");
            GatewayRequest post = gateway.PostRequests.ShouldHaveSingleItem();
            using JsonDocument requestDocument = JsonDocument.Parse(post.Body);
            JsonElement request = requestDocument.RootElement;
            request.GetProperty("tenant").GetString().ShouldBe("platform:routing");
            request.GetProperty("domain").GetString().ShouldBe("routing");
            request.GetProperty("aggregateId").GetString().ShouldBe(ItemId);
            request.GetProperty("commandType").GetString().ShouldBe("apply-scope");
            AssertJson(request.GetProperty("payload").GetRawText(), JsonSerializer.Serialize(new { ItemId }));
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    private static Assembly BuildPlatformScopeCommandAssembly()
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("ScopeProbe.Cli.Contracts." + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        assembly.SetCustomAttribute(new CustomAttributeBuilder(typeof(HexalithModuleAttribute).GetConstructor(
            [typeof(string), typeof(string), typeof(IdentifierKind)])!,
            ["scope-probe", "Isolated platform-scope command fixture.", IdentifierKind.Ulid]));
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(RouteCatalogDeclarationSourceAttribute).GetConstructor([typeof(Type)])!,
            [typeof(ScopeProbeCommandDeclarations)]));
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

    public static class ScopeProbeCommandDeclarations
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
