using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;

using Hexalith.EventStore.Aspire;
using Hexalith.EventStore.Contracts.Queries;
using Hexalith.McpCli.AppHost;
using Hexalith.McpCli.Cli.Tests;

using ModelContextProtocol.Protocol;

using Shouldly;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Proves populated paged Projects reads, authorized detail reads, and 403/404 denials with CLI/MCP parity under DW-82.</summary>
[Collection("AspireTopology")]
[Trait("Category", "Integration")]
public sealed class ProjectsReadQualificationTests(AspireTopologyFixture fixture)
{
    private const string ListProjectsV2QueryType = "Hexalith.Projects.Queries.ListProjects.v2";
    private const string GetProjectQueryType = "Hexalith.Projects.Queries.GetProject.v1";

    private static readonly string[] ProtectedValues =
    [
        NativeProjectsQualificationSetup.ProjectAId,
        NativeProjectsQualificationSetup.ProjectBId,
        NativeProjectsQualificationSetup.ProjectAName,
        NativeProjectsQualificationSetup.ProjectADescription,
        NativeProjectsQualificationSetup.ProjectBName,
        NativeProjectsQualificationSetup.ProjectBDescription,
        NativeProjectsQualificationSetup.FolderAId,
        NativeProjectsQualificationSetup.FolderBId,
        NativeProjectsQualificationSetup.FolderADisplayName,
        NativeProjectsQualificationSetup.FolderBDisplayName,
    ];

    private static readonly string[] DescriptiveValues =
    [
        NativeProjectsQualificationSetup.ProjectAName,
        NativeProjectsQualificationSetup.ProjectADescription,
        NativeProjectsQualificationSetup.ProjectBName,
        NativeProjectsQualificationSetup.ProjectBDescription,
    ];

    private static readonly string[] DescribeProjectAIsolationMarkers =
    [
        NativeProjectsQualificationSetup.ProjectBId,
        NativeProjectsQualificationSetup.ProjectBName,
        NativeProjectsQualificationSetup.ProjectBDescription,
        NativeProjectsQualificationSetup.FolderBId,
        NativeProjectsQualificationSetup.FolderBDisplayName,
        NativeProjectsQualificationSetup.FolderADisplayName,
    ];

    /// <summary>Executes populated ordered paging, authorized safe/inspected detail reads, positive controls, and Gateway/owner denials across CLI and stdio MCP.</summary>
    [Fact]
    public async Task QualifiesPopulatedReadsAndAccessDenial()
    {
        fixture.SkipIfUnavailable();
        CancellationToken cancellation = TestContext.Current.CancellationToken;
        await fixture.RequireAdministratorAuthorityAsync(cancellation);
        await fixture.RequireProjectionWriterAsync(cancellation);
        await NativeProjectsQualificationSetup.PrepareAsync(fixture, cancellation);

        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-projects-qual-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        var receipts = new List<object>();

        try
        {
            await using var forwarder = new LiveGatewayForwarder(fixture.GatewayEndpoint);
            string profile = Path.Combine(directory, "mcpcli.json");
            const string inspectPayload = """{"inspectDescriptiveMetadata":true}""";

            // 1. Populated list page 1: pageSize=1 returns project-a, Complete, Enumeration: Current, hasMore: true, nonempty nextCursor.
            string authorizedToken = fixture.CreateProjectsAuthorizedReaderIdentity();
            (HeadResult cliPage1, HeadResult mcpPage1) = await InvokeDualQueryAsync(
                forwarder, profile, "projects.list", "{}", authorizedToken,
                aggregateId: null, pageSize: 1, cursor: null, expectedStatus: 200);
            string cliNextCursor = AssertPopulatedListPage(cliPage1, NativeProjectsQualificationSetup.ProjectAId, expectedHasMore: true);
            string mcpNextCursor = AssertPopulatedListPage(mcpPage1, NativeProjectsQualificationSetup.ProjectAId, expectedHasMore: true);
            AssertNoMarkers(cliPage1.AllChannels, DescriptiveValues);
            AssertNoMarkers(mcpPage1.AllChannels, DescriptiveValues);
            AssertCanonicalSuccessParity(cliPage1, mcpPage1, maskCursor: true);
            receipts.Add(new
            {
                scenario = "populated-list-page-1",
                operation = "projects.list",
                httpStatus = 200,
                items = new[] { NativeProjectsQualificationSetup.ProjectAId },
                responseState = "Complete",
                enumerationFreshness = "Current",
                paging = new { pageSize = 1, hasMore = true, nextCursorPresent = true },
                descriptiveMetadataOmitted = true,
                cliMcpParity = true,
            });

            // 2. Populated cursor page 2: pageSize=1 + cursor returns project-b, Complete, hasMore: false, no nextCursor.
            (HeadResult cliPage2, HeadResult mcpPage2) = await InvokeDualQueryAsync(
                forwarder, profile, "projects.list", "{}", authorizedToken,
                aggregateId: null, pageSize: 1, cursor: cliNextCursor, expectedStatus: 200, mcpCursorOverride: mcpNextCursor);
            _ = AssertPopulatedListPage(cliPage2, NativeProjectsQualificationSetup.ProjectBId, expectedHasMore: false);
            _ = AssertPopulatedListPage(mcpPage2, NativeProjectsQualificationSetup.ProjectBId, expectedHasMore: false);
            AssertNoMarkers(cliPage2.AllChannels, DescriptiveValues);
            AssertNoMarkers(mcpPage2.AllChannels, DescriptiveValues);
            AssertCanonicalSuccessParity(cliPage2, mcpPage2, maskCursor: false);
            receipts.Add(new
            {
                scenario = "populated-list-cursor-page-2",
                operation = "projects.list",
                httpStatus = 200,
                items = new[] { NativeProjectsQualificationSetup.ProjectBId },
                responseState = "Complete",
                enumerationFreshness = "Current",
                paging = new { pageSize = 1, hasMore = false, nextCursorPresent = false },
                descriptiveMetadataOmitted = true,
                cliMcpParity = true,
            });

            // 3a. Authorized detail read (safe metadata {}): omits name/description; Project/Setup/Authorization Current; Folder Unavailable.
            (HeadResult cliSafeDetail, HeadResult mcpSafeDetail) = await InvokeDualQueryAsync(
                forwarder, profile, "projects.describe", "{}", authorizedToken,
                aggregateId: NativeProjectsQualificationSetup.ProjectAId, pageSize: null, cursor: null, expectedStatus: 200);
            AssertAuthorizedDetail(cliSafeDetail, inspected: false);
            AssertAuthorizedDetail(mcpSafeDetail, inspected: false);
            AssertNoMarkers(cliSafeDetail.AllChannels, DescriptiveValues);
            AssertNoMarkers(mcpSafeDetail.AllChannels, DescriptiveValues);
            AssertNoMarkers(cliSafeDetail.AllChannels, DescribeProjectAIsolationMarkers);
            AssertNoMarkers(mcpSafeDetail.AllChannels, DescribeProjectAIsolationMarkers);
            AssertCanonicalSuccessParity(cliSafeDetail, mcpSafeDetail, maskCursor: false);
            receipts.Add(new
            {
                scenario = "authorized-detail-safe",
                operation = "projects.describe",
                aggregateId = NativeProjectsQualificationSetup.ProjectAId,
                httpStatus = 200,
                responseState = "Unavailable",
                lifecycleState = "Active",
                components = new { Project = "Current", Setup = "Current", Authorization = "Current", Folder = "Unavailable" },
                descriptiveMetadataOmitted = true,
                cliMcpParity = true,
            });

            // 3b. Authorized detail read (inspected {"inspectDescriptiveMetadata": true}): returns synthetic name/description.
            (HeadResult cliInspectedDetail, HeadResult mcpInspectedDetail) = await InvokeDualQueryAsync(
                forwarder, profile, "projects.describe", inspectPayload, authorizedToken,
                aggregateId: NativeProjectsQualificationSetup.ProjectAId, pageSize: null, cursor: null, expectedStatus: 200);
            AssertAuthorizedDetail(cliInspectedDetail, inspected: true);
            AssertAuthorizedDetail(mcpInspectedDetail, inspected: true);
            AssertNoMarkers(cliInspectedDetail.AllChannels, DescribeProjectAIsolationMarkers);
            AssertNoMarkers(mcpInspectedDetail.AllChannels, DescribeProjectAIsolationMarkers);
            AssertCanonicalSuccessParity(cliInspectedDetail, mcpInspectedDetail, maskCursor: false);
            receipts.Add(new
            {
                scenario = "authorized-detail-inspected",
                operation = "projects.describe",
                aggregateId = NativeProjectsQualificationSetup.ProjectAId,
                httpStatus = 200,
                responseState = "Unavailable",
                lifecycleState = "Active",
                components = new { Project = "Current", Setup = "Current", Authorization = "Current", Folder = "Unavailable" },
                returnedName = NativeProjectsQualificationSetup.ProjectAName,
                returnedDescription = NativeProjectsQualificationSetup.ProjectADescription,
                cliMcpParity = true,
            });

            // 4. Gateway permission denial (missing query:read -> 403 insufficient_permission) on both list and describe.
            string gatewayDeniedToken = fixture.CreateProjectsGatewayDeniedIdentity();
            await AssertDualDenialAsync(
                forwarder, profile, receipts, "gateway-denial-missing-query-read-list",
                "projects.list", "{}", gatewayDeniedToken, aggregateId: null, pageSize: 1,
                expectedStatus: 403, expectedReason: "insufficient_permission");
            await AssertDualDenialAsync(
                forwarder, profile, receipts, "gateway-denial-missing-query-read-describe",
                "projects.describe", "{}", gatewayDeniedToken, aggregateId: NativeProjectsQualificationSetup.ProjectAId, pageSize: null,
                expectedStatus: 403, expectedReason: "insufficient_permission");

            // 5a. Positive control + owner denial for listOnlyToken (HTTP 200 Complete with 0 visible items on projects.list {}, denied 404 on projects.describe {}).
            string listOnlyToken = fixture.CreateProjectsListOnlyIdentity();
            (HeadResult cliListOnlyControl, HeadResult mcpListOnlyControl) = await InvokeDualQueryAsync(
                forwarder, profile, "projects.list", "{}", listOnlyToken,
                aggregateId: null, pageSize: 1, cursor: null, expectedStatus: 200);
            AssertEmptyAuthorizedListPage(cliListOnlyControl);
            AssertEmptyAuthorizedListPage(mcpListOnlyControl);
            AssertNoMarkers(cliListOnlyControl.AllChannels, ProtectedValues);
            AssertNoMarkers(mcpListOnlyControl.AllChannels, ProtectedValues);
            AssertCanonicalSuccessParity(cliListOnlyControl, mcpListOnlyControl, maskCursor: false);
            receipts.Add(new
            {
                scenario = "positive-control-list-only-list",
                operation = "projects.list",
                httpStatus = 200,
                items = Array.Empty<string>(),
                responseState = "Complete",
                enumerationFreshness = "Current",
                paging = new { pageSize = 1, hasMore = false, nextCursorPresent = false },
                zeroProtectedDataLeaked = true,
                cliMcpParity = true,
            });
            await AssertDualDenialAsync(
                forwarder, profile, receipts, "owner-denial-missing-projects-read-describe",
                "projects.describe", "{}", listOnlyToken, aggregateId: NativeProjectsQualificationSetup.ProjectAId, pageSize: null,
                expectedStatus: 404, expectedReason: QueryProblemReasonCodes.ProjectionMissing);

            // 5b. Positive control + owner denials for readWithoutInspectToken (succeeds on projects.describe {}, denied 404 on inspect).
            string readWithoutInspectToken = fixture.CreateProjectsReadWithoutInspectIdentity();
            (HeadResult cliReadControl, HeadResult mcpReadControl) = await InvokeDualQueryAsync(
                forwarder, profile, "projects.describe", "{}", readWithoutInspectToken,
                aggregateId: NativeProjectsQualificationSetup.ProjectAId, pageSize: null, cursor: null, expectedStatus: 200);
            AssertAuthorizedDetail(cliReadControl, inspected: false);
            AssertAuthorizedDetail(mcpReadControl, inspected: false);
            AssertNoMarkers(cliReadControl.AllChannels, DescriptiveValues);
            AssertNoMarkers(mcpReadControl.AllChannels, DescriptiveValues);
            AssertNoMarkers(cliReadControl.AllChannels, DescribeProjectAIsolationMarkers);
            AssertNoMarkers(mcpReadControl.AllChannels, DescribeProjectAIsolationMarkers);
            AssertCanonicalSuccessParity(cliReadControl, mcpReadControl, maskCursor: false);
            receipts.Add(new
            {
                scenario = "positive-control-read-without-inspect-describe",
                operation = "projects.describe",
                aggregateId = NativeProjectsQualificationSetup.ProjectAId,
                httpStatus = 200,
                responseState = "Unavailable",
                lifecycleState = "Active",
                components = new { Project = "Current", Setup = "Current", Authorization = "Current", Folder = "Unavailable" },
                descriptiveMetadataOmitted = true,
                cliMcpParity = true,
            });
            await AssertDualDenialAsync(
                forwarder, profile, receipts, "owner-denial-missing-inspect-describe",
                "projects.describe", inspectPayload, readWithoutInspectToken, aggregateId: NativeProjectsQualificationSetup.ProjectAId, pageSize: null,
                expectedStatus: 404, expectedReason: QueryProblemReasonCodes.ProjectionMissing);
            await AssertDualDenialAsync(
                forwarder, profile, receipts, "owner-denial-missing-inspect-list",
                "projects.list", inspectPayload, readWithoutInspectToken, aggregateId: null, pageSize: 1,
                expectedStatus: 404, expectedReason: QueryProblemReasonCodes.ProjectionMissing);

            // 5c. Owner safe denial for nonmember on both list and describe.
            string nonmemberToken = fixture.CreateProjectsNonmemberIdentity();
            await AssertDualDenialAsync(
                forwarder, profile, receipts, "owner-denial-nonmember-list",
                "projects.list", "{}", nonmemberToken, aggregateId: null, pageSize: 1,
                expectedStatus: 404, expectedReason: QueryProblemReasonCodes.ProjectionMissing);
            await AssertDualDenialAsync(
                forwarder, profile, receipts, "owner-denial-nonmember-describe",
                "projects.describe", "{}", nonmemberToken, aggregateId: NativeProjectsQualificationSetup.ProjectAId, pageSize: null,
                expectedStatus: 404, expectedReason: QueryProblemReasonCodes.ProjectionMissing);

            string output = Environment.GetEnvironmentVariable("MCPCLI_LIVE_OUTPUT") ?? string.Empty;
            if (string.IsNullOrWhiteSpace(output))
            {
                throw new InvalidOperationException("The isolated Projects qualification case needs its evidence output directory.");
            }

            Directory.CreateDirectory(output);
            string contractsVersion = ResolveEnrolledProjectsContractsVersion();
            await File.WriteAllTextAsync(Path.Combine(output, "projects-qualification-result.json"),
                JsonSerializer.Serialize(new
                {
                    result = "passed",
                    contractsPackage = "Hexalith.Projects.Contracts",
                    contractsVersion,
                    tenantId = NativeProjectsQualificationSetup.TenantId,
                    syntheticSeeds = new[]
                    {
                        new
                        {
                            projectId = NativeProjectsQualificationSetup.ProjectAId,
                            folderId = NativeProjectsQualificationSetup.FolderAId,
                            folderDisplayName = NativeProjectsQualificationSetup.FolderADisplayName,
                            name = NativeProjectsQualificationSetup.ProjectAName,
                            description = NativeProjectsQualificationSetup.ProjectADescription,
                        },
                        new
                        {
                            projectId = NativeProjectsQualificationSetup.ProjectBId,
                            folderId = NativeProjectsQualificationSetup.FolderBId,
                            folderDisplayName = NativeProjectsQualificationSetup.FolderBDisplayName,
                            name = NativeProjectsQualificationSetup.ProjectBName,
                            description = NativeProjectsQualificationSetup.ProjectBDescription,
                        },
                    },
                    testedIdentities = new
                    {
                        uiSeeder = new
                        {
                            subject = NativeProjectsQualificationSetup.SeederId,
                            surface = "ui",
                            tenant = NativeProjectsQualificationSetup.TenantId,
                            domain = "projects",
                            jwtRole = "TenantProjectAdministrator",
                            permissions = new[] { "command:submit", "projects:create", "projects:set_folder" },
                        },
                        authorizedReader = new
                        {
                            subject = NativeProjectsQualificationSetup.ReaderId,
                            surface = "agent",
                            tenant = NativeProjectsQualificationSetup.TenantId,
                            domain = "projects",
                            tenantMembershipRole = "TenantReader",
                            jwtRole = "TenantOperator",
                            scopes = new[] { "projects.list", "projects.read" },
                            permissions = new[] { "query:read", "projects:list", "projects:read", "projects:inspect_descriptive_metadata" },
                        },
                        gatewayDenied = new
                        {
                            subject = NativeProjectsQualificationSetup.ReaderId,
                            surface = "agent",
                            tenant = NativeProjectsQualificationSetup.TenantId,
                            domain = "projects",
                            tenantMembershipRole = "TenantReader",
                            jwtRole = "TenantOperator",
                            scopes = new[] { "projects.list", "projects.read" },
                            permissions = new[] { "projects:list", "projects:read", "projects:inspect_descriptive_metadata" },
                            missing = "query:read",
                        },
                        listOnly = new
                        {
                            subject = NativeProjectsQualificationSetup.ReaderId,
                            surface = "agent",
                            tenant = NativeProjectsQualificationSetup.TenantId,
                            domain = "projects",
                            tenantMembershipRole = "TenantReader",
                            jwtRole = "TenantOperator",
                            scopes = new[] { "projects.list", "projects.read" },
                            permissions = new[] { "query:read", "projects:list" },
                            missing = "projects:read",
                        },
                        readWithoutInspect = new
                        {
                            subject = NativeProjectsQualificationSetup.ReaderId,
                            surface = "agent",
                            tenant = NativeProjectsQualificationSetup.TenantId,
                            domain = "projects",
                            tenantMembershipRole = "TenantReader",
                            jwtRole = "TenantOperator",
                            scopes = new[] { "projects.list", "projects.read" },
                            permissions = new[] { "query:read", "projects:list", "projects:read" },
                            missing = "projects:inspect_descriptive_metadata",
                        },
                        nonmember = new
                        {
                            subject = NativeFixtureIdentity.NonmemberId,
                            surface = "agent",
                            tenant = NativeProjectsQualificationSetup.TenantId,
                            domain = "projects",
                            jwtRole = "TenantOperator",
                            scopes = new[] { "projects.list", "projects.read" },
                            permissions = new[] { "query:read", "projects:list", "projects:read", "projects:inspect_descriptive_metadata" },
                            missing = "tenant-membership",
                        },
                    },
                    cases = receipts,
                }, new JsonSerializerOptions { WriteIndented = true }), cancellation);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    private static string ResolveEnrolledProjectsContractsVersion()
    {
        string root = RepositoryProjectPaths.GetRepositoryRoot();
        string dllPath = Path.Combine(root,
            "tests", "Hexalith.McpCli.ConformanceHost", "bin", "Release", "net11.0", "Hexalith.Projects.Contracts.dll");
        File.Exists(dllPath).ShouldBeTrue($"Expected enrolled Contracts binary at '{dllPath}'.");
        string policyPath = Path.Combine(root, "tools", "dependency-policy.json");
        using JsonDocument policy = JsonDocument.Parse(File.ReadAllBytes(policyPath));
        string? version = policy.RootElement.GetProperty("modules").GetProperty("Hexalith.Projects.Contracts").GetString();
        version.ShouldNotBeNullOrWhiteSpace();
        return version!;
    }

    private static async Task<(HeadResult Cli, HeadResult Mcp)> InvokeDualQueryAsync(
        LiveGatewayForwarder forwarder, string profile, string operation, string payload, string token,
        string? aggregateId, int? pageSize, string? cursor, int expectedStatus, string? mcpCursorOverride = null)
    {
        (HeadResult cli, GatewayRequest cliRequest, _) = await InvokeSingleQueryAsync(forwarder, profile, mcp: false, operation, payload, token,
            aggregateId, pageSize, cursor, expectedStatus);
        string? mcpCursor = mcpCursorOverride ?? cursor;
        (HeadResult mcp, GatewayRequest mcpRequest, _) = await InvokeSingleQueryAsync(forwarder, profile, mcp: true, operation, payload, token,
            aggregateId, pageSize, mcpCursor, expectedStatus);
        AssertOutgoingRequestParity(cliRequest.Body, mcpRequest.Body, maskCursor: mcpCursorOverride is not null);
        return (cli, mcp);
    }

    private static async Task<(HeadResult Result, GatewayRequest Request, string ResponseBody)> InvokeSingleQueryAsync(
        LiveGatewayForwarder forwarder, string profile, bool mcp, string operation, string payload, string token,
        string? aggregateId, int? pageSize, string? cursor, int expectedStatus)
    {
        int beforeRequests = forwarder.PostRequests.Count;
        int beforeResponses = forwarder.PostResponses.Count;
        var environment = new Dictionary<string, string?>
        {
            ["EVENTSTORE_GATEWAY"] = forwarder.Url,
            ["EVENTSTORE_ISSUER"] = TopologyConfiguration.NativeFixtureIssuer,
            ["EVENTSTORE_AUDIENCE"] = TopologyConfiguration.NativeFixtureAudience,
            ["EVENTSTORE_TOKEN_SOURCE"] = "bearer-env",
            ["EVENTSTORE_TOKEN"] = token,
        };
        var globals = new List<string> { "--tenant", NativeProjectsQualificationSetup.TenantId };

        HeadResult result;
        if (mcp)
        {
            var arguments = new Dictionary<string, object?>
            {
                ["operation"] = operation,
                ["payload"] = payload,
            };
            if (aggregateId is not null) arguments["aggregateId"] = aggregateId;
            if (pageSize is not null) arguments["pageSize"] = pageSize.Value;
            if (cursor is not null) arguments["cursor"] = cursor;
            result = await BoundaryHeads.InvokeMcpAsync(profile, environment, globals, "run_query", arguments);
        }
        else
        {
            var cliArgs = new List<string> { "query", operation, "--payload", payload };
            if (aggregateId is not null) cliArgs.AddRange(["--aggregate-id", aggregateId]);
            if (pageSize is not null) cliArgs.AddRange(["--page-size", pageSize.Value.ToString(CultureInfo.InvariantCulture)]);
            if (cursor is not null) cliArgs.AddRange(["--cursor", cursor]);
            cliArgs.AddRange(globals);
            result = await BoundaryHeads.InvokeCliAsync(profile, environment, cliArgs);
        }

        result.AllChannels.ShouldNotContain(token);
        forwarder.PostRequests.Count.ShouldBe(beforeRequests + 1);
        forwarder.PostResponses.Count.ShouldBe(beforeResponses + 1);
        GatewayRequest request = forwarder.PostRequests[^1];
        (_, int status, string responseBody) = forwarder.PostResponses[^1];
        status.ShouldBe(expectedStatus);
        HeadDiagnostics.AssertGatewayOnly(result, forwarder.Url, "/api/v1/queries", expectedStatus, process: true);
        AssertOutgoingRequestShape(request.Body, operation, payload, aggregateId, pageSize, cursor);

        if (expectedStatus == 200)
        {
            if (mcp)
            {
                result.Exit.ShouldBe(0, result.Error);
                result.Output.ShouldBeEmpty();
                result.Tool.ShouldNotBeNull();
                result.Tool.IsError.ShouldBe(false);
                string structured = result.Tool.StructuredContent.ShouldNotBeNull().GetRawText();
                string text = result.Tool.Content.ShouldHaveSingleItem().ShouldBeOfType<TextContentBlock>().Text;
                JsonElement.DeepEquals(JsonSerializer.Deserialize<JsonElement>(structured), JsonSerializer.Deserialize<JsonElement>(text))
                    .ShouldBeTrue("MCP structuredContent and text content must match.");
            }
            else
            {
                result.Exit.ShouldBe(0, result.Output + result.Error);
            }
        }

        return (result, request, responseBody);
    }

    private static void AssertOutgoingRequestShape(string body, string operation, string expectedPayloadJson,
        string? aggregateId, int? pageSize, string? cursor)
    {
        using JsonDocument requestDoc = JsonDocument.Parse(body);
        JsonElement root = requestDoc.RootElement;
        root.GetProperty("tenant").GetString().ShouldBe(NativeProjectsQualificationSetup.TenantId);
        root.GetProperty("domain").GetString().ShouldBe("projects");

        using JsonDocument expectedPayloadDoc = JsonDocument.Parse(expectedPayloadJson);
        JsonElement sentPayload = root.GetProperty("payload");
        JsonElement.DeepEquals(sentPayload, expectedPayloadDoc.RootElement)
            .ShouldBeTrue($"Outgoing payload diverged for '{operation}': {sentPayload.GetRawText()}");
        sentPayload.TryGetProperty("pageSize", out _).ShouldBeFalse();
        sentPayload.TryGetProperty("cursor", out _).ShouldBeFalse();
        sentPayload.TryGetProperty("offset", out _).ShouldBeFalse();

        if (operation == "projects.list")
        {
            root.GetProperty("aggregateId").GetString().ShouldBe("projects");
            root.GetProperty("queryType").GetString().ShouldBe(ListProjectsV2QueryType);
            JsonElement paging = root.GetProperty("paging");
            paging.GetProperty("pageSize").GetInt32().ShouldBe(pageSize!.Value);
            paging.TryGetProperty("offset", out _).ShouldBeFalse();
            if (cursor is not null)
            {
                paging.GetProperty("cursor").GetString().ShouldBe(cursor);
            }
            else
            {
                paging.TryGetProperty("cursor", out _).ShouldBeFalse();
            }
        }
        else if (operation == "projects.describe")
        {
            root.GetProperty("aggregateId").GetString().ShouldBe(aggregateId);
            root.GetProperty("queryType").GetString().ShouldBe(GetProjectQueryType);
            if (root.TryGetProperty("paging", out JsonElement paging))
            {
                paging.ValueKind.ShouldBe(JsonValueKind.Null);
            }
        }
        else
        {
            throw new InvalidOperationException($"Unexpected operation '{operation}'.");
        }
    }

    private static void AssertOutgoingRequestParity(string cliBody, string mcpBody, bool maskCursor)
    {
        JsonObject cliNode = JsonNode.Parse(cliBody)!.AsObject();
        JsonObject mcpNode = JsonNode.Parse(mcpBody)!.AsObject();
        if (maskCursor)
        {
            foreach (JsonObject node in new[] { cliNode, mcpNode })
            {
                if (node["paging"] is JsonObject paging && paging.ContainsKey("cursor"))
                {
                    paging["cursor"] = "<opaque-cursor>";
                }
            }
        }

        JsonElement.DeepEquals(JsonSerializer.SerializeToElement(cliNode), JsonSerializer.SerializeToElement(mcpNode))
            .ShouldBeTrue($"CLI and MCP outgoing Gateway requests diverged.\nCLI: {cliNode}\nMCP: {mcpNode}");
    }

    private static async Task AssertDualDenialAsync(
        LiveGatewayForwarder forwarder, string profile, List<object> receipts, string scenario,
        string operation, string payload, string token, string? aggregateId, int? pageSize,
        int expectedStatus, string expectedReason)
    {
        (HeadResult cli, GatewayRequest cliRequest, string cliGatewayBody) = await InvokeSingleQueryAsync(forwarder, profile, mcp: false, operation, payload, token,
            aggregateId, pageSize, cursor: null, expectedStatus);
        JsonElement cliError = AssertDenialDocument(cli, cliGatewayBody, expectedStatus, expectedReason);

        (HeadResult mcp, GatewayRequest mcpRequest, string mcpGatewayBody) = await InvokeSingleQueryAsync(forwarder, profile, mcp: true, operation, payload, token,
            aggregateId, pageSize, cursor: null, expectedStatus);
        JsonElement mcpError = AssertDenialDocument(mcp, mcpGatewayBody, expectedStatus, expectedReason);

        AssertOutgoingRequestParity(cliRequest.Body, mcpRequest.Body, maskCursor: false);
        AssertNoMarkers(cli.AllChannels, ProtectedValues);
        AssertNoMarkers(mcp.AllChannels, ProtectedValues);
        AssertNoMarkers(cliGatewayBody, ProtectedValues);
        AssertNoMarkers(mcpGatewayBody, ProtectedValues);
        AssertCanonicalErrorParity(cliError, mcpError);

        receipts.Add(new
        {
            scenario,
            operation,
            aggregateId,
            httpStatus = expectedStatus,
            errorCode = "gateway_error",
            reason = expectedReason,
            gatewayRequestsPerHead = 1,
            cliExitCode = cli.Exit,
            mcpIsError = mcp.Tool!.IsError == true,
            cliMcpParity = true,
            zeroProtectedDataLeaked = true,
        });
    }

    private static string AssertPopulatedListPage(HeadResult result, string expectedProjectId, bool expectedHasMore)
    {
        using JsonDocument parsed = JsonDocument.Parse(result.Document);
        JsonElement root = parsed.RootElement;
        root.GetProperty("operation").GetString().ShouldBe("projects.list");
        root.GetProperty("tenant").GetString().ShouldBe(NativeProjectsQualificationSetup.TenantId);

        JsonElement document = root.GetProperty("document");
        JsonElement items = document.GetProperty("items");
        items.ValueKind.ShouldBe(JsonValueKind.Array);
        items.GetArrayLength().ShouldBe(1);
        JsonElement row = items[0];
        row.GetProperty("projectId").GetString().ShouldBe(expectedProjectId);
        row.GetProperty("lifecycleState").GetString().ShouldBe("Active");
        row.TryGetProperty("name", out _).ShouldBeFalse();
        row.TryGetProperty("description", out _).ShouldBeFalse();

        JsonElement snapshot = document.GetProperty("snapshot");
        snapshot.GetProperty("responseState").GetString().ShouldBe("Complete");
        AssertComponentFreshness(snapshot, "Enumeration", "Current");

        JsonElement paging = root.GetProperty("paging");
        paging.GetProperty("pageSize").GetInt32().ShouldBe(1);
        paging.GetProperty("hasMore").GetBoolean().ShouldBe(expectedHasMore);
        paging.TryGetProperty("offset", out _).ShouldBeFalse();

        if (expectedHasMore)
        {
            string? nextCursor = paging.GetProperty("nextCursor").GetString();
            nextCursor.ShouldNotBeNullOrWhiteSpace();
            return nextCursor!;
        }

        paging.TryGetProperty("nextCursor", out _).ShouldBeFalse();
        return string.Empty;
    }

    private static void AssertEmptyAuthorizedListPage(HeadResult result)
    {
        using JsonDocument parsed = JsonDocument.Parse(result.Document);
        JsonElement root = parsed.RootElement;
        root.GetProperty("operation").GetString().ShouldBe("projects.list");
        root.GetProperty("tenant").GetString().ShouldBe(NativeProjectsQualificationSetup.TenantId);

        JsonElement document = root.GetProperty("document");
        JsonElement items = document.GetProperty("items");
        items.ValueKind.ShouldBe(JsonValueKind.Array);
        items.GetArrayLength().ShouldBe(0);

        JsonElement snapshot = document.GetProperty("snapshot");
        snapshot.GetProperty("responseState").GetString().ShouldBe("Complete");
        AssertComponentFreshness(snapshot, "Enumeration", "Current");

        JsonElement paging = root.GetProperty("paging");
        paging.GetProperty("pageSize").GetInt32().ShouldBe(1);
        paging.GetProperty("hasMore").GetBoolean().ShouldBeFalse();
        paging.TryGetProperty("offset", out _).ShouldBeFalse();
        paging.TryGetProperty("nextCursor", out _).ShouldBeFalse();
    }

    private static void AssertAuthorizedDetail(HeadResult result, bool inspected)
    {
        using JsonDocument parsed = JsonDocument.Parse(result.Document);
        JsonElement root = parsed.RootElement;
        root.GetProperty("operation").GetString().ShouldBe("projects.describe");
        root.GetProperty("tenant").GetString().ShouldBe(NativeProjectsQualificationSetup.TenantId);
        root.TryGetProperty("paging", out _).ShouldBeFalse();

        JsonElement document = root.GetProperty("document");
        document.GetProperty("projectId").GetString().ShouldBe(NativeProjectsQualificationSetup.ProjectAId);
        document.GetProperty("lifecycleState").GetString().ShouldBe("Active");

        if (inspected)
        {
            document.GetProperty("name").GetString().ShouldBe(NativeProjectsQualificationSetup.ProjectAName);
            document.GetProperty("description").GetString().ShouldBe(NativeProjectsQualificationSetup.ProjectADescription);
        }
        else
        {
            document.TryGetProperty("name", out _).ShouldBeFalse();
            document.TryGetProperty("description", out _).ShouldBeFalse();
        }

        JsonElement snapshot = document.GetProperty("snapshot");
        snapshot.GetProperty("responseState").GetString().ShouldBe("Unavailable");
        AssertComponentFreshness(snapshot, "Project", "Current");
        AssertComponentFreshness(snapshot, "Setup", "Current");
        AssertComponentFreshness(snapshot, "Authorization", "Current");
        AssertComponentFreshness(snapshot, "Folder", "Unavailable");
    }

    private static void AssertComponentFreshness(JsonElement snapshot, string componentName, string expectedFreshness)
    {
        JsonElement components = snapshot.GetProperty("components");
        JsonElement match = components.EnumerateArray()
            .Single(component => component.GetProperty("name").GetString() == componentName);
        match.GetProperty("freshness").GetString().ShouldBe(expectedFreshness);
    }

    private static JsonElement AssertDenialDocument(HeadResult result, string gatewayBody, int expectedStatus, string expectedReason)
    {
        using JsonDocument problem = JsonDocument.Parse(gatewayBody);
        JsonElement value = problem.RootElement;
        value.GetProperty("reasonCode").GetString().ShouldBe(expectedReason);

        string? detail = value.GetProperty("detail").GetString();
        detail.ShouldNotBeNullOrWhiteSpace();
        var expectedError = new Dictionary<string, object?>
        {
            ["code"] = "gateway_error",
            ["status"] = expectedStatus,
            ["detail"] = detail,
            ["reason"] = expectedReason,
        };
        if (value.TryGetProperty("correlationId", out JsonElement correlation))
        {
            string? correlationId = correlation.GetString();
            correlationId.ShouldNotBeNullOrWhiteSpace();
            expectedError["correlationId"] = correlationId;
        }

        foreach (string member in new[] { "retryable", "clientAction", "retryAfter" })
        {
            if (value.TryGetProperty(member, out JsonElement metadata) && metadata.ValueKind != JsonValueKind.Null)
            {
                expectedError[member] = metadata.Clone();
            }
        }

        string expectedJson = JsonSerializer.Serialize(new { error = expectedError });
        BoundaryHeads.AssertDocument(result, expectedJson, isError: true);
        return JsonSerializer.Deserialize<JsonElement>(result.Document);
    }

    private static void AssertCanonicalSuccessParity(HeadResult cli, HeadResult mcp, bool maskCursor)
    {
        JsonElement normalizedCli = NormalizeSuccess(cli.Document, maskCursor);
        JsonElement normalizedMcp = NormalizeSuccess(mcp.Document, maskCursor);
        JsonElement.DeepEquals(normalizedCli, normalizedMcp)
            .ShouldBeTrue($"CLI and MCP responses diverged.\nCLI: {normalizedCli}\nMCP: {normalizedMcp}");
    }

    private static JsonElement NormalizeSuccess(string json, bool maskCursor)
    {
        JsonObject root = JsonNode.Parse(json)!.AsObject();
        if (maskCursor && root["paging"] is JsonObject paging && paging.ContainsKey("nextCursor"))
        {
            paging["nextCursor"] = "<opaque-cursor>";
        }

        if (root["document"] is JsonObject document)
        {
            NormalizeSnapshot(document["snapshot"] as JsonObject);
            if (document["items"] is JsonArray items)
            {
                foreach (JsonNode? item in items)
                {
                    if (item is JsonObject row)
                    {
                        NormalizeSnapshot(row["snapshot"] as JsonObject);
                    }
                }
            }
        }

        return JsonSerializer.SerializeToElement(root);
    }

    private static void NormalizeSnapshot(JsonObject? snapshot)
    {
        if (snapshot is null)
        {
            return;
        }

        if (snapshot.ContainsKey("asOf"))
        {
            snapshot["asOf"] = "<observed-at>";
        }

        if (snapshot["components"] is JsonArray components)
        {
            foreach (JsonNode? entry in components)
            {
                if (entry is JsonObject component
                    && component["name"]?.GetValue<string>() == "Authorization"
                    && component.ContainsKey("lastVerifiedAt"))
                {
                    component["lastVerifiedAt"] = "<observed-at>";
                }
            }
        }
    }

    private static void AssertCanonicalErrorParity(JsonElement cliError, JsonElement mcpError)
    {
        JsonObject cliNode = JsonNode.Parse(cliError.GetRawText())!.AsObject();
        JsonObject mcpNode = JsonNode.Parse(mcpError.GetRawText())!.AsObject();
        foreach (JsonObject node in new[] { cliNode, mcpNode })
        {
            if (node["error"] is JsonObject error && error.ContainsKey("correlationId"))
            {
                error["correlationId"] = "<correlation-id>";
            }
        }

        JsonElement.DeepEquals(JsonSerializer.SerializeToElement(cliNode), JsonSerializer.SerializeToElement(mcpNode))
            .ShouldBeTrue($"CLI and MCP error documents diverged.\nCLI: {cliNode}\nMCP: {mcpNode}");
    }

    private static void AssertNoMarkers(string content, IReadOnlyList<string> markers)
    {
        foreach (string marker in markers)
        {
            content.ShouldNotContain(marker, Case.Insensitive, $"Protected marker '{marker}' leaked into output.");
        }
    }
}
