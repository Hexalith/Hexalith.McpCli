using System.Text.Json;

using Hexalith.McpCli.Integration.Tests;

namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Protects native signed scope grants without starting an application.</summary>
public sealed class NativeFixtureIdentityTests
{
    /// <summary>Every live scenario has its exact normal tenant grants.</summary>
    [Fact]
    public void LiveIdentityGrantsExactlyTheRequiredNormalTenants()
    {
        string root = FindRepositoryRoot();
        var expected = new HashSet<string>(StringComparer.Ordinal) { NativeAdministratorBoundary.TargetTenant };
        var liveOperations = new HashSet<string>(StringComparer.Ordinal);
        foreach (string file in Directory.EnumerateFiles(Path.Combine(root, "tools/live-topology/plans-current"), "*.json"))
        {
            using JsonDocument plan = JsonDocument.Parse(File.ReadAllBytes(file));
            liveOperations.Add(plan.RootElement.GetProperty("operation").GetString()!);
            Visit(plan.RootElement);
        }
        foreach (string file in Directory.EnumerateFiles(Path.Combine(root, "tools/conformance-vectors/v1/current/modules"),
                     "*.vector.json", SearchOption.AllDirectories))
        {
            using JsonDocument vector = JsonDocument.Parse(File.ReadAllBytes(file));
            if (liveOperations.Contains(vector.RootElement.GetProperty("operation").GetString()!))
                Visit(vector.RootElement);
        }
        IReadOnlyDictionary<string, object> claims = NativeFixtureIdentity.CreateClaims(1000, live: true);
        Assert.Equal(expected.Order(StringComparer.Ordinal), ((string[])claims["eventstore:tenant"]).Order(StringComparer.Ordinal));
        Assert.Equal("agent", claims["eventstore:surface"]);
        Assert.Equal(true, claims["global_admin"]);
        Assert.False(claims.ContainsKey("role"));
        Assert.False(claims.ContainsKey("tenants"));
        Assert.Equal(new[] { "command:submit", "query:read", "tenants:read", "global-administrators:read",
            "tenants:create", "tenants:update", "tenants:add-user", "tenants:change-user-role", "tenants:set-configuration" },
            (string[])claims["eventstore:permission"]);

        void Visit(JsonElement value)
        {
            if (value.ValueKind == JsonValueKind.Object)
            {
                foreach (JsonProperty property in value.EnumerateObject())
                {
                    if (property.Name == "envelope" && property.Value.TryGetProperty("tenant", out JsonElement tenant)
                        && tenant.ValueKind == JsonValueKind.String && tenant.GetString() is { } scope && !scope.StartsWith("platform:", StringComparison.Ordinal))
                        expected.Add(scope);
                    Visit(property.Value);
                }
            }
            else if (value.ValueKind == JsonValueKind.Array)
                foreach (JsonElement item in value.EnumerateArray()) Visit(item);
        }
    }

    /// <summary>The excluded administrator read uses its actual UI eligibility and exact read permission.</summary>
    [Fact]
    public void AuthorityObservationUsesUiEligibilityWithoutGrantingAdministratorClaims()
    {
        IReadOnlyDictionary<string, object> claims = NativeFixtureIdentity.CreateClaims(1000, live: false, authorityRead: true);
        Assert.Equal("ui", claims["eventstore:surface"]);
        Assert.Equal(new[] { "query:read", "global-administrators:read" }, (string[])claims["eventstore:permission"]);
        Assert.Equal(new[] { "global-administrators" }, (string[])claims["eventstore:domain"]);
        Assert.Empty((string[])claims["eventstore:tenant"]);
        Assert.False(claims.ContainsKey("global_admin"));
        Assert.False(claims.ContainsKey("role"));
    }

    /// <summary>The signed nonmember has the same bounded hint and grants with only its real authenticated subject changed.</summary>
    [Fact]
    public void NonmemberChangesOnlyTheSignedSubject()
    {
        var member = NativeFixtureIdentity.CreateClaims(1000, live: true);
        var nonmember = NativeFixtureIdentity.CreateClaims(1000, live: true, nonmember: true);
        Assert.Equal(NativeFixtureIdentity.NonmemberId, nonmember["sub"]);
        foreach (string key in member.Keys.Where(key => key != "sub"))
            Assert.Equal(JsonSerializer.Serialize(member[key]), JsonSerializer.Serialize(nonmember[key]));
        Assert.Contains(NativeAdministratorBoundary.TargetTenant, (string[])nonmember["eventstore:tenant"]);
        Assert.Equal(true, nonmember["global_admin"]);
        Assert.False(nonmember.ContainsKey("role"));
    }

    /// <summary>Writer maintenance carries the signed JSON boolean global_admin claim with UI surface.</summary>
    [Fact]
    public void MaintenanceIdentityGrantsBooleanGlobalAdminWithUiSurface()
    {
        IReadOnlyDictionary<string, object> claims = NativeFixtureIdentity.CreateClaims(1000, live: true, maintenance: true);
        Assert.Equal("ui", claims["eventstore:surface"]);
        Assert.IsType<bool>(claims["global_admin"]);
        Assert.Equal(true, claims["global_admin"]);
        Assert.False(claims.ContainsKey("role"));
    }

    private static string FindRepositoryRoot()
    {
        DirectoryInfo? current = new(AppContext.BaseDirectory);
        while (current is not null && !File.Exists(Path.Combine(current.FullName, "Hexalith.McpCli.slnx"))) current = current.Parent;
        return current?.FullName ?? throw new InvalidOperationException("Repository root is unavailable.");
    }

    /// <summary>The independent smoke is an exact read caller without any business tenant or write grant.</summary>
    [Fact]
    public void SmokeIdentityCarriesOnlyItsNativeReadPermissions()
    {
        IReadOnlyDictionary<string, object> claims = NativeFixtureIdentity.CreateClaims(1000, live: false);
        Assert.Empty((string[])claims["eventstore:tenant"]);
        Assert.Equal(new[] { "query:read", "tenants:read" }, (string[])claims["eventstore:permission"]);
        Assert.Equal(new[] { "tenants" }, (string[])claims["eventstore:domain"]);
        Assert.Equal("agent", claims["eventstore:surface"]);
        Assert.False(claims.ContainsKey("global_admin"));
        Assert.False(claims.ContainsKey("role"));
    }
}
