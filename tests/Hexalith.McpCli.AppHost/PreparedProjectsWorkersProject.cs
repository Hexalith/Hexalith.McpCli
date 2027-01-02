using Hexalith.EventStore.Aspire;

namespace Hexalith.McpCli.AppHost;

/// <summary>Uses the sealed Projects worker that projects authorized Tenant events.</summary>
internal sealed class PreparedProjectsWorkersProject : PreparedProjectMetadata
{
    private readonly string? _repositoryRoot;

    /// <summary>Initializes metadata using the ambient repository root.</summary>
    public PreparedProjectsWorkersProject()
        : this(null)
    {
    }

    internal PreparedProjectsWorkersProject(string? repositoryRoot) => _repositoryRoot = repositoryRoot;

    /// <inheritdoc />
    protected override string ResolveProjectPath() => Path.Combine(
        NativeSourceFixtures.ModuleRoot(_repositoryRoot ?? RepositoryProjectPaths.GetRepositoryRoot(), "Hexalith.Projects"),
        "src", "Hexalith.Projects.Workers", "Hexalith.Projects.Workers.csproj");
}
