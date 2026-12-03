using System.Buffers.Text;
using System.Reflection;
using System.Reflection.Emit;
using System.Text;
using System.Text.Json;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Sample.Contracts;
using Json.Schema;
using NSubstitute;
using Shouldly;
using Routing = global::Catalog.Routing.Contracts;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Covers Story 3.8 connected execution gating, JWT sub actor derivation, and actor/surface override refusal.</summary>
public sealed class ConnectedExecutionGatingAndJwtActorTests
{
    private const string ItemId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";
    private const string CorrelationId = "01J9MZHXT3RKM0VWXRXGSJDATK";

    /// <summary>JwtSubjectExtractor accepts valid compact JWS tokens with a single non-empty string sub.</summary>
    [Theory]
    [InlineData("RS256", "agent-user-1")]
    [InlineData("ES256", "01J9MZHXT3RKM0VWXRXGSJDATK")]
    [InlineData("HS256", "service@example.com")]
    public void JwtSubjectExtractorReadsValidSubject(string alg, string expectedSubject)
    {
        string jwt = TestCatalogMetadata.CreateJwt(expectedSubject, alg);
        JwtSubjectExtractor.TryExtractSubject(jwt, out string? subject).ShouldBeTrue();
        subject.ShouldBe(expectedSubject);
    }

    /// <summary>JwtSubjectExtractor fails closed on non-JWTs, alg:none, padded base64, duplicate sub, or missing/invalid sub.</summary>
    [Fact]
    public void JwtSubjectExtractorRejectsMalformedOrMissingSubjectTokens()
    {
        string validHeader = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"alg":"RS256"}"""));
        string noneHeader = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"alg":"none"}"""));
        string validPayload = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"sub":"agent-1"}"""));
        string dupSubPayload = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"sub":"agent-1","sub":"agent-2"}"""));
        string missingSubPayload = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"iss":"https://auth.example"}"""));
        string blankSubPayload = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"sub":"   "}"""));
        string numericSubPayload = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"sub":42}"""));
        string controlSubPayload = Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"sub":"bad\nsub"}"""));
        string invalidUtf8 = Base64Url.EncodeToString([0xFF, 0xFE, 0xFD]);

        string?[] rejected =
        [
            null,
            string.Empty,
            "opaque-loopback-token",
            $"{validHeader}.{validPayload}",
            $"{validHeader}.{validPayload}.sig.extra",
            $"{validHeader}.{validPayload}.",
            $".{validPayload}.sig",
            $"{noneHeader}.{validPayload}.sig",
            $"{validHeader}.{validPayload}==",
            $"{validHeader}.{validPayload}.sig+",
            $"{validHeader}.{dupSubPayload}.sig",
            $"{validHeader}.{missingSubPayload}.sig",
            $"{validHeader}.{blankSubPayload}.sig",
            $"{validHeader}.{numericSubPayload}.sig",
            $"{validHeader}.{controlSubPayload}.sig",
            $"{validHeader}.{invalidUtf8}.sig",
            $"{invalidUtf8}.{validPayload}.sig",
            new string('a', TokenSourceKinds.MaximumTokenLength + 1),
        ];

        foreach (string? candidate in rejected)
        {
            JwtSubjectExtractor.TryExtractSubject(candidate, out string? subject).ShouldBeFalse($"Expected rejection for: {candidate}");
            subject.ShouldBeNull();
        }
    }

    /// <summary>Connected execution refuses non-agent-eligible operations before any POST submission.</summary>
    [Theory]
    [InlineData(ServedEligibilityKinds.UiOnly, true)]
    [InlineData(ServedEligibilityKinds.ConfirmationRequired, true)]
    [InlineData(ServedEligibilityKinds.StepUp, true)]
    [InlineData(ServedEligibilityKinds.UiOnly, false)]
    [InlineData(ServedEligibilityKinds.ConfirmationRequired, false)]
    [InlineData(ServedEligibilityKinds.StepUp, false)]
    public async Task NonAgentEligibleOperationRefusesWithEligibilityDeniedAndZeroPostAsync(string eligibility, bool isCommand)
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        IGatewayCatalogMetadataClient metadata = TestCatalogMetadata.FromAssemblies([typeof(CreateItemCommand).Assembly], served =>
        {
            var mutated = new RouteOperationContract(served.RouteId, served.ContractVersion, "public", eligibility,
                served.RequestSchema, served.ResultSchema, served.Digest, served.Kind, served.Domain, served.MessageType);
            string digest = RouteCatalogCodec.ComputeOperationContractDigest(mutated);
            return served with { Eligibility = eligibility, Digest = digest };
        });

        OperationExecutor executor = CreateSampleExecutor(gateway, metadata);
        OperationCall call = isCommand
            ? new SendCommandArguments("sample.create-item", $$"""{"ItemId":"{{ItemId}}","Title":"Hello"}""")
            : new RunQueryArguments("sample.get-item", $$"""{"ItemId":"{{ItemId}}"}""");

        OperationOutcome outcome = await executor.ExecuteAsync(call, EmptyContext(), TestContext.Current.CancellationToken);

        outcome.Document.ShouldBeNull();
        OperationError error = outcome.Error.ShouldNotBeNull();
        error.Code.ShouldBe(NonExecutableReasons.EligibilityDenied);
        error.Message.ShouldNotBeNullOrWhiteSpace();
        AssertValidErrorSchema(isCommand ? typeof(CommandResult) : typeof(QueryResult), error);
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Connected execution refuses disabled/unserved operations with not_served and zero POST.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task UnservedOperationRefusesWithNotServedAndZeroPostAsync(bool isCommand)
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        IGatewayCatalogMetadataClient metadata = TestCatalogMetadata.FromOperations([]);
        OperationExecutor executor = CreateSampleExecutor(gateway, metadata);
        OperationCall call = isCommand
            ? new SendCommandArguments("sample.create-item", $$"""{"ItemId":"{{ItemId}}","Title":"Hello"}""")
            : new RunQueryArguments("sample.get-item", $$"""{"ItemId":"{{ItemId}}"}""");

        OperationOutcome outcome = await executor.ExecuteAsync(call, EmptyContext(), TestContext.Current.CancellationToken);

        outcome.Document.ShouldBeNull();
        OperationError error = outcome.Error.ShouldNotBeNull();
        error.Code.ShouldBe(NonExecutableReasons.NotServed);
        AssertValidErrorSchema(isCommand ? typeof(CommandResult) : typeof(QueryResult), error);
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Connected execution refuses digest mismatches with digest_mismatch and zero POST.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task DigestMismatchRefusesWithDigestMismatchAndZeroPostAsync(bool isCommand)
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        IGatewayCatalogMetadataClient metadata = TestCatalogMetadata.FromAssemblies([typeof(CreateItemCommand).Assembly], served =>
        {
            var drifted = new RouteOperationContract(served.RouteId, "v99", "public", served.Eligibility,
                served.RequestSchema, served.ResultSchema, served.Digest, served.Kind, served.Domain, served.MessageType);
            string digest = RouteCatalogCodec.ComputeOperationContractDigest(drifted);
            return served with { ContractVersion = "v99", Digest = digest };
        });

        OperationExecutor executor = CreateSampleExecutor(gateway, metadata);
        OperationCall call = isCommand
            ? new SendCommandArguments("sample.create-item", $$"""{"ItemId":"{{ItemId}}","Title":"Hello"}""")
            : new RunQueryArguments("sample.get-item", $$"""{"ItemId":"{{ItemId}}"}""");

        OperationOutcome outcome = await executor.ExecuteAsync(call, EmptyContext(), TestContext.Current.CancellationToken);

        outcome.Document.ShouldBeNull();
        OperationError error = outcome.Error.ShouldNotBeNull();
        error.Code.ShouldBe(NonExecutableReasons.DigestMismatch);
        AssertValidErrorSchema(isCommand ? typeof(CommandResult) : typeof(QueryResult), error);
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Connected execution propagates metadata fetch errors fail-closed with zero POST.</summary>
    [Theory]
    [InlineData("unauthorized")]
    [InlineData("gateway_unavailable")]
    [InlineData("invalid_metadata")]
    [InlineData("null_client")]
    public async Task MetadataFailureRefusesFailClosedWithZeroPostAsync(string scenario)
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        IGatewayCatalogMetadataClient? metadata = null;
        string expectedCode = scenario == "null_client" ? "gateway_unavailable" : scenario;
        if (scenario != "null_client")
        {
            metadata = Substitute.For<IGatewayCatalogMetadataClient>();
            metadata.FetchAsync(Arg.Any<CancellationToken>())
                .Returns(Task.FromResult(new GatewayCatalogMetadataResult(null, new OperationError(scenario, Message: "Metadata failed."))));
        }

        OperationExecutor executor = CreateSampleExecutor(gateway, metadata);
        OperationOutcome outcome = await executor.ExecuteAsync(
            new SendCommandArguments("sample.create-item", $$"""{"ItemId":"{{ItemId}}","Title":"Hello"}"""),
            EmptyContext(), TestContext.Current.CancellationToken);

        outcome.Document.ShouldBeNull();
        outcome.Error.ShouldNotBeNull().Code.ShouldBe(expectedCode);
        AssertValidErrorSchema(typeof(CommandResult), outcome.Error);
        gateway.ReceivedCalls().ShouldBeEmpty();
    }

    /// <summary>Non-actor operations never inspect JWT claims on the token source.</summary>
    [Fact]
    public async Task NonActorOperationDoesNotInspectTokenSourceAsync()
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
            .Returns(Task.FromResult(new SubmitCommandResponse(CorrelationId)));
        ITokenSource tokenSource = Substitute.For<ITokenSource>();
        tokenSource.Kind.Returns(TokenSourceKinds.LoopbackToken);

        OperationExecutor executor = CreateSampleExecutor(gateway,
            TestCatalogMetadata.FromAssemblies([typeof(CreateItemCommand).Assembly]),
            tokenSource);
        OperationOutcome outcome = await executor.ExecuteAsync(
            new SendCommandArguments("sample.create-item", $$"""{"ItemId":"{{ItemId}}","Title":"Hello"}"""),
            EmptyContext(), TestContext.Current.CancellationToken);

        outcome.Error.ShouldBeNull();
        await tokenSource.DidNotReceive().AcquireTokenAsync(Arg.Any<CancellationToken>());
        await gateway.Received(1).SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>());
    }

    /// <summary>PropertyRole.Actor commands fill omitted or matching actors from JWT sub and reject mismatches or non-JWT tokens.</summary>
    [Theory]
    [InlineData("omitted", "agent-sub-42", true, null)]
    [InlineData("matching", "agent-sub-42", true, null)]
    [InlineData("mismatched", "agent-sub-42", false, "validation_failed")]
    [InlineData("non-jwt", "opaque-secret-token-value", false, "unauthorized")]
    [InlineData("missing-sub", "", false, "unauthorized")]
    public async Task ActorRoleDerivesStrictlyFromJwtSubjectAsync(
        string scenario, string tokenOrSubject, bool expectSuccess, string? expectedErrorCode)
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        SubmitCommandRequest? captured = null;
        gateway.SubmitCommandAsync(Arg.Do<SubmitCommandRequest>(r => captured = r), Arg.Any<CancellationToken>())
            .Returns(Task.FromResult(new SubmitCommandResponse(CorrelationId)));

        string rawToken = scenario switch
        {
            "non-jwt" => tokenOrSubject,
            "missing-sub" => Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"alg":"RS256"}""")) + "."
                + Base64Url.EncodeToString(Encoding.UTF8.GetBytes("""{"iss":"local"}""")) + ".sig",
            _ => TestCatalogMetadata.CreateJwt(tokenOrSubject),
        };

        var provider = new CatalogProvider(() => [typeof(Routing.Module).Assembly], new RecordingLogger<CatalogProvider>());
        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false,
            TestCatalogMetadata.FromAssemblies([typeof(Routing.Module).Assembly]),
            new LoopbackTokenSource(rawToken));

        string payload = scenario switch
        {
            "matching" => $$"""{"ItemId":"{{ItemId}}","Actor":"{{tokenOrSubject}}"}""",
            "mismatched" => $$"""{"ItemId":"{{ItemId}}","Actor":"impersonated-actor"}""",
            _ => $$"""{"ItemId":"{{ItemId}}"}""",
        };

        OperationOutcome outcome = await executor.ExecuteAsync(
            new SendCommandArguments("routing-fixture.envelope-item", payload, IdempotencyKey: CorrelationId),
            new EnvelopeContext("acme", false, new HashSet<string>()),
            TestContext.Current.CancellationToken);

        if (expectSuccess)
        {
            outcome.Error.ShouldBeNull();
            captured.ShouldNotBeNull();
            captured.Payload.GetProperty("Actor").GetString().ShouldBe(tokenOrSubject);
            await gateway.Received(1).SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>());
        }
        else
        {
            outcome.Document.ShouldBeNull();
            OperationError error = outcome.Error.ShouldNotBeNull();
            error.Code.ShouldBe(expectedErrorCode);
            string serialized = JsonSerializer.Serialize(new { error }, McpCliJson.Result);
            serialized.ShouldNotContain(rawToken);
            serialized.ShouldNotContain("opaque-secret-token-value");
            await gateway.DidNotReceive().SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>());
        }
    }

    /// <summary>SettingsResolver refuses actor and surface overrides across flags, env vars, and stored profiles with configuration_invalid.</summary>
    [Theory]
    [InlineData("flag-actor", "operator-1")]
    [InlineData("flag-actor-empty", "")]
    [InlineData("flag-surface", "ui")]
    [InlineData("flag-surface-empty", "")]
    [InlineData("env-actor", "operator-1")]
    [InlineData("env-actor-empty", "")]
    [InlineData("env-surface", "service")]
    [InlineData("env-surface-empty", "")]
    [InlineData("profile-actor", "operator-1")]
    [InlineData("profile-surface", "ui")]
    public void SettingsResolverRefusesActorAndSurfaceOverrides(string scenario, string overrideValue)
    {
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-override-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        try
        {
            string profilePath = Path.Combine(directory, "mcpcli.json");
            if (scenario is "profile-actor" or "profile-surface")
            {
                string field = scenario == "profile-actor" ? "actor" : "surface";
                File.WriteAllText(profilePath, $$$$"""
                    {"version":2,"activeProfile":"dev","profiles":{"dev":{"gateway":"http://127.0.0.1:18170/","issuer":"http://127.0.0.1:18080/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"bearer-env","{{{{field}}}}":"{{{{overrideValue}}}}"}}}
                    """);
            }

            var env = new Dictionary<string, string?>();
            SettingsInput input = new();
            switch (scenario)
            {
                case "flag-actor":
                case "flag-actor-empty":
                    input = new SettingsInput(Actor: overrideValue);
                    break;
                case "flag-surface":
                case "flag-surface-empty":
                    input = new SettingsInput(Surface: overrideValue);
                    break;
                case "env-actor":
                case "env-actor-empty":
                    env["EVENTSTORE_ACTOR"] = overrideValue;
                    break;
                case "env-surface":
                case "env-surface-empty":
                    env["EVENTSTORE_SURFACE"] = overrideValue;
                    break;
            }

            SettingsResolution resolution = new SettingsResolver(new ProfileStore(profilePath), env).Resolve(input);

            resolution.Settings.ShouldBeNull();
            OperationError error = resolution.Error.ShouldNotBeNull();
            error.Code.ShouldBe("configuration_invalid");
            if (!string.IsNullOrEmpty(overrideValue))
            {
                error.Message!.ShouldNotContain(overrideValue);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>JwtSubjectExtractor rejects whitespace/control alg, Unicode Format/Line/Paragraph separator sub, and UTF-8 BOM segments.</summary>
    [Fact]
    public void JwtSubjectExtractorRejectsWhitespaceAlgFormatSubAndUtf8Bom()
    {
        string validHeader = Base64Url.EncodeToString("""{"alg":"RS256","typ":"JWT"}"""u8);
        string validPayload = Base64Url.EncodeToString("""{"sub":"alice"}"""u8);

        string[] badAlgs = [" none ", "RS 256", "RS256\n", "\tRS256", "RS256\u0000"];
        foreach (string alg in badAlgs)
        {
            string hdr = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { alg }));
            JwtSubjectExtractor.TryExtractSubject($"{hdr}.{validPayload}.sig", out _).ShouldBeFalse(alg);
        }

        string[] badSubs = ["alice\u200Bbob", "alice\uFEFFbob", "alice\u2028bob", "alice\u2029bob", "alice\u00ADbob"];
        foreach (string sub in badSubs)
        {
            string pay = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { sub }));
            JwtSubjectExtractor.TryExtractSubject($"{validHeader}.{pay}.sig", out _).ShouldBeFalse(sub);
        }

        byte[] bomHeaderBytes = [0xEF, 0xBB, 0xBF, .. Encoding.UTF8.GetBytes("""{"alg":"RS256"}""")];
        byte[] bomPayloadBytes = [0xEF, 0xBB, 0xBF, .. Encoding.UTF8.GetBytes("""{"sub":"alice"}""")];
        JwtSubjectExtractor.TryExtractSubject($"{Base64Url.EncodeToString(bomHeaderBytes)}.{validPayload}.sig", out _).ShouldBeFalse();
        JwtSubjectExtractor.TryExtractSubject($"{validHeader}.{Base64Url.EncodeToString(bomPayloadBytes)}.sig", out _).ShouldBeFalse();
    }

    /// <summary>Actor-bearing commands validate non-string raw Actor and aggregateId before beforeSubmit and metadata GET.</summary>
    [Theory]
    [InlineData("""{"ItemId":"01ARZ3NDEKTSV4RRFFQ69G5FAV","Actor":123}""", null, "/Actor")]
    [InlineData("""{"ItemId":"01ARZ3NDEKTSV4RRFFQ69G5FAV","Actor":null}""", null, "/Actor")]
    [InlineData("""{"ItemId":"not-a-ulid"}""", null, "/aggregateId")]
    [InlineData("""{"ItemId":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}""", "01ARZ3NDEKTSV4RRFFQ69G5FAW", "/aggregateId")]
    public async Task ActorBearingOperationValidatesRawActorTypeAndAggregateIdBeforePreflightAndMetadataAsync(
        string payload,
        string? explicitAggregateId,
        string expectedPointer)
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        IGatewayCatalogMetadataClient metadata = TestCatalogMetadata.FromAssemblies([typeof(Routing.Module).Assembly]);
        ITokenSource tokenSource = TestCatalogMetadata.JwtTokenSource("alice");
        var provider = new CatalogProvider(() => [typeof(Routing.Module).Assembly], new RecordingLogger<CatalogProvider>());
        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false, metadata, tokenSource);

        bool beforeSubmitCalled = false;
        OperationOutcome outcome = await executor.ExecuteAsync(
            new SendCommandArguments("routing-fixture.computed-envelope", payload, AggregateId: explicitAggregateId),
            new EnvelopeContext("acme", false, new HashSet<string>()),
            TestContext.Current.CancellationToken,
            beforeSubmit: _ =>
            {
                beforeSubmitCalled = true;
                return Task.FromResult<OperationError?>(null);
            });

        outcome.Document.ShouldBeNull();
        OperationError error = outcome.Error.ShouldNotBeNull();
        error.Code.ShouldBe("validation_failed");
        error.Violations.ShouldNotBeNull().ShouldContain(v => v.Path == expectedPointer);
        beforeSubmitCalled.ShouldBeFalse();
        await metadata.DidNotReceive().FetchAsync(Arg.Any<CancellationToken>());
        await gateway.DidNotReceive().SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>());
    }

    /// <summary>A singleton OperationExecutor fetches fresh gateway metadata on every call and refuses revoked eligibility with zero POST.</summary>
    [Fact]
    public async Task SingletonExecutorRefetchesFreshMetadataPerCallAsync()
    {
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        gateway.SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>())
            .Returns(call => new SubmitCommandResponse(call.Arg<SubmitCommandRequest>().CorrelationId ?? "corr-1", null, call.Arg<SubmitCommandRequest>().MessageId));

        RouteOperationContract original = SampleCatalogDeclarations.Operations.Single(o => o.MessageType == "create-item");
        var eligibleOp = new GatewayServedOperation(original.RouteId, original.ContractVersion, ServedEligibilityKinds.AgentEligible,
            original.Digest, original.RequestSchema, original.ResultSchema, original.Kind!, original.Domain!, original.MessageType!);
        var revokedOp = eligibleOp with { Eligibility = ServedEligibilityKinds.UiOnly };

        IGatewayCatalogMetadataClient metadata = Substitute.For<IGatewayCatalogMetadataClient>();
        metadata.FetchAsync(Arg.Any<CancellationToken>()).Returns(
            Task.FromResult(new GatewayCatalogMetadataResult(new GatewayCatalogMetadataDocument(3, 1, TestCatalogMetadata.RootDigest, [eligibleOp]), null)),
            Task.FromResult(new GatewayCatalogMetadataResult(new GatewayCatalogMetadataDocument(3, 2, TestCatalogMetadata.RootDigest, [revokedOp]), null)));

        OperationExecutor executor = CreateSampleExecutor(gateway, metadata);
        string payload = $$"""{"ItemId":"{{ItemId}}","Title":"Fresh"}""";

        OperationOutcome first = await executor.ExecuteAsync(
            new SendCommandArguments("sample.create-item", payload), EmptyContext(), TestContext.Current.CancellationToken);
        first.Error.ShouldBeNull();
        first.Document.ShouldNotBeNull();

        OperationOutcome second = await executor.ExecuteAsync(
            new SendCommandArguments("sample.create-item", payload), EmptyContext(), TestContext.Current.CancellationToken);
        second.Document.ShouldBeNull();
        second.Error.ShouldNotBeNull().Code.ShouldBe(NonExecutableReasons.EligibilityDenied);

        await metadata.Received(2).FetchAsync(Arg.Any<CancellationToken>());
        await gateway.Received(1).SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>());
    }

    /// <summary>RouteKeyMatcher and CatalogBuilder handle primary ambiguity, fallback ambiguity, primary-vs-fallback ownership, and query non-fallback.</summary>
    [Fact]
    public void RouteKeyMatcherAndCatalogBuilderHandlePrimaryFallbackCollisionsAndQueriesAsync()
    {
        Assembly collisionAssembly = BuildCollisionProbeAssembly();
        CatalogSnapshot snapshot = CatalogBuilder.Build([collisionAssembly]);
        snapshot.Diagnostics.ShouldBeEmpty();
        ModuleDescriptor module = snapshot.Modules.ShouldHaveSingleItem();

        OperationDescriptor fallbackOne = module.Operations.Single(o => o.Name == "probe.dup-one");
        OperationDescriptor fallbackTwo = module.Operations.Single(o => o.Name == "probe.dup-two");
        OperationDescriptor primaryOwner = module.Operations.Single(o => o.Name == "probe.primary-short");
        OperationDescriptor shadowedFallback = module.Operations.Single(o => o.Name == "probe.shadowed-full");
        OperationDescriptor primaryDupA = module.Operations.Single(o => o.Name == "probe.same-primary-a");
        OperationDescriptor primaryDupB = module.Operations.Single(o => o.Name == "probe.same-primary-b");
        OperationDescriptor queryFull = module.Operations.Single(o => o.Name == "probe.full-query");

        // CatalogBuilder must NOT bind ambiguous short-name fallback digests (fallback collision or primary-claimed short name).
        fallbackOne.ContractDigest.ShouldBeNull();
        fallbackTwo.ContractDigest.ShouldBeNull();
        primaryOwner.ContractDigest.ShouldNotBeNull();
        shadowedFallback.ContractDigest.ShouldBeNull();

        // Queries never receive a clr-short-name-v1 fallback key.
        RouteKeyMatcher.ShortNameFallbackKey(queryFull.Kind, queryFull.Routing.Domain, queryFull.Routing.WireType, queryFull.ContractType)
            .ShouldBeNull();

        // Unserved keys ALWAYS return (null, false) -> not_served, never (null, true) ambiguity.
        RouteKeyMatcher.MatchServed(snapshot, primaryDupA, []).ShouldBe((null, false));
        RouteKeyMatcher.MatchServed(snapshot, fallbackOne, []).ShouldBe((null, false));
        RouteKeyMatcher.MatchServed(snapshot, shadowedFallback, []).ShouldBe((null, false));

        // Served primary collision -> (null, true) ambiguity.
        GatewayServedOperation servedSharedPrimary = MakeServed("r-shared", "command", "probe", "shared-primary");
        RouteKeyMatcher.MatchServed(snapshot, primaryDupA, [servedSharedPrimary]).ShouldBe((null, true));
        RouteKeyMatcher.MatchServed(snapshot, primaryDupB, [servedSharedPrimary]).ShouldBe((null, true));

        // Served fallback collision -> (null, true) ambiguity.
        GatewayServedOperation servedDupShort = MakeServed("r-dup", "command", "probe", "DupAction");
        RouteKeyMatcher.MatchServed(snapshot, fallbackOne, [servedDupShort]).ShouldBe((null, true));
        RouteKeyMatcher.MatchServed(snapshot, fallbackTwo, [servedDupShort]).ShouldBe((null, true));

        // Served key owned by a primary local command -> primary matches, shadowed fallback returns (null, false) (not_served).
        GatewayServedOperation servedClaimed = MakeServed("r-claimed", "command", "probe", "ClaimedAction");
        RouteKeyMatcher.MatchServed(snapshot, primaryOwner, [servedClaimed]).ShouldBe((servedClaimed, false));
        RouteKeyMatcher.MatchServed(snapshot, shadowedFallback, [servedClaimed]).ShouldBe((null, false));

        // Query short name is never matched to full-name query.
        GatewayServedOperation servedShortQuery = MakeServed("r-qshort", "query", "probe", "FullQuery");
        RouteKeyMatcher.MatchServed(snapshot, queryFull, [servedShortQuery]).ShouldBe((null, false));
    }

    /// <summary>A local operation with null ContractDigest refuses with digest_mismatch and zero POST even when served agent-eligible.</summary>
    [Fact]
    public async Task NullContractDigestRefusesWithDigestMismatchAndZeroPostAsync()
    {
        Assembly unsignedAssembly = BuildUnsignedCommandAssembly();
        IEventStoreGatewayClient gateway = Substitute.For<IEventStoreGatewayClient>();
        GatewayServedOperation served = MakeServed("r-unsigned", "command", "unsigned", "run-unsigned");
        IGatewayCatalogMetadataClient metadata = TestCatalogMetadata.FromOperations([served]);
        var provider = new CatalogProvider(() => [unsignedAssembly], new RecordingLogger<CatalogProvider>());
        var executor = new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false, metadata);

        OperationOutcome outcome = await executor.ExecuteAsync(
            new SendCommandArguments("unsigned.run", $$"""{"ItemId":"{{ItemId}}"}"""),
            new EnvelopeContext("acme", false, new HashSet<string>()),
            TestContext.Current.CancellationToken);

        outcome.Document.ShouldBeNull();
        outcome.Error.ShouldNotBeNull().Code.ShouldBe(NonExecutableReasons.DigestMismatch);
        await gateway.DidNotReceive().SubmitCommandAsync(Arg.Any<SubmitCommandRequest>(), Arg.Any<CancellationToken>());
    }

    /// <summary>CatalogService does not match both primary and fallback served entries to the same local command.</summary>
    [Fact]
    public async Task CatalogServiceDeduplicatesDualPrimaryAndFallbackServedKeysAsync()
    {
        Assembly assembly = BuildSingleFullNameCommandAssembly();
        CatalogSnapshot snap = CatalogBuilder.Build([assembly]);
        OperationDescriptor op = snap.Modules.Single().Operations.Single();
        op.ContractDigest.ShouldNotBeNull();

        GatewayServedOperation primaryServed = MakeServed("r-primary", "command", "dual", op.Routing.WireType, op.ContractDigest);
        GatewayServedOperation fallbackServed = MakeServed("r-fallback", "command", "dual", op.ContractType.Name, op.ContractDigest);
        IGatewayCatalogMetadataClient metadata = TestCatalogMetadata.FromOperations([primaryServed, fallbackServed]);

        var provider = new CatalogProvider(() => [assembly], new RecordingLogger<CatalogProvider>());
        var service = new CatalogService(provider, new ExecutionAvailability(false, true), strict: false, metadata);

        CatalogLookupResult<OperationsDocument> opsResult = await service.ListOperationsAsync("dual", null, TestContext.Current.CancellationToken);
        opsResult.Error.ShouldBeNull();
        OperationSummary matched = opsResult.Document.ShouldNotBeNull().Operations.ShouldHaveSingleItem();
        matched.Name.ShouldBe("dual.single-action");
        matched.Executable.ShouldBeTrue();

        var gatewayOnly = await service.ListOperationsAsync("gateway-domain-dual", null, TestContext.Current.CancellationToken);
        OperationSummary unmatched = gatewayOnly.Document.ShouldNotBeNull().Operations.ShouldHaveSingleItem();
        unmatched.Name.ShouldStartWith("gateway-domain-dual.");
        unmatched.NonExecutableReason.ShouldBe(NonExecutableReasons.UnknownOperation);
    }

    private static GatewayServedOperation MakeServed(
        string routeId,
        string kind,
        string domain,
        string messageType,
        string? digest = null)
    {
        JsonElement schema = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();
        var contract = new RouteOperationContract(routeId, "v1", "public", ServedEligibilityKinds.AgentEligible,
            schema, schema, new string('0', 64), kind, domain, messageType);
        string resolvedDigest = digest ?? RouteCatalogCodec.ComputeOperationContractDigest(contract);
        return new GatewayServedOperation(routeId, "v1", ServedEligibilityKinds.AgentEligible, resolvedDigest,
            schema, schema, kind, domain, messageType);
    }

    private static Assembly BuildCollisionProbeAssembly()
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("CollisionProbe" + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(HexalithModuleAttribute).GetConstructor([typeof(string), typeof(string), typeof(IdentifierKind)])!,
            ["probe", "Collision probe fixture.", IdentifierKind.Ulid],
            [typeof(HexalithModuleAttribute).GetProperty(nameof(HexalithModuleAttribute.WireTypeConvention))!],
            [WireTypeConvention.FullTypeName]));
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(RouteCatalogDeclarationSourceAttribute).GetConstructor([typeof(Type)])!,
            [typeof(CollisionProbeDeclarations)]));
        ModuleBuilder mod = assembly.DefineDynamicModule("probe");

        DefineCommandType(mod, "NsA.DupAction", "dup-one", "probe", wireType: null);
        DefineCommandType(mod, "NsB.DupAction", "dup-two", "probe", wireType: null);
        DefineCommandType(mod, "NsPrimary.ExplicitOwner", "primary-short", "probe", wireType: "ClaimedAction");
        DefineCommandType(mod, "NsShadowed.ClaimedAction", "shadowed-full", "probe", wireType: null);
        DefineCommandType(mod, "NsDupP.PrimaryA", "same-primary-a", "probe", wireType: "shared-primary");
        DefineCommandType(mod, "NsDupP.PrimaryB", "same-primary-b", "probe", wireType: "shared-primary");
        DefineQueryType(mod, "NsQ.FullQuery", "full-query", "probe");
        return assembly;
    }

    private static Assembly BuildUnsignedCommandAssembly()
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("UnsignedProbe" + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(HexalithModuleAttribute).GetConstructor([typeof(string), typeof(string), typeof(IdentifierKind)])!,
            ["unsigned", "Unsigned probe fixture.", IdentifierKind.Ulid]));
        ModuleBuilder mod = assembly.DefineDynamicModule("unsigned");
        DefineCommandType(mod, "Unsigned.RunCommand", "run", "unsigned", wireType: "run-unsigned");
        return assembly;
    }

    private static Assembly BuildSingleFullNameCommandAssembly()
    {
        AssemblyBuilder assembly = AssemblyBuilder.DefineDynamicAssembly(
            new AssemblyName("DualKeyProbe" + Guid.NewGuid().ToString("N")), AssemblyBuilderAccess.Run);
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(HexalithModuleAttribute).GetConstructor([typeof(string), typeof(string), typeof(IdentifierKind)])!,
            ["dual", "Dual key probe fixture.", IdentifierKind.Ulid],
            [typeof(HexalithModuleAttribute).GetProperty(nameof(HexalithModuleAttribute.WireTypeConvention))!],
            [WireTypeConvention.FullTypeName]));
        assembly.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(RouteCatalogDeclarationSourceAttribute).GetConstructor([typeof(Type)])!,
            [typeof(DualKeyProbeDeclarations)]));
        ModuleBuilder mod = assembly.DefineDynamicModule("dual");
        DefineCommandType(mod, "DualNs.SingleAction", "single-action", "dual", wireType: null);
        return assembly;
    }

    private static void DefineCommandType(ModuleBuilder mod, string fullName, string opName, string domain, string? wireType)
    {
        TypeBuilder type = mod.DefineType(fullName, TypeAttributes.Public);
        _ = type.DefineDefaultConstructor(MethodAttributes.Public);
        AddStringProperty(type, "ItemId");
        var propNames = new List<string> { "Name", "Domain", "AggregateIdProperty" };
        var propValues = new List<object> { opName, domain, "ItemId" };
        if (wireType is not null)
        {
            propNames.Add("WireType");
            propValues.Add(wireType);
        }

        type.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(HexalithCommandAttribute).GetConstructor([typeof(string)])!,
            [$"Probe command {opName}."],
            propNames.Select(n => typeof(HexalithCommandAttribute).GetProperty(n)!).ToArray(),
            [.. propValues]));
        _ = type.CreateType();
    }

    private static void DefineQueryType(ModuleBuilder mod, string fullName, string opName, string domain)
    {
        TypeBuilder type = mod.DefineType(fullName, TypeAttributes.Public);
        _ = type.DefineDefaultConstructor(MethodAttributes.Public);
        AddStringProperty(type, "ItemId");
        type.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(HexalithQueryAttribute).GetConstructor([typeof(string)])!,
            [$"Probe query {opName}."],
            [typeof(HexalithQueryAttribute).GetProperty("Name")!,
             typeof(HexalithQueryAttribute).GetProperty("Domain")!,
             typeof(HexalithQueryAttribute).GetProperty("AggregateIdProperty")!],
            [opName, domain, "ItemId"]));
        _ = type.CreateType();
    }

    private static void AddStringProperty(TypeBuilder type, string name)
    {
        FieldBuilder field = type.DefineField("_" + name, typeof(string), FieldAttributes.Private);
        PropertyBuilder prop = type.DefineProperty(name, PropertyAttributes.None, typeof(string), null);
        MethodBuilder getter = type.DefineMethod("get_" + name, MethodAttributes.Public | MethodAttributes.SpecialName, typeof(string), Type.EmptyTypes);
        ILGenerator get = getter.GetILGenerator();
        get.Emit(OpCodes.Ldarg_0);
        get.Emit(OpCodes.Ldfld, field);
        get.Emit(OpCodes.Ret);
        MethodBuilder setter = type.DefineMethod("set_" + name, MethodAttributes.Public | MethodAttributes.SpecialName, typeof(void), [typeof(string)]);
        ILGenerator set = setter.GetILGenerator();
        set.Emit(OpCodes.Ldarg_0);
        set.Emit(OpCodes.Ldarg_1);
        set.Emit(OpCodes.Stfld, field);
        set.Emit(OpCodes.Ret);
        prop.SetGetMethod(getter);
        prop.SetSetMethod(setter);
    }

    private static class CollisionProbeDeclarations
    {
        private static readonly JsonElement Schema = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();

        public static IReadOnlyList<RouteOperationContract> Operations { get; } =
        [
            Build("probe-dup-action", "command", "probe", "DupAction"),
            Build("probe-claimed-action", "command", "probe", "ClaimedAction"),
            Build("probe-shared-primary", "command", "probe", "shared-primary"),
        ];

        private static RouteOperationContract Build(string id, string kind, string domain, string msg)
        {
            var raw = new RouteOperationContract(id, "v1", "public", ServedEligibilityKinds.AgentEligible,
                Schema, Schema, new string('0', 64), kind, domain, msg);
            return raw with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(raw) };
        }
    }

    private static class DualKeyProbeDeclarations
    {
        private static readonly JsonElement Schema = JsonDocument.Parse("""{"type":"object"}""").RootElement.Clone();

        public static IReadOnlyList<RouteOperationContract> Operations { get; } =
        [
            Build("dual-single-action", "command", "dual", "DualNs.SingleAction"),
        ];

        private static RouteOperationContract Build(string id, string kind, string domain, string msg)
        {
            var raw = new RouteOperationContract(id, "v1", "public", ServedEligibilityKinds.AgentEligible,
                Schema, Schema, new string('0', 64), kind, domain, msg);
            return raw with { Digest = RouteCatalogCodec.ComputeOperationContractDigest(raw) };
        }
    }

    private static OperationExecutor CreateSampleExecutor(
        IEventStoreGatewayClient gateway,
        IGatewayCatalogMetadataClient? metadata,
        ITokenSource? tokenSource = null)
    {
        var provider = new CatalogProvider(() => [typeof(CreateItemCommand).Assembly], new RecordingLogger<CatalogProvider>());
        return new OperationExecutor(provider, new ExecutionAvailability(false, true), gateway, strict: false, metadata, tokenSource);
    }

    private static EnvelopeContext EmptyContext() => new(null, false, new HashSet<string>());

    private static void AssertValidErrorSchema(Type successType, OperationError error)
    {
        JsonSchema schema = JsonSchema.FromText(ResultDocumentSchema.Create(successType).GetRawText());
        JsonElement element = JsonSerializer.SerializeToElement(new { error }, McpCliJson.Result);
        schema.Evaluate(element).IsValid.ShouldBeTrue(element.GetRawText());
    }
}
