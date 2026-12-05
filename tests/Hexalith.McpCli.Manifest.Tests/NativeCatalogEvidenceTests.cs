using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.AppHost;
using Hexalith.McpCli.Integration.Tests;

namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Rejects invalid SDK readbacks without starting or replacing SDK activation authority.</summary>
[Collection("TopologyFixtureEnvironment")]
public sealed class NativeCatalogEvidenceTests : IDisposable
{
    private readonly string _root = Path.Combine(Path.GetTempPath(), "mcpcli-native-readback-" + Guid.NewGuid().ToString("N"));
    private readonly string[] _hosts = TopologyConfiguration.NativeCatalogHosts;

    /// <summary>Creates a synthetic immutable backup and actual SDK-schema coordination documents for verifier controls only.</summary>
    public NativeCatalogEvidenceTests()
    {
        Directory.CreateDirectory(_root);
        string backup = Path.Combine(_root, "initial.rdb");
        File.WriteAllBytes(backup, "REDIS0000"u8.ToArray());
        File.WriteAllText(Receipt, JsonSerializer.Serialize(new { databaseSize = 0, createdBeforeApplications = true, backupFile = backup,
            sha256 = Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(backup))) }));
        File.WriteAllText(Path.Combine(_root, "native-catalog-coordinates.json"), JsonSerializer.Serialize(new
        {
            directory = _root, rootDigest = "actual-root", hosts = _hosts,
            inputs = new { preparations = new { tenantPreparation = new { dependencies = new[] { new { name = "SDK.dll", sha256 = "sdk-hash" } } } } },
        }));
        foreach (string host in _hosts) Write(host, Readback());
    }

    private string Receipt => Path.Combine(_root, "backup.json");
    private string Evidence => Path.Combine(_root, "native-catalog.json");

    /// <summary>Wrong roots, non-serving or incomplete participants, and disagreement cannot leave a successful receipt.</summary>
    [Theory]
    [InlineData("wrong-root")]
    [InlineData("not-serving")]
    [InlineData("incomplete-hosts")]
    [InlineData("missing-owner-executable")]
    [InlineData("disagreeing-readbacks")]
    public async Task InvalidReadbackRefusesWithoutNativeEvidence(string defect)
    {
        RouteCatalogGenerationReadback actual = defect switch
        {
            "wrong-root" => Readback() with { RootDigest = "wrong-root" },
            "not-serving" => Readback() with { Serving = false },
            "incomplete-hosts" => Readback() with { RequiredHosts = Readback().RequiredHosts.Take(2).ToArray() },
            "missing-owner-executable" => Readback() with { RequiredHosts = Readback().RequiredHosts.Select(peer =>
                peer.HostId == "parties" ? peer with { ExecutableDigest = null } : peer).ToArray() },
            _ => Readback() with { Epoch = 2 },
        };
        Write("tenants", actual);
        File.WriteAllText(Evidence, "stale success");
        await Assert.ThrowsAsync<InvalidDataException>(() => NativeCatalogEvidence.RequireAsync(Receipt, TestContext.Current.CancellationToken));
        Assert.False(File.Exists(Evidence));
    }

    /// <summary>Matching SDK-schema readbacks retain their safe inventories without mutating any authority.</summary>
    [Fact]
    public async Task MatchingReadbacksRetainSanitizedInventory()
    {
        await NativeCatalogEvidence.RequireAsync(Receipt, TestContext.Current.CancellationToken);
        using JsonDocument evidence = JsonDocument.Parse(File.ReadAllBytes(Evidence));
        Assert.Equal("passed", evidence.RootElement.GetProperty("result").GetString());
        using JsonDocument selection = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(
            DependencyPolicyTests.FindRepositoryRoot(), "tools", "live-topology", "native-runtime-current.json")));
        Assert.Equal(selection.RootElement.GetProperty("eventStoreVersion").GetString(),
            evidence.RootElement.GetProperty("sdkVersion").GetString());
        Assert.Contains("sdk-hash", evidence.RootElement.GetProperty("inputs").GetRawText(), StringComparison.Ordinal);
    }

    /// <summary>Configured native runs must prove the exact prepared manifest before persisting acceptance.</summary>
    [Theory]
    [InlineData("missing")]
    [InlineData("mismatched")]
    [InlineData("matching")]
    [InlineData("invalid-format")]
    [InlineData("short-digest")]
    [InlineData("upper-digest")]
    public async Task NativeAcceptanceRequiresConfiguredBundleDigest(string proof)
    {
        string coordinates = Path.Combine(_root, "native-catalog-coordinates.json");
        string expectedDigest = proof switch
        {
            "invalid-format" => new('z', 64),
            "short-digest" => new('a', 63),
            "upper-digest" => new('A', 64),
            _ => new('a', 64),
        };
        if (proof != "missing")
        {
            JsonNode document = JsonNode.Parse(File.ReadAllText(coordinates))!;
            document["inputs"]!["nativeCatalogBundleSha256"] = proof == "mismatched" ? new string('b', 64) : expectedDigest;
            File.WriteAllText(coordinates, document.ToJsonString());
        }
        if (proof == "matching")
        {
            await NativeCatalogEvidence.RequireAsync(Receipt, TestContext.Current.CancellationToken, expectedDigest);
            using JsonDocument evidence = JsonDocument.Parse(File.ReadAllBytes(Evidence));
            Assert.Equal(expectedDigest, evidence.RootElement.GetProperty("inputs").GetProperty("nativeCatalogBundleSha256").GetString());
        }
        else
        {
            File.WriteAllText(Evidence, "stale success");
            InvalidDataException error = await Assert.ThrowsAsync<InvalidDataException>(() =>
                NativeCatalogEvidence.RequireAsync(Receipt, TestContext.Current.CancellationToken, expectedDigest));
            Assert.Equal(proof is "invalid-format" or "short-digest" or "upper-digest" ? "Native catalog evidence requires a valid prepared bundle SHA-256."
                : "Native catalog evidence does not identify the prepared bundle manifest.", error.Message);
            Assert.False(File.Exists(Evidence));
        }
    }

    /// <summary>The live entry point takes both the genesis receipt path and the manifest digest from the environment.</summary>
    [Fact]
    public async Task LiveEntryPointForwardsPreparedManifestDigest()
    {
        const string backupVariable = "MCPCLI_ISOLATED_REDIS_BACKUP_RECEIPT";
        const string bundleVariable = "MCPCLI_NATIVE_CATALOG_BUNDLE_SHA256";
        string? backup = Environment.GetEnvironmentVariable(backupVariable);
        string? bundle = Environment.GetEnvironmentVariable(bundleVariable);
        try
        {
            Environment.SetEnvironmentVariable(backupVariable, Receipt);
            string expectedDigest = new('a', 64);
            Environment.SetEnvironmentVariable(bundleVariable, expectedDigest);
            InvalidDataException failure = await Assert.ThrowsAsync<InvalidDataException>(() =>
                NativeCatalogEvidence.RequireAsync(TestContext.Current.CancellationToken));
            Assert.Equal("Native catalog evidence does not identify the prepared bundle manifest.", failure.Message);
            Assert.False(File.Exists(Evidence));

            string coordinates = Path.Combine(_root, "native-catalog-coordinates.json");
            JsonNode document = JsonNode.Parse(File.ReadAllText(coordinates))!;
            document["inputs"]!["nativeCatalogBundleSha256"] = expectedDigest;
            File.WriteAllText(coordinates, document.ToJsonString());
            await NativeCatalogEvidence.RequireAsync(TestContext.Current.CancellationToken);
            using (JsonDocument evidence = JsonDocument.Parse(File.ReadAllBytes(Evidence)))
            {
                Assert.Equal(expectedDigest, evidence.RootElement.GetProperty("inputs").GetProperty("nativeCatalogBundleSha256").GetString());
            }

            Environment.SetEnvironmentVariable(bundleVariable, null);
            File.Delete(Evidence);
            await NativeCatalogEvidence.RequireAsync(TestContext.Current.CancellationToken);
            Assert.True(File.Exists(Evidence));
        }
        finally
        {
            Environment.SetEnvironmentVariable(backupVariable, backup);
            Environment.SetEnvironmentVariable(bundleVariable, bundle);
        }
    }

    private RouteCatalogGenerationReadback Readback() => new(1, 1, "actual-root", "routes", "admission", "Development",
        _hosts.Select(host => new RouteCatalogHostIdentity(host, host, "inventory", "topology", "authentication")
            { ExecutableDigest = host == "eventstore" ? null : "executable" }).ToArray(), true)
        { AttemptId = "attempt", ActivationBindingDigest = "binding" };

    private void Write(string host, RouteCatalogGenerationReadback readback)
        => File.WriteAllText(Path.Combine(_root, host + ".committed.json"), JsonSerializer.Serialize(readback));

    /// <inheritdoc />
    public void Dispose() => Directory.Delete(_root, recursive: true);
}
