using System.Diagnostics;
using System.Globalization;
using System.IdentityModel.Tokens.Jwt;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.Loader;
using System.Security.Claims;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

using Microsoft.IdentityModel.Tokens;

namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Protects Projects DW-82 JWT helpers and Gateway QueryAuthority wiring without starting live infrastructure.</summary>
[Collection("TopologyFixtureEnvironment")]
public sealed class ProjectsFixtureGuardTests
{
    /// <summary>Every Projects fixture JWT builder signs exact least-privilege claims with a 960-second lifetime and refuses forged signatures.</summary>
    [Theory]
    [InlineData("CreateProjectsUiSeederIdentity", "mcpcli-project-seeder", "ui", "TenantProjectAdministrator", null, "command:submit,projects:create,projects:set_folder")]
    [InlineData("CreateProjectsAuthorizedReaderIdentity", "mcpcli-project-qualification-reader", "agent", "TenantOperator", "projects.list projects.read", "query:read,projects:list,projects:read,projects:inspect_descriptive_metadata")]
    [InlineData("CreateProjectsGatewayDeniedIdentity", "mcpcli-project-qualification-reader", "agent", "TenantOperator", "projects.list projects.read", "projects:list,projects:read,projects:inspect_descriptive_metadata")]
    [InlineData("CreateProjectsListOnlyIdentity", "mcpcli-project-qualification-reader", "agent", "TenantOperator", "projects.list projects.read", "query:read,projects:list")]
    [InlineData("CreateProjectsReadWithoutInspectIdentity", "mcpcli-project-qualification-reader", "agent", "TenantOperator", "projects.list projects.read", "query:read,projects:list,projects:read")]
    [InlineData("CreateProjectsNonmemberIdentity", "mcpcli-live-nonmember", "agent", "TenantOperator", "projects.list projects.read", "query:read,projects:list,projects:read,projects:inspect_descriptive_metadata")]
    [InlineData("CreateProjectsListIdentity", "mcpcli-project-list-reader", "agent", "TenantOperator", "projects.list", "query:read,projects:list")]
    public void ProjectsJwtBuildersEmitExactLeastPrivilegeClaimsAnd960sLifetime(
        string methodName, string expectedSubject, string expectedSurface, string expectedRole,
        string? expectedScope, string expectedPermissionsCsv)
    {
        string configuration = new DirectoryInfo(AppContext.BaseDirectory).Parent!.Name;
        string assemblyPath = Path.Combine(DependencyPolicyTests.FindRepositoryRoot(), "tests", "Hexalith.McpCli.Integration.Tests",
            "bin", configuration, "net11.0", "Hexalith.McpCli.Integration.Tests.dll");
        var context = new AssemblyLoadContext("projects-jwt-guard-" + Guid.NewGuid().ToString("N"), isCollectible: true);
        var resolver = new AssemblyDependencyResolver(assemblyPath);
        context.Resolving += (_, name) => resolver.ResolveAssemblyToPath(name) is { } resolved ? context.LoadFromAssemblyPath(resolved) : null;
        try
        {
            Type fixtureType = context.LoadFromAssemblyPath(assemblyPath)
                .GetType("Hexalith.McpCli.Integration.Tests.AspireTopologyFixture", throwOnError: true)!;
            object fixture = Activator.CreateInstance(fixtureType)!;
            MethodInfo method = fixtureType.GetMethod(methodName, BindingFlags.Instance | BindingFlags.NonPublic)
                ?? throw new InvalidOperationException($"Missing JWT builder '{methodName}'.");
            string token = (string)method.Invoke(fixture, null)!;
            string signingKey = (string)fixtureType.GetField("_signingKey", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(fixture)!;

            var handler = new JwtSecurityTokenHandler { MapInboundClaims = false };
            var validation = new TokenValidationParameters
            {
                ValidIssuer = "https://mcpcli-live-tests.invalid",
                ValidAudience = "hexalith-eventstore",
                ValidateLifetime = true,
                RequireSignedTokens = true,
                ValidateIssuerSigningKey = true,
                IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(signingKey)),
                ValidAlgorithms = [SecurityAlgorithms.HmacSha256],
            };

            ClaimsPrincipal principal = handler.ValidateToken(token, validation, out SecurityToken validated);
            JwtSecurityToken jwt = Assert.IsType<JwtSecurityToken>(validated);
            Assert.Equal(expectedSubject, principal.FindFirst("sub")!.Value);
            Assert.Equal(expectedSurface, principal.FindFirst("eventstore:surface")!.Value);
            Assert.Equal("tenant-a", principal.FindFirst("eventstore:tenant")!.Value);
            Assert.Equal("projects", principal.FindFirst("eventstore:domain")!.Value);
            Assert.Equal(expectedRole, principal.FindFirst("role")!.Value);
            Assert.Equal(expectedScope, principal.FindFirst("scope")?.Value);

            string[] expectedPermissions = expectedPermissionsCsv.Split(',', StringSplitOptions.RemoveEmptyEntries);
            string[] actualPermissions = principal.FindAll("eventstore:permission").Select(claim => claim.Value).ToArray();
            Assert.Equal(expectedPermissions, actualPermissions);
            Assert.DoesNotContain(actualPermissions, permission => permission.Contains('*', StringComparison.Ordinal));
            Assert.NotEqual("GlobalAdministrator", expectedRole);
            Assert.False(principal.HasClaim(claim => claim.Type is "global_admin" or "is_global_admin"));

            long iat = long.Parse(principal.FindFirst("iat")!.Value, CultureInfo.InvariantCulture);
            long nbf = long.Parse(principal.FindFirst("nbf")!.Value, CultureInfo.InvariantCulture);
            long exp = long.Parse(principal.FindFirst("exp")!.Value, CultureInfo.InvariantCulture);
            Assert.Equal(30, iat - nbf);
            Assert.Equal(960, exp - iat);
            Assert.Equal(SecurityAlgorithms.HmacSha256, jwt.Header.Alg);

            int signatureStart = token.LastIndexOf('.') + 1;
            string forged = token[..signatureStart] + (token[signatureStart] == 'A' ? 'B' : 'A') + token[(signatureStart + 1)..];
            Assert.Throws<SecurityTokenSignatureKeyNotFoundException>(() => handler.ValidateToken(forged, validation, out _));
        }
        finally
        {
            context.Unload();
        }
    }

    /// <summary>The native packaged AppHost wires both ListProjects.v2 and GetProject.v1 under Gateway QueryAuthority RequiredQueries.</summary>
    [Fact]
    public async Task NativePackagedAppHostWiresProjectsListAndDescribeQueryAuthority()
    {
        string workspace = Path.Combine(Path.GetTempPath(), "mcpcli-projects-apphost-" + Guid.NewGuid().ToString("N"));
        string root = Path.Combine(workspace, "repo");
        string fixturesRoot = Path.Combine(workspace, "private-fixtures");
        Directory.CreateDirectory(root);
        Directory.CreateDirectory(fixturesRoot);
        try
        {
            string repository = DependencyPolicyTests.FindRepositoryRoot();
            string configuration = new DirectoryInfo(AppContext.BaseDirectory).Parent!.Name;
            string appHostOutput = Path.Combine(repository, "tests", "Hexalith.McpCli.AppHost", "bin", configuration, "net11.0");
            string targetAppHost = Path.Combine(root, "tests", "Hexalith.McpCli.AppHost", "bin", configuration, "net11.0");
            Directory.CreateDirectory(Path.Combine(root, "src"));
            CopyDirectory(appHostOutput, targetAppHost);

            // Seed declared root checkouts required by TopologyConfiguration.ValidateWorkspace.
            string[] workspaceModules = ["Hexalith.EventStore", "Hexalith.Tenants", "Hexalith.Parties"];
            File.WriteAllText(Path.Combine(root, ".gitmodules"), string.Join('\n', workspaceModules.Select(module =>
                $"[submodule \"{module}\"]\n path = references/{module}")));
            foreach (string module in workspaceModules)
            {
                string checkout = Path.Combine(root, "references", module);
                CreateStubProject(Path.Combine(checkout, "src", module), module + ".csproj");
                InitAndCommitGit(checkout);
            }

            // Seed the packaged Gateway project required by TopologyConfiguration.ResolveGatewayProject.
            CreateStubProject(
                Path.Combine(root, "tests", "Hexalith.McpCli.EventStoreGateway.TestHost"),
                "Hexalith.McpCli.EventStoreGateway.TestHost.csproj");

            // Seed sealed private native source fixtures for Tenants, Parties, and Projects (plus Projects.Workers).
            var selectionSources = new Dictionary<string, object>();
            var proofSelection = new Dictionary<string, string>();
            var proofModules = new Dictionary<string, object>();
            foreach (string module in new[] { "Hexalith.Tenants", "Hexalith.Parties", "Hexalith.Projects" })
            {
                string moduleRoot = Path.Combine(fixturesRoot, module);
                if (module == "Hexalith.Projects")
                {
                    CreateStubProject(Path.Combine(moduleRoot, "src", "Hexalith.Projects.Server"), "Hexalith.Projects.Server.csproj");
                    CreateStubProject(Path.Combine(moduleRoot, "src", "Hexalith.Projects.Workers"), "Hexalith.Projects.Workers.csproj");
                }
                else
                {
                    CreateStubProject(Path.Combine(moduleRoot, "src", module), module + ".csproj");
                }

                string commit = InitAndCommitGit(moduleRoot);
                string sealedRelative = module == "Hexalith.Projects"
                    ? "src/Hexalith.Projects.Server/Hexalith.Projects.Server.csproj"
                    : $"src/{module}/{module}.csproj";
                string sealedHash = Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(Path.Combine(moduleRoot, sealedRelative))));

                selectionSources[module] = new { repository = $"https://github.com/Hexalith/{module}.git", commit };
                proofSelection[module] = commit;
                proofModules[module] = new
                {
                    path = moduleRoot,
                    commit,
                    files = new Dictionary<string, string> { [sealedRelative] = sealedHash },
                };
            }

            string selectionPath = Path.Combine(root, "tools", "live-topology", "native-runtime-current.json");
            Directory.CreateDirectory(Path.GetDirectoryName(selectionPath)!);
            File.WriteAllText(selectionPath, JsonSerializer.Serialize(new { sources = selectionSources }));

            string receiptPath = Path.Combine(fixturesRoot, "source-fixtures.json");
            byte[] receiptBytes = JsonSerializer.SerializeToUtf8Bytes(new
            {
                schemaVersion = 1,
                result = "prepared",
                selection = proofSelection,
                modules = proofModules,
            });
            File.WriteAllBytes(receiptPath, receiptBytes);
            string receiptHash = Convert.ToHexStringLower(SHA256.HashData(receiptBytes));

            using var listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            int port = ((IPEndPoint)listener.LocalEndpoint).Port;
            listener.Stop();

            string dotnet = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH")
                ?? Path.GetFullPath(Path.Combine(System.Runtime.InteropServices.RuntimeEnvironment.GetRuntimeDirectory(),
                    "..", "..", "..", OperatingSystem.IsWindows() ? "dotnet.exe" : "dotnet"));
            string stub = Path.Combine(repository, "tests", "fixtures", "Topology.DaprStub", "bin", configuration, "net11.0");
            var start = new ProcessStartInfo(dotnet)
            {
                WorkingDirectory = root,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
            };
            start.ArgumentList.Add(Path.Combine(targetAppHost, "Hexalith.McpCli.AppHost.dll"));
            start.ArgumentList.Add("--environment=Development");
            start.ArgumentList.Add("--Topology:InspectComposition=true");
            start.ArgumentList.Add("--Topology:UsePackagedGateway=true");
            start.ArgumentList.Add("--Authentication:JwtBearer:SigningKey=" + new string('k', 32));
            start.ArgumentList.Add("--Dapr:GatewayHttpPort=" + port.ToString(CultureInfo.InvariantCulture));
            start.Environment["PATH"] = stub + Path.PathSeparator + start.Environment["PATH"];
            start.Environment["DAPR_STUB_STDOUT"] = "[]";
            start.Environment["McpCliCurrentNativeProfile"] = "true";
            start.Environment["MCPCLI_NATIVE_SOURCE_FIXTURES"] = receiptPath;
            start.Environment["MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256"] = receiptHash;

            using Process process = Process.Start(start)!;
            Task<string> stdoutTask = process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
            Task<string> stderrTask = process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
            deadline.CancelAfter(TimeSpan.FromSeconds(30));
            try { await process.WaitForExitAsync(deadline.Token); }
            finally { if (!process.HasExited) process.Kill(entireProcessTree: true); }

            string stdout = await stdoutTask;
            string stderr = await stderrTask;
            Assert.Equal(0, process.ExitCode);
            Assert.Equal(string.Empty, stderr);

            string jsonLine = stdout.Split('\n', StringSplitOptions.RemoveEmptyEntries)
                .Select(line => line.Trim())
                .Last(line => line.StartsWith('{'));
            using JsonDocument snapshot = JsonDocument.Parse(jsonLine);
            JsonElement resources = snapshot.RootElement.GetProperty("resources");
            JsonElement gateway = resources.EnumerateArray().Single(item => item.GetProperty("name").GetString() == "eventstore");
            JsonElement requiredQueries = gateway.GetProperty("queryAuthorityRequiredQueries");
            Assert.Equal(
                "Hexalith.Projects.Queries.ListProjects.v2",
                requiredQueries.GetProperty("Authentication__QueryAuthority__RequiredQueries__projects__0").GetString());
            Assert.Equal(
                "Hexalith.Projects.Queries.GetProject.v1",
                requiredQueries.GetProperty("Authentication__QueryAuthority__RequiredQueries__projects__1").GetString());
        }
        finally
        {
            Directory.Delete(workspace, recursive: true);
        }
    }

    private static void CreateStubProject(string projectDir, string csprojName)
    {
        Directory.CreateDirectory(projectDir);
        File.WriteAllText(Path.Combine(projectDir, csprojName), "<Project />");
        File.WriteAllText(Path.Combine(projectDir, "Program.cs"), string.Empty);
        string propertiesDir = Path.Combine(projectDir, "Properties");
        Directory.CreateDirectory(propertiesDir);
        File.WriteAllText(Path.Combine(propertiesDir, "launchSettings.json"),
            """{"profiles":{"test":{"commandName":"Project","applicationUrl":"http://localhost:6123;https://localhost:7123"}}}""");
    }

    private static void CopyDirectory(string source, string target)
    {
        foreach (string file in Directory.EnumerateFiles(source, "*", SearchOption.AllDirectories))
        {
            string destination = Path.Combine(target, Path.GetRelativePath(source, file));
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            File.Copy(file, destination);
        }
    }

    private static string InitAndCommitGit(string directory)
    {
        RunGit(directory, "init", "--quiet");
        RunGit(directory, "config", "user.name", "GuardTest");
        RunGit(directory, "config", "user.email", "guard@hexalith.local");
        RunGit(directory, "add", "-A");
        RunGit(directory, "commit", "--quiet", "-m", "fixture");
        return RunGit(directory, "rev-parse", "HEAD");
    }

    private static string RunGit(string directory, params string[] args)
    {
        var start = new ProcessStartInfo("git") { RedirectStandardOutput = true, RedirectStandardError = true };
        start.ArgumentList.Add("-C");
        start.ArgumentList.Add(directory);
        foreach (string arg in args) start.ArgumentList.Add(arg);
        using Process git = Process.Start(start)!;
        string stdout = git.StandardOutput.ReadToEnd();
        string stderr = git.StandardError.ReadToEnd();
        git.WaitForExit();
        Assert.True(git.ExitCode == 0, $"git {string.Join(' ', args)} failed: {stderr}");
        return stdout.Trim();
    }
}
