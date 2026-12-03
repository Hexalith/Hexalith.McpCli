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

        string path = ResolveOutputPath(output, profilePath);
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
    /// <param name="beforeTemporaryIdentityCheck">Test seam before inspecting a temporary entry.</param>
    internal static void ProtectProfileFiles(string destination, OutputTargetKind kind, string? profilePath,
        SafeFileHandle? opened = null, Action? beforeTemporaryIdentityCheck = null)
    {
        if (profilePath is null)
        {
            return;
        }

        string profile = Path.GetFullPath(profilePath);
        string? parent = Path.GetDirectoryName(profile);
        if (parent is not null)
        {
            parent = ResolveProfileParent(parent);
            // Windows can trim the original leaf before lookup, but those characters still
            // belong to the lock and temporary filenames when followed by a suffix.
            string profileLeaf = Path.GetFileName(OperatingSystem.IsWindows() ? profilePath : profile);
            profile = Path.Join(parent, profileLeaf);
        }

        string compareDestination = OperatingSystem.IsWindows()
            ? NormalizeWindowsComparisonPath(destination)
            : destination;
        string compareProfile = OperatingSystem.IsWindows()
            ? NormalizeWindowsComparisonPath(profile)
            : profile;
        string lockFile = profile + ProfileFileTransaction.LockSuffix;
        string temporaryPrefix = profile + ProfileFileTransaction.TemporarySuffix;
        string compareLockFile = OperatingSystem.IsWindows() ? NormalizeWindowsComparisonPath(lockFile) : lockFile;
        string compareTemporaryPrefix = OperatingSystem.IsWindows()
            ? NormalizeWindowsComparisonPath(temporaryPrefix)
            : temporaryPrefix;
        StringComparison comparison = OperatingSystem.IsWindows() || OperatingSystem.IsMacOS()
            ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (compareDestination.Equals(compareProfile, comparison)
            || compareDestination.Equals(compareLockFile, comparison)
            || compareDestination.StartsWith(compareTemporaryPrefix, comparison))
        {
            throw new ProfileOutputConflictException();
        }

        if (parent is null || !Directory.Exists(parent))
        {
            return;
        }

        string profileFileName = Path.GetFileName(compareProfile);
        string lockFileName = Path.GetFileName(compareLockFile);
        string temporaryFilePrefix = Path.GetFileName(compareTemporaryPrefix);

        (ulong Volume, ulong Low, ulong High) file;
        if (kind == OutputTargetKind.Missing)
        {
            // Linux lookup can fold case. An absent leaf cannot be compared by file identity,
            // so reserve case variants only under the same store directory identity.
            StringComparison leafComparison = OperatingSystem.IsLinux() ? StringComparison.OrdinalIgnoreCase : comparison;
            string destinationFileName = Path.GetFileName(compareDestination);
            if ((destinationFileName.Equals(profileFileName, leafComparison)
                    || destinationFileName.Equals(lockFileName, leafComparison)
                    || destinationFileName.StartsWith(temporaryFilePrefix, leafComparison))
                && Path.GetDirectoryName(destination) is { Length: > 0 } destinationParent
                && OutputFileType.DirectoryIdentity(parent) is { } profileDirectory
                && OutputFileType.DirectoryIdentity(destinationParent) is { } destinationDirectory
                && destinationDirectory == profileDirectory)
            {
                throw new ProfileOutputConflictException();
            }

            int adsColon = OperatingSystem.IsWindows() ? WindowsStreamSeparator(destination) : -1;
            if (adsColon < 0 || OutputFileType.Inspect(destination[..adsColon]) is not { Kind: OutputTargetKind.Regular } baseFile)
            {
                return;
            }

            // A missing Windows stream can still belong to an existing protected file via a hard link.
            file = (baseFile.Volume, baseFile.Low, baseFile.High);
        }
        else
        {
            bool canHaveFileIdentity = kind == OutputTargetKind.Regular
                || (!OperatingSystem.IsWindows() && kind is OutputTargetKind.Pipe or OutputTargetKind.Device);
            if (!canHaveFileIdentity)
            {
                return;
            }

            var identity = opened is null ? OutputFileType.FileIdentity(destination) : OutputFileType.FileIdentity(opened);
            if (identity is not { } existing)
            {
                return;
            }

            file = (existing.Volume, existing.Low, existing.High);
        }

        // A directory entry can refer to a different volume than its parent (e.g. a mount or link).
        // Check the published profile before the directory scan (so a direct hard link is still
        // identified when the store directory is unlistable) and again after it, in case a
        // transaction was promoted during the scan.
        if (IsSameFile(profile) || IsSameFile(lockFile)
            || HasMatchingTemporaryFile(parent, temporaryFilePrefix, comparison, MatchesTemporaryFile)
            || IsSameFile(profile))
        {
            throw new ProfileOutputConflictException();
        }

        bool MatchesTemporaryFile(string candidate)
        {
            beforeTemporaryIdentityCheck?.Invoke();
            return IsSameFile(candidate);
        }

        bool IsSameFile(string candidate)
        {
            try
            {
                return OutputFileType.FileIdentity(candidate) is { } other
                    && file == (other.Volume, other.Low, other.High);
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                // A stale or inaccessible store entry (e.g. a dangling loop or delete-pending
                // file) must not prevent use of an unrelated destination that was inspected successfully.
                return false;
            }
        }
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
            var options = new EnumerationOptions { AttributesToSkip = 0, IgnoreInaccessible = false };
            foreach (string entry in Directory.EnumerateFiles(parent, "*", options))
            {
                if (Path.GetFileName(entry).StartsWith(temporaryFilePrefix, comparison) && isSameFile(entry))
                {
                    return true;
                }
            }

            return false;
        }
        catch (IOException) when (!Directory.Exists(parent))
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

        int adsColon = WindowsStreamSeparator(normalized);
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

    private static int WindowsStreamSeparator(string path)
    {
        int leafStart = Math.Max(path.LastIndexOf('\\'), path.LastIndexOf('/')) + 1;
        bool startsWithDevicePrefix = leafStart == 4 && path[0] is '\\' or '/' && path[1] is '\\' or '/'
            && path[2] is '.' or '?';
        if ((leafStart == 0 || startsWithDevicePrefix) && path.Length >= leafStart + 2
            && char.IsAsciiLetter(path[leafStart]) && path[leafStart + 1] == ':')
        {
            leafStart += 2;
        }

        return path.IndexOf(':', leafStart);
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
    /// <param name="beforeNewDestinationStaging">Test seam for a parent change after inspecting a missing destination.</param>
    /// <param name="beforeNewDestinationPublish">Test seam for a destination or parent change after staging a new destination.</param>
    /// <returns>Zero for a result or two for an error.</returns>
    internal static async Task<int> WriteAsync(object? document, OperationError? error,
        ResolvedSettings settings, CancellationToken cancellationToken, string? tableHeader = null,
        Func<FileStream, CancellationToken, Task>? afterDestinationTruncated = null, string? profilePath = null,
        Action? beforeExistingDestinationOpen = null, Action? beforeNewDestinationStaging = null,
        Action? beforeNewDestinationPublish = null)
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
                afterDestinationTruncated, profilePath, beforeExistingDestinationOpen, beforeNewDestinationStaging,
                beforeNewDestinationPublish).ConfigureAwait(false);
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
        Func<FileStream, CancellationToken, Task>? afterDestinationTruncated, string? profilePath,
        Action? beforeExistingDestinationOpen, Action? beforeNewDestinationStaging, Action? beforeNewDestinationPublish)
    {
        if (WindowsOutputDevice.Resolve(path) is string device)
        {
            WindowsOutputDevice.Write(device, output, cancellationToken);
            return;
        }

        path = ResolveOutputPath(path, profilePath);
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
            if (!existing)
            {
                beforeNewDestinationStaging?.Invoke();
                if (profilePath is not null)
                {
                    // Verify before creating the staged file so a swapped parent cannot receive staged output.
                    VerifyMissingDestination(path, profilePath);
                }
            }

            await using (FileStream stage = CreatePrivateTemporaryFile(stagedPath))
            {
                await stage.WriteAsync(Encoding.UTF8.GetBytes(output), cancellationToken).ConfigureAwait(false);
                await stage.FlushAsync(cancellationToken).ConfigureAwait(false);
            }

            if (!existing)
            {
                beforeNewDestinationPublish?.Invoke();
                if (profilePath is not null)
                {
                    // Re-resolve and re-inspect before publish in case the parent or target changed during staging.
                    VerifyMissingDestination(path, profilePath);
                }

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

    private static void VerifyMissingDestination(string path, string profilePath)
    {
        string resolved = ResolveOutputPath(path, profilePath);
        OutputTarget current = OutputFileType.Inspect(resolved);
        ProtectProfileFiles(resolved, current.Kind, profilePath);
    }

    /// <summary>Resolves symlinks along an output path while checking leaf hops against the protected profile store.</summary>
    internal static string ResolveOutputPath(string path, string? profilePath, bool? windowsLeafStreams = null)
        => ResolveSymlinks(path,
            profilePath is null
                ? null
                : candidate => ProtectProfileFiles(candidate, OutputTargetKind.Missing, profilePath),
            windowsLeafStreams);

    private static string ResolveProfileParent(string parent)
    {
        string trimmed = Path.TrimEndingDirectorySeparator(parent);
        if (Path.EndsInDirectorySeparator(trimmed))
        {
            return trimmed;
        }

        try
        {
            return ResolveSymlinks(trimmed);
        }
        catch (IOException) when (!Directory.Exists(trimmed))
        {
            return trimmed;
        }
    }

    private static string QualifyPath(string path)
    {
        if (Path.IsPathFullyQualified(path))
        {
            return path;
        }

        string? root = Path.GetPathRoot(path);
        // On Windows a drive-relative or root-relative prefix has its own base. Expand only
        // that prefix, keeping subsequent ".." components for physical traversal.
        return root is { Length: > 0 }
            ? Path.Join(Path.GetFullPath(root), path[root.Length..])
            : Path.Combine(Directory.GetCurrentDirectory(), path);
    }

    private static string ResolveSymlinks(string path, Action<string>? beforeFollowingLeaf = null,
        bool? windowsLeafStreams = null)
    {
        if (Path.EndsInDirectorySeparator(path))
        {
            throw new IOException("A result file path cannot end in a directory separator.");
        }

        // Resolve one component at a time: lexical normalization of ".." before following a
        // directory link can select a different file than the operating system would open.
        bool checkLeafStreams = windowsLeafStreams ?? OperatingSystem.IsWindows();
        string absolute = QualifyPath(path);
        string root = Path.GetPathRoot(absolute)!;
        string current = root;
        var remaining = new LinkedList<string>(SplitComponents(absolute[root.Length..]));
        string? pendingStream = null;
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

            // A Windows component such as d:stream is an ADS leaf here, not a new drive root.
            string candidate = Path.Join(current, part);
            string lookupCandidate = candidate;
            string? leafStream = null;
            if (remaining.Count == 0)
            {
                beforeFollowingLeaf?.Invoke(candidate);
                if (checkLeafStreams && pendingStream is null && WindowsStreamSeparator(candidate) is >= 0 and int adsColon)
                {
                    lookupCandidate = candidate[..adsColon];
                    leafStream = candidate[adsColon..];
                }
            }

            string? target = new FileInfo(lookupCandidate).LinkTarget;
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
            if (remaining.Count == 0 && leafStream is null && IsProcFdPath(candidate))
            {
                return candidate;
            }

            if (leafStream is not null)
            {
                pendingStream = leafStream;
            }

            bool directoryRequired = Path.EndsInDirectorySeparator(target);
            if (Path.IsPathRooted(target))
            {
                (root, target) = ResolveRootedSymlinkTarget(target, root, OperatingSystem.IsWindows());
                current = root;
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

        return pendingStream is null ? current : current + pendingStream;
    }

    /// <summary>Rebases a rooted symlink target against the link's volume root for Windows root-relative targets.</summary>
    internal static (string Root, string Remaining) ResolveRootedSymlinkTarget(string target, string currentRoot,
        bool isWindows)
    {
        if (isWindows && target.Length >= 1 && target[0] is '\\' or '/'
            && (target.Length == 1 || target[1] is not ('\\' or '/')))
        {
            return (currentRoot, target[1..]);
        }

        string qualified = QualifyPath(target);
        string targetRoot = Path.GetPathRoot(qualified)!;
        return (targetRoot, qualified[targetRoot.Length..]);
    }

    private static bool IsProcFdPath(string path)
    {
        string? descriptor = Path.GetFileName(path);
        if (!OperatingSystem.IsLinux() || !int.TryParse(descriptor, out _))
        {
            return false;
        }

        string? fdDirectory = Path.GetDirectoryName(path);
        string? ownerDirectory = Path.GetDirectoryName(fdDirectory);
        string? owner = Path.GetFileName(ownerDirectory);
        if (Path.GetFileName(fdDirectory) != "fd" || !int.TryParse(owner, out int ownerId))
        {
            return false;
        }

        string? ownerParent = Path.GetDirectoryName(ownerDirectory);
        if (ownerParent == "/proc")
        {
            return true;
        }

        // /proc/thread-self resolves to the current process's task/<tid> directory.
        string? processDirectory = Path.GetDirectoryName(ownerParent);
        string? process = Path.GetFileName(processDirectory);
        return Path.GetFileName(ownerParent) == "task" && Path.GetDirectoryName(processDirectory) == "/proc"
            && IsAsciiDecimal(descriptor) && IsAsciiDecimal(owner) && ownerId > 0
            && IsAsciiDecimal(process) && int.TryParse(process, out int processId) && processId > 0;

        static bool IsAsciiDecimal(string? value) => value is { Length: > 0 } && value.All(char.IsAsciiDigit);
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
                => $"{TableCell(operation.Name)}\t{TableCell(operation.Kind)}\t{(operation.Executable ? "true" : "false")}\t{TableCell(operation.NonExecutableReason ?? string.Empty)}\t{TableCell(operation.Description)}").ToArray();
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
