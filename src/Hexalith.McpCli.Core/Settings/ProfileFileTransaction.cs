using System.Security.AccessControl;
using System.Security.Principal;
using System.Text.Json;
using System.Runtime.Versioning;

namespace Hexalith.McpCli.Core.Settings;

/// <summary>Serializes one profile mutation through an exclusive cross-process lock.</summary>
internal sealed class ProfileFileTransaction(string path, Action? onLockRetry = null)
{
    /// <summary>The suffix of the sibling file used to serialize profile transactions.</summary>
    internal const string LockSuffix = ".lock";

    /// <summary>The prefix suffix shared by all transient files of one profile store.</summary>
    internal const string TemporarySuffix = ".tmp-";

    private static readonly UnixFileMode PrivateFileMode = UnixFileMode.UserRead | UnixFileMode.UserWrite;
    private static readonly UnixFileMode PrivateDirectoryMode = PrivateFileMode | UnixFileMode.UserExecute;

    internal ProfileSnapshot Apply(Func<ProfileSnapshot> read, Func<ProfileSnapshot, ProfileSnapshot> update,
        JsonSerializerOptions options, CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        RejectNonRegularFile(path);
        string directory = Path.GetDirectoryName(path) ?? throw new InvalidDataException("The profile path has no directory.");
        RejectSymlinkDirectory(directory);
        Directory.CreateDirectory(directory);
        RejectSymlinkDirectory(directory);
        RestrictDirectory(directory);
        string lockPath = path + LockSuffix;
        RejectNonRegularFile(lockPath);
        using FileStream mutex = AcquireLock(lockPath, cancellationToken);
        cancellationToken.ThrowIfCancellationRequested();
        ProfileSnapshot next = update(read());
        RejectNonRegularFile(path);

        string temporaryPath = path + TemporarySuffix + Guid.NewGuid().ToString("N");
        try
        {
            bool encrypt = OperatingSystem.IsWindows()
                && File.Exists(path)
                && (File.GetAttributes(path) & FileAttributes.Encrypted) != 0;
            bool exceeded;
            using (FileStream temporary = CreatePrivateFile(temporaryPath, encrypt))
            {
                using var bounded = new BoundedWriteStream(temporary, ProfileStore.MaximumFileBytes);
                JsonSerializer.Serialize(bounded, next, options);
                exceeded = bounded.Exceeded;
                if (!exceeded)
                {
                    temporary.Flush(flushToDisk: true);
                }
            }

            RejectNonRegularFile(path);
            cancellationToken.ThrowIfCancellationRequested();
            if (exceeded)
            {
                throw new InvalidDataException(FormattableString.Invariant(
                    $"The mcpcli profile file would exceed {ProfileStore.MaximumFileBytes:N0} bytes. Shorten profile values or remove an unused profile and retry."));
            }

            // Publish the private staged file with a single same-directory rename.
            File.Move(temporaryPath, path, overwrite: true);

            return next;
        }
        finally
        {
            if (File.Exists(temporaryPath))
            {
                File.Delete(temporaryPath);
            }
        }
    }

    private FileStream AcquireLock(string lockPath, CancellationToken cancellationToken)
    {
        DateTime deadline = DateTime.UtcNow.AddSeconds(10);
        while (true)
        {
            cancellationToken.ThrowIfCancellationRequested();
            try
            {
                FileStream stream = new(lockPath, LockOptions());
                try
                {
                    RestrictFile(lockPath);
                    return stream;
                }
                catch
                {
                    stream.Dispose();
                    throw;
                }
            }
            catch (IOException) when (DateTime.UtcNow < deadline)
            {
                onLockRetry?.Invoke();
                Thread.Sleep(25);
            }
        }
    }

    private static FileStream CreatePrivateFile(string path, bool encrypt)
    {
        var options = new FileStreamOptions
        {
            Mode = FileMode.CreateNew,
            Access = FileAccess.Write,
            Share = FileShare.None,
            // Apply per-file EFS encryption as part of creating the stage.
            Options = FileOptions.WriteThrough | (encrypt ? FileOptions.Encrypted : FileOptions.None),
        };
        if (!OperatingSystem.IsWindows())
        {
            options.UnixCreateMode = PrivateFileMode;
        }

        FileStream stream = new(path, options);
        try
        {
            RestrictFile(path);
            return stream;
        }
        catch
        {
            stream.Dispose();
            throw;
        }
    }

    private static FileStreamOptions LockOptions()
    {
        var options = new FileStreamOptions
        {
            Mode = FileMode.OpenOrCreate,
            Access = FileAccess.ReadWrite,
            Share = FileShare.None,
        };
        if (!OperatingSystem.IsWindows())
        {
            options.UnixCreateMode = PrivateFileMode;
        }

        return options;
    }

    private static void RestrictDirectory(string path)
    {
        if (!OperatingSystem.IsWindows())
        {
            File.SetUnixFileMode(path, PrivateDirectoryMode);
            return;
        }

        var directory = new DirectoryInfo(path);
        var security = new DirectorySecurity();
        security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        AddCurrentUserAndSystem(security);
        directory.SetAccessControl(security);
    }

    private static void RestrictFile(string path)
    {
        if (!OperatingSystem.IsWindows())
        {
            File.SetUnixFileMode(path, PrivateFileMode);
            return;
        }

        var file = new FileInfo(path);
        var security = new FileSecurity();
        security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        AddCurrentUserAndSystem(security);
        file.SetAccessControl(security);
    }

    [SupportedOSPlatform("windows")]
    private static void AddCurrentUserAndSystem(FileSystemSecurity security)
    {
        SecurityIdentifier user = WindowsIdentity.GetCurrent().User
            ?? throw new InvalidDataException("The current Windows user has no security identifier.");
        SecurityIdentifier system = new(WellKnownSidType.LocalSystemSid, null);
        // Existing children must retain inherited access when a permissive parent ACL is replaced.
        // File, temporary-file and lock ACLs remain protected and explicit with no inheritance flags.
        InheritanceFlags inheritance = security is DirectorySecurity
            ? InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit
            : InheritanceFlags.None;
        security.AddAccessRule(new FileSystemAccessRule(user, FileSystemRights.FullControl,
            inheritance, PropagationFlags.None, AccessControlType.Allow));
        security.AddAccessRule(new FileSystemAccessRule(system, FileSystemRights.FullControl,
            inheritance, PropagationFlags.None, AccessControlType.Allow));
    }

    private static void RejectNonRegularFile(string path)
    {
        var file = new FileInfo(path);
        if (file.LinkTarget is not null || Directory.Exists(path))
        {
            throw new InvalidDataException("The mcpcli profile or lock path must be a regular file, not a symbolic link.");
        }
    }

    private static void RejectSymlinkDirectory(string path)
    {
        if (new DirectoryInfo(path).LinkTarget is not null)
        {
            throw new InvalidDataException("The mcpcli profile directory cannot be a symbolic link.");
        }
    }
}
