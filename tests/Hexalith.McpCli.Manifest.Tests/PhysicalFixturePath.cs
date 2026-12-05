namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Resolves test fixture paths without relying on an OS temp path's symbolic links.</summary>
internal static class PhysicalFixturePath
{
    /// <summary>Gets the existing physical temp directory for fixtures that reject linked ancestors.</summary>
    internal static string TemporaryDirectory => ResolveDirectory(new DirectoryInfo(Path.GetTempPath()));

    private static string ResolveDirectory(DirectoryInfo directory)
    {
        if (directory.Parent is not { } parent) return directory.FullName;
        string path = Path.Combine(ResolveDirectory(parent), directory.Name);
        return Directory.ResolveLinkTarget(path, returnFinalTarget: true)?.FullName ?? path;
    }
}
