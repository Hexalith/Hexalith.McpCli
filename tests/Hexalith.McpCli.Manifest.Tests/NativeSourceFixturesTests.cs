using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;

using Aspire.Hosting;

using Hexalith.McpCli.AppHost;

namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Verifies per-instance prepared project memoization and fresh native fixture integrity enforcement.</summary>
[Collection("TopologyFixtureEnvironment")]
public sealed class NativeSourceFixturesTests
{
    /// <summary>Each prepared metadata instance verifies once and caches its path without leaking across new instances.</summary>
    [Theory]
    [InlineData("tenants", "Hexalith.Tenants", "src/Hexalith.Tenants/Hexalith.Tenants.csproj")]
    [InlineData("parties", "Hexalith.Parties", "src/Hexalith.Parties/Hexalith.Parties.csproj")]
    [InlineData("projects", "Hexalith.Projects", "src/Hexalith.Projects.Server/Hexalith.Projects.Server.csproj")]
    [InlineData("projects-workers", "Hexalith.Projects", "src/Hexalith.Projects.Workers/Hexalith.Projects.Workers.csproj")]
    public async Task PreparedProjectMetadataCachesVerifiedPathPerInstanceWithoutLeakingAcrossInstances(
        string kind, string module, string expectedRelativeProject)
    {
        using FixtureScope scope = FixtureScope.Create();
        scope.BindNativeEnvironment();

        IProjectMetadata first = CreatePreparedMetadata(kind, scope.RepoRoot);
        string expectedPath = Path.Combine(scope.ModuleRoot(module), expectedRelativeProject.Replace('/', Path.DirectorySeparatorChar));

        Assert.True(first.SuppressBuild);
        Assert.Equal(expectedPath, first.ProjectPath);

        // Mutate a sealed build output on disk after the first verified read.
        string sealedOutput = scope.SealedOutputPath(module);
        File.WriteAllBytes(sealedOutput, "tampered-output"u8.ToArray());

        // The already-verified instance serves its memoized path (including concurrently) without re-hashing.
        string[] repeated = await Task.WhenAll(Enumerable.Range(0, 4)
            .Select(_ => Task.Run(() => first.ProjectPath, TestContext.Current.CancellationToken)));
        Assert.All(repeated, path => Assert.Equal(expectedPath, path));

        // A new metadata instance and direct RequireModule both re-verify disk bytes and reject tampering.
        IProjectMetadata second = CreatePreparedMetadata(kind, scope.RepoRoot);
        InvalidDataException freshError = Assert.Throws<InvalidDataException>(() => second.ProjectPath);
        Assert.Contains("Private source fixture bytes changed:", freshError.Message, StringComparison.Ordinal);

        InvalidDataException directError = Assert.Throws<InvalidDataException>(() =>
            NativeSourceFixtures.RequireModule(scope.RepoRoot, module, scope.ReceiptPath, scope.ReceiptHash));
        Assert.Contains("Private source fixture bytes changed:", directError.Message, StringComparison.Ordinal);
    }

    /// <summary>Failed verification on a prepared metadata instance is never cached once the environment is corrected.</summary>
    [Fact]
    public void PreparedProjectMetadataDoesNotCacheFailedVerification()
    {
        using FixtureScope scope = FixtureScope.Create();
        scope.BindNativeEnvironment(digestOverride: new string('0', 64));

        var metadata = new PreparedTenantsProject(scope.RepoRoot);
        InvalidDataException failure = Assert.Throws<InvalidDataException>(() => metadata.ProjectPath);
        Assert.Contains("receipt changed", failure.Message, StringComparison.Ordinal);

        Environment.SetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256", scope.ReceiptHash);
        string expected = Path.Combine(scope.ModuleRoot("Hexalith.Tenants"), "src", "Hexalith.Tenants", "Hexalith.Tenants.csproj");
        Assert.Equal(expected, metadata.ProjectPath);
    }

    /// <summary>Git cleanliness verification still rejects mutations to tracked files outside the hashed build/runtime list.</summary>
    [Fact]
    public void RequireModuleRejectsDirtyUnsealedTrackedFileViaGitStatus()
    {
        using FixtureScope scope = FixtureScope.Create();
        string moduleRoot = scope.ModuleRoot("Hexalith.Projects");

        Assert.Equal(moduleRoot, NativeSourceFixtures.RequireModule(
            scope.RepoRoot, "Hexalith.Projects", scope.ReceiptPath, scope.ReceiptHash));

        File.WriteAllText(Path.Combine(moduleRoot, "_bmad-output", "unsealed-evidence.txt"), "mutated-unsealed-file");

        InvalidDataException error = Assert.Throws<InvalidDataException>(() => NativeSourceFixtures.RequireModule(
            scope.RepoRoot, "Hexalith.Projects", scope.ReceiptPath, scope.ReceiptHash));
        Assert.Equal("The private source fixture changed its qualified source identity.", error.Message);
    }

    /// <summary>PreparedGatewayProject caches its resolved path per instance while new instances verify live presence.</summary>
    [Fact]
    public void PreparedGatewayProjectCachesResolvedPathPerInstance()
    {
        using FixtureScope scope = FixtureScope.Create();
        string gatewayProject = Path.Combine(scope.RepoRoot, "tests", "Hexalith.McpCli.EventStoreGateway.TestHost",
            "Hexalith.McpCli.EventStoreGateway.TestHost.csproj");
        Directory.CreateDirectory(Path.GetDirectoryName(gatewayProject)!);
        File.WriteAllText(gatewayProject, "<Project />");

        var first = new PreparedGatewayProject(scope.RepoRoot);
        Assert.True(first.SuppressBuild);
        Assert.Equal(gatewayProject, first.ProjectPath);

        File.Delete(gatewayProject);
        Assert.Equal(gatewayProject, first.ProjectPath);

        var second = new PreparedGatewayProject(scope.RepoRoot);
        InvalidOperationException missing = Assert.Throws<InvalidOperationException>(() => second.ProjectPath);
        Assert.Contains("missing; no alternate host was selected", missing.Message, StringComparison.Ordinal);
    }

    private static IProjectMetadata CreatePreparedMetadata(string kind, string repoRoot) => kind switch
    {
        "tenants" => new PreparedTenantsProject(repoRoot),
        "parties" => new PreparedPartiesProject(repoRoot),
        "projects" => new PreparedProjectsProject(repoRoot),
        "projects-workers" => new PreparedProjectsWorkersProject(repoRoot),
        _ => throw new ArgumentOutOfRangeException(nameof(kind)),
    };

    private sealed class FixtureScope : IDisposable
    {
        private readonly string _workspace;
        private readonly Dictionary<string, string> _moduleRoots;
        private readonly Dictionary<string, string> _sealedOutputs;
        private readonly string? _priorNativeProfile;
        private readonly string? _priorReceipt;
        private readonly string? _priorDigest;

        private FixtureScope(string workspace, string repoRoot, string receiptPath, string receiptHash,
            Dictionary<string, string> moduleRoots, Dictionary<string, string> sealedOutputs)
        {
            _workspace = workspace;
            RepoRoot = repoRoot;
            ReceiptPath = receiptPath;
            ReceiptHash = receiptHash;
            _moduleRoots = moduleRoots;
            _sealedOutputs = sealedOutputs;
            _priorNativeProfile = Environment.GetEnvironmentVariable("McpCliCurrentNativeProfile");
            _priorReceipt = Environment.GetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES");
            _priorDigest = Environment.GetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256");
        }

        internal string RepoRoot { get; }
        internal string ReceiptPath { get; }
        internal string ReceiptHash { get; }

        internal string ModuleRoot(string module) => _moduleRoots[module];
        internal string SealedOutputPath(string module) => _sealedOutputs[module];

        internal void BindNativeEnvironment(string? digestOverride = null)
        {
            Environment.SetEnvironmentVariable("McpCliCurrentNativeProfile", "true");
            Environment.SetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES", ReceiptPath);
            Environment.SetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256", digestOverride ?? ReceiptHash);
        }

        internal static FixtureScope Create()
        {
            string workspace = Path.Combine(Path.GetTempPath(), "mcpcli-native-fixtures-" + Guid.NewGuid().ToString("N"));
            string repoRoot = Path.Combine(workspace, "repo");
            string fixturesRoot = Path.Combine(workspace, "private-fixtures");
            Directory.CreateDirectory(repoRoot);
            Directory.CreateDirectory(fixturesRoot);

            var selectionSources = new Dictionary<string, object>();
            var proofSelection = new Dictionary<string, string>();
            var proofModules = new Dictionary<string, object>();
            var moduleRoots = new Dictionary<string, string>();
            var sealedOutputs = new Dictionary<string, string>();

            foreach (string module in new[] { "Hexalith.Tenants", "Hexalith.Parties", "Hexalith.Projects" })
            {
                string moduleRoot = Path.Combine(fixturesRoot, module);
                Directory.CreateDirectory(moduleRoot);
                File.WriteAllText(Path.Combine(moduleRoot, ".gitignore"), "bin/\nobj/\n");

                string relativeProject;
                string relativeOutput;
                if (module == "Hexalith.Projects")
                {
                    relativeProject = "src/Hexalith.Projects.Server/Hexalith.Projects.Server.csproj";
                    WriteFile(moduleRoot, relativeProject, "<Project />");
                    WriteFile(moduleRoot, "src/Hexalith.Projects.Workers/Hexalith.Projects.Workers.csproj", "<Project />");
                    WriteFile(moduleRoot, "_bmad-output/unsealed-evidence.txt", "original-unsealed-content");
                    relativeOutput = "src/Hexalith.Projects.Server/bin/Release/net11.0/host.dll";
                }
                else
                {
                    relativeProject = $"src/{module}/{module}.csproj";
                    WriteFile(moduleRoot, relativeProject, "<Project />");
                    relativeOutput = $"src/{module}/bin/Release/net11.0/host.dll";
                }

                string commit = InitAndCommitGit(moduleRoot);
                string outputFullPath = WriteFile(moduleRoot, relativeOutput, "original-output");
                var files = new Dictionary<string, string>
                {
                    [".gitignore"] = HashFile(Path.Combine(moduleRoot, ".gitignore")),
                    [relativeProject] = HashFile(Path.Combine(moduleRoot, relativeProject.Replace('/', Path.DirectorySeparatorChar))),
                    [relativeOutput] = HashFile(outputFullPath),
                };

                selectionSources[module] = new { repository = $"https://github.com/Hexalith/{module}.git", commit };
                proofSelection[module] = commit;
                proofModules[module] = new { path = moduleRoot, commit, files };
                moduleRoots[module] = moduleRoot;
                sealedOutputs[module] = outputFullPath;
            }

            string selectionPath = Path.Combine(repoRoot, "tools", "live-topology", "native-runtime-current.json");
            Directory.CreateDirectory(Path.GetDirectoryName(selectionPath)!);
            File.WriteAllText(selectionPath, JsonSerializer.Serialize(new { sources = selectionSources }));

            string receiptPath = Path.Combine(fixturesRoot, "native-source-fixtures.json");
            byte[] receiptBytes = JsonSerializer.SerializeToUtf8Bytes(new
            {
                schemaVersion = 1,
                result = "prepared",
                selection = proofSelection,
                modules = proofModules,
            });
            File.WriteAllBytes(receiptPath, receiptBytes);
            string receiptHash = Convert.ToHexStringLower(SHA256.HashData(receiptBytes));

            return new FixtureScope(workspace, repoRoot, receiptPath, receiptHash, moduleRoots, sealedOutputs);
        }

        public void Dispose()
        {
            Environment.SetEnvironmentVariable("McpCliCurrentNativeProfile", _priorNativeProfile);
            Environment.SetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES", _priorReceipt);
            Environment.SetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256", _priorDigest);
            try { Directory.Delete(_workspace, recursive: true); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        private static string WriteFile(string root, string relativePath, string content)
        {
            string fullPath = Path.Combine(root, relativePath.Replace('/', Path.DirectorySeparatorChar));
            Directory.CreateDirectory(Path.GetDirectoryName(fullPath)!);
            File.WriteAllText(fullPath, content);
            return fullPath;
        }

        private static string HashFile(string path) =>
            Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(path)));

        private static string InitAndCommitGit(string directory)
        {
            RunGit(directory, "init", "--quiet");
            RunGit(directory, "config", "user.name", "FixtureTest");
            RunGit(directory, "config", "user.email", "fixture@hexalith.invalid");
            RunGit(directory, "config", "commit.gpgsign", "false");
            RunGit(directory, "add", "-A");
            RunGit(directory, "commit", "--quiet", "-m", "test: seed native source fixture");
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
}
