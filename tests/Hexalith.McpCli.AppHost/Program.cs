using Aspire.Hosting;
using Aspire.Hosting.ApplicationModel;

using CommunityToolkit.Aspire.Hosting.Dapr;

using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

using Hexalith.EventStore.Aspire;
using Hexalith.McpCli.AppHost;
using Hexalith.Parties.Aspire;

using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Hosting;

IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(args);
builder.Configuration.AddJsonFile(Path.Combine(builder.AppHostDirectory, "appsettings.json"), optional: false)
    .AddEnvironmentVariables().AddCommandLine(args);
string? signingKey = builder.Configuration["Authentication:JwtBearer:SigningKey"];
int gatewayPort;
bool preflightOnly;
bool inspectComposition;
bool prepareNativeCatalog = false;
bool usePackagedGateway;
string? bundlePath;
string gatewayProject;
string sourceRoot;
var routes = new Dictionary<string, string>();
var topicOverrides = new Dictionary<string, string>();
try
{
    gatewayPort = builder.Configuration.GetValue("Dapr:GatewayHttpPort", TopologyConfiguration.GatewaySidecarHttpPort);
    preflightOnly = builder.Configuration.GetValue<bool>("Topology:PreflightOnly");
    inspectComposition = builder.Configuration.GetValue<bool>("Topology:InspectComposition");
    if (builder.Configuration["Topology:PrepareNativeCatalog"] is string preparation
        && !bool.TryParse(preparation, out prepareNativeCatalog))
        throw new InvalidOperationException("Topology:PrepareNativeCatalog must be true or false.");
    usePackagedGateway = builder.Configuration.GetValue<bool>("Topology:UsePackagedGateway") && !builder.ExecutionContext.IsPublishMode;
    if (prepareNativeCatalog && (preflightOnly || inspectComposition || !usePackagedGateway || !NativeSourceFixtures.Enabled
        || !builder.ExecutionContext.IsRunMode || !builder.Environment.IsDevelopment()))
        throw new InvalidOperationException("Native catalog preparation requires the current packaged fixture in Development run mode.");
    bundlePath = builder.Configuration["Topology:NativeCatalogBundlePath"];
    if (prepareNativeCatalog && string.IsNullOrWhiteSpace(bundlePath))
        throw new InvalidOperationException("Topology:NativeCatalogBundlePath is required.");
    if (!preflightOnly && !inspectComposition && !prepareNativeCatalog && Environment.GetEnvironmentVariable("MCPCLI_ISOLATED_TOPOLOGY") != "1")
        throw new InvalidOperationException("Live topology tests require tools/live-topology/run-isolated.py; refusing to use host Dapr or Redis.");
    foreach (IConfigurationSection route in builder.Configuration.GetSection("Gateway:Routes").GetChildren())
    {
        foreach (string field in new[] { "TenantId", "Domain", "Version", "AppId", "MethodName" })
        {
            string? value = route[field];
            if (string.IsNullOrWhiteSpace(value))
                throw new InvalidOperationException($"Gateway:Routes:{route.Key}:{field} is required.");
            routes.Add($"EventStore__DomainServices__Registrations__{route.Key}__{field}", value);
        }
    }
    foreach (IConfigurationSection topic in builder.Configuration.GetSection("Gateway:TopicOverrides").GetChildren())
    {
        if (string.IsNullOrWhiteSpace(topic.Value))
            throw new InvalidOperationException($"Gateway:TopicOverrides:{topic.Key} is required.");
        topicOverrides.Add($"EventStore__Publisher__TopicOverrides__{topic.Key}", topic.Value);
    }
    TopologyConfiguration.ValidateGatewayPort(gatewayPort);
    sourceRoot = RepositoryProjectPaths.GetRepositoryRoot();
    TopologyConfiguration.ValidateWorkspace(sourceRoot);
    gatewayProject = TopologyConfiguration.ResolveGatewayProject(sourceRoot,
        usePackagedGateway, builder.ExecutionContext.IsPublishMode);
    TopologyConfiguration.RequireCurrentManagedRuntime();
    if (!prepareNativeCatalog) TopologyConfiguration.ValidateSigningKey(signingKey);
    TopologyConfiguration.ValidateBootstrap(builder.Configuration.GetValue<bool>("Tenants:BootstrapGlobalAdminEnabled"),
        builder.Configuration["Tenants:BootstrapGlobalAdminUserId"]);
    if (!prepareNativeCatalog) TopologyConfiguration.EnsureNoConflictingTopology(gatewayPort);
    if (prepareNativeCatalog)
    {
        var preparationTenants = builder.AddProject<PreparedTenantsProject>("tenants");
        var preparationProjects = builder.AddProject<PreparedProjectsProject>("projects");
        await NativeCatalogBundle.PrepareAsync(builder, preparationTenants, preparationProjects, bundlePath!).ConfigureAwait(false);
        return 0;
    }
}
catch (Exception exception) when (exception is InvalidOperationException or TimeoutException
    or System.ComponentModel.Win32Exception or JsonException
    || prepareNativeCatalog && exception is IOException or InvalidDataException or UnauthorizedAccessException or ArgumentException or OperationCanceledException)
{
    Console.Error.WriteLine(exception.Message);
    return 2;
}

// Executable boundary checks run these same guards and exit before adding any resource.
if (preflightOnly) return 0;

string components = Path.Combine(builder.AppHostDirectory, "DaprComponents");
string access = Path.Combine(components, usePackagedGateway ? "accesscontrol.published.yaml" : "accesscontrol.yaml");
string? placement = builder.Configuration["Dapr:PlacementHostAddress"];
string? scheduler = builder.Configuration["Dapr:SchedulerHostAddress"];
IResourceBuilder<ParameterResource> key = builder.AddParameter("live-test-signing-key", () => signingKey!, secret: true);

// Load the test-owned settings instead of the source host's sample Development registrations.
IResourceBuilder<ProjectResource> gateway = (NativeSourceFixtures.Enabled && usePackagedGateway
    ? builder.AddProject<PreparedGatewayProject>("eventstore")
    : builder.AddProject("eventstore", gatewayProject))
    .WithEnvironment("ASPNETCORE_CONTENTROOT", builder.AppHostDirectory);
foreach ((string name, string value) in routes.Concat(topicOverrides))
    gateway.WithEnvironment(name, value);

HexalithEventStoreResources topology = builder.AddHexalithEventStore(gateway, adminServer: null, adminUI: null,
    eventStoreDaprConfigPath: access, adminServerDaprConfigPath: null, resiliencyConfigPath: null,
    stateStoreComponentPath: Path.Combine(components, "statestore.yaml"),
    eventStoreDaprHttpPort: gatewayPort, daprPlacementHostAddress: placement,
    daprSchedulerHostAddress: scheduler, pubSubComponentPath: Path.Combine(components, "pubsub.yaml"));
// The pinned helper provisions the Gateway token in run mode.
// Apply explicit token wiring only when the helper has not provisioned it.
if (!builder.Resources.OfType<ParameterResource>().Any(parameter => parameter.Name == gateway.Resource.Name + "-app-api-token"))
    gateway.WithGeneratedEventStoreAppChannelToken();
// The native lane uses separately built, byte-sealed source fixtures with the same Dapr resource graph.
IResourceBuilder<ProjectResource> tenants = (NativeSourceFixtures.Enabled
    ? builder.AddProject<PreparedTenantsProject>("tenants")
    : builder.AddProject("tenants", Path.Combine(sourceRoot, "references",
        "Hexalith.Tenants", "src", "Hexalith.Tenants", "Hexalith.Tenants.csproj")))
    .AddEventStoreDomainModule(topology, "tenants", access,
        daprPlacementHostAddress: placement, daprSchedulerHostAddress: scheduler)
    .WithGeneratedEventStoreAppChannelToken()
    .WithEnvironment("Tenants__BootstrapGlobalAdminEnabled", builder.Configuration["Tenants:BootstrapGlobalAdminEnabled"])
    .WithEnvironment("Tenants__BootstrapGlobalAdminUserId", builder.Configuration["Tenants:BootstrapGlobalAdminUserId"]);
IResourceBuilder<ProjectResource> parties = (NativeSourceFixtures.Enabled
    ? builder.AddProject<PreparedPartiesProject>("parties").AddEventStoreDomainModule(topology, "parties", access,
        daprPlacementHostAddress: placement, daprSchedulerHostAddress: scheduler)
    : builder.AddHexalithPartiesServer(topology, access,
        daprPlacementHostAddress: placement, daprSchedulerHostAddress: scheduler))
    .WithGeneratedEventStoreAppChannelToken();
IResourceBuilder<ProjectResource>? projects = NativeSourceFixtures.Enabled
    ? builder.AddProject<PreparedProjectsProject>("projects").AddEventStoreDomainModule(topology, "projects", access,
        daprPlacementHostAddress: placement, daprSchedulerHostAddress: scheduler)
        .WithGeneratedEventStoreAppChannelToken()
        .WithEnvironment("Projects__IsolatedLiveFixtures__Enabled", "true")
    : null;
IResourceBuilder<ProjectResource>? projectsWorkers = projects is null ? null
    : builder.AddProject<PreparedProjectsWorkersProject>("projects-workers")
        .WithHttpEndpoint(name: "http")
        .AddEventStoreDomainModule(topology, "projects-workers", access,
            daprPlacementHostAddress: placement, daprSchedulerHostAddress: scheduler)
        .WithGeneratedEventStoreAppChannelToken()
        .WithEnvironment("Projects__IsolatedLiveFixtures__Enabled", "true");
IResourceBuilder<ProjectResource>[] launched = projects is null
    ? [gateway, tenants, parties]
    : [gateway, tenants, parties, projects, projectsWorkers!];

// Current qualification uses one managed runtime for metadata and its isolated resource processes.
// Refuse roll-forward so every current net11 resource uses the sealed runtime image.
if (string.Equals(Environment.GetEnvironmentVariable("McpCliCurrentNativeProfile"), "true", StringComparison.OrdinalIgnoreCase))
{
    foreach (IResourceBuilder<ProjectResource> resource in launched)
        resource.WithEnvironment("DOTNET_ROLL_FORWARD", "Disable");
}

// Tenants proves its current administrator and owner state through the real,
// authenticated stream boundary. Private proof material exists only for this run.
if (usePackagedGateway)
{
    using RSA tenantSourceKey = RSA.Create(2048);
    string tenantPrivateKey = Convert.ToBase64String(tenantSourceKey.ExportPkcs8PrivateKey());
    IResourceBuilder<ParameterResource> tenantProof = builder.AddParameter("live-tenants-source-key", () => tenantPrivateKey, secret: true);
    tenants.WithEnvironment("Authentication__BoundStreamRead__PrivateKey", tenantProof);
    gateway.WithEnvironment("Authentication__BoundStreamRead__PublicKeys__tenants", Convert.ToBase64String(tenantSourceKey.ExportSubjectPublicKeyInfo()))
        .WithEnvironment("Authentication__BoundStreamRead__AllowedDomains__tenants", "tenants,global-administrators")
        .WithEnvironment("Authentication__DaprInternal__Audience", "eventstore")
        .WithEnvironment("Authentication__DaprInternal__AllowedCallers__0", "tenants");
    if (projects is not null)
        gateway.WithEnvironment("EventStore__Publisher__TopicOverrides__tenants", "system.tenants.events")
            .WithEnvironment("Authentication__QueryAuthority__RequiredQueries__projects__0", "Hexalith.Projects.Queries.ListProjects.v2")
            .WithEnvironment("Authentication__QueryAuthority__RequiredQueries__projects__1", "Hexalith.Projects.Queries.GetProject.v1");
}

foreach (IResourceBuilder<ProjectResource> resource in launched)
{
    DaprSidecarAnnotation sidecar = resource.Resource.Annotations.OfType<DaprSidecarAnnotation>().Single();
    DaprSidecarOptionsAnnotation settings = sidecar.Sidecar.Annotations.OfType<DaprSidecarOptionsAnnotation>().Last();
    sidecar.Sidecar.Annotations[sidecar.Sidecar.Annotations.IndexOf(settings)] =
        new DaprSidecarOptionsAnnotation(settings.Options with
        {
            DaprInternalGrpcPort = TopologyConfiguration.SidecarInternalGrpcPort(resource.Resource.Name),
        });

    resource.WithEnvironment("UseHexalithProjectReferences", "false")
        .WithEnvironment("UseNuGetDeps", "true")
        .WithEnvironment("HexalithEventStoreFromSource", "false")
        .WithEnvironment("HexalithEventStoreVersion", "5.7.1")
        .WithEnvironment("ASPNETCORE_ENVIRONMENT", "Development")
        .WithEnvironment("DOTNET_ENVIRONMENT", "Development")
        .WithEnvironment("Authentication__JwtBearer__Authority", string.Empty)
        .WithEnvironment("Authentication__JwtBearer__Issuer", TopologyConfiguration.NativeFixtureIssuer)
        .WithEnvironment("Authentication__JwtBearer__Audience", TopologyConfiguration.NativeFixtureAudience)
        .WithEnvironment("Authentication__JwtBearer__ValidAudiences__0", TopologyConfiguration.NativeFixtureAudience)
        .WithEnvironment("Authentication__JwtBearer__AllowedAlgorithms__0", "HS256")
        .WithEnvironment("Authentication__JwtBearer__SigningKey", key)
        .WithEnvironment("Authentication__JwtBearer__RequireHttpsMetadata", "false");
    if (usePackagedGateway)
        resource.WithEnvironment("Authentication__WorkloadIssuer__Workload", resource.Resource.Name)
            .WithEnvironment("Authentication__Workload__Audience", resource.Resource.Name)
            .WithEnvironment("Authentication__Workload__AllowedCallers__0", "eventstore");
    if (resource == projects)
    {
        // The fixture exercises the authenticated Gateway-to-owner path. Direct human calls require OIDC.
        const string humanIssuer = "https://projects-human.invalid";
        resource.WithEnvironment("Authentication__JwtBearer__Authority", humanIssuer)
            .WithEnvironment("Authentication__JwtBearer__Issuer", humanIssuer)
            .WithEnvironment("Authentication__JwtBearer__AllowedAlgorithms__0", "RS256")
            .WithEnvironment("Authentication__JwtBearer__SigningKey", string.Empty)
            .WithEnvironment("Authentication__JwtBearer__RequireHttpsMetadata", "true")
            .WithEnvironment("Authentication__WorkloadJwtBearer__Issuer", TopologyConfiguration.NativeFixtureIssuer)
            .WithEnvironment("Authentication__WorkloadJwtBearer__Audience", "projects")
            .WithEnvironment("Authentication__WorkloadJwtBearer__AllowedAlgorithms__0", "HS256")
            .WithEnvironment("Authentication__WorkloadJwtBearer__SigningKey", key)
            .WithEnvironment("Authentication__WorkloadJwtBearer__RequireHttpsMetadata", "false");
    }
    foreach (EndpointAnnotation endpoint in resource.Resource.Annotations.OfType<EndpointAnnotation>())
    {
        endpoint.Port = null;
        endpoint.TargetPort = null;
    }
}

parties.WithEnvironment("HexalithTenantsVersion", "5.11.2").WithEnvironment("HexalithMemoriesVersion", "3.0.11");

// Evaluate the actual composed model without starting it; never emit secret values.
if (inspectComposition)
{
    var snapshots = new List<object>();
    foreach (IResourceBuilder<ProjectResource> resource in launched)
    {
        DaprSidecarAnnotation sidecar = resource.Resource.Annotations.OfType<DaprSidecarAnnotation>().Single();
        DaprSidecarOptions options = sidecar.Sidecar.Annotations.OfType<DaprSidecarOptionsAnnotation>().Last().Options;
        Dictionary<string, object> appEnvironment = await EnvironmentAsync(resource.Resource);
        Dictionary<string, object> sidecarEnvironment = await EnvironmentAsync(sidecar.Sidecar);
        string? appToken = await ValueAsync(appEnvironment.GetValueOrDefault("APP_API_TOKEN"));
        string? sidecarToken = await ValueAsync(sidecarEnvironment.GetValueOrDefault("APP_API_TOKEN"));
        IProjectMetadata metadata = resource.Resource.GetProjectMetadata();
#pragma warning disable ASPIREEXTENSION001
        ProjectLaunchConfiguration launch = await resource.Resource.CreateLaunchConfigurationAsync(ExecutableLaunchMode.NoDebug)
            .ConfigureAwait(false) as ProjectLaunchConfiguration
            ?? throw new InvalidOperationException("The inspected resource has no actual .NET project launch configuration.");
#pragma warning restore ASPIREEXTENSION001
        snapshots.Add(new
        {
            name = resource.Resource.Name,
            projectPath = metadata.ProjectPath,
            launch = new
            {
                projectPath = launch.ProjectPath,
                buildConfiguration = launch.BuildConfiguration,
                metadataSuppressBuild = metadata.SuppressBuild,
                suppressBuild = launch.SuppressBuild,
                hasUnsupportedLaunchArgumentOverride = resource.Resource.Annotations.Any(annotation =>
                    annotation.GetType().Name is "LaunchToolArgsCallbackAnnotation" or "ProjectLaunchArgsOverrideAnnotation"),
            },
            aspnetcoreEnvironment = await ValueAsync(appEnvironment.GetValueOrDefault("ASPNETCORE_ENVIRONMENT")),
            dotnetEnvironment = await ValueAsync(appEnvironment.GetValueOrDefault("DOTNET_ENVIRONMENT")),
            endpoints = resource.Resource.Annotations.OfType<EndpointAnnotation>()
                .Select(endpoint => new { name = endpoint.Name, port = endpoint.Port, targetPort = endpoint.TargetPort }),
            gatewaySettings = appEnvironment.Keys.Where(name => name.StartsWith("EventStore__DomainServices__Registrations__", StringComparison.Ordinal)
                || name.StartsWith("EventStore__Publisher__TopicOverrides__", StringComparison.Ordinal))
                .ToDictionary(name => name, name => appEnvironment[name].ToString()),
            queryAuthorityRequiredQueries = appEnvironment.Keys
                .Where(name => name.StartsWith("Authentication__QueryAuthority__RequiredQueries__", StringComparison.Ordinal))
                .ToDictionary(name => name, name => appEnvironment[name].ToString()),
            authentication = new
            {
                authority = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__JwtBearer__Authority")),
                issuer = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__JwtBearer__Issuer")),
                audience = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__JwtBearer__Audience")),
                validAudience = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__JwtBearer__ValidAudiences__0")),
                algorithm = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__JwtBearer__AllowedAlgorithms__0")),
                requireHttpsMetadata = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__JwtBearer__RequireHttpsMetadata")),
                signingKeyHash = Hash(await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__JwtBearer__SigningKey"))),
            },
            daprHttpPort = options.DaprHttpPort,
            daprInternalGrpcPort = options.DaprInternalGrpcPort,
            placementHostAddress = options.PlacementHostAddress,
            schedulerHostAddress = options.SchedulerHostAddress,
            components = sidecar.Sidecar.Annotations.OfType<DaprComponentReferenceAnnotation>()
                .ToDictionary(component => component.Component.Name, component => component.Component.Options?.LocalPath),
            appTokenLength = appToken?.Length ?? 0,
            sidecarTokenLength = sidecarToken?.Length ?? 0,
            tokensMatch = !string.IsNullOrEmpty(appToken) && appToken == sidecarToken,
            tokenHash = Hash(appToken),
            configuration = options.Config,
            contentRoot = await ValueAsync(appEnvironment.GetValueOrDefault("ASPNETCORE_CONTENTROOT")),
            bootstrapEnabled = await ValueAsync(appEnvironment.GetValueOrDefault("Tenants__BootstrapGlobalAdminEnabled")),
            bootstrapUserId = await ValueAsync(appEnvironment.GetValueOrDefault("Tenants__BootstrapGlobalAdminUserId")),
            streamReadPublicKeyHash = await StreamReadKeyHashAsync(appEnvironment),
            streamReadAllowedDomains = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__BoundStreamRead__AllowedDomains__tenants")),
            workload = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__WorkloadIssuer__Workload")),
            workloadAudience = await ValueAsync(appEnvironment.GetValueOrDefault("Authentication__Workload__Audience")),
        });
    }
    Console.WriteLine(JsonSerializer.Serialize(new
    {
        appHostDirectory = builder.AppHostDirectory,
        environment = builder.Environment.EnvironmentName,
        isRunMode = builder.ExecutionContext.IsRunMode,
        resources = snapshots,
        appChannelTokenParameters = builder.Resources.OfType<ParameterResource>()
            .Where(parameter => parameter.Name.EndsWith("-app-api-token", StringComparison.Ordinal))
            .Select(parameter => parameter.Name).Order(StringComparer.Ordinal),
    }));
    return 0;
}

await using NativeCatalogRuntime? catalog = usePackagedGateway
    ? await NativeCatalogRuntime.CreateAsync(builder, gateway, tenants, parties, projects, projectsWorkers,
        Path.Combine(components, "statestore.yaml")).ConfigureAwait(false)
    : null;
await using DistributedApplication application = builder.Build();
await application.RunAsync().ConfigureAwait(false);

async Task<Dictionary<string, object>> EnvironmentAsync(IResource resource)
{
    var values = new Dictionary<string, object>();
    var context = new EnvironmentCallbackContext(builder.ExecutionContext, resource, values);
    foreach (EnvironmentCallbackAnnotation callback in resource.Annotations.OfType<EnvironmentCallbackAnnotation>())
        await callback.Callback(context).ConfigureAwait(false);
    return values;
}

static string? Hash(string? value) => value is null ? null : Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));

static async Task<string?> ValueAsync(object? value) => value is IValueProvider provider
    ? await provider.GetValueAsync(CancellationToken.None).ConfigureAwait(false) : value?.ToString();

static async Task<string?> StreamReadKeyHashAsync(Dictionary<string, object> environment)
{
    string? publicKey = await ValueAsync(environment.GetValueOrDefault("Authentication__BoundStreamRead__PublicKeys__tenants"));
    if (publicKey is not null) return Hash(publicKey);
    string? privateKey = await ValueAsync(environment.GetValueOrDefault("Authentication__BoundStreamRead__PrivateKey"));
    if (privateKey is null) return null;
    using RSA key = RSA.Create();
    key.ImportPkcs8PrivateKey(Convert.FromBase64String(privateKey), out _);
    return Hash(Convert.ToBase64String(key.ExportSubjectPublicKeyInfo()));
}
return 0;
