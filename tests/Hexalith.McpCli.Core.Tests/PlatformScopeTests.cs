using System.Reflection;
using System.Reflection.Emit;
using System.Text.Json;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Queries;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using NSubstitute;
using Shouldly;
using Routing = global::Catalog.Routing.Contracts;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Checks declared platform scopes without changing ordinary tenant selection.</summary>
public sealed class PlatformScopeTests
{
    private const string ItemId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";

    /// <summary>Discovery identifies platform operations and keeps ordinary tenant inputs visible.</summary>
    [Fact]
    public async Task DiscoveryShowsOnlyDeclaredPlatformScopes()
    {
        var provider = Provider();
        ICatalog catalog = new CatalogService(provider, new ExecutionAvailability(false, false), strict: false);

        foreach (string name in new[] { "routing-fixture.colon-wire", "routing-fixture.items-list" })
        {
            OperationDescriptionDocument description = (await catalog.DescribeAsync(name, TestContext.Current.CancellationToken)).Document.ShouldNotBeNull();
            OperationEnvelopeDocument envelope = description.Envelope.ShouldNotBeNull();
            envelope.PlatformScope.ShouldBe("platform:routing");
            envelope.FixedTenant.ShouldBeNull();
            envelope.Arguments.ShouldNotContain("tenant");
            JsonElement json = JsonSerializer.SerializeToElement(description, McpCliJson.Result);
            json.GetProperty("envelope").GetProperty("platformScope").GetString().ShouldBe("platform:routing");
            json.GetProperty("envelope").TryGetProperty("fixedTenant", out _).ShouldBeFalse();
        }

        OperationEnvelopeDocument ordinary = (await catalog.DescribeAsync("routing-fixture.get-http2-status", TestContext.Current.CancellationToken))
            .Document.ShouldNotBeNull().Envelope.ShouldNotBeNull();
        ordinary.PlatformScope.ShouldBeNull();
        ordinary.Arguments.ShouldContain("tenant");
    }

    /// <summary>A declared query scope wins over a session tenant and reaches the gateway unchanged.</summary>
    [Theory]
    [InlineData(null)]
    [InlineData("platform:routing")]
    public async Task QueryForwardsDeclaredPlatformScopeAsync(string? callScope)
    {
        IEventStoreGatewayClient gateway = Gateway();
        OperationOutcome outcome = await Executor(gateway).ExecuteAsync(
            new RunQueryArguments("routing-fixture.items-list", "{}", Tenant: callScope, AggregateId: ItemId), Context("\u212Aelvin"),
            TestContext.Current.CancellationToken);

        outcome.Error.ShouldBeNull();
        outcome.Document.ShouldBeOfType<Hexalith.McpCli.Core.Execution.QueryResult>()
            .Tenant.ShouldBe("platform:routing");
        gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]
            .ShouldBeOfType<SubmitQueryRequest>().Tenant.ShouldBe("platform:routing");
    }

    /// <summary>A declared command scope wins over a session tenant and reaches the gateway unchanged.</summary>
    [Theory]
    [InlineData(null)]
    [InlineData("platform:routing")]
    public async Task CommandForwardsDeclaredPlatformScopeAsync(string? callScope)
    {
        Assembly fixture = CommandScopeFixture();
        var provider = new CatalogProvider(() => [fixture], new RecordingLogger<CatalogProvider>());
        IEventStoreGatewayClient gateway = Gateway();
        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false,
            TestCatalogMetadata.FromAssemblies([fixture]));
        OperationOutcome outcome = await executor.ExecuteAsync(
            new SendCommandArguments("scope-probe.apply", $$"""{"ItemId":"{{ItemId}}"}""", Tenant: callScope),
            Context("\u212Aelvin"), TestContext.Current.CancellationToken);

        outcome.Error.ShouldBeNull();
        outcome.Document.ShouldBeOfType<CommandResult>().Tenant.ShouldBe("platform:routing");
        gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]
            .ShouldBeOfType<SubmitCommandRequest>().Tenant.ShouldBe("platform:routing");
    }

    /// <summary>Uppercase ASCII is canonicalized before the override check and tenant selection.</summary>
    [Theory]
    [InlineData("AcMe", null, false, "acme")]
    [InlineData(null, "AcMe", false, "acme")]
    [InlineData("AcMe", "ACME", false, "acme")]
    [InlineData("AcMe", "OtHeR", true, "other")]
    public async Task PublicTenantIsCanonicalizedBeforeOverrideCheckAsync(string? sessionTenant, string? callTenant,
        bool allowOverride, string expectedTenant)
    {
        IEventStoreGatewayClient gateway = Gateway();
        OperationOutcome outcome = await Executor(gateway).ExecuteAsync(
            new RunQueryArguments("routing-fixture.get-http2-status", "{}", Tenant: callTenant, AggregateId: ItemId),
            Context(sessionTenant) with { AllowTenantOverride = allowOverride }, TestContext.Current.CancellationToken);

        outcome.Error.ShouldBeNull();
        gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]
            .ShouldBeOfType<SubmitQueryRequest>().Tenant.ShouldBe(expectedTenant);
    }

    /// <summary>Both public inputs must be ASCII before either participates in tenant selection.</summary>
    [Theory]
    [InlineData("\u212Aelvin", null, false)]
    [InlineData(null, "\u212Aelvin", false)]
    [InlineData("kelvin", "\u212Aelvin", false)]
    [InlineData("acme", "\u212Aelvin", false)]
    [InlineData("acme", "\u212Aelvin", true)]
    [InlineData("\u212Aelvin", "kelvin", false)]
    [InlineData("\u212Aelvin", "acme", false)]
    [InlineData("\u212Aelvin", "kelvin", true)]
    [InlineData("\u212Aelvin", "acme", true)]
    [InlineData("caf\u00E9", "acme", true)]
    public async Task NonAsciiPublicTenantFailsBeforeOverrideAsync(string? sessionTenant, string? callTenant, bool allowOverride)
    {
        const string operation = "routing-fixture.get-http2-status";
        IEventStoreGatewayClient gateway = Gateway();

        OperationOutcome outcome = await Executor(gateway).ExecuteAsync(
            new RunQueryArguments(operation, "{}", Tenant: callTenant, AggregateId: ItemId),
            Context(sessionTenant) with { AllowTenantOverride = allowOverride }, TestContext.Current.CancellationToken);

        AssertTenantRefusal(outcome, operation, "The tenant does not match the Gateway tenant pattern.");
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Read-only refusal and payload parsing precede the non-ASCII tenant check for direct callers.</summary>
    /// <param name="tenant">The non-ASCII session tenant.</param>
    [Theory]
    [InlineData("\u212Aelvin")]
    [InlineData("\u00A0")]
    public async Task EarlierFailuresPrecedeNonAsciiTenantAsync(string tenant)
    {
        IEventStoreGatewayClient gateway = Gateway();
        var readOnly = new OperationExecutor(Provider(), new ExecutionAvailability(true, true), gateway, strict: false);
        OperationOutcome refused = await readOnly.ExecuteAsync(
            new SendCommandArguments("routing-fixture.renamed-aggregate", $$"""{"aggregate/~id":"{{ItemId}}"}"""), Context(tenant),
            TestContext.Current.CancellationToken);
        refused.Document.ShouldBeNull();
        refused.Error.ShouldNotBeNull().ShouldBe(new OperationError("read_only",
            Message: "Command submission is disabled in read-only mode."));

        foreach (OperationCall call in new OperationCall[]
        {
            new SendCommandArguments("routing-fixture.renamed-aggregate", "{"),
            new RunQueryArguments("routing-fixture.get-http2-status", "{", AggregateId: ItemId),
        })
        {
            OperationOutcome malformed = await Executor(gateway).ExecuteAsync(call, Context(tenant), TestContext.Current.CancellationToken);
            AssertValidationFailure(malformed, call.Operation, "/", "The payload must be valid JSON without duplicate properties.");
        }

        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Conflicting per-call scopes are refused before any gateway call.</summary>
    [Theory]
    [InlineData("routing-fixture.items-list", "other-tenant")]
    [InlineData("routing-fixture.items-list", "platform:other")]
    [InlineData("routing-fixture.colon-wire", "system")]
    [InlineData("routing-fixture.items-list", "Platform:routing")]
    [InlineData("routing-fixture.items-list", "platform:Routing")]
    [InlineData("routing-fixture.items-list", "PLATFORM:ROUTING")]
    [InlineData("routing-fixture.items-list", "\u212Aelvin")]
    [InlineData("routing-fixture.colon-wire", "Platform:routing")]
    [InlineData("routing-fixture.colon-wire", "platform:Routing")]
    [InlineData("routing-fixture.colon-wire", "PLATFORM:ROUTING")]
    public async Task PlatformScopeConflictIsRefusedAsync(string operation, string suppliedScope)
    {
        IEventStoreGatewayClient gateway = Gateway();
        OperationCall call = operation.EndsWith("items-list", StringComparison.Ordinal)
            ? new RunQueryArguments(operation, "{}", Tenant: suppliedScope)
            : new SendCommandArguments(operation, $$"""{"ItemId":"{{ItemId}}"}""", Tenant: suppliedScope);

        OperationOutcome outcome = await Executor(gateway).ExecuteAsync(call, Context("\u212Aelvin"),
            TestContext.Current.CancellationToken);

        AssertTenantRefusal(outcome, operation, "The per-call tenant disagrees with the operation's platform scope.");
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Public system is refused for variable-scope operations before gateway submission.</summary>
    [Theory]
    [InlineData(null, "system")]
    [InlineData("system", null)]
    [InlineData(null, "System")]
    [InlineData("SYSTEM", null)]
    public async Task PublicSystemIsRefusedAsync(string? sessionTenant, string? callTenant)
    {
        const string operation = "routing-fixture.get-http2-status";
        IEventStoreGatewayClient gateway = Gateway();
        OperationOutcome outcome = await Executor(gateway).ExecuteAsync(
            new RunQueryArguments(operation, "{}", Tenant: callTenant, AggregateId: ItemId),
            Context(sessionTenant), TestContext.Current.CancellationToken);

        AssertTenantRefusal(outcome, operation, "The public tenant 'system' is reserved.");
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Malformed and module-conflicting declarations are excluded from the catalog.</summary>
    [Theory]
    [InlineData("platform:Upper", null)]
    [InlineData("platform:", null)]
    [InlineData("platform:double--dash", null)]
    [InlineData("platform:-routing", null)]
    [InlineData("platform:routing-", null)]
    [InlineData("platform:rou_ting", null)]
    [InlineData("platform:a:b", null)]
    [InlineData("other-tenant", null)]
    [InlineData("platform:routing", "fixed-tenant")]
    public void InvalidPlatformDeclarationIsExcluded(string scope, string? moduleFixedTenant)
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("PlatformScopeProbe" + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        ConstructorInfo moduleConstructor = typeof(HexalithModuleAttribute).GetConstructor(
            [typeof(string), typeof(string), typeof(IdentifierKind)])!;
        assembly.SetCustomAttribute(new CustomAttributeBuilder(moduleConstructor,
            ["scope-probe", "Platform scope validation probe.", IdentifierKind.String],
            [typeof(HexalithModuleAttribute).GetProperty(nameof(HexalithModuleAttribute.FixedTenant))!],
            [moduleFixedTenant]));
        TypeBuilder type = assembly.DefineDynamicModule("probe").DefineType("ProbeQuery", TypeAttributes.Public);
        ConstructorInfo queryConstructor = typeof(HexalithQueryAttribute).GetConstructor([typeof(string)])!;
        type.SetCustomAttribute(new CustomAttributeBuilder(queryConstructor, ["Probe invalid platform scope."],
            [typeof(HexalithQueryAttribute).GetProperty(nameof(HexalithQueryAttribute.PlatformScope))!],
            [scope]));
        _ = type.CreateType();

        CatalogSnapshot catalog = CatalogBuilder.Build([assembly]);

        catalog.Modules.Single().Operations.ShouldBeEmpty();
        catalog.Diagnostics.ShouldContain(diagnostic => diagnostic.Category == "invalid_routing_value"
            && diagnostic.TypeName == "ProbeQuery" && diagnostic.Message.Contains("PlatformScope", StringComparison.Ordinal));
    }

    /// <summary>A platform scope fills an omitted tenant property and rejects a conflicting payload.</summary>
    [Theory]
    [InlineData(null, false)]
    [InlineData("platform:routing", false)]
    [InlineData("platform:other", true)]
    public async Task PlatformScopeControlsMappedPayloadTenantAsync(string? suppliedTenant, bool refused)
    {
        Assembly fixture = TenantPropertyFixture();
        var provider = new CatalogProvider(() => [fixture], new RecordingLogger<CatalogProvider>());
        IEventStoreGatewayClient gateway = Gateway();
        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false,
            TestCatalogMetadata.FromAssemblies([fixture]));
        string payload = suppliedTenant is null ? "{}" : JsonSerializer.Serialize(new { Tenant = suppliedTenant });

        OperationOutcome outcome = await executor.ExecuteAsync(new RunQueryArguments("scope-probe.inspect", payload),
            Context("unrelated-session"), TestContext.Current.CancellationToken);

        if (refused)
        {
            outcome.Error.ShouldNotBeNull().Violations.ShouldNotBeNull().ShouldHaveSingleItem().Path.ShouldBe("/Tenant");
            gateway.ReceivedCalls().ShouldBeEmpty();
            return;
        }

        outcome.Error.ShouldBeNull();
        SubmitQueryRequest request = gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]
            .ShouldBeOfType<SubmitQueryRequest>();
        request.Tenant.ShouldBe("platform:routing");
        request.Payload.ShouldNotBeNull().GetProperty("Tenant").GetString().ShouldBe("platform:routing");
    }

    /// <summary>Legacy fixed-system declarations still forward their exact historical scope.</summary>
    [Fact]
    public async Task LegacyFixedSystemRemainsUnchangedAsync()
    {
        Assembly fixture = TenantPropertyFixture(platformScope: null, fixedTenant: "system");
        var provider = new CatalogProvider(() => [fixture], new RecordingLogger<CatalogProvider>());
        IEventStoreGatewayClient gateway = Gateway();
        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false,
            TestCatalogMetadata.FromAssemblies([fixture]));

        OperationOutcome outcome = await executor.ExecuteAsync(new RunQueryArguments("scope-probe.inspect", "{}"),
            Context("unrelated-session"), TestContext.Current.CancellationToken);

        outcome.Error.ShouldBeNull();
        gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]
            .ShouldBeOfType<SubmitQueryRequest>().Tenant.ShouldBe("system");
    }

    /// <summary>A fixed module tenant accepts only its exact per-call value; case variants never reach the gateway.</summary>
    [Theory]
    [InlineData("fixed-tenant", null, false)]
    [InlineData("fixed-tenant", "fixed-tenant", false)]
    [InlineData("fixed-tenant", "Fixed-Tenant", true)]
    [InlineData("fixed-tenant", "FIXED-TENANT", true)]
    [InlineData("fixed-tenant", "\u212Aelvin", true)]
    [InlineData("system", "system", false)]
    [InlineData("system", "System", true)]
    [InlineData("system", "SYSTEM", true)]
    public async Task FixedTenantRequiresExactPerCallValueAsync(string fixedTenant, string? callTenant, bool refused)
    {
        Assembly fixture = TenantPropertyFixture(platformScope: null, fixedTenant: fixedTenant);
        var provider = new CatalogProvider(() => [fixture], new RecordingLogger<CatalogProvider>());
        IEventStoreGatewayClient gateway = Gateway();
        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false,
            TestCatalogMetadata.FromAssemblies([fixture]));

        const string operation = "scope-probe.inspect";
        OperationOutcome outcome = await executor.ExecuteAsync(
            new RunQueryArguments(operation, "{}", Tenant: callTenant), Context("\u212Aelvin"),
            TestContext.Current.CancellationToken);

        if (!refused)
        {
            outcome.Error.ShouldBeNull();
            gateway.ReceivedCalls().ShouldHaveSingleItem().GetArguments()[0]
                .ShouldBeOfType<SubmitQueryRequest>().Tenant.ShouldBe(fixedTenant);
            return;
        }

        AssertTenantRefusal(outcome, operation, "The per-call tenant disagrees with the module's fixed tenant.");
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    private static void AssertTenantRefusal(OperationOutcome outcome, string operation, string message)
        => AssertValidationFailure(outcome, operation, "/tenant", message);

    private static void AssertValidationFailure(OperationOutcome outcome, string operation, string path, string message)
    {
        outcome.Document.ShouldBeNull();
        JsonElement actual = JsonSerializer.SerializeToElement(new { error = outcome.Error }, McpCliJson.Result);
        JsonElement expected = JsonSerializer.SerializeToElement(new
        {
            error = new
            {
                code = "validation_failed",
                operation,
                violations = new[] { new { path, message } },
            },
        });
        JsonElement.DeepEquals(actual, expected).ShouldBeTrue(actual.GetRawText());
    }

    private static Assembly TenantPropertyFixture(string? platformScope = "platform:routing", string? fixedTenant = null)
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("TenantPropertyProbe" + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        assembly.SetCustomAttribute(new CustomAttributeBuilder(typeof(HexalithModuleAttribute).GetConstructor(
            [typeof(string), typeof(string), typeof(IdentifierKind)])!,
            ["scope-probe", "Isolated tenant property fixture.", IdentifierKind.String],
            [typeof(HexalithModuleAttribute).GetProperty(nameof(HexalithModuleAttribute.FixedTenant))!], [fixedTenant]));
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(RouteCatalogDeclarationSourceAttribute).GetConstructor([typeof(Type)])!,
            [typeof(ScopeProbeDeclarations)]));
        TypeBuilder type = assembly.DefineDynamicModule("probe").DefineType("ProbeQuery", TypeAttributes.Public);
        _ = type.DefineDefaultConstructor(MethodAttributes.Public);
        FieldBuilder field = type.DefineField("_tenant", typeof(string), FieldAttributes.Private);
        PropertyBuilder property = type.DefineProperty("Tenant", PropertyAttributes.None, typeof(string), null);
        MethodBuilder getter = type.DefineMethod("get_Tenant", MethodAttributes.Public | MethodAttributes.SpecialName,
            typeof(string), Type.EmptyTypes);
        ILGenerator get = getter.GetILGenerator();
        get.Emit(OpCodes.Ldarg_0);
        get.Emit(OpCodes.Ldfld, field);
        get.Emit(OpCodes.Ret);
        MethodBuilder setter = type.DefineMethod("set_Tenant", MethodAttributes.Public | MethodAttributes.SpecialName,
            typeof(void), [typeof(string)]);
        ILGenerator set = setter.GetILGenerator();
        set.Emit(OpCodes.Ldarg_0);
        set.Emit(OpCodes.Ldarg_1);
        set.Emit(OpCodes.Stfld, field);
        set.Emit(OpCodes.Ret);
        property.SetGetMethod(getter);
        property.SetSetMethod(setter);
        string[] names = ["Name", "Domain", "WireType", "ProjectionType", "AggregateId", "TenantProperty", "PlatformScope"];
        type.SetCustomAttribute(new CustomAttributeBuilder(typeof(HexalithQueryAttribute).GetConstructor([typeof(string)])!,
            ["Inspect the isolated tenant scope."], names.Select(name => typeof(HexalithQueryAttribute).GetProperty(name)!).ToArray(),
            ["inspect", "scope", "inspect", "scope-items", ItemId, "Tenant", platformScope]));
        _ = type.CreateType();
        return assembly;
    }

    private static CatalogProvider Provider() => new(() => [typeof(Routing.Module).Assembly],
        new RecordingLogger<CatalogProvider>());

    private static IOperationExecutor Executor(IEventStoreGatewayClient gateway)
        => new OperationExecutor(Provider(), new ExecutionAvailability(false, true), gateway, strict: false,
            TestCatalogMetadata.FromAssemblies([typeof(Routing.Module).Assembly]));

    private static EnvelopeContext Context(string? tenant) => new(tenant, false, new HashSet<string>());

    private static Assembly CommandScopeFixture()
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("CommandScopeProbe" + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        assembly.SetCustomAttribute(new CustomAttributeBuilder(typeof(HexalithModuleAttribute).GetConstructor(
            [typeof(string), typeof(string), typeof(IdentifierKind)])!,
            ["scope-probe", "Isolated platform-scope command fixture.", IdentifierKind.Ulid]));
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(RouteCatalogDeclarationSourceAttribute).GetConstructor([typeof(Type)])!,
            [typeof(ScopeProbeDeclarations)]));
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
            ["apply", "scope", "apply-scope", "ItemId", "platform:routing"]));
        _ = type.CreateType();
        return assembly;
    }

    private static class ScopeProbeDeclarations
    {
        private static readonly JsonElement EmptyObject = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();

        public static IReadOnlyList<RouteOperationContract> Operations { get; } =
        [
            Create("scope-probe-inspect", "query", "scope", "inspect"),
            Create("scope-probe-apply", "command", "scope", "apply-scope"),
        ];

        private static RouteOperationContract Create(string routeId, string kind, string domain, string messageType)
        {
            var raw = new RouteOperationContract(routeId, "v1", "public", "agent-eligible",
                EmptyObject, EmptyObject, new string('0', 64), kind, domain, messageType);
            return raw with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(raw) };
        }
    }

    private static IEventStoreGatewayClient Gateway()
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        gateway.SubmitQueryAsync(Arg.Any<SubmitQueryRequest>(), Arg.Any<string?>(), Arg.Any<CancellationToken>())
            .Returns(Task.FromResult(new EventStoreQueryResult(ItemId,
                JsonSerializer.SerializeToElement(new { items = Array.Empty<string>() }), false, null)));
        gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
            .Returns(Task.FromResult(new SubmitCommandResponse(ItemId)));
        return gateway;
    }
}
