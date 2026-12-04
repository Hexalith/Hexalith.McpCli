using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

using Hexalith.McpCli.Cli.Tests;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Compares typed raw input bounds and the legacy flat argument guard on the sealed Parties cohort.</summary>
internal static class CompositeBoundsQualification
{
    private const string Tenant = "tenant-b";
    private const string CommandPath = "/api/v1/commands";
    private const string NestedId = "bounds-value";
    private const string RemovalId = "bounds-remove";
    private const string ValidationRejection = "PartyCommandValidationRejected";

    /// <summary>Proves the one-unit limits, the legacy trimming difference and the durable effects without altering validation.</summary>
    internal static async Task<object> ExecuteAsync(LegacyPartiesMcpHost legacy, LiveGatewayForwarder forwarder,
        HttpClient persistedState, string token, Func<string, Task> create, Func<string, bool, Task<JsonElement>> read,
        Func<string, Task> requireAbsent, Func<bool, string, string, Task<HeadResult>> send, CancellationToken cancellationToken)
    {
        var cases = new List<object>();
        foreach (bool update in new[] { false, true })
        foreach (string head in new[] { "legacy", "cli", "mcp" })
        foreach (string scenario in head == "legacy" ? new[] { "field-limit", "field-over", "legacy-local-over" }
            : new[] { "field-limit", "field-over", "total-limit", "total-over" })
        {
            string operation = update ? "parties.update-party" : "parties.create-party";
            string tool = update ? "update_party" : "create_party";
            bool total = scenario.StartsWith("total-", StringComparison.Ordinal);
            bool above = scenario.EndsWith("-over", StringComparison.Ordinal);
            bool legacyHead = head == "legacy";
            bool local = scenario == "legacy-local-over";
            string id = $"bounds-{(update ? "update" : "create")}-{head}-{(total ? "total" : "field")}-{(local ? "local" : above ? "hi" : "lo")}";
            bool rejected = local || !legacyHead && above;
            bool remove = update && total;
            // A non-BMP character consumes two UTF-16 units. The extra raw unit is whitespace.
            const string Marker = "\U0001F642";
            string value = local ? new string('x', 513) : new string(' ', 512 - Marker.Length + (above ? 1 : 0)) + Marker;

            JsonElement? businessBefore = null;
            if (update)
            {
                await create(id);
                if (remove)
                {
                    int seedPosition = forwarder.PostResponses.Count;
                    HeadResult seeded = await send(false, operation, JsonSerializer.Serialize(new
                    {
                        PartyId = id,
                        AddIdentifiers = new[] { Identifier(id, RemovalId, "remove") },
                    }));
                    var seed = Assert.Single(forwarder.PostResponses.Skip(seedPosition));
                    Assert.Equal(202, seed.Status);
                    BoundaryHeads.AssertCommandAccepted(seeded, operation, Tenant, id, seed.Request, seed.Body);
                    _ = await WaitForBusinessAsync(id, detail => detail.GetProperty("identifiers").EnumerateArray()
                        .Any(item => item.GetProperty("id").GetString() == RemovalId));
                }
                businessBefore = await read(id, true);
            }
            else
            {
                await requireAbsent(id);
            }

            var before = await PersistedPartyEvents.ReadEventTypesAsync(persistedState, Tenant, id, cancellationToken);
            int responsePosition = forwarder.PostResponses.Count;
            int requestPosition = forwarder.Requests.Count;
            string? legacyCode = null;
            HeadResult? generic = null;
            string payload = BuildPayload(id, update, total, above, value);
            if (legacyHead)
            {
                var args = new Dictionary<string, object?> { ["partyId"] = id, [update ? "addIdentifierValue" : "identifierValue"] = value };
                if (!update)
                {
                    args["partyType"] = "person";
                    args["givenName"] = "A";
                    args["familyName"] = "B";
                }
                JsonElement result = await legacy.CallAsync(tool, args, Tenant, AspireTopologyFixture.AdministratorId, token, cancellationToken);
                legacyCode = result.GetProperty("code").GetString();
                Assert.Equal(tool, result.GetProperty("toolName").GetString());
                Assert.Equal(local ? "validation_failed" : "success", result.GetProperty("category").GetString());
                if (local) Assert.Equal("parties-mcp-payload-too-large", legacyCode);
            }
            else
            {
                generic = await send(head == "mcp", operation, payload);
            }

            object? journal = null;
            if (local)
            {
                Assert.Empty(forwarder.Requests.Skip(requestPosition));
                Assert.Empty(forwarder.PostResponses.Skip(responsePosition));
            }
            else
            {
                Assert.Equal(CommandPath, Assert.Single(forwarder.Requests.Skip(requestPosition)).Path);
                var response = Assert.Single(forwarder.PostResponses.Skip(responsePosition));
                Assert.Equal(CommandPath, response.Request.Path);
                Assert.True(response.Request.Headers.TryGetValue("Authorization", out string? auth)
                    && string.Equals(auth, "Bearer " + token, StringComparison.Ordinal), "The head did not forward the exact synthetic credential.");
                using JsonDocument request = JsonDocument.Parse(response.Request.Body);
                Assert.Equal(Tenant, request.RootElement.GetProperty("tenant").GetString());
                Assert.Equal(id, request.RootElement.GetProperty("aggregateId").GetString());
                string commandType = request.RootElement.GetProperty("commandType").GetString()!;
                Assert.Equal(update ? "UpdatePartyComposite" : "CreatePartyComposite", ShortName(commandType));
                JsonElement sent = request.RootElement.GetProperty("payload");
                int[] lengths = Read(sent, update ? "AddIdentifiers" : "Identifiers").EnumerateArray()
                    .Select(item => Read(item, "Value").GetString()!.Length).ToArray();
                if (legacyHead) Assert.Equal(new[] { Marker.Length }, lengths);
                else if (total)
                {
                    Assert.Equal(8, lengths.Length);
                    Assert.All(lengths, length => Assert.InRange(length, 1, 512));
                    Assert.Equal(4096 + (above ? 1 : 0), RawLength(sent));
                }
                else Assert.Equal(new[] { value.Length }, lengths);

                Assert.Equal(rejected ? 422 : 202, response.Status);
                const string reason = "party-command-validation-rejected";
                if (rejected)
                    SharedHeadBoundaryTests.AssertGatewayRefusal(generic!, forwarder, responsePosition, 422, reason, operation);
                else if (generic is not null)
                    BoundaryHeads.AssertCommandAccepted(generic, operation, Tenant, id, response.Request, response.Body);
                journal = new { path = CommandPath, status = response.Status, commandType, sentRawUnits = RawLength(sent),
                    identifierValueUnits = lengths, reason = rejected ? reason : null };
            }

            JsonElement? businessAfter;
            if (rejected)
            {
                if (update)
                {
                    businessAfter = await read(id, true);
                    Assert.True(JsonElement.DeepEquals(businessBefore!.Value, businessAfter.Value), "A refused write changed the persisted party detail.");
                }
                else
                {
                    await requireAbsent(id);
                    businessAfter = null;
                }
            }
            else
            {
                businessAfter = await WaitForBusinessAsync(id, detail =>
                {
                    JsonElement.ArrayEnumerator entries = detail.GetProperty("identifiers").EnumerateArray();
                    return entries.Count() == 1 && (!remove || entries.All(item => item.GetProperty("id").GetString() != RemovalId));
                });
            }

            var after = await PersistedPartyEvents.ReadEventTypesAsync(persistedState, Tenant, id, cancellationToken);
            Assert.Equal(before, after.Take(before.Count));
            string[] delta = after.Skip(before.Count).Select(item => ShortName(item.Type)).ToArray();
            if (local) Assert.Empty(delta);
            else if (rejected) Assert.All(delta, eventName => Assert.Equal(ValidationRejection, eventName));
            else if (!update) Assert.Equal(new[] { "PartyCreated", "PartyDisplayNameDerived", "IdentifierAdded" }, delta);
            else Assert.Equal(remove ? new[] { "IdentifierAdded", "IdentifierRemoved" } : new[] { "IdentifierAdded" }, delta);
            cases.Add(new { operation, scenario, head, legacyCode, inputFieldUnits = total ? (int?)null : value.Length,
                gatewayJournal = journal, beforeSequence = before.Count, afterSequence = after.Count, eventDelta = delta,
                businessBeforeSha256 = Hash(businessBefore), businessAfterSha256 = Hash(businessAfter) });
        }

        return new { result = "observed", legacy.SourceCommit, legacy.ExecutableSha256, cases,
            limitation = "The flat legacy API cannot encode the repeated nested entries in the typed total-bound probes." };

        async Task<JsonElement> WaitForBusinessAsync(string id, Func<JsonElement, bool> predicate)
        {
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            timeout.CancelAfter(TimeSpan.FromSeconds(35));
            while (true)
            {
                JsonElement detail = await read(id, true);
                if (predicate(detail)) return detail;
                await Task.Delay(TimeSpan.FromMilliseconds(250), timeout.Token);
            }
        }
    }

    private static string BuildPayload(string id, bool update, bool total, bool above, string value)
    {
        const int repeats = 8;
        string[] removalIds = update && total ? [RemovalId, RemovalId] : [];
        // The middle siblings carry the same ID and value. The final occurrence spends the remaining
        // budget and only its last unit differs across the 4096/4097 pair.
        int remaining = 4096 - id.Length - (update ? removalIds.Sum(entry => entry.Length) : 2)
            - repeats * (id.Length + NestedId.Length);
        static string Padded(int count) => new string(' ', count - 1) + "x";
        string[] values = total ? [.. Enumerable.Repeat(Padded(remaining / repeats), repeats - 1),
            Padded(remaining - (remaining / repeats * (repeats - 1)) + (above ? 1 : 0))] : [value];
        object[] entries = values.Select(item => Identifier(id, NestedId, item)).ToArray();
        return update
            ? JsonSerializer.Serialize(new { PartyId = id, AddIdentifiers = entries, RemoveIdentifierIds = removalIds })
            : JsonSerializer.Serialize(new { PartyId = id, Type = "Person", PersonDetails = new { FirstName = "A", LastName = "B" }, Identifiers = entries });
    }

    private static object Identifier(string party, string identifier, string value)
        => new { PartyId = party, IdentifierId = identifier, Type = "Other", Value = value };

    private static JsonElement Read(JsonElement payload, string key)
        => payload.EnumerateObject().Single(member => member.Name.Equals(key, StringComparison.OrdinalIgnoreCase)).Value;

    private static int RawLength(JsonElement value)
        => value.ValueKind switch
        {
            // Typed enum strings on the wire are not owner string fields after deserialization.
            JsonValueKind.Object => value.EnumerateObject().Where(member => !member.Name.Equals("type", StringComparison.OrdinalIgnoreCase))
                .Sum(member => RawLength(member.Value)),
            JsonValueKind.Array => value.EnumerateArray().Sum(RawLength),
            JsonValueKind.String => value.GetString()!.Length,
            _ => 0,
        };

    private static string ShortName(string type) => type[(type.LastIndexOf('.') + 1)..];

    private static string? Hash(JsonElement? element) => element is { } value
        ? Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(value.GetRawText()))) : null;
}
