using System.Text.Json;
using System.Text;
using Microsoft.Win32.SafeHandles;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;

namespace Hexalith.McpCli.Cli;

/// <summary>Writes one public Core document to the CLI output channel.</summary>
internal static class CliOutput
{
    /// <summary>The safe public message for a failed result-path preflight.</summary>
    internal const string PreflightFailureMessage = "The result destination cannot be written; no request was sent.";

    /// <summary>Checks predictable destination failures before an action can have side effects.</summary>
    internal static void Preflight(string? output, string? profilePath = null, Action? beforeExistingDestinationOpen = null)
    {
        if (output is null)
        {
            return;
        }

        try
        {
            PreflightCore(output, profilePath, beforeExistingDestinationOpen);
        }
        catch (Exception exception)
        {
            throw new OutputPreflightException(PreflightFailureMessage, exception);
        }
    }

    private static void PreflightCore(string output, string? profilePath, Action? beforeExistingDestinationOpen)
    {
        if (WindowsOutputDevice.Resolve(output) is string device)
        {
            WindowsOutputDevice.Probe(device);
            return;
        }

        string preLeafPath = ResolveParentSymlinks(output);
        ProtectProfileFiles(preLeafPath, OutputTargetKind.Missing, profilePath);
        string path = ResolveFinalSymlink(output);
        OutputTarget expected = OutputFileType.Inspect(path);
        OutputTargetKind kind = expected.Kind;
        ProtectProfileFiles(path, kind, profilePath);
        if (kind == OutputTargetKind.Missing)
        {
            ProbeStagingDirectory(Path.GetDirectoryName(Path.GetFullPath(path))!);
            return;
        }

        if (kind == OutputTargetKind.Unsupported)
        {
            throw new IOException("The result target is not a supported file type.");
        }

        if (!OperatingSystem.IsWindows())
        {
            OutputFileType.RequireAccess(path, kind == OutputTargetKind.Regular);
        }

        if (kind is OutputTargetKind.Pipe or OutputTargetKind.Device)
        {
            return;
        }

        if (OperatingSystem.IsWindows() && (File.GetAttributes(path) & FileAttributes.ReadOnly) != 0)
        {
            throw new UnauthorizedAccessException("The existing result file is read-only.");
        }

        if (!OperatingSystem.IsWindows())
        {
            UnixFileMode mode = File.GetUnixFileMode(path);
            if ((mode & (UnixFileMode.UserRead | UnixFileMode.GroupRead | UnixFileMode.OtherRead)) == 0
                || (mode & (UnixFileMode.UserWrite | UnixFileMode.GroupWrite | UnixFileMode.OtherWrite)) == 0)
            {
                throw new UnauthorizedAccessException("The existing result file cannot be safely updated.");
            }
        }

        beforeExistingDestinationOpen?.Invoke();
        using (SafeFileHandle handle = OutputFileType.OpenExisting(path, FileAccess.ReadWrite, FileShare.Read))
        {
            OutputTarget opened = OutputFileType.Inspect(handle);
            ProtectProfileFiles(path, opened.Kind, profilePath, handle);
            expected.RequireMatch(opened);
            OutputFileType.RequireSharedAccess(handle);
        }

        ProbeStagingDirectory(Path.GetTempPath());
    }

    /// <summary>Rejects destinations that match or alias the protected profile store, lock, or temporary transaction files.</summary>
    /// <param name="destination">The destination path to verify.</param>
    /// <param name="kind">The inspected target kind.</param>
    /// <param name="profilePath">The protected profile file path, when present.</param>
    /// <param name="opened">Optional opened file handle for identity verification.</param>
    internal static void ProtectProfileFiles(string destination, OutputTargetKind kind, string? profilePath,
        SafeFileHandle? opened = null)
    {
        if (profilePath is null)
        {
            return;
        }

        string profile = Path.GetFullPath(profilePath);
        string? parent = Path.GetDirectoryName(profile);
        bool parentExists = parent is not null && Directory.Exists(parent);
        if (parentExists)
        {
            string trimmedParent = Path.TrimEndingDirectorySeparator(parent!);
            parent = Path.EndsInDirectorySeparator(trimmedParent)
                ? trimmedParent
                : ResolveFinalSymlink(trimmedParent);
            profile = Path.Combine(parent, Path.GetFileName(profile));
        }

        string compareDestination = OperatingSystem.IsWindows()
            ? NormalizeWindowsComparisonPath(destination)
            : destination;
        string compareProfile = OperatingSystem.IsWindows()
            ? NormalizeWindowsComparisonPath(profile)
            : profile;
        string lockFile = profile + ProfileFileTransaction.LockSuffix;
        string compareLockFile = compareProfile + ProfileFileTransaction.LockSuffix;
        string compareTemporaryPrefix = compareProfile + ProfileFileTransaction.TemporarySuffix;
        StringComparison comparison = OperatingSystem.IsWindows() || OperatingSystem.IsMacOS()
            ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (compareDestination.Equals(compareProfile, comparison)
            || compareDestination.Equals(compareLockFile, comparison)
            || compareDestination.StartsWith(compareTemporaryPrefix, comparison))
        {
            throw new ProfileOutputConflictException();
        }

        if (!parentExists)
        {
            return;
        }

        (ulong Volume, ulong Low, ulong High)? parentIdentity = OutputFileType.DirectoryIdentity(parent!);
        string profileFileName = Path.GetFileName(compareProfile);
        string lockFileName = profileFileName + ProfileFileTransaction.LockSuffix;
        string temporaryFilePrefix = profileFileName + ProfileFileTransaction.TemporarySuffix;

        if (kind == OutputTargetKind.Missing)
        {
            string? destinationParent = Path.GetDirectoryName(destination);
            if (parentIdentity is { } profileDirectory
                && destinationParent is not null
                && OutputFileType.DirectoryIdentity(destinationParent) is { } destinationDirectory
                && destinationDirectory == profileDirectory)
            {
                string destinationFileName = Path.GetFileName(compareDestination);
                if (destinationFileName.Equals(profileFileName, comparison)
                    || destinationFileName.Equals(lockFileName, comparison)
                    || destinationFileName.StartsWith(temporaryFilePrefix, comparison))
                {
                    throw new ProfileOutputConflictException();
                }
            }

            return;
        }

        bool canHaveFileIdentity = kind == OutputTargetKind.Regular
            || (!OperatingSystem.IsWindows() && kind is OutputTargetKind.Pipe or OutputTargetKind.Device);
        if (!canHaveFileIdentity)
        {
            return;
        }

        var identity = opened is null ? OutputFileType.FileIdentity(destination) : OutputFileType.FileIdentity(opened);
        if (identity is not { } file)
        {
            return;
        }

        if (IsSameFile(profile) || IsSameFile(lockFile)
            || (parentIdentity is null || file.Volume == parentIdentity.Value.Volume)
                && HasMatchingTemporaryFile(parent!, temporaryFilePrefix, comparison, IsSameFile))
        {
            throw new ProfileOutputConflictException();
        }

        bool IsSameFile(string candidate)
            => OutputFileType.FileIdentity(candidate) is { } other
                && (file.Volume, file.Low, file.High) == (other.Volume, other.Low, other.High);
    }

    /// <summary>Checks whether a profile directory contains a temporary transaction file matching the destination identity.</summary>
    /// <param name="parent">The profile directory to scan.</param>
    /// <param name="temporaryFilePrefix">The temporary filename prefix for the profile.</param>
    /// <param name="comparison">The filename comparison mode for the current OS.</param>
    /// <param name="isSameFile">Returns true when a candidate path shares the destination file identity.</param>
    /// <returns>True when a matching temporary transaction file exists; false otherwise.</returns>
    internal static bool HasMatchingTemporaryFile(string parent, string temporaryFilePrefix,
        StringComparison comparison, Func<string, bool> isSameFile)
    {
        try
        {
            foreach (string entry in Directory.EnumerateFiles(parent, "*", new EnumerationOptions { AttributesToSkip = 0 }))
            {
                if (Path.GetFileName(entry).StartsWith(temporaryFilePrefix, comparison) && isSameFile(entry))
                {
                    return true;
                }
            }

            return false;
        }
        catch (DirectoryNotFoundException)
        {
            return false;
        }
    }

    /// <summary>Normalizes Windows extended-length, device, ADS, and ordinary trailing-dot/space paths for profile comparison.</summary>
    /// <param name="path">The path to normalize.</param>
    /// <returns>The normalized Windows comparison path.</returns>
    internal static string NormalizeWindowsComparisonPath(string path)
    {
        bool verbatim = path.StartsWith(@"\\?\", StringComparison.Ordinal);
        string normalized = verbatim ? path : path.Replace('/', '\\');
        if (normalized.StartsWith(@"\\?\UNC\", StringComparison.OrdinalIgnoreCase))
        {
            normalized = @"\\" + normalized[@"\\?\UNC\".Length..];
        }
        else if (normalized.StartsWith(@"\\.\UNC\", StringComparison.OrdinalIgnoreCase))
        {
            normalized = @"\\" + normalized[@"\\.\UNC\".Length..];
        }
        else if (normalized.StartsWith(@"\\?\", StringComparison.Ordinal))
        {
            normalized = normalized[@"\\?\".Length..];
        }
        else if (normalized.StartsWith(@"\\.\", StringComparison.Ordinal))
        {
            normalized = normalized[@"\\.\".Length..];
        }

        int leafStart = normalized.LastIndexOf('\\') + 1;
        if (leafStart == 0 && normalized.Length >= 2 && normalized[1] == ':' && char.IsAsciiLetter(normalized[0]))
        {
            leafStart = 2;
        }

        int adsColon = normalized.IndexOf(':', leafStart);
        if (adsColon >= 0)
        {
            normalized = normalized[..adsColon];
        }

        if (verbatim)
        {
            return normalized;
        }

        // Ordinary Win32 file paths ignore trailing dots and spaces on every path segment.
        string[] segments = normalized.Split('\\');
        for (int index = 0; index < segments.Length; index++)
        {
            string segment = segments[index];
            if (segment.Length == 0 || segment is "." or "..")
            {
                continue;
            }

            string trimmed = segment.TrimEnd('.', ' ');
            if (trimmed.Length > 0)
            {
                segments[index] = trimmed;
            }
        }

        return string.Join('\\', segments);
    }

    private static void ProbeStagingDirectory(string directory)
    {
        string path = Path.Combine(directory, ".mcpcli-probe-" + Guid.NewGuid().ToString("N"));
        using (CreatePrivateTemporaryFile(path))
        {
        }

        TryDelete(path);
    }

    /// <summary>Writes a result or error using the requested format and destination.</summary>
    /// <param name="document">The successful result document.</param>
    /// <param name="error">The failure document, when no result is available.</param>
    /// <param name="settings">The resolved presentation settings.</param>
    /// <param name="cancellationToken">Cancels file output.</param>
    /// <param name="tableHeader">The verb's tab-separated column names, or null for JSON-only results.</param>
    /// <param name="afterDestinationTruncated">Test seam for a recoverable failure after existing-file truncation.</param>
    /// <param name="profilePath">The profile store protected from result writes, when present.</param>
    /// <param name="beforeExistingDestinationOpen">Test seam for a destination change after inspection.</param>
    /// <returns>Zero for a result or two for an error.</returns>
    internal static async Task<int> WriteAsync(object? document, OperationError? error,
        ResolvedSettings settings, CancellationToken cancellationToken, string? tableHeader = null,
        Func<FileStream, CancellationToken, Task>? afterDestinationTruncated = null, string? profilePath = null,
        Action? beforeExistingDestinationOpen = null)
    {
        bool table = error is null && settings.Format == "table" && tableHeader is not null;
        string terminator = table ? Environment.NewLine : "\n";
        string output = error is not null
            ? McpCliJson.SerializeText(new { error })
            : settings.Format == "table" && tableHeader is not null
                ? FormatTable(document!, tableHeader)
                : McpCliJson.SerializeText(document);
        if (error is null && settings.Output is not null)
        {
            await WriteResultFileAsync(settings.Output, output + terminator, cancellationToken,
                afterDestinationTruncated, profilePath, beforeExistingDestinationOpen).ConfigureAwait(false);
        }
        else
        {
            await Console.Out.WriteAsync(output + terminator).ConfigureAwait(false);
        }

        if (error is null && settings.Format == "table" && tableHeader is null)
        {
            await Console.Error.WriteLineAsync("This result is emitted as JSON; no table view is defined.").ConfigureAwait(false);
        }

        return error is null ? 0 : 2;
    }

    internal static Task<int> WriteErrorAsync(OperationError error, CancellationToken cancellationToken)
    {
        _ = cancellationToken;
        return WriteDirectErrorAsync(error);
    }

    private static async Task<int> WriteDirectErrorAsync(OperationError error)
    {
        await Console.Out.WriteAsync(McpCliJson.SerializeText(new { error }) + "\n").ConfigureAwait(false);
        return 2;
    }

    private static async Task WriteResultFileAsync(string path, string output, CancellationToken cancellationToken,
        Func<FileStream, CancellationToken, Task>? afterDestinationTruncated, string? profilePath, Action? beforeExistingDestinationOpen)
    {
        if (WindowsOutputDevice.Resolve(path) is string device)
        {
            WindowsOutputDevice.Write(device, output, cancellationToken);
            return;
        }

        string preLeafPath = ResolveParentSymlinks(path);
        ProtectProfileFiles(preLeafPath, OutputTargetKind.Missing, profilePath);
        path = ResolveFinalSymlink(path);
        cancellationToken.ThrowIfCancellationRequested();
        OutputTarget expected = OutputFileType.Inspect(path);
        OutputTargetKind kind = expected.Kind;
        ProtectProfileFiles(path, kind, profilePath);
        if (kind is OutputTargetKind.Pipe or OutputTargetKind.Device)
        {
            beforeExistingDestinationOpen?.Invoke();
            using SafeFileHandle handle = OutputFileType.OpenExisting(path, FileAccess.Write, FileShare.ReadWrite);
            OutputTarget opened = OutputFileType.Inspect(handle);
            ProtectProfileFiles(path, opened.Kind, profilePath, handle);
            expected.RequireMatch(opened);
            byte[] bytes = Encoding.UTF8.GetBytes(output);
            if (kind == OutputTargetKind.Pipe)
            {
                OutputFileType.WriteStream(handle, bytes, cancellationToken);
                return;
            }

            OutputFileType.AllowBlockingDeviceWrites(handle);
            await using FileStream target = new(handle, FileAccess.Write, bufferSize: 1);
            await target.WriteAsync(bytes, cancellationToken).ConfigureAwait(false);
            await target.FlushAsync(cancellationToken).ConfigureAwait(false);
            return;
        }

        if (kind == OutputTargetKind.Unsupported)
        {
            throw new IOException("The result target is not a supported file type.");
        }

        bool existing = kind == OutputTargetKind.Regular;

        string stagingDirectory = existing ? Path.GetTempPath() : Path.GetDirectoryName(Path.GetFullPath(path))!;
        string stagedPath = Path.Combine(stagingDirectory, ".mcpcli-result-" + Guid.NewGuid().ToString("N"));
        string? backupPath = null;
        try
        {
            await using (FileStream stage = CreatePrivateTemporaryFile(stagedPath))
            {
                await stage.WriteAsync(Encoding.UTF8.GetBytes(output), cancellationToken).ConfigureAwait(false);
                await stage.FlushAsync(cancellationToken).ConfigureAwait(false);
            }

            if (!existing)
            {
                File.Move(stagedPath, path);
                return;
            }

            if (OperatingSystem.IsWindows())
            {
                if ((File.GetAttributes(path) & FileAttributes.ReadOnly) != 0)
                {
                    throw new UnauthorizedAccessException("The existing result file is read-only.");
                }
            }
            else
            {
                UnixFileMode mode = File.GetUnixFileMode(path);
                if ((mode & (UnixFileMode.UserRead | UnixFileMode.GroupRead | UnixFileMode.OtherRead)) == 0
                    || (mode & (UnixFileMode.UserWrite | UnixFileMode.GroupWrite | UnixFileMode.OtherWrite)) == 0)
                {
                    throw new UnauthorizedAccessException("The existing result file cannot be safely updated.");
                }
            }

            backupPath = Path.Combine(Path.GetTempPath(), ".mcpcli-backup-" + Guid.NewGuid().ToString("N"));
            beforeExistingDestinationOpen?.Invoke();
            using SafeFileHandle handle = OutputFileType.OpenExisting(path, FileAccess.ReadWrite, FileShare.Read);
            OutputTarget opened = OutputFileType.Inspect(handle);
            ProtectProfileFiles(path, opened.Kind, profilePath, handle);
            expected.RequireMatch(opened);
            OutputFileType.RequireSharedAccess(handle);
            await using FileStream destination = new(handle, FileAccess.ReadWrite, bufferSize: 1);
            if (!destination.CanSeek)
            {
                throw new IOException("The existing result target is not seekable.");
            }

            await using (FileStream backup = CreatePrivateTemporaryFile(backupPath))
            {
                await destination.CopyToAsync(backup, cancellationToken).ConfigureAwait(false);
                await backup.FlushAsync(cancellationToken).ConfigureAwait(false);
            }

            try
            {
                ResetDestination(destination);
                if (afterDestinationTruncated is not null)
                {
                    await afterDestinationTruncated(destination, cancellationToken).ConfigureAwait(false);
                }

                await using FileStream stage = new(stagedPath, FileMode.Open, FileAccess.Read, FileShare.Read,
                    bufferSize: 4096, useAsync: true);
                await stage.CopyToAsync(destination, cancellationToken).ConfigureAwait(false);
                await destination.FlushAsync(cancellationToken).ConfigureAwait(false);
            }
            catch
            {
                await using FileStream backup = new(backupPath, FileMode.Open, FileAccess.Read, FileShare.Read,
                    bufferSize: 4096, useAsync: true);
                ResetDestination(destination);
                await backup.CopyToAsync(destination, CancellationToken.None).ConfigureAwait(false);
                await destination.FlushAsync(CancellationToken.None).ConfigureAwait(false);
                throw;
            }
        }
        finally
        {
            // A failed cleanup after the destination changes must not turn a successful invocation into exit 2.
            TryDelete(stagedPath);
            if (backupPath is not null)
            {
                TryDelete(backupPath);
            }
        }
    }

    private static void ResetDestination(FileStream destination)
    {
        destination.SetLength(0);
        destination.Position = 0;
        // Native file-to-file copies use the handle's offset rather than the stream position.
        _ = destination.SafeFileHandle;
    }

    private static string ResolveFinalSymlink(string path)
        => ResolveSymlinks(path, followFinalLeaf: true);

    private static string ResolveParentSymlinks(string path)
        => ResolveSymlinks(path, followFinalLeaf: false);

    private static string ResolveSymlinks(string path, bool followFinalLeaf)
    {
        if (Path.EndsInDirectorySeparator(path))
        {
            throw new IOException("A result file path cannot end in a directory separator.");
        }

        // Resolve one component at a time: lexical normalization of ".." before following a
        // directory link can select a different file than the operating system would open.
        string absolute = Path.IsPathRooted(path) ? path : Path.Combine(Directory.GetCurrentDirectory(), path);
        string root = Path.GetPathRoot(absolute)!;
        string current = root;
        var remaining = new LinkedList<string>(SplitComponents(absolute[root.Length..]));
        int linkCount = 0;
        while (remaining.First is not null)
        {
            string part = remaining.First.Value;
            remaining.RemoveFirst();
            if (part is "." or "..")
            {
                if (!Directory.Exists(current))
                {
                    throw new IOException("A result path parent is not a directory.");
                }

                if (part == "..")
                {
                    current = Path.GetDirectoryName(Path.TrimEndingDirectorySeparator(current)) ?? root;
                }

                continue;
            }

            string candidate = Path.Combine(current, part);
            if (!followFinalLeaf && remaining.Count == 0)
            {
                current = candidate;
                continue;
            }

            string? target = new FileInfo(candidate).LinkTarget;
            if (target is null)
            {
                if (remaining.Count != 0 && !Directory.Exists(candidate))
                {
                    throw new IOException("A result path parent is not a directory.");
                }

                current = candidate;
                continue;
            }

            if (++linkCount > 40)
            {
                throw new IOException("The result path has too many symbolic links.");
            }

            // Proc fd links may name a pipe, socket, or unlinked file. Keep the fd path so
            // the open handle remains the destination even when its old name is gone.
            if (remaining.Count == 0 && IsProcFdPath(candidate))
            {
                return candidate;
            }

            bool directoryRequired = Path.EndsInDirectorySeparator(target);
            if (Path.IsPathRooted(target))
            {
                current = Path.GetPathRoot(target)!;
                target = target[current.Length..];
            }

            string[] targetParts = SplitComponents(target);
            if (directoryRequired)
            {
                remaining.AddFirst(".");
            }

            for (int index = targetParts.Length - 1; index >= 0; index--)
            {
                remaining.AddFirst(targetParts[index]);
            }
        }

        return current;
    }

    private static bool IsProcFdPath(string path)
    {
        if (!OperatingSystem.IsLinux() || !int.TryParse(Path.GetFileName(path), out _))
        {
            return false;
        }

        string? fdDirectory = Path.GetDirectoryName(path);
        string? processDirectory = fdDirectory is null ? null : Path.GetDirectoryName(fdDirectory);
        return Path.GetFileName(fdDirectory) == "fd" && processDirectory is not null
            && Path.GetDirectoryName(processDirectory) == "/proc"
            && int.TryParse(Path.GetFileName(processDirectory), out _);
    }

    private static string[] SplitComponents(string path)
        => path.Split([Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar], StringSplitOptions.RemoveEmptyEntries);

    private static FileStream CreatePrivateTemporaryFile(string path)
    {
        var options = new FileStreamOptions
        {
            Mode = FileMode.CreateNew,
            Access = FileAccess.ReadWrite,
            Share = FileShare.None,
            Options = FileOptions.Asynchronous,
        };
        if (!OperatingSystem.IsWindows())
        {
            options.UnixCreateMode = UnixFileMode.UserRead | UnixFileMode.UserWrite;
        }

        FileStream stream = new(path, options);
        try
        {
            if (!OperatingSystem.IsWindows())
            {
                // UnixCreateMode is still masked by the process umask.
                File.SetUnixFileMode(path, UnixFileMode.UserRead | UnixFileMode.UserWrite);
            }

            return stream;
        }
        catch
        {
            stream.Dispose();
            TryDelete(path);
            throw;
        }
    }

    private static void TryDelete(string path)
    {
        try
        {
            File.Delete(path);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    private static string FormatTable(object document, string header)
    {
        if (document is ModulesDocument modules)
        {
            string[] rows = modules.Modules.Select(module
                => $"{TableCell(module.Name)}\t{module.OperationCount}\t{TableCell(module.Description)}").ToArray();
            return rows.Length == 0 ? header : header + Environment.NewLine + string.Join(Environment.NewLine, rows);
        }

        if (document is OperationsDocument operations)
        {
            string[] rows = operations.Operations.Select(operation
                => $"{TableCell(operation.Name)}\t{TableCell(operation.Kind)}\t{TableCell(operation.Description)}").ToArray();
            return rows.Length == 0 ? header : header + Environment.NewLine + string.Join(Environment.NewLine, rows);
        }

        JsonElement json = JsonSerializer.SerializeToElement(document, McpCliJson.Result);
        string[] fields = json.EnumerateObject().Select(property
            => TableCell(property.Name) + "\t" + McpCliJson.SerializeCompactText(property.Value)).ToArray();
        return fields.Length == 0 ? header : header + Environment.NewLine + string.Join(Environment.NewLine, fields);
    }

    private static string TableCell(string value)
        => value.Replace("\\", "\\\\", StringComparison.Ordinal)
            .Replace("\t", "\\t", StringComparison.Ordinal)
            .Replace("\r", "\\r", StringComparison.Ordinal)
            .Replace("\n", "\\n", StringComparison.Ordinal);
}
