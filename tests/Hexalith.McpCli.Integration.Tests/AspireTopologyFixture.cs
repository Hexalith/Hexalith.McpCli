using System.Net.Http.Headers;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

using Hexalith.EventStore.Aspire;
using Hexalith.EventStore.Testing.Integration;
using Hexalith.McpCli.AppHost;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Uses the platform lifecycle and prerequisite handling for the live native test topology.</summary>
public sealed class AspireTopologyFixture : IsolatedTopologyLifecycle<Projects.Hexalith_McpCli_AppHost>, IAsyncLifetime
{
    /// <summary>The test-owned identity bootstrapped by the server inside private state.</summary>
    internal const string AdministratorId = TopologyConfiguration.BootstrapAdministratorId;
    private string? _additionalPrerequisiteFailure;
    private readonly string _signingKey = Convert.ToBase64String(RandomNumberGenerator.GetBytes(32));

    /// <inheritdoc/>
    protected override IReadOnlyList<AspireResource> Resources
    {
        get
        {
            AspireResource gateway = new("eventstore", "http", TimeSpan.FromSeconds(30), TimeSpan.FromMinutes(2), true, TimeSpan.FromMinutes(2));
            AspireResource tenants = new("tenants", "http", TimeSpan.FromSeconds(30), TimeSpan.FromMinutes(2), true, TimeSpan.FromMinutes(2));
            AspireResource parties = new("parties", "http", TimeSpan.FromSeconds(30), TimeSpan.FromMinutes(2), true, TimeSpan.FromMinutes(2));
            return TopologyConfiguration.NativeLaneEnabled
                ? [gateway, parties, new("projects", "http", TimeSpan.FromSeconds(30), TimeSpan.FromMinutes(2), true, TimeSpan.FromMinutes(2)),
                    new("projects-workers", "http", TimeSpan.FromSeconds(30), TimeSpan.FromMinutes(2), true, TimeSpan.FromMinutes(2)),
                    tenants with { ReadinessTimeout = TimeSpan.FromMinutes(2) }]
                : [gateway, tenants, parties];
        }
    }

    /// <inheritdoc/>
    protected override IReadOnlyList<string> ExtraAppArgs =>
    [
        // The published SDK prepares child metadata only for an explicit Development AppHost.
        "--environment=Development",
        $"--Dapr:GatewayHttpPort={TopologyConfiguration.GatewaySidecarHttpPort}",
        $"--Authentication:JwtBearer:SigningKey={_signingKey}",
    ];

    /// <summary>Rejects an existing requested topology before the platform starts or waits on resources.</summary>
    public new async ValueTask InitializeAsync()
    {
        if (Environment.GetEnvironmentVariable("MCPCLI_ISOLATED_TOPOLOGY") != "1")
            throw new InvalidOperationException("Live topology tests require tools/live-topology/run-isolated.py; refusing to use host Dapr or Redis.");
        TopologyConfiguration.RequireCurrentManagedRuntime();
        TopologyConfiguration.ValidateWorkspace(RepositoryProjectPaths.GetRepositoryRoot());
        _additionalPrerequisiteFailure = await TopologyPrerequisites.GetFailureAsync().ConfigureAwait(false);
        if (_additionalPrerequisiteFailure is not null) return;

        if (!await TopologyPrerequisites.BasicAvailableAsync().ConfigureAwait(false))
        {
            _additionalPrerequisiteFailure = "Basic platform Redis, placement or scheduler prerequisites are unavailable.";
            return;
        }
        TopologyConfiguration.EnsureNoConflictingTopology(TopologyConfiguration.GatewaySidecarHttpPort);
        if (!await TopologyPrerequisites.IsDockerHealthyAsync().ConfigureAwait(false))
        {
            _additionalPrerequisiteFailure = "Docker is not running or is not healthy enough for Aspire container orchestration.";
            return;
        }

        await base.InitializeAsync().ConfigureAwait(false);
    }

    /// <inheritdoc/>
    protected override async Task WaitForReadinessAsync(CancellationToken cancellationToken)
    {
        using var client = new HttpClient(new SocketsHttpHandler { UseProxy = false });
        string[] applications = Resources.Select(resource => resource.Name).ToArray();
        Uri[] sidecars = await GatewaySidecarEndpoint.DiscoverAsync(applications, cancellationToken).ConfigureAwait(false);
        await Task.WhenAll(sidecars.Select((endpoint, index) => DaprDiagnostics.WaitForAppHostEndpointAsync(
            client, new Uri(endpoint, "/v1.0/healthz").AbsoluteUri,
            $"{applications[index]} Dapr sidecar", TimeSpan.FromSeconds(30), TimeSpan.FromMilliseconds(250), cancellationToken)))
            .ConfigureAwait(false);
    }

    /// <summary>Reports missing topology-specific prerequisites using the standard skip diagnostic.</summary>
    public void SkipIfUnavailable()
    {
        if (_additionalPrerequisiteFailure is not null)
            Assert.Skip(TopologyPrerequisites.SkipReason + " " + _additionalPrerequisiteFailure);
    }

    /// <summary>Creates a caller-owned client at the platform-discovered endpoint with a short-lived test identity.</summary>
    internal HttpClient CreateAuthenticatedGatewayClient(bool invalidSignature = false)
    {
        // The pinned Gateway client sets buffering before its first request, so it
        // needs a fresh client after the platform's liveness client has been used.
        var client = new HttpClient { BaseAddress = Client("eventstore").BaseAddress, Timeout = TimeSpan.FromSeconds(35) };
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", CreateIdentity(invalidSignature, live: false));
        return client;
    }

    /// <summary>The platform-discovered Gateway endpoint; never a configured host topology.</summary>
    internal Uri GatewayEndpoint => Client("eventstore").BaseAddress!;

    /// <summary>Discovers the Gateway sidecar inside this fixture's isolated Dapr process registry.</summary>
    internal async Task<Uri> DiscoverGatewaySidecarEndpointAsync(CancellationToken cancellationToken)
        => (await GatewaySidecarEndpoint.DiscoverAsync(["eventstore"], cancellationToken).ConfigureAwait(false))[0];

    /// <summary>Signs a credential limited to the Projects list action on the seeded tenant.</summary>
    internal string CreateProjectsListIdentity()
        => CreateProjectsIdentity(NativeProjectsListSetup.ReaderId, NativeProjectsListSetup.TenantId, "agent",
            ["query:read", "projects:list"], "projects.list", "TenantOperator");

    /// <summary>Signs the UI-surface seeder credential for synthetic Projects creation and folder binding.</summary>
    internal string CreateProjectsUiSeederIdentity()
        => CreateProjectsIdentity(NativeProjectsQualificationSetup.SeederId, NativeProjectsQualificationSetup.TenantId, "ui",
            ["command:submit", "projects:create", "projects:set_folder"], scope: null, "TenantProjectAdministrator");

    /// <summary>Signs the authorized agent reader credential for list, detail, and descriptive inspection.</summary>
    internal string CreateProjectsAuthorizedReaderIdentity()
        => CreateProjectsIdentity(NativeProjectsQualificationSetup.ReaderId, NativeProjectsQualificationSetup.TenantId, "agent",
            ["query:read", "projects:list", "projects:read", "projects:inspect_descriptive_metadata"],
            "projects.list projects.read", "TenantOperator");

    /// <summary>Signs a member credential on tenant-a/projects missing Gateway query:read.</summary>
    internal string CreateProjectsGatewayDeniedIdentity()
        => CreateProjectsIdentity(NativeProjectsQualificationSetup.ReaderId, NativeProjectsQualificationSetup.TenantId, "agent",
            ["projects:list", "projects:read", "projects:inspect_descriptive_metadata"],
            "projects.list projects.read", "TenantOperator");

    /// <summary>Signs a member credential with query:read and projects:list but missing projects:read.</summary>
    internal string CreateProjectsListOnlyIdentity()
        => CreateProjectsIdentity(NativeProjectsQualificationSetup.ReaderId, NativeProjectsQualificationSetup.TenantId, "agent",
            ["query:read", "projects:list"], "projects.list projects.read", "TenantOperator");

    /// <summary>Signs a member credential with list and read but missing projects:inspect_descriptive_metadata.</summary>
    internal string CreateProjectsReadWithoutInspectIdentity()
        => CreateProjectsIdentity(NativeProjectsQualificationSetup.ReaderId, NativeProjectsQualificationSetup.TenantId, "agent",
            ["query:read", "projects:list", "projects:read"], "projects.list projects.read", "TenantOperator");

    /// <summary>Signs a nonmember credential carrying full Projects permissions to prove owner tenant denial.</summary>
    internal string CreateProjectsNonmemberIdentity()
        => CreateProjectsIdentity(NativeFixtureIdentity.NonmemberId, NativeProjectsQualificationSetup.TenantId, "agent",
            ["query:read", "projects:list", "projects:read", "projects:inspect_descriptive_metadata"],
            "projects.list projects.read", "TenantOperator");

    private string CreateProjectsIdentity(string subject, string tenantId, string surface,
        IReadOnlyList<string> permissions, string? scope, string role)
    {
        long now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var claims = new Dictionary<string, object>
        {
            ["iss"] = TopologyConfiguration.NativeFixtureIssuer, ["aud"] = TopologyConfiguration.NativeFixtureAudience, ["sub"] = subject,
            ["eventstore:surface"] = surface,
            ["eventstore:tenant"] = tenantId,
            ["eventstore:domain"] = "projects",
            ["eventstore:permission"] = permissions,
            ["role"] = role,
            ["iat"] = now, ["nbf"] = now - 30, ["exp"] = now + 960,
        };
        if (scope is not null) claims["scope"] = scope;
        return Sign(claims);
    }

    /// <summary>Creates the short-lived delegated identity shared privately with one runner.</summary>
    internal string CreateLiveIdentity() => CreateIdentity(invalidSignature: false, live: true);

    /// <summary>Signs the bounded live role hint for the independent nonmember control.</summary>
    internal string CreateNonmemberIdentity() => CreateIdentity(invalidSignature: false, live: true, nonmember: true);

    /// <summary>Creates the boundary owner's exact two-tenant credential without expanding vector/smoke grants.</summary>
    internal string CreateBoundaryAuthorizedIdentity() => CreateIdentity(false, live: true, boundaryAuthority: true);

    /// <summary>Signs the private UI-surface credential used to seed a processing restriction for C05.</summary>
    internal string CreatePartiesRestrictionSeederIdentity()
    {
        long now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var claims = new Dictionary<string, object>(NativeFixtureIdentity.CreateClaims(now, live: true))
        {
            ["eventstore:surface"] = "ui",
            ["eventstore:tenant"] = "tenant-b",
            ["eventstore:domain"] = "party",
            ["eventstore:permission"] = new[] { "command:submit", "party:restrict-processing" },
        };
        return Sign(claims);
    }

    /// <summary>Creates exact negative-control grants without a global-administrator bypass.</summary>
    internal string CreateBoundaryIdentity(bool nonmember = false, bool invalidSignature = false)
        => CreateIdentity(invalidSignature, live: true, boundary: true, nonmember: nonmember);

    /// <summary>Activates the standard platform prerequisite before allowing vector writes into fresh state.</summary>
    internal async Task RequireProjectionWriterAsync(CancellationToken cancellationToken)
    {
        string receipt = Environment.GetEnvironmentVariable("MCPCLI_ISOLATED_REDIS_BACKUP_RECEIPT")
            ?? throw new InvalidOperationException("The isolated wrapper omitted its pre-application Redis backup receipt.");
        if (bool.TryParse(Environment.GetEnvironmentVariable("Topology__UsePackagedGateway"), out bool packaged) && packaged)
        {
            string commit = Environment.GetEnvironmentVariable("MCPCLI_EVENTSTORE_PACKAGE_SOURCE_COMMIT")
                ?? throw new InvalidOperationException("The published gateway profile omitted its restored package source commit.");
            using var packagedHttp = new HttpClient { BaseAddress = GatewayEndpoint, Timeout = TimeSpan.FromSeconds(30) };
            packagedHttp.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", CreateIdentity(invalidSignature: false, live: true, maintenance: true));
            await ProjectionWriterBootstrap.ActivateAsync(packagedHttp, receipt, commit, cancellationToken).ConfigureAwait(false);
            return;
        }
        var start = new ProcessStartInfo("git") { RedirectStandardOutput = true, RedirectStandardError = true };
        foreach (string argument in new[] { "-C", Path.Combine(RepositoryProjectPaths.GetRepositoryRoot(), "references", "Hexalith.EventStore"), "rev-parse", "HEAD" })
            start.ArgumentList.Add(argument);
        using Process git = Process.Start(start)!;
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        deadline.CancelAfter(TimeSpan.FromSeconds(10));
        Task<string> output = git.StandardOutput.ReadToEndAsync(deadline.Token);
        Task<string> error = git.StandardError.ReadToEndAsync(deadline.Token);
        try { await git.WaitForExitAsync(deadline.Token).ConfigureAwait(false); }
        finally { if (!git.HasExited) git.Kill(entireProcessTree: true); }
        if (git.ExitCode != 0) throw new InvalidOperationException("Cannot identify the deployed EventStore source commit for private writer activation.");
        _ = await error.ConfigureAwait(false);
        using var http = new HttpClient { BaseAddress = GatewayEndpoint, Timeout = TimeSpan.FromSeconds(30) };
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", CreateIdentity(invalidSignature: false, live: true, maintenance: true));
        await ProjectionWriterBootstrap.ActivateAsync(http, receipt, (await output.ConfigureAwait(false)).Trim(), cancellationToken).ConfigureAwait(false);
    }

    /// <summary>Waits for a privileged persisted-membership query, independently of resource liveness.</summary>
    internal async Task RequireAdministratorAuthorityAsync(CancellationToken cancellationToken)
    {
        if (bool.TryParse(Environment.GetEnvironmentVariable("Topology__UsePackagedGateway"), out bool native) && native)
            await NativeCatalogEvidence.RequireAsync(cancellationToken).ConfigureAwait(false);
        using var http = new HttpClient { BaseAddress = GatewayEndpoint, Timeout = TimeSpan.FromSeconds(15) };
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", CreateIdentity(invalidSignature: false, live: false, authorityRead: true));
        await AdministratorAuthorityBootstrap.RequireAsync(http, AdministratorId, cancellationToken).ConfigureAwait(false);
    }

    private string CreateIdentity(bool invalidSignature, bool live, bool maintenance = false, bool authorityRead = false, bool nonmember = false, bool boundary = false, bool boundaryAuthority = false)
    {
        long now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        IReadOnlyDictionary<string, object> claims = NativeFixtureIdentity.CreateClaims(now, live, maintenance, authorityRead, nonmember);
        if (boundary || boundaryAuthority)
        {
            var bounded = new Dictionary<string, object>(claims);
            if (boundary) bounded.Remove("global_admin");
            bounded["eventstore:tenant"] = boundaryAuthority ? new[] { "tenant-a", "tenant-b" }
                : nonmember ? Array.Empty<string>() : new[] { "tenant-a" };
            claims = bounded;
        }
        return Sign(claims, invalidSignature);
    }

    private string Sign(IReadOnlyDictionary<string, object> claims, bool invalidSignature = false)
    {
        string header = Encode(JsonSerializer.SerializeToUtf8Bytes(new { alg = "HS256", typ = "JWT" }));
        string payload = Encode(JsonSerializer.SerializeToUtf8Bytes(claims));
        string unsigned = header + "." + payload;
        string signature = Encode(HMACSHA256.HashData(Encoding.UTF8.GetBytes(invalidSignature ? Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)) : _signingKey), Encoding.ASCII.GetBytes(unsigned)));
        return unsigned + "." + signature;
    }

    private static string Encode(byte[] bytes) => Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');
}
