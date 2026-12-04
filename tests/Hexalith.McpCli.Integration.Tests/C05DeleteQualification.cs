using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;

using Hexalith.Commons.UniqueIds;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.McpCli.Cli.Tests;

using Microsoft.Extensions.Options;

using Shouldly;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Compares real legacy and generic delete behavior against durable Parties state.</summary>
internal static class C05DeleteQualification
{
    private const string Tenant = "tenant-b";
    private const string Deactivate = "parties.deactivate-party";
    private const string CommandPath = "/api/v1/commands";
    private const string QueryPath = "/api/v1/queries";

    /// <summary>Exercises the disputed pre-read paths without changing the owner projection code.</summary>
    internal static async Task<object> ExecuteAsync(AspireTopologyFixture fixture, LiveGatewayForwarder forwarder,
        LegacyPartiesMcpHost legacy, HttpClient persistedState, string token, Func<string, Task> create, Func<string, bool, Task<JsonElement>> read,
        Func<bool, string, string, Task<HeadResult>> send, CancellationToken cancellationToken)
    {
        string? daprToken = Environment.GetEnvironmentVariable("DAPR_API_TOKEN");
        using HttpClient projection = PersistedPartyEvents.CreateClient(
            (await GatewaySidecarEndpoint.DiscoverAsync(["parties"], cancellationToken))[0], daprToken);
        using HttpClient statusHttp = GatewayHttp(fixture.GatewayEndpoint, token);
        statusHttp.DefaultRequestHeaders.Add("X-Hexalith-Tenant", Tenant);
        IEventStoreGatewayClient statusClient = Gateway(statusHttp);
        var cases = new List<object>();
        foreach (string scenario in new[] { "stale-active", "stale-inactive", "processing-restricted" })
        foreach (string head in new[] { "legacy", "cli", "mcp" })
        {
            string id = $"c05-{scenario}-{head}";
            await create(id);
            bool? staleActive = null;
            if (scenario == "stale-active")
            {
                var previous = await ReadProjectionAsync(id);
                await SeedTransitionAsync("DeactivateParty", id);
                _ = await read(id, false);
                await RestoreProjectionAsync(id, previous);
                staleActive = true;
            }
            else if (scenario == "stale-inactive")
            {
                await SeedTransitionAsync("DeactivateParty", id);
                _ = await read(id, false);
                var previous = await ReadProjectionAsync(id);
                await SeedTransitionAsync("ReactivateParty", id);
                _ = await read(id, true);
                await RestoreProjectionAsync(id, previous);
                staleActive = false;
            }
            else
            {
                using HttpClient restricted = GatewayHttp(fixture.GatewayEndpoint, fixture.CreatePartiesRestrictionSeederIdentity());
                IEventStoreGatewayClient seeder = Gateway(restricted);
                await seeder.SubmitCommandAsync(new SubmitCommandRequest(UniqueIdHelper.GenerateSortableUniqueStringId(),
                    Tenant, "party", id, "RestrictProcessing", JsonSerializer.SerializeToElement(new { PartyId = id, TenantId = Tenant, Reason = "Synthetic C05 restriction" })), cancellationToken);
                await WaitForEffectAsync(id, "ProcessingRestricted", minimum: 1);
            }

            if (staleActive is { } projected) _ = await read(id, projected);
            var before = await PersistedPartyEvents.ReadEventTypesAsync(persistedState, Tenant, id, cancellationToken);
            int position = forwarder.PostResponses.Count;
            int requestPosition = forwarder.Requests.Count;
            bool bypass = head == "legacy" && scenario == "stale-inactive";
            bool restrictedCase = scenario == "processing-restricted";
            HeadResult? generic = null;
            string? legacyCode = null;
            if (head == "legacy")
            {
                JsonElement result = await legacy.CallAsync("delete_party", new Dictionary<string, object?> { ["partyId"] = id },
                    Tenant, AspireTopologyFixture.AdministratorId, token, cancellationToken);
                legacyCode = result.GetProperty("code").GetString();
                Assert.Equal(restrictedCase ? "validation_failed" : "success", result.GetProperty("category").GetString());
                if (!restrictedCase)
                {
                    JsonElement data = result.GetProperty("data");
                    Assert.False(data.GetProperty("gdprErasurePerformed").GetBoolean());
                    Assert.Equal("soft-deactivation", data.GetProperty("operation").GetString());
                    if (bypass)
                    {
                        Assert.True(data.GetProperty("idempotent").GetBoolean());
                        Assert.Equal("parties-mcp-delete-idempotent", legacyCode);
                    }
                }
            }
            else generic = await send(head == "mcp", Deactivate, id);

            var responses = forwarder.PostResponses.Skip(position).ToArray();
            string[] paths = head != "legacy" ? [CommandPath] : bypass ? [QueryPath] : [QueryPath, CommandPath];
            Assert.Equal(paths, forwarder.Requests.Skip(requestPosition).Select(request => request.Path));
            Assert.Equal(paths, responses.Select(response => response.Request.Path));
            var journal = new List<object>();
            foreach (var response in responses)
            {
                Assert.True(response.Request.Headers.TryGetValue("Authorization", out string? authorization)
                    && string.Equals(authorization, "Bearer " + token, StringComparison.Ordinal), "The head did not forward the exact synthetic credential.");
                using JsonDocument request = JsonDocument.Parse(response.Request.Body);
                Assert.Equal(id, request.RootElement.GetProperty("aggregateId").GetString());
                Assert.Equal(Tenant, request.RootElement.GetProperty("tenant").GetString());
                if (response.Request.Path == QueryPath)
                {
                    Assert.Equal("PartyDetail", request.RootElement.GetProperty("queryType").GetString());
                    Assert.Equal("party-detail", request.RootElement.GetProperty("projectionType").GetString());
                    Assert.Equal(id, request.RootElement.GetProperty("entityId").GetString());
                    response.Status.ShouldBe(200);
                    using JsonDocument readBody = JsonDocument.Parse(response.Body);
                    bool observedActive = readBody.RootElement.GetProperty("payload").GetProperty("isActive").GetBoolean();
                    Assert.Equal(staleActive ?? true, observedActive);
                    string? provenance = readBody.RootElement.GetProperty("metadata").GetProperty("provenance").GetString();
                    Assert.Equal("ProjectionBacked", provenance);
                    journal.Add(new { path = QueryPath, status = response.Status, queryType = "PartyDetail", projectionType = "party-detail", provenance, observedActive });
                }
                else
                {
                    string? commandType = request.RootElement.GetProperty("commandType").GetString();
                    Assert.True(commandType is "DeactivateParty" or "Hexalith.Parties.Contracts.Commands.DeactivateParty");
                    response.Status.ShouldBe(restrictedCase ? 422 : 202);
                    if (restrictedCase)
                    {
                        using JsonDocument problem = JsonDocument.Parse(response.Body);
                        Assert.Equal("party-processing-restricted", problem.RootElement.GetProperty("reasonCode").GetString());
                        if (generic is not null)
                            SharedHeadBoundaryTests.AssertGatewayRefusal(generic, forwarder, position, 422, "party-processing-restricted", Deactivate);
                    }
                    int? committedEvents = null;
                    if (!restrictedCase)
                    {
                        if (generic is not null)
                            BoundaryHeads.AssertCommandAccepted(generic, Deactivate, Tenant, id, response.Request, response.Body);
                        string messageId = request.RootElement.GetProperty("messageId").GetString()!;
                        string correlationId = request.RootElement.GetProperty("correlationId").GetString()!;
                        CommandStatusQueryResponse completed = await WaitForCompletionAsync(statusClient, messageId, cancellationToken);
                        Assert.Equal(correlationId, completed.CorrelationId);
                        Assert.Equal(Tenant, completed.TenantId);
                        Assert.Equal("party", completed.Domain);
                        Assert.Equal(id, completed.AggregateId);
                        committedEvents = completed.EventCount;
                        Assert.Equal(scenario == "stale-active" ? 0 : 1, committedEvents);
                    }
                    journal.Add(new { path = CommandPath, status = response.Status, commandType, committedEvents,
                        reason = restrictedCase ? "party-processing-restricted" : null });
                }
            }

            int expectedDeactivations = scenario == "stale-inactive" && !bypass ? 1 : 0;
            if (expectedDeactivations == 1) await WaitForEffectAsync(id, "PartyDeactivated", minimum: 2);
            var after = await PersistedPartyEvents.ReadEventTypesAsync(persistedState, Tenant, id, cancellationToken);
            Assert.True(after.Take(before.Count).SequenceEqual(before));
            string[] delta = after.Skip(before.Count).Select(item => EventName(item.Type)).ToArray();
            if (restrictedCase) Assert.All(delta, name => Assert.Equal("PartyProcessingRestricted", name));
            else Assert.Equal(expectedDeactivations == 1 ? ["PartyDeactivated"] : Array.Empty<string>(), delta);
            cases.Add(new
            {
                scenario, head, legacyCode, projectedActiveBefore = staleActive,
                gatewayJournal = journal,
                commandOutcome = bypass ? "not-submitted" : restrictedCase ? "rejected" : expectedDeactivations == 1 ? "deactivated" : "no-op",
                beforeSequence = before.Count, afterSequence = after.Count, eventDelta = delta,
            });
        }

        return new
        {
            result = "partial", legacy.SourceCommit, legacy.ExecutableSha256,
            sourceFixtureSha256 = Environment.GetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256"),
            dispatch = "sealed native Parties SDK detail projection (PartyDetail / party-detail)", cases,
            unresolved = new[] { "Erased-detail suppression requires an owner-qualified persisted erasure fixture." },
        };

        async Task SeedTransitionAsync(string command, string id)
        {
            using HttpClient http = GatewayHttp(fixture.GatewayEndpoint, token);
            await Gateway(http).SubmitCommandAsync(new SubmitCommandRequest(UniqueIdHelper.GenerateSortableUniqueStringId(),
                Tenant, "party", id, command, JsonSerializer.SerializeToElement(new { PartyId = id })), cancellationToken);
            await WaitForEffectAsync(id, command == "DeactivateParty" ? "PartyDeactivated" : "PartyReactivated", minimum: 1);
        }

        async Task WaitForEffectAsync(string id, string type, int minimum)
        {
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            timeout.CancelAfter(TimeSpan.FromSeconds(30));
            while ((await PersistedPartyEvents.ReadEventTypesAsync(persistedState, Tenant, id, timeout.Token))
                .Count(item => EventName(item.Type) == type) < minimum)
                await Task.Delay(150, timeout.Token);
        }

        async Task<(JsonElement Value, string ETag)> ReadProjectionAsync(string id)
        {
            using HttpResponseMessage response = await projection.GetAsync("v1.0/state/statestore/" + Uri.EscapeDataString(ProjectionKey(id))
                + "?consistency=strong", cancellationToken);
            response.EnsureSuccessStatusCode();
            string tag = response.Headers.ETag?.Tag.Trim('"') ?? Assert.Single(response.Headers.GetValues("ETag"));
            using JsonDocument model = JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync(cancellationToken));
            return (model.RootElement.Clone(), tag);
        }

        async Task RestoreProjectionAsync(string id, (JsonElement Value, string ETag) snapshot)
        {
            // Replace only the isolated SDK detail with its previously observed owner-produced value.
            // The aggregate state is never rewritten. An intervening write must fail the CAS.
            var latest = await ReadProjectionAsync(id);
            Assert.NotEqual(snapshot.ETag, latest.ETag);
            Assert.False(JsonElement.DeepEquals(snapshot.Value, latest.Value));
            using HttpResponseMessage response = await projection.PostAsJsonAsync("v1.0/state/statestore", new[]
            {
                new { key = ProjectionKey(id), value = snapshot.Value, etag = latest.ETag, options = new { concurrency = "first-write" } },
            }, cancellationToken);
            response.EnsureSuccessStatusCode();
            Assert.True(JsonElement.DeepEquals(snapshot.Value, (await ReadProjectionAsync(id)).Value));
        }
    }

    private static string ProjectionKey(string id) => $"readmodel:{Tenant}:party:party-detail:{id}:detail";
    private static string EventName(string type) => type[(type.LastIndexOf('.') + 1)..];

    private static async Task<CommandStatusQueryResponse> WaitForCompletionAsync(IEventStoreGatewayClient gateway,
        string messageId, CancellationToken cancellationToken)
    {
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        deadline.CancelAfter(TimeSpan.FromSeconds(30));
        while (true)
        {
            CommandStatusQueryResponse? status = await gateway.GetCommandStatusAsync(messageId, deadline.Token);
            if (status?.Status == nameof(CommandStatus.Completed)) return status;
            Assert.False(status?.Status is nameof(CommandStatus.Rejected) or nameof(CommandStatus.TimedOut)
                || status?.Status == nameof(CommandStatus.PublishFailed) && status.Retryable is not true,
                "The accepted C05 command reached a non-completed terminal status.");
            await Task.Delay(TimeSpan.FromMilliseconds(250), deadline.Token);
        }
    }

    private static HttpClient GatewayHttp(Uri endpoint, string token)
    {
        var result = new HttpClient { BaseAddress = endpoint, Timeout = TimeSpan.FromSeconds(35) };
        result.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return result;
    }

    private static IEventStoreGatewayClient Gateway(HttpClient http) => new EventStoreGatewayClient(http, Options.Create(new EventStoreGatewayClientOptions()));
}
