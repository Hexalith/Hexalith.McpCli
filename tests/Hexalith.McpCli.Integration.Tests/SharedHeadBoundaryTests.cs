using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Hexalith.EventStore.Aspire;
using Hexalith.EventStore.Testing.Integration;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Queries;
using Hexalith.McpCli.Cli.Tests;
using Hexalith.McpCli.AppHost;
using Microsoft.Extensions.Options;
using Shouldly;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Proves credential refusal, tenant isolation and repeated soft deactivation against fresh persisted state.</summary>
[Collection("AspireTopology")]
[Trait("Category", "Integration")]
public sealed class SharedHeadBoundaryTests(AspireTopologyFixture fixture)
{
    private const string Party = "retirement-boundary-party";
    private const string Missing = "retirement-missing-party";
    /// <summary>Runs each boundary with independent end-state reads; the two concurrent Commands are CLI-only.</summary>
    [Fact]
    public async Task SharedHeadsPreserveAuthorizationAndDeactivationSafety()
    {
        fixture.SkipIfUnavailable();
        CancellationToken cancellation = TestContext.Current.CancellationToken;
        await fixture.RequireAdministratorAuthorityAsync(cancellation);
        await fixture.RequireProjectionWriterAsync(cancellation);
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-live-safety-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        var receipts = new List<object>();
        var missingTokenDocuments = new Dictionary<bool, JsonElement>();
        using HttpClient persistedState = PersistedPartyEvents.CreateClient(
            await fixture.DiscoverGatewaySidecarEndpointAsync(cancellation), Environment.GetEnvironmentVariable("DAPR_API_TOKEN"));
        string authorizedToken = fixture.CreateBoundaryAuthorizedIdentity();
        using var authorizedHttp = new HttpClient { BaseAddress = fixture.GatewayEndpoint, Timeout = TimeSpan.FromSeconds(35) };
        authorizedHttp.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", authorizedToken);
        IEventStoreGatewayClient authorized = new EventStoreGatewayClient(authorizedHttp, Options.Create(new EventStoreGatewayClientOptions()));
        try
        {
            await using var forwarder = new LiveGatewayForwarder(fixture.GatewayEndpoint);
            string profile = Path.Combine(directory, "mcpcli.json");
            JsonElement active = await CreateAndProveActorAsync(mcp: false, Party);
            _ = await CreateAndProveActorAsync(mcp: true, Party + "-actor-mcp");
            foreach (bool mcp in new[] { false, true })
            foreach (bool command in new[] { false, true })
            {
                foreach (var scenario in new[]
                {
                    (Name: "missing-token", Token: (string?)null, Status: (int?)null, Reason: (string?)null),
                    (Name: "forged-token", Token: (string?)fixture.CreateBoundaryIdentity(invalidSignature: true), Status: 401, Reason: (string?)"authentication_required"),
                    (Name: "tenant-a-grant", Token: (string?)fixture.CreateBoundaryIdentity(), Status: 403, Reason: (string?)"tenant_mismatch"),
                    (Name: "nonmember", Token: (string?)fixture.CreateBoundaryIdentity(nonmember: true), Status: 403, Reason: (string?)"principal_not_member"),
                })
                {
                    JsonElement before = await ReadAsync(Party, active: true);
                    long durableBefore = await PersistedPartyEvents.ReadSequenceAsync(persistedState, "tenant-b", Party, cancellation);
                    int requests = forwarder.Requests.Count;
                    int postRequests = forwarder.PostRequests.Count;
                    int responses = forwarder.Responses.Count;
                    string operation = command ? "parties.deactivate-party" : "parties.get-party";
                    HeadResult refused = await InvokeAsync(mcp, command, operation, Payload(Party), "tenant-b", scenario.Token);
                    JsonElement publicError = JsonSerializer.Deserialize<JsonElement>(refused.Document);
                    int expectedRequests;
                    int? observedStatus = null;
                    string responseFormat;
                    if (scenario.Token is null)
                    {
                        // bearer-env without EVENTSTORE_TOKEN fails closed before contacting the gateway.
                        forwarder.Requests.Count.ShouldBe(requests);
                        BoundaryHeads.AssertDocument(refused, """{"error":{"code":"unauthorized","message":"Token source bearer-env requires a non-empty EVENTSTORE_TOKEN environment variable."}}""", isError: true);
                        HeadDiagnostics.AssertNoGateway(refused, process: true);
                        if (mcp) JsonElement.DeepEquals(missingTokenDocuments[command], publicError).ShouldBeTrue();
                        else missingTokenDocuments[command] = publicError;
                        expectedRequests = 0;
                        responseFormat = "local_refusal";
                    }
                    else if (scenario.Name == "forged-token")
                    {
                        // Connected execution authenticates the catalog request before attempting a submission.
                        forwarder.Requests.Count.ShouldBe(requests + 1);
                        forwarder.PostRequests.Count.ShouldBe(postRequests);
                        var completed = forwarder.Responses;
                        completed.Count.ShouldBe(responses + 1);
                        var response = completed[^1];
                        response.Request.Method.ShouldBe("GET");
                        response.Request.Path.ShouldBe("/api/v1/routing/catalog");
                        response.Request.Headers.ContainsKey("Authorization").ShouldBeTrue();
                        response.Status.ShouldBe(scenario.Status.ShouldNotBeNull());
                        BoundaryHeads.AssertDocument(refused, """{"error":{"code":"unauthorized","message":"The gateway rejected authentication or authorization for routing catalog metadata."}}""", isError: true);
                        HeadDiagnostics.AssertMetadataOnly(refused, forwarder.Url, response.Status, process: true);
                        expectedRequests = 1;
                        observedStatus = response.Status;
                        responseFormat = "empty";
                        if (response.Body.Length != 0)
                        {
                            response.MediaType.ShouldBe("application/problem+json");
                            using JsonDocument problem = JsonDocument.Parse(response.Body);
                            problem.RootElement.GetProperty("status").GetInt32().ShouldBe(response.Status);
                            problem.RootElement.GetProperty("reasonCode").GetString().ShouldBe(scenario.Reason);
                            responseFormat = "problem+json";
                        }
                    }
                    else
                    {
                        AssertGatewayRefusal(refused, forwarder, postRequests, scenario.Status.ShouldNotBeNull(), scenario.Reason, operation);
                        expectedRequests = 1;
                        var response = forwarder.PostResponses[^1];
                        observedStatus = response.Status;
                        responseFormat = response.Body.Length == 0 ? "empty" : "problem+json";
                    }
                    JsonElement after = await ReadAsync(Party, active: true);
                    JsonElement.DeepEquals(before, after).ShouldBeTrue("A rejected call changed the authorized persisted read.");
                    long durableAfter = await PersistedPartyEvents.RequireUnchangedSequenceAsync(persistedState, "tenant-b", Party, durableBefore, cancellation);
                    receipts.Add(new { scenario = scenario.Name, head = mcp ? "mcp" : "cli", kind = command ? "command" : "query",
                        status = observedStatus, gatewayRequests = expectedRequests, responseFormat,
                        publicError, durableSequenceBefore = durableBefore, durableSequenceAfter = durableAfter,
                        persistedBeforeSha256 = Hash(before), persistedAfterSha256 = Hash(after) });
                }
                if (mcp)
                {
                    int requests = forwarder.Requests.Count;
                    string operation = command ? "parties.deactivate-party" : "parties.get-party";
                    long localSequenceBefore = await PersistedPartyEvents.ReadSequenceAsync(persistedState, "tenant-b", Party, cancellation);
                    HeadResult denied = await InvokeAsync(true, command, operation, Payload(Party), "tenant-a", authorizedToken,
                        perCallTenant: "tenant-b");
                    AssertLocal(denied, operation, "Per-call tenant override is disabled.");
                    forwarder.Requests.Count.ShouldBe(requests);
                    JsonElement.DeepEquals(active, await ReadAsync(Party, active: true)).ShouldBeTrue();
                    long localSequenceAfter = await PersistedPartyEvents.RequireUnchangedSequenceAsync(persistedState, "tenant-b", Party, localSequenceBefore, cancellation);
                    int postRequests = forwarder.PostRequests.Count;
                    long gatewaySequenceBefore = await PersistedPartyEvents.ReadSequenceAsync(persistedState, "tenant-b", Party, cancellation);
                    HeadResult crossTenant = await InvokeAsync(true, command, operation, Payload(Party), "tenant-a",
                        fixture.CreateBoundaryIdentity(), perCallTenant: "tenant-b", allowOverride: true);
                    AssertGatewayRefusal(crossTenant, forwarder, postRequests, 403, "tenant_mismatch", operation);
                    JsonElement.DeepEquals(active, await ReadAsync(Party, active: true)).ShouldBeTrue();
                    long gatewaySequenceAfter = await PersistedPartyEvents.RequireUnchangedSequenceAsync(persistedState, "tenant-b", Party, gatewaySequenceBefore, cancellation);
                    receipts.Add(new { scenario = "mcp-override-disabled-and-authorized-selection-denied", kind = command ? "command" : "query",
                        gatewayRequests = 1, localSequenceBefore, localSequenceAfter, gatewaySequenceBefore, gatewaySequenceAfter, persistedAfterSha256 = Hash(active) });
                }
                foreach (string tenant in new[] { "platform:tenants", "system", "SYSTEM", "tenant-\u0430", "\u0130", "\uff54\uff45\uff4e\uff41\uff4e\uff54" })
                {
                    int requests = forwarder.Requests.Count;
                    string operation = command ? "parties.deactivate-party" : "parties.get-party";
                    long durableBefore = await PersistedPartyEvents.ReadSequenceAsync(persistedState, "tenant-b", Party, cancellation);
                    HeadResult refused = await InvokeAsync(mcp, command, operation, Payload(Party), tenant, authorizedToken);
                    AssertLocal(refused, operation, tenant.Equals("system", StringComparison.OrdinalIgnoreCase)
                        ? "The public tenant 'system' is reserved." : "The tenant does not match the Gateway tenant pattern.");
                    forwarder.Requests.Count.ShouldBe(requests);
                    JsonElement.DeepEquals(active, await ReadAsync(Party, active: true)).ShouldBeTrue();
                    long durableAfter = await PersistedPartyEvents.RequireUnchangedSequenceAsync(persistedState, "tenant-b", Party, durableBefore, cancellation);
                    receipts.Add(new { scenario = "invalid-public-tenant", tenant, head = mcp ? "mcp" : "cli",
                        kind = command ? "command" : "query", gatewayRequests = 0, durableSequenceBefore = durableBefore,
                        durableSequenceAfter = durableAfter, persistedAfterSha256 = Hash(active) });
                }
            }
            // Missing aggregate: the command is submitted once, and independent authorized reads prove absence.
            foreach (bool mcp in new[] { false, true })
            {
                string target = Missing + (mcp ? "-mcp" : "-cli");
                await RequireAbsentAsync(target);
                int beforeMissing = forwarder.PostRequests.Count;
                HeadResult missing = await InvokeAsync(mcp, true, "parties.deactivate-party", Payload(target), "tenant-b", authorizedToken);
                AssertGatewayRefusal(missing, forwarder, beforeMissing, 404, "party-not-found", "parties.deactivate-party");
                await RequireAbsentAsync(target);
                receipts.Add(new { scenario = "C05-missing", head = mcp ? "mcp" : "cli", status = 404,
                    reason = "party-not-found", persistedPartyAbsentBeforeAndAfter = true });
            }

            // Separate processes are required for truly concurrent CLI calls: Console capture is process-global.
            int beforeConcurrent = forwarder.PostRequests.Count;
            Task capturedPair = forwarder.CaptureConcurrentPairAsync(TimeSpan.FromSeconds(15));
            HeadResult[] concurrent = await Task.WhenAll(ConcurrentDeactivateAsync(), ConcurrentDeactivateAsync());
            await capturedPair;
            forwarder.PostRequests.Count.ShouldBe(beforeConcurrent + 2);
            foreach (var response in forwarder.PostResponses.Skip(beforeConcurrent))
            {
                response.Status.ShouldBe(202);
                using JsonDocument request = JsonDocument.Parse(response.Request.Body);
                string messageId = request.RootElement.GetProperty("messageId").GetString()!;
                HeadResult result = concurrent.Single(candidate => JsonDocument.Parse(candidate.Document).RootElement
                    .GetProperty("messageId").GetString() == messageId);
                BoundaryHeads.AssertCommandAccepted(result, "parties.deactivate-party", "tenant-b", Party, response.Request, response.Body);
            }
            string[] messageIds = forwarder.PostRequests.Skip(beforeConcurrent).Select(request =>
                JsonDocument.Parse(request.Body).RootElement.GetProperty("messageId").GetString()!).ToArray();
            messageIds.Distinct(StringComparer.Ordinal).Count().ShouldBe(2);
            JsonElement inactive = await ReadAsync(Party, active: false);
            long sequence = await PersistedPartyEvents.RequireOneDeactivationAsync(persistedState, "tenant-b", Party, cancellation);
            receipts.Add(new { scenario = "C05-concurrent-repeat", accepted = 2, distinctMessageIds = messageIds,
                persistedDeactivationEvents = 1, sequence, persistedAfterSha256 = Hash(inactive) });
            object partiesC05 = new { result = "unresolved", reason = "Supplemental real legacy host and lifecycle qualification was not requested." };
            object partiesCompositeBounds = new { result = "unresolved", reason = "Supplemental real legacy host and bounds qualification was not requested." };
            if (Environment.GetEnvironmentVariable("MCPCLI_QUALIFY_PARTIES_C05") == "1")
            {
                await using LegacyPartiesMcpHost legacy = await LegacyPartiesMcpHost.StartAsync(forwarder.Url, cancellation);
                partiesC05 = await C05DeleteQualification.ExecuteAsync(fixture, forwarder, legacy, persistedState, authorizedToken,
                    CreateForSupplementAsync, ReadAsync,
                    (mcp, operation, id) => InvokeAsync(mcp, true, operation, Payload(id), "tenant-b", authorizedToken), cancellation);
                partiesCompositeBounds = await CompositeBoundsQualification.ExecuteAsync(legacy, forwarder, persistedState, authorizedToken,
                    CreateForSupplementAsync, ReadAsync, RequireAbsentAsync,
                    (mcp, operation, payload) => InvokeAsync(mcp, true, operation, payload, "tenant-b", authorizedToken), cancellation);
            }
            string output = Environment.GetEnvironmentVariable("MCPCLI_LIVE_OUTPUT")
                ?? throw new InvalidOperationException("The isolated boundary case needs its evidence output directory.");
            await File.WriteAllTextAsync(Path.Combine(output, "boundary-result.json"), JsonSerializer.Serialize(new
            { result = "passed", identityAuthority = "Gateway checks exact signed tenant grants; administrator bootstrap independently reads persisted membership.", cases = receipts, partiesC05, partiesCompositeBounds },
                new JsonSerializerOptions { WriteIndented = true }), cancellation);

            async Task CreateForSupplementAsync(string id) => _ = await CreateAndProveActorAsync(mcp: false, id);

            async Task<JsonElement> CreateAndProveActorAsync(bool mcp, string target)
            {
                string payload = JsonSerializer.Serialize(new { PartyId = target, Type = "Person",
                    PersonDetails = new { FirstName = "BoundaryPrivateMarker", LastName = "MustNotBeDisclosed" } });
                int before = forwarder.PostResponses.Count;
                HeadResult created = await InvokeAsync(mcp, true, "parties.create-party", payload, "tenant-b",
                    authorizedToken);
                forwarder.PostResponses.Count.ShouldBe(before + 1);
                var creation = forwarder.PostResponses[^1];
                creation.Status.ShouldBe(202);
                BoundaryHeads.AssertCommandAccepted(created, "parties.create-party", "tenant-b", target, creation.Request, creation.Body);
                HeadDiagnostics.AssertGatewayOnly(created, forwarder.Url, "/api/v1/commands", 202, process: true);
                JsonElement business = await ReadAsync(target, active: true);
                using JsonDocument result = JsonDocument.Parse(created.Document);
                string correlationId = result.RootElement.GetProperty("correlationId").GetString()!;
                await PersistedPartyEvents.RequireCreationActorAsync(persistedState, "tenant-b", target,
                    correlationId, AspireTopologyFixture.AdministratorId, cancellation);
                receipts.Add(new { scenario = "G04-persisted-actor", head = mcp ? "mcp" : "cli",
                    persistedActorMatchesSignedSubject = true, acceptedCorrelationMatches = true });
                return business;
            }

            async Task<HeadResult> InvokeAsync(bool mcp, bool command, string operation, string payload, string tenant, string? token,
                string? perCallTenant = null, bool allowOverride = false)
            {
                var environment = new Dictionary<string, string?>
                {
                    ["EVENTSTORE_GATEWAY"] = forwarder.Url,
                    ["EVENTSTORE_ISSUER"] = TopologyConfiguration.NativeFixtureIssuer,
                    ["EVENTSTORE_AUDIENCE"] = TopologyConfiguration.NativeFixtureAudience,
                    ["EVENTSTORE_TOKEN_SOURCE"] = "bearer-env",
                    ["EVENTSTORE_TOKEN"] = token,
                };
                var globals = new List<string> { "--tenant", tenant };
                if (allowOverride) globals.Add("--allow-tenant-override");
                HeadResult result;
                if (mcp)
                {
                    var arguments = new Dictionary<string, object?> { ["operation"] = operation, ["payload"] = payload };
                    if (perCallTenant is not null) arguments["tenant"] = perCallTenant;
                    result = await BoundaryHeads.InvokeMcpAsync(profile, environment, globals,
                        command ? "send_command" : "run_query", arguments);
                }
                else result = await BoundaryHeads.InvokeCliAsync(profile, environment,
                    [command ? "send" : "query", operation, "--payload", payload, .. globals]);
                if (token is not null) Channels(result).ShouldNotContain(token);
                if (operation != "parties.create-party")
                    foreach (string marker in new[] { "BoundaryPrivateMarker", "MustNotBeDisclosed" })
                        Channels(result).ShouldNotContain(marker);
                return result;
            }

            async Task<HeadResult> ConcurrentDeactivateAsync()
            {
                // The shared launcher pins the working directory and Production environment; each process keeps its own profile path.
                HeadResult result = await BoundaryHeads.InvokeCliAsync(Path.Combine(directory, Guid.NewGuid().ToString("N") + ".json"),
                    new Dictionary<string, string?>
                    {
                        ["EVENTSTORE_GATEWAY"] = forwarder.Url,
                        ["EVENTSTORE_ISSUER"] = TopologyConfiguration.NativeFixtureIssuer,
                        ["EVENTSTORE_AUDIENCE"] = TopologyConfiguration.NativeFixtureAudience,
                        ["EVENTSTORE_TOKEN_SOURCE"] = "bearer-env",
                        ["EVENTSTORE_TOKEN"] = authorizedToken,
                    },
                    ["send", "parties.deactivate-party", "--payload", Payload(Party), "--tenant", "tenant-b"]);
                Channels(result).ShouldNotContain(authorizedToken);
                HeadDiagnostics.AssertGatewayOnly(result, forwarder.Url, "/api/v1/commands", 202);
                return result;
            }
        }
        finally { Directory.Delete(directory, recursive: true); }

        async Task<JsonElement> ReadAsync(string id, bool active)
        {
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
            deadline.CancelAfter(TimeSpan.FromSeconds(45));
            while (true)
            {
                try
                {
                    EventStoreQueryResult result = await authorized.SubmitQueryAsync(Query(id), cancellationToken: deadline.Token);
                    if (result.Payload is { } payload && payload.GetProperty("isActive").GetBoolean() == active)
                    {
                        // Freshness reports this observation's clock; compare all persisted business members.
                        JsonObject business = JsonNode.Parse(payload.GetRawText())!.AsObject();
                        business.Remove("freshness");
                        return JsonSerializer.SerializeToElement(business);
                    }
                }
                catch (EventStoreGatewayException missing) when (missing.StatusCode == 404
                    || missing.StatusCode == 500 && missing.ReasonCode == QueryProblemReasonCodes.InternalError
                        && missing.Detail == QueryAdapterFailureReason.ReadModelUnavailable) { }
                await Task.Delay(250, deadline.Token);
            }
        }
        async Task RequireAbsentAsync(string id)
        {
            EventStoreGatewayException missing = await Assert.ThrowsAsync<EventStoreGatewayException>(() =>
                authorized.SubmitQueryAsync(Query(id), cancellationToken: cancellation));
            // The qualified SDK's missing-detail sentinel maps to 500 in EventStore 4.1.0 (inventory C05).
            Assert.Equal(500, missing.StatusCode);
            Assert.Equal(QueryProblemReasonCodes.InternalError, missing.ReasonCode);
            Assert.Equal(QueryAdapterFailureReason.ReadModelUnavailable, missing.Detail);
            await PersistedPartyEvents.RequireNoPartyCreatedAsync(persistedState, "tenant-b", id, cancellation);
        }
    }

    private static SubmitQueryRequest Query(string id) => new("tenant-b", "party", id, "PartyDetail", "party-detail",
        JsonSerializer.SerializeToElement(new { PartyId = id }));
    private static string Payload(string id) => JsonSerializer.Serialize(new { PartyId = id });
    private static string Hash(JsonElement value) => Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(value.GetRawText())));
    private static string Channels(HeadResult result) => result.AllChannels;
    private static void AssertLocal(HeadResult result, string operation, string message)
    {
        BoundaryHeads.AssertDocument(result, JsonSerializer.Serialize(new { error = new { code = "validation_failed", operation,
            violations = new[] { new { path = "/tenant", message } } } }), isError: true);
        HeadDiagnostics.AssertNoGateway(result, process: true);
    }
    /// <summary>Checks an exact public denial against the real Gateway response and head diagnostics.</summary>
    internal static void AssertGatewayRefusal(HeadResult result, LiveGatewayForwarder forwarder, int before,
        int status, string? reason, string operation)
    {
        forwarder.PostRequests.Count.ShouldBe(before + 1);
        (_, int receivedStatus, string body) = forwarder.PostResponses[^1];
        receivedStatus.ShouldBe(status);
        if (status == 401 && body.Length == 0)
        {
            BoundaryHeads.AssertAuthenticationRefusal(result, forwarder.PostRequests[^1].Headers.ContainsKey("Authorization"), emptyBody: true);
        }
        else if (status == 403 && body.Length == 0)
        {
            // The qualified Command controller refuses absent tenant grants before the structured pipeline.
            operation.ShouldBe("parties.deactivate-party");
            BoundaryHeads.AssertTenantAuthorizationRefusal(result, "tenant-b", reason!, string.Empty, emptyBody: true);
        }
        else
        {
            using JsonDocument problem = JsonDocument.Parse(body);
            JsonElement value = problem.RootElement;
            value.GetProperty("reasonCode").GetString().ShouldBe(reason);
            if (status == 401)
            {
                value.TryGetProperty("correlationId", out _).ShouldBeFalse();
                BoundaryHeads.AssertAuthenticationRefusal(result, forwarder.PostRequests[^1].Headers.ContainsKey("Authorization"));
            }
            else if (status == 403)
            {
                BoundaryHeads.AssertTenantAuthorizationRefusal(result, "tenant-b", reason!, value.GetProperty("correlationId").GetString()!);
            }
            else
            {
                var error = new Dictionary<string, object?> { ["code"] = "gateway_error", ["status"] = status };
                string? detail = value.GetProperty("detail").GetString();
                error["detail"] = detail;
                error["reason"] = reason;
                if (value.TryGetProperty("correlationId", out JsonElement correlation))
                {
                    error["correlationId"] = correlation.GetString();
                }
                foreach (string member in new[] { "retryable", "clientAction", "retryAfter" })
                    if (value.TryGetProperty(member, out JsonElement metadata)) error[member] = metadata.Clone();
                BoundaryHeads.AssertDocument(result, JsonSerializer.Serialize(new { error }), isError: true);
            }
        }
        HeadDiagnostics.AssertGatewayOnly(result, forwarder.Url, operation == "parties.get-party" ? "/api/v1/queries" : "/api/v1/commands", status, process: true);
    }
}
