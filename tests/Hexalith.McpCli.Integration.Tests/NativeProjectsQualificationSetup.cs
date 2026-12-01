using System.Net.Http.Headers;
using System.Text.Json;
using System.Text.Json.Serialization;

using Hexalith.Commons.UniqueIds;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Queries;
using Hexalith.Tenants.Contracts.Commands;
using Hexalith.Tenants.Contracts.Identity;
using Hexalith.Tenants.Contracts.Queries;

using Microsoft.Extensions.Options;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Seeds controlled synthetic folder-bound Projects records via EventStore commands for DW-82 read qualification.</summary>
internal static class NativeProjectsQualificationSetup
{
    private static readonly JsonSerializerOptions PayloadJsonOptions = new(JsonSerializerDefaults.Web)
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    };

    /// <summary>The tenant used for Projects qualification.</summary>
    internal const string TenantId = "tenant-a";

    /// <summary>The UI-surface seeder subject that submits synthetic CreateProject and SetProjectFolder commands.</summary>
    internal const string SeederId = "mcpcli-project-seeder";

    /// <summary>The enrolled tenant member subject used for authorized and permission-scoped Projects reads.</summary>
    internal const string ReaderId = "mcpcli-project-qualification-reader";

    /// <summary>The first synthetic project identifier (ordinal first).</summary>
    internal const string ProjectAId = "project-a";

    /// <summary>The second synthetic project identifier (ordinal second).</summary>
    internal const string ProjectBId = "project-b";

    /// <summary>The synthetic folder identifier bound to project-a.</summary>
    internal const string FolderAId = "folder-a";

    /// <summary>The synthetic folder identifier bound to project-b.</summary>
    internal const string FolderBId = "folder-b";

    /// <summary>The synthetic descriptive name for project-a.</summary>
    internal const string ProjectAName = "Synthetic Qualification Alpha";

    /// <summary>The synthetic description for project-a.</summary>
    internal const string ProjectADescription = "Confidential synthetic alpha description for DW-82 read qualification.";

    /// <summary>The synthetic descriptive name for project-b.</summary>
    internal const string ProjectBName = "Synthetic Qualification Beta";

    /// <summary>The synthetic description for project-b.</summary>
    internal const string ProjectBDescription = "Confidential synthetic beta description for DW-82 read qualification.";

    /// <summary>The synthetic folder display name for folder-a.</summary>
    internal const string FolderADisplayName = "Synthetic Alpha Folder";

    /// <summary>The synthetic folder display name for folder-b.</summary>
    internal const string FolderBDisplayName = "Synthetic Beta Folder";

    private const string ProjectsDomain = "projects";
    private const string CreateProjectCommandType = "Hexalith.Projects.Commands.CreateProject";
    private const string SetProjectFolderCommandType = "Hexalith.Projects.Commands.SetProjectFolder";
    private const string ListProjectsV2QueryType = "Hexalith.Projects.Queries.ListProjects.v2";
    private const string GetProjectQueryType = "Hexalith.Projects.Queries.GetProject.v1";

    /// <summary>Creates the tenant, enrolls the reader, seeds folder-bound project-a and project-b, and waits for project-reads projection readiness.</summary>
    /// <param name="fixture">The live isolated topology fixture.</param>
    /// <param name="cancellationToken">The test cancellation token.</param>
    internal static async Task PrepareAsync(AspireTopologyFixture fixture, CancellationToken cancellationToken)
    {
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        deadline.CancelAfter(TimeSpan.FromSeconds(120));

        using HttpClient adminHttp = CreateClient(fixture.GatewayEndpoint, fixture.CreateLiveIdentity());
        IEventStoreGatewayClient tenants = new EventStoreGatewayClient(adminHttp, Options.Create(new EventStoreGatewayClientOptions()));

        await SubmitTenantCommandAsync(tenants, CreateTenant.CommandType,
            new CreateTenant(TenantId, "Projects qualification fixture", null), deadline.Token).ConfigureAwait(false);
        var tenantQuery = new SubmitQueryRequest(TenantId, GetTenantQuery.Domain, TenantId, GetTenantQuery.QueryType,
            GetTenantQuery.ProjectionType, JsonSerializer.SerializeToElement(new GetTenantQuery { TenantId = TenantId }));
        await WaitForQueryAsync(tenants, tenantQuery, [404], static _ => true, deadline.Token, cancellationToken).ConfigureAwait(false);
        await SubmitTenantCommandAsync(tenants, AddUserToTenant.CommandType,
            new { TenantId, UserId = ReaderId, Role = "TenantReader" }, deadline.Token).ConfigureAwait(false);

        string seederIdentity = fixture.CreateProjectsUiSeederIdentity();
        using HttpClient seederHttp = CreateClient(fixture.GatewayEndpoint, seederIdentity);
        IEventStoreGatewayClient seeder = new EventStoreGatewayClient(seederHttp, Options.Create(new EventStoreGatewayClientOptions()));
        using HttpClient statusHttp = CreateClient(fixture.GatewayEndpoint, seederIdentity);
        statusHttp.DefaultRequestHeaders.Add("X-Hexalith-Tenant", TenantId);
        IEventStoreGatewayClient statusClient = new EventStoreGatewayClient(statusHttp, Options.Create(new EventStoreGatewayClientOptions()));

        await SeedProjectAsync(seeder, statusClient, ProjectAId, ProjectAName, ProjectADescription, FolderAId, FolderADisplayName, deadline.Token).ConfigureAwait(false);
        await SeedProjectAsync(seeder, statusClient, ProjectBId, ProjectBName, ProjectBDescription, FolderBId, FolderBDisplayName, deadline.Token).ConfigureAwait(false);

        using HttpClient readerHttp = CreateClient(fixture.GatewayEndpoint, fixture.CreateProjectsAuthorizedReaderIdentity());
        IEventStoreGatewayClient reader = new EventStoreGatewayClient(readerHttp, Options.Create(new EventStoreGatewayClientOptions()));

        var listQuery = new SubmitQueryRequest(TenantId, ProjectsDomain, ProjectsDomain, ListProjectsV2QueryType,
            Payload: JsonSerializer.SerializeToElement(new { }))
        {
            Paging = new QueryPagingOptions(PageSize: 50),
        };
        await WaitForQueryAsync(reader, listQuery, [403, 404], IsPopulatedListReady, deadline.Token, cancellationToken).ConfigureAwait(false);

        var detailQuery = new SubmitQueryRequest(TenantId, ProjectsDomain, ProjectAId, GetProjectQueryType,
            Payload: JsonSerializer.SerializeToElement(new { }));
        await WaitForQueryAsync(reader, detailQuery, [403, 404], IsProjectDetailReady, deadline.Token, cancellationToken).ConfigureAwait(false);
    }

    private static async Task SeedProjectAsync(IEventStoreGatewayClient seeder, IEventStoreGatewayClient statusClient,
        string projectId, string name, string description, string folderId, string folderDisplayName, CancellationToken cancellationToken)
    {
        string createMessageId = UniqueIdHelper.GenerateSortableUniqueStringId();
        string createTaskId = "seed-create-" + projectId;
        await seeder.SubmitCommandAsync(new SubmitCommandRequest(
            createMessageId,
            TenantId,
            ProjectsDomain,
            projectId,
            CreateProjectCommandType,
            JsonSerializer.SerializeToElement(new { name, description }, PayloadJsonOptions),
            createMessageId,
            Extensions: new Dictionary<string, string> { ["taskId"] = createTaskId }), cancellationToken).ConfigureAwait(false);
        await WaitForCommandCompletedAsync(statusClient, createMessageId, CreateProjectCommandType, projectId, cancellationToken).ConfigureAwait(false);

        string folderMessageId = UniqueIdHelper.GenerateSortableUniqueStringId();
        string folderTaskId = "seed-folder-" + projectId;
        await seeder.SubmitCommandAsync(new SubmitCommandRequest(
            folderMessageId,
            TenantId,
            ProjectsDomain,
            projectId,
            SetProjectFolderCommandType,
            JsonSerializer.SerializeToElement(new
            {
                requestSchemaVersion = "v1",
                operation = "set",
                projectId,
                folderId,
                folderMetadata = new { displayName = folderDisplayName },
                replacementConfirmed = false,
            }, PayloadJsonOptions),
            folderMessageId,
            Extensions: new Dictionary<string, string> { ["taskId"] = folderTaskId }), cancellationToken).ConfigureAwait(false);
        await WaitForCommandCompletedAsync(statusClient, folderMessageId, SetProjectFolderCommandType, projectId, cancellationToken).ConfigureAwait(false);
    }

    private static async Task WaitForCommandCompletedAsync(IEventStoreGatewayClient gateway, string messageId,
        string commandType, string aggregateId, CancellationToken cancellationToken)
    {
        while (true)
        {
            CommandStatusQueryResponse? status = await gateway.GetCommandStatusAsync(messageId, cancellationToken).ConfigureAwait(false);
            if (status is not null)
            {
                if (string.Equals(status.Status, nameof(CommandStatus.Completed), StringComparison.Ordinal))
                {
                    return;
                }

                if (string.Equals(status.Status, nameof(CommandStatus.Rejected), StringComparison.Ordinal)
                    || string.Equals(status.Status, nameof(CommandStatus.PublishFailed), StringComparison.Ordinal)
                    || string.Equals(status.Status, nameof(CommandStatus.TimedOut), StringComparison.Ordinal))
                {
                    throw new InvalidOperationException(
                        $"Seed command {commandType} for '{aggregateId}' reached terminal status '{status.Status}' (rejection='{status.RejectionEventType}', failure='{status.FailureReason}').");
                }
            }

            await Task.Delay(TimeSpan.FromMilliseconds(250), cancellationToken).ConfigureAwait(false);
        }
    }

    private static bool IsPopulatedListReady(JsonElement payload)
    {
        if (payload.ValueKind != JsonValueKind.Object
            || !payload.TryGetProperty("snapshot", out JsonElement snapshot)
            || snapshot.ValueKind != JsonValueKind.Object
            || !snapshot.TryGetProperty("responseState", out JsonElement responseState)
            || responseState.ValueKind != JsonValueKind.String
            || responseState.GetString() != "Complete"
            || !HasComponentFreshness(snapshot, "Enumeration", "Current")
            || !payload.TryGetProperty("items", out JsonElement items)
            || items.ValueKind != JsonValueKind.Array)
        {
            return false;
        }

        var ids = new List<string>();
        foreach (JsonElement item in items.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object
                || !item.TryGetProperty("projectId", out JsonElement id)
                || id.ValueKind != JsonValueKind.String
                || id.GetString() is not { } value)
            {
                return false;
            }

            ids.Add(value);
        }

        return ids.SequenceEqual([ProjectAId, ProjectBId]);
    }

    private static bool IsProjectDetailReady(JsonElement payload)
        => payload.ValueKind == JsonValueKind.Object
            && payload.TryGetProperty("projectId", out JsonElement id)
            && id.ValueKind == JsonValueKind.String
            && id.GetString() == ProjectAId
            && payload.TryGetProperty("lifecycleState", out JsonElement lifecycle)
            && lifecycle.ValueKind == JsonValueKind.String
            && lifecycle.GetString() == "Active"
            && payload.TryGetProperty("snapshot", out JsonElement snapshot)
            && snapshot.ValueKind == JsonValueKind.Object
            && HasComponentFreshness(snapshot, "Project", "Current")
            && HasComponentFreshness(snapshot, "Setup", "Current")
            && HasComponentFreshness(snapshot, "Authorization", "Current")
            && HasComponentFreshness(snapshot, "Folder", "Unavailable");

    private static bool HasComponentFreshness(JsonElement snapshot, string componentName, string expectedFreshness)
    {
        if (!snapshot.TryGetProperty("components", out JsonElement components)
            || components.ValueKind != JsonValueKind.Array)
        {
            return false;
        }

        foreach (JsonElement component in components.EnumerateArray())
        {
            if (component.ValueKind == JsonValueKind.Object
                && component.TryGetProperty("name", out JsonElement name)
                && name.ValueKind == JsonValueKind.String
                && name.GetString() == componentName
                && component.TryGetProperty("freshness", out JsonElement freshness)
                && freshness.ValueKind == JsonValueKind.String
                && freshness.GetString() == expectedFreshness)
            {
                return true;
            }
        }

        return false;
    }

    private static async Task SubmitTenantCommandAsync(IEventStoreGatewayClient tenants, string commandType,
        object payload, CancellationToken cancellationToken)
    {
        string message = UniqueIdHelper.GenerateSortableUniqueStringId();
        await tenants.SubmitCommandAsync(new SubmitCommandRequest(message, TenantPlatformScopes.Tenants, CreateTenant.Domain,
            TenantId, commandType, JsonSerializer.SerializeToElement(payload), message), cancellationToken).ConfigureAwait(false);
    }

    private static HttpClient CreateClient(Uri endpoint, string identity) => new()
    {
        BaseAddress = endpoint,
        Timeout = TimeSpan.FromSeconds(15),
        DefaultRequestHeaders = { Authorization = new AuthenticationHeaderValue("Bearer", identity) },
    };

    private static async Task WaitForQueryAsync(IEventStoreGatewayClient gateway, SubmitQueryRequest query,
        int[] pendingStatuses, Func<JsonElement, bool> isReady, CancellationToken deadlineToken, CancellationToken outerCancellation)
    {
        string lastObserved = "no response received";
        while (true)
        {
            try
            {
                EventStoreQueryResult response = await gateway.SubmitQueryAsync(query, cancellationToken: deadlineToken).ConfigureAwait(false);
                if (response.Payload is { } payload)
                {
                    if (isReady(payload))
                    {
                        return;
                    }

                    string raw = payload.GetRawText();
                    lastObserved = "HTTP 200 not ready: " + (raw.Length > 400 ? raw[..400] + "..." : raw);
                }
                else
                {
                    lastObserved = "HTTP 200 without payload";
                }
            }
            catch (EventStoreGatewayException pending) when (pendingStatuses.Contains(pending.StatusCode))
            {
                lastObserved = $"HTTP {pending.StatusCode} (reason='{pending.ReasonCode}', detail='{pending.Detail}')";
            }
            catch (OperationCanceledException ex) when (deadlineToken.IsCancellationRequested && !outerCancellation.IsCancellationRequested)
            {
                throw new TimeoutException(
                    $"Timed out waiting for query '{query.QueryType}' on '{query.AggregateId}'. Last observed: {lastObserved}", ex);
            }

            try
            {
                await Task.Delay(TimeSpan.FromMilliseconds(500), deadlineToken).ConfigureAwait(false);
            }
            catch (OperationCanceledException ex) when (deadlineToken.IsCancellationRequested && !outerCancellation.IsCancellationRequested)
            {
                throw new TimeoutException(
                    $"Timed out waiting for query '{query.QueryType}' on '{query.AggregateId}'. Last observed: {lastObserved}", ex);
            }
        }
    }
}
