using System.Text.Json;
using Hexalith.McpCli.Hosting;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Checks the scripted catalog independently of CLI startup.</summary>
public sealed class ScriptedGatewayTests
{
    /// <summary>Reading the fixture first must resolve published attributes and include all enrolled routes.</summary>
    [Fact]
    public void DefaultCatalogIncludesEnrolledRoutesBeforeCliStartup()
    {
        using JsonDocument catalog = JsonDocument.Parse(ScriptedGateway.DefaultCatalogJson);
        using JsonDocument enrolled = JsonDocument.Parse(ScriptedGateway.BuildCatalogJson(ManifestLoader.Load()));
        var routes = catalog.RootElement.GetProperty("operations").EnumerateArray()
            .Select(operation => operation.GetProperty("routeId").GetString())
            .ToHashSet(StringComparer.Ordinal);
        JsonElement operations = enrolled.RootElement.GetProperty("operations");
        Assert.NotEmpty(operations.EnumerateArray());
        foreach (JsonElement operation in operations.EnumerateArray())
        {
            Assert.Contains(operation.GetProperty("routeId").GetString(), routes);
        }
    }
}
