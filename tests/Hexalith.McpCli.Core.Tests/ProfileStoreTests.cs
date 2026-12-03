using System.Globalization;
using System.Runtime.Versioning;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using Hexalith.McpCli.Core.Settings;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Checks profile transactions, validation, and private storage.</summary>
public sealed class ProfileStoreTests
{
    /// <summary>A token entered for the old endpoint cannot overwrite the replacement profile.</summary>
    [Fact]
    public void RotationRefusesAConcurrentlyChangedGateway()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile("http://127.0.0.1:18170/", "original-token"));
            (string url, string issuer, string audience) = store.ValidateRotation("dev");
            store.Add("dev", LoopbackProfile("http://127.0.0.1:18171/", "replacement-token"));
            byte[] before = File.ReadAllBytes(store.ProfilePath);
            Should.Throw<InvalidDataException>(() => store.RotateToken("dev", url, issuer, audience, "pending-token",
                    TestContext.Current.CancellationToken))
                .Message.ShouldBe("The profile connection settings changed during token entry. Rerun token rotation.");
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Store mutations refuse a credentialed remote HTTP profile even when no settings resolver is involved.</summary>
    [Fact]
    public void RemoteHttpCredentialsCannotBeAddedOrRetainedOnUpdate()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string failure = "A gateway URL must use HTTPS or a loopback IP address.";
            Directory.CreateDirectory(directory);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.WriteAllText(store.ProfilePath, """
                {"version":2,"activeProfile":"dev","profiles":{"dev":{"gateway":"http://gateway.example/","issuer":"http://127.0.0.1:18080/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"loopback-token","token":"old-token"}}}
                """);
            byte[] before = File.ReadAllBytes(store.ProfilePath);

            Should.Throw<InvalidDataException>(() => store.Add("new", LoopbackProfile("http://localhost:18170/", "new-token")))
                .Message.ShouldBe(failure);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            Should.Throw<InvalidDataException>(() => store.Set("dev", "tenant", "new-tenant")).Message.ShouldBe(failure);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Cancellation after a competing handle forces a lock retry preserves the stored profile.</summary>
    [Fact]
    public void TokenRotationCanCancelWhileWaitingForLock()
    {
        string directory = TemporaryDirectory();
        try
        {
            using var cancellation = new CancellationTokenSource();
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"), cancellation.Cancel);
            store.Add("dev", LoopbackProfile("http://127.0.0.1:18170/", "original-token"));
            byte[] before = File.ReadAllBytes(store.ProfilePath);
            using FileStream mutex = File.Open(store.ProfilePath + ".lock", FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            Should.Throw<OperationCanceledException>(() => store.RotateToken("dev", "http://127.0.0.1:18170/", LocalIssuer, DefaultAudience, "pending-token", cancellation.Token));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Cancellation during serialization preserves the target and removes the temporary file.</summary>
    [Fact]
    public void ProfileTransactionCanCancelBeforeReplacement()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile("http://127.0.0.1:18170/", "original-token"));
            byte[] before = File.ReadAllBytes(store.ProfilePath);
            var profile = new FileInfo(store.ProfilePath);
            string? originalAcl = null;
            if (OperatingSystem.IsWindows())
            {
                // A private ACL from Add alone would also match a premature RestrictFile call.
                var everyone = new SecurityIdentifier(WellKnownSidType.WorldSid, null);
                FileSecurity security = profile.GetAccessControl(AccessControlSections.Access);
                security.AddAccessRule(new FileSystemAccessRule(everyone, FileSystemRights.Read, AccessControlType.Allow));
                profile.SetAccessControl(security);
                originalAcl = profile.GetAccessControl(AccessControlSections.Access)
                    .GetSecurityDescriptorSddlForm(AccessControlSections.Access);
            }
            else
            {
                File.SetUnixFileMode(store.ProfilePath, UnixFileMode.UserRead);
            }

            using var cancellation = new CancellationTokenSource();
            JsonSerializerOptions options = ConnectionProfileProbeConverter.Options(_ => cancellation.Cancel());

            Should.Throw<OperationCanceledException>(() => new ProfileFileTransaction(store.ProfilePath).Apply(
                store.Read, snapshot => snapshot with { ActiveProfile = "dev" }, options, cancellation.Token));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            if (OperatingSystem.IsWindows())
            {
                profile.GetAccessControl(AccessControlSections.Access).GetSecurityDescriptorSddlForm(AccessControlSections.Access)
                    .ShouldBe(originalAcl);
            }
            else
            {
                File.GetUnixFileMode(store.ProfilePath).ShouldBe(UnixFileMode.UserRead);
            }

            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The explicit file wins over home and an unset override retains the user-profile default.</summary>
    [Fact]
    public void HomeResolutionPreservesPathPrecedence()
    {
        string user = Path.Combine(Path.GetTempPath(), "default-user");
        string home = Path.Combine(Path.GetTempPath(), "isolated-user");
        ProfileStore.ResolvePath("explicit.json", "invalid-relative-home", user).ShouldBe("explicit.json");
        ProfileStore.ResolvePath(null, null, user).ShouldBe(Path.Combine(user, ".eventstore", "mcpcli.json"));
        ProfileStore.ResolvePath(null, home, user).ShouldBe(Path.Combine(home, ".eventstore", "mcpcli.json"));
    }

    /// <summary>Invalid home overrides fail safely instead of falling back to the real user's profile.</summary>
    /// <param name="home">The invalid override.</param>
    [Theory]
    [InlineData("")]
    [InlineData(" ")]
    [InlineData("relative-secret")]
    [InlineData("../relative-secret")]
    [InlineData("~/secret")]
    [InlineData("\n")]
    [InlineData("bad\0path")]
    public void InvalidHomeNeverFallsBack(string home)
    {
        Should.Throw<InvalidDataException>(() => ProfileStore.ResolvePath(null, home, Path.GetTempPath()))
            .Message.ShouldBe("MCPCLI_HOME must be an absolute directory path.");
    }

    /// <summary>A file cannot be used as the tool's home directory.</summary>
    [Fact]
    public void ExistingFileCannotBeHome()
    {
        string file = Path.GetTempFileName();
        try
        {
            Should.Throw<InvalidDataException>(() => ProfileStore.ResolvePath(null, file, Path.GetTempPath()))
                .Message.ShouldBe("MCPCLI_HOME must be an absolute directory path.");
        }
        finally
        {
            File.Delete(file);
        }
    }

    /// <summary>Token masking uses safe Unicode text-element prefixes and never returns the complete token.</summary>
    [Theory]
    [InlineData("abcd", "***")]
    [InlineData("***", "###")]
    [InlineData("****", "***")]
    [InlineData("abcd*", "***")]
    [InlineData("abcd***", "***")]
    [InlineData("\u001babcdef", "***")]
    [InlineData("\u2028abcdef", "***")]
    [InlineData("\u2029abcdef", "***")]
    [InlineData("\u202eabcdef", "***")]
    [InlineData("😀😁😂🤣", "***")]
    [InlineData("😀a\u0301bcdef", "😀a\u0301bc***")]
    public void MasksTokenSafely(string token, string expected)
    {
        string masked = ProfileStore.MaskToken(token).ShouldNotBeNull();

        masked.ShouldBe(expected);
        masked.ShouldNotContain(token);
    }

    /// <summary>All profile commands round-trip without exposing the admin CLI file.</summary>
    [Fact]
    public void MutationsRoundTripAndKeepPrivatePermissions()
    {
        string directory = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(directory);
            string adminPath = Path.Combine(directory, "profiles.json");
            File.WriteAllText(adminPath, "admin-sentinel");
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            store.Add("dev", LoopbackProfile(token: "secret-token", format: "json"));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Set("dev", "allowTenantOverride", "1");
            store.Set("dev", "allowedExtensions", "task-id,trace-id");

            ProfileSnapshot snapshot = store.Read();
            snapshot.ActiveProfile.ShouldBe("dev");
            snapshot.Profiles["dev"].Tenant.ShouldBe("acme");
            snapshot.Profiles["dev"].AllowTenantOverride.ShouldBe(true);
            snapshot.Profiles["dev"].AllowedExtensions.ShouldBe(new[] { "task-id", "trace-id" });
            ProfileStore.MaskToken(snapshot.Profiles["dev"].Token).ShouldBe("secr***");
            File.ReadAllText(adminPath).ShouldBe("admin-sentinel");

            if (!OperatingSystem.IsWindows())
            {
                File.GetUnixFileMode(directory).ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
                File.GetUnixFileMode(store.ProfilePath).ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite);
                File.GetUnixFileMode(store.ProfilePath + ".lock").ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite);
            }

            store.Remove("dev");
            store.Read().ActiveProfile.ShouldBeNull();
            store.Read().Profiles.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Initial creation accepts the exact UTF-8 limit and cleans up an oversized attempt.</summary>
    [Fact]
    public void ProfileCreationEnforcesSerializedByteLimit()
    {
        const int Limit = 1_048_576;
        const string OverflowMessage = "The mcpcli profile file would exceed 1,048,576 bytes. Shorten profile values or remove an unused profile and retry.";
        string sizingDirectory = TemporaryDirectory();
        string directory = TemporaryDirectory();
        try
        {
            var sizingStore = new ProfileStore(Path.Combine(sizingDirectory, "sizing.json"));
            sizingStore.Add("dev", BearerEnvProfile(allowedExtensions: ["seed"]));
            int padding = Limit - (int)new FileInfo(sizingStore.ProfilePath).Length;
            IReadOnlyList<string> exactExtensions = BuildPaddingExtensions(padding);
            IReadOnlyList<string> oversizedExtensions = BuildPaddingExtensions(padding + 1);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            Should.Throw<InvalidDataException>(() => store.Add("dev", BearerEnvProfile(allowedExtensions: oversizedExtensions)))
                .Message.ShouldBe(OverflowMessage);
            File.Exists(store.ProfilePath).ShouldBeFalse();
            ProfileSnapshot afterRefusal = new ProfileStore(store.ProfilePath).Read();
            afterRefusal.ActiveProfile.ShouldBeNull();
            afterRefusal.Profiles.ShouldBeEmpty();
            TemporaryFiles(store).ShouldBeEmpty();

            store.Add("dev", BearerEnvProfile(allowedExtensions: exactExtensions));
            new FileInfo(store.ProfilePath).Length.ShouldBe(Limit);
            ProfileSnapshot reopened = new ProfileStore(store.ProfilePath).Read();
            reopened.ActiveProfile.ShouldBeNull();
            reopened.Profiles["dev"].AllowedExtensions.ShouldBe(exactExtensions);
            AssertPrivateProfilePermissions(store.ProfilePath);
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            if (Directory.Exists(sizingDirectory))
            {
                Directory.Delete(sizingDirectory, recursive: true);
            }

            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>Reading enforces the inclusive byte limit without changing profile data.</summary>
    [Fact]
    public void ProfileReadEnforcesSerializedByteLimit()
    {
        const int Limit = 1_048_576;
        string directory = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(directory);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            byte[] oversized = new byte[Limit + 1];
            Array.Fill(oversized, (byte)' ');
            """
                {"version":2,"activeProfile":"dev","profiles":{"dev":{"gateway":"https://gateway.example/café/","issuer":"http://127.0.0.1:18080/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"bearer-env"}}}
                """u8.CopyTo(oversized);
            Encoding.UTF8.GetCharCount(oversized).ShouldBe(Limit);
            byte[] exact = oversized[..Limit];
            File.WriteAllBytes(store.ProfilePath, exact);
            new FileInfo(store.ProfilePath).Length.ShouldBe(Limit);

            ProfileSnapshot snapshot = store.Read();
            snapshot.ActiveProfile.ShouldBe("dev");
            snapshot.Profiles["dev"].ShouldBe(BearerEnvProfile(gateway: "https://gateway.example/café/"));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(exact);

            File.WriteAllBytes(store.ProfilePath, oversized);
            new FileInfo(store.ProfilePath).Length.ShouldBe(Limit + 1);
            CultureInfo previousCulture = CultureInfo.CurrentCulture;
            var otherCulture = (CultureInfo)CultureInfo.InvariantCulture.Clone();
            otherCulture.NumberFormat.NumberGroupSeparator = "_";
            try
            {
                CultureInfo.CurrentCulture = otherCulture;
                Should.Throw<InvalidDataException>(() => store.Read()).Message
                    .ShouldBe("The mcpcli profile file exceeds the size limit of 1,048,576 bytes.");
            }
            finally
            {
                CultureInfo.CurrentCulture = previousCulture;
            }

            File.ReadAllBytes(store.ProfilePath).ShouldBe(oversized);
            Directory.GetFileSystemEntries(directory).ShouldBe([store.ProfilePath]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An oversized update preserves the readable file, active selection and permissions.</summary>
    [Fact]
    public void ProfileUpdateEnforcesSerializedByteLimit()
    {
        const int Limit = 1_048_576;
        const string OverflowMessage = "The mcpcli profile file would exceed 1,048,576 bytes. Shorten profile values or remove an unused profile and retry.";
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile(allowedExtensions: ["seed"]));
            store.Use("dev");
            int padding = Limit - (int)new FileInfo(store.ProfilePath).Length;
            IReadOnlyList<string> exactExtensions = BuildPaddingExtensions(padding);
            IReadOnlyList<string> oversizedExtensions = BuildPaddingExtensions(padding + 1);

            store.Set("dev", "allowedExtensions", string.Join(',', exactExtensions));
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            previous.Length.ShouldBe(Limit);
            AssertPrivateProfilePermissions(store.ProfilePath);
            ProfileSnapshot reopened = new ProfileStore(store.ProfilePath).Read();
            reopened.ActiveProfile.ShouldBe("dev");
            reopened.Profiles["dev"].AllowedExtensions.ShouldBe(exactExtensions);

            // Distinguish untouched target permissions from a premature reset to private permissions.
            if (OperatingSystem.IsWindows())
            {
                var profile = new FileInfo(store.ProfilePath);
                var everyone = new SecurityIdentifier(WellKnownSidType.WorldSid, null);
                FileSecurity security = profile.GetAccessControl(AccessControlSections.Access);
                security.AddAccessRule(new FileSystemAccessRule(everyone, FileSystemRights.Read, AccessControlType.Allow));
                profile.SetAccessControl(security);
            }
            else
            {
                File.SetUnixFileMode(store.ProfilePath, UnixFileMode.UserRead);
            }

            string permissions = ReadProfilePermissions(store.ProfilePath);

            Should.Throw<InvalidDataException>(() => store.Set("dev", "allowedExtensions", string.Join(',', oversizedExtensions)))
                .Message.ShouldBe(OverflowMessage);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            ReadProfilePermissions(store.ProfilePath).ShouldBe(permissions);
            ProfileSnapshot afterRefusal = new ProfileStore(store.ProfilePath).Read();
            afterRefusal.ActiveProfile.ShouldBe("dev");
            afterRefusal.Profiles["dev"].AllowedExtensions.ShouldBe(exactExtensions);
            TemporaryFiles(store).ShouldBeEmpty();

            store.Set("dev", "allowedExtensions", "after-refusal");
            ProfileSnapshot recovered = new ProfileStore(store.ProfilePath).Read();
            recovered.ActiveProfile.ShouldBe("dev");
            recovered.Profiles["dev"].AllowedExtensions.ShouldBe(["after-refusal"]);
            AssertPrivateProfilePermissions(store.ProfilePath);
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An oversized serialization stops writing to the staging file at or below the byte limit.</summary>
    [Fact]
    public void OversizedProfileStopsWritingToStagingFileBeforeLimit()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile("https://gateway.example/"));
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            long observedStageLength = -1;
            JsonSerializerOptions options = ConnectionProfileProbeConverter.Options(index =>
            {
                if (index == 2)
                {
                    observedStageLength = new FileInfo(TemporaryFiles(store).Single()).Length;
                }
            });

            Should.Throw<InvalidDataException>(() => new ProfileFileTransaction(store.ProfilePath).Apply(
                store.Read,
                snapshot => snapshot with
                {
                    Profiles = new Dictionary<string, ConnectionProfile>(snapshot.Profiles, StringComparer.Ordinal)
                    {
                        ["oversized"] = BearerEnvProfile(allowedExtensions: BuildPaddingExtensions(ProfileStore.MaximumFileBytes + 65_536)),
                        ["tail"] = BearerEnvProfile(tenant: "tail"),
                    },
                },
                options))
                .Message.ShouldBe("The mcpcli profile file would exceed 1,048,576 bytes. Shorten profile values or remove an unused profile and retry.");

            observedStageLength.ShouldBeGreaterThanOrEqualTo(0);
            observedStageLength.ShouldBeLessThanOrEqualTo(ProfileStore.MaximumFileBytes);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The bounded write stream enforces the exact inclusive limit and suppresses overflow writes and flushes.</summary>
    [Fact]
    public void BoundedWriteStreamCapsOutputAtInclusiveLimit()
    {
        using var inner = new TrackingWriteStream();
        using var bounded = new BoundedWriteStream(inner, 4);

        bounded.Write([1, 2], 0, 2);
        bounded.WriteByte(3);
        bounded.Write([4]);
        bounded.Flush();
        bounded.Exceeded.ShouldBeFalse();
        inner.ToArray().ShouldBe([1, 2, 3, 4]);
        inner.FlushCount.ShouldBe(1);

        bounded.WriteByte(5);
        bounded.Flush();
        bounded.Exceeded.ShouldBeTrue();
        inner.ToArray().ShouldBe([1, 2, 3, 4]);
        inner.FlushCount.ShouldBe(1);
    }

    /// <summary>Concurrent writers reload under the lock, preserving every update.</summary>
    [Fact]
    public async Task ConcurrentWritersDoNotLoseProfilesAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            string path = Path.Combine(directory, "mcpcli.json");
            Task[] writes = Enumerable.Range(0, 12).Select(index => Task.Run(() =>
                new ProfileStore(path).Add("profile_" + index, BearerEnvProfile("https://gateway.example/")))).ToArray();
            await Task.WhenAll(writes);

            new ProfileStore(path).Read().Profiles.Count.ShouldBe(12);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Invalid updates leave the complete prior target untouched.</summary>
    [Fact]
    public void InvalidMutationsDoNotReplaceTheTarget()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile("https://gateway.example/"));
            string previous = File.ReadAllText(store.ProfilePath);

            Should.Throw<InvalidDataException>(() => store.Set("dev", "allowedExtensions", "task-id,TASK-ID"));
            Should.Throw<InvalidDataException>(() => store.Set("missing", "tenant", "acme"));
            Should.Throw<InvalidDataException>(() => store.Add("invalid name", BearerEnvProfile("https://gateway.example/")));
            File.ReadAllText(store.ProfilePath).ShouldBe(previous);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A stale temporary file is ignored and the target remains readable.</summary>
    [Fact]
    public void IgnoresInterruptedTemporaryFile()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile("https://gateway.example/"));
            File.WriteAllText(store.ProfilePath + ".tmp-stale", "{broken");

            store.Add("test", BearerEnvProfile("https://test.example/"));

            store.Read().Profiles.Count.ShouldBe(2);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Symlink targets and lock files are never opened for mutation.</summary>
    [Fact]
    public void RejectsSymlinkTargetAndLock()
    {
        if (OperatingSystem.IsWindows())
        {
            return;
        }

        string directory = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(directory);
            string external = Path.Combine(directory, "external.json");
            File.WriteAllText(external, "sentinel");
            string target = Path.Combine(directory, "mcpcli.json");
            File.CreateSymbolicLink(target, external);
            var store = new ProfileStore(target);
            Should.Throw<InvalidDataException>(() => store.Add("dev", BearerEnvProfile("https://gateway.example/")));
            File.Delete(target);
            File.CreateSymbolicLink(target + ".lock", external);
            Should.Throw<InvalidDataException>(() => store.Add("dev", BearerEnvProfile("https://gateway.example/")));
            File.ReadAllText(external).ShouldBe("sentinel");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A linked profile directory is rejected before chmod or any write.</summary>
    [Fact]
    public void RejectsSymlinkProfileDirectory()
    {
        if (OperatingSystem.IsWindows())
        {
            return;
        }

        string root = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(root);
            string external = Path.Combine(root, "external");
            Directory.CreateDirectory(external);
            UnixFileMode originalMode = File.GetUnixFileMode(external);
            string linked = Path.Combine(root, ".eventstore");
            Directory.CreateSymbolicLink(linked, external);

            var store = new ProfileStore(Path.Combine(linked, "mcpcli.json"));
            Should.Throw<InvalidDataException>(() => store.Read());
            Should.Throw<InvalidDataException>(() => store.Add("dev", BearerEnvProfile("https://gateway.example/")));
            File.Exists(Path.Combine(external, "mcpcli.json")).ShouldBeFalse();
            File.GetUnixFileMode(external).ShouldBe(originalMode);
        }
        finally
        {
            Directory.Delete(root, recursive: true);
        }
    }

    /// <summary>Malformed, unknown-field, duplicate-key, and unsupported-version targets fail without being overwritten.</summary>
    /// <param name="content">The hostile target document.</param>
    /// <param name="message">The expected fixed refusal message.</param>
    [Theory]
    [InlineData("""{"version":2,"profiles":{"dev":{"token":"hostile-secret" """,
        "The mcpcli profile document is malformed or has unknown or duplicate fields.")]
    [InlineData("""{"version":2,"profiles":{"dev":{"gateway":"https://gateway.example/","issuer":"https://auth.example/","audience":"eventstore","tokenSource":"bearer-env","colour":"red"}}}""",
        "The mcpcli profile document is malformed or has unknown or duplicate fields.")]
    [InlineData("""{"version":2,"profiles":{},"extra":true}""",
        "The mcpcli profile document is malformed or has unknown or duplicate fields.")]
    [InlineData("""{"version":2,"profiles":{"dev":{"gateway":"https://a.example/","issuer":"https://auth.example/","audience":"eventstore","tokenSource":"bearer-env"},"dev":{"gateway":"https://b.example/","issuer":"https://auth.example/","audience":"eventstore","tokenSource":"bearer-env"}}}""",
        "The mcpcli profile document is malformed or has unknown or duplicate fields.")]
    [InlineData("""{"version":3,"profiles":{"dev":{"gateway":"https://gateway.example/","issuer":"https://auth.example/","audience":"eventstore","tokenSource":"bearer-env"}}}""",
        "The mcpcli profile document has an unsupported version or missing profiles.")]
    public void HostileTargetsFailWithoutMutation(string content, string message)
    {
        string directory = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(directory);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.WriteAllText(store.ProfilePath, content);
            byte[] previous = File.ReadAllBytes(store.ProfilePath);

            InvalidDataException read = Should.Throw<InvalidDataException>(() => store.Read());
            InvalidDataException add = Should.Throw<InvalidDataException>(
                () => store.Add("dev", LoopbackProfile(token: "new-secret")));
            InvalidDataException use = Should.Throw<InvalidDataException>(() => store.Use("dev"));
            InvalidDataException clear = Should.Throw<InvalidDataException>(() => store.Use(null));

            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            foreach (InvalidDataException exception in new[] { read, add, use, clear })
            {
                exception.Message.ShouldBe(message);
                exception.Message.ShouldNotContain("hostile-secret");
                exception.Message.ShouldNotContain("new-secret");
                exception.InnerException.ShouldBeNull();
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The written document stores only supplied fields and never writes explicit nulls.</summary>
    [Fact]
    public void WritesOnlySuppliedFields()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            store.Add("dev", LoopbackProfile(token: "secret-token"));

            using JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            JsonElement root = written.RootElement;
            root.EnumerateObject().Select(property => property.Name).ShouldBe(["version", "profiles"]);
            root.GetProperty("version").GetInt32().ShouldBe(2);
            JsonElement profile = root.GetProperty("profiles").GetProperty("dev");
            profile.EnumerateObject().Select(property => property.Name).ShouldBe(["gateway", "issuer", "audience", "tokenSource", "token"]);
            profile.GetProperty("gateway").GetString().ShouldBe("http://127.0.0.1:18170/");

            store.Use("dev");
            store.Use(null);
            using JsonDocument cleared = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            cleared.RootElement.TryGetProperty("activeProfile", out _).ShouldBeFalse();
            store.Read().ActiveProfile.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Setting one field changes only that field and keeps every other profile and the selection.</summary>
    [Fact]
    public void SetChangesOnlyTheNamedField()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var original = LoopbackProfile(token: "secret-token", tenant: "acme");
            var other = BearerEnvProfile("https://test.example/", tenant: "tester");
            store.Add("dev", original);
            store.Add("test", other);
            store.Use("test");

            store.Set("dev", "allowTenantOverride", "true");

            ProfileSnapshot snapshot = store.Read();
            snapshot.Profiles["dev"].ShouldBe(original with { AllowTenantOverride = true });
            snapshot.Profiles["test"].ShouldBe(other);
            snapshot.ActiveProfile.ShouldBe("test");
            using JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            written.RootElement.GetProperty("profiles").GetProperty("dev").EnumerateObject()
                .Select(property => property.Name).ShouldBe(["gateway", "issuer", "audience", "tokenSource", "token", "tenant", "allowTenantOverride"], ignoreOrder: true);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Pending input is refused before reading a profile file unless it is the only loopback token source.</summary>
    [Theory]
    [InlineData(TokenSourceKinds.BearerEnv, null)]
    [InlineData(TokenSourceKinds.BearerStdin, null)]
    [InlineData(TokenSourceKinds.Oidc, null)]
    [InlineData(TokenSourceKinds.LoopbackToken, "already-supplied-token")]
    [InlineData(TokenSourceKinds.LoopbackToken, "")]
    public void ValidateAddRefusesConflictingPrivateInputBeforeReadingProfile(string tokenSource, string? token)
    {
        string directory = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(directory);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            const string corruptProfile = "not-json";
            File.WriteAllText(store.ProfilePath, corruptProfile);
            ConnectionProfile profile = LoopbackProfile() with { TokenSource = tokenSource, Token = token };
            string expected = tokenSource == TokenSourceKinds.LoopbackToken
                ? "A profile cannot supply a bearer token when private token input is pending."
                : "Plaintext tokens are only permitted with tokenSource 'loopback-token' on a loopback gateway.";

            Should.Throw<InvalidDataException>(() => store.ValidateAdd("dev", profile, tokenInput: true)).Message.ShouldBe(expected);
            File.ReadAllText(store.ProfilePath).ShouldBe(corruptProfile);
            Directory.GetFiles(directory).ShouldBe([store.ProfilePath]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Stored audience text must not be padded or longer than 256 characters.</summary>
    [Theory]
    [InlineData(" eventstore")]
    [InlineData("eventstore ")]
    [InlineData("over-limit")]
    public void ProfileRejectsInvalidAudienceWithBoundedRequirement(string value)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string audience = value == "over-limit" ? new string('a', 257) : value;
            ConnectionProfile profile = BearerEnvProfile() with { Audience = audience };

            Should.Throw<InvalidDataException>(() => store.ValidateAdd("dev", profile)).Message.ShouldBe(
                "A profile audience must contain 1 to 256 printable ASCII characters without leading or trailing whitespace.");
            Directory.Exists(directory).ShouldBeFalse();
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>Allowed extensions are split on commas without trimming, and an empty value stores an empty list.</summary>
    [Fact]
    public void SetStoresAllowedExtensionsAsValidatedList()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile("https://gateway.example/"));

            store.Set("dev", "allowedExtensions", "task-id,trace-id");
            store.Read().Profiles["dev"].AllowedExtensions.ShouldBe(["task-id", "trace-id"]);

            store.Set("dev", "allowedExtensions", string.Empty);
            store.Read().Profiles["dev"].AllowedExtensions.ShouldNotBeNull().ShouldBeEmpty();
            using JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            JsonElement extensions = written.RootElement.GetProperty("profiles").GetProperty("dev").GetProperty("allowedExtensions");
            extensions.ValueKind.ShouldBe(JsonValueKind.Array);
            extensions.GetArrayLength().ShouldBe(0);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Tenant writes reject values the executor cannot route and preserve the existing profile.</summary>
    [Theory]
    [InlineData("acme corp")]
    [InlineData("acme_1")]
    [InlineData("-acme")]
    [InlineData("acme-")]
    [InlineData("acme\n")]
    [InlineData("\u212Aelvin")]
    [InlineData("caf\u00E9")]
    [InlineData("tenant-123456789012345678901234567890123456789012345678901234567890")]
    public void InvalidTenantWritesPreserveProfile(string tenant)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile(tenant: "acme"));
            store.Use("dev");
            byte[] previous = File.ReadAllBytes(store.ProfilePath);

            const string message = "A lowercased profile tenant must contain 1 to 64 ASCII letters, digits, or hyphens and start and end with a letter or digit.";
            var invalid = BearerEnvProfile(tenant: tenant);
            Should.Throw<InvalidDataException>(() => store.ValidateAdd("dev", invalid)).Message.ShouldBe(message);
            Should.Throw<InvalidDataException>(() => store.Add("dev", invalid)).Message.ShouldBe(message);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            Should.Throw<InvalidDataException>(() => store.ValidateSet("dev", "tenant", tenant)).Message.ShouldBe(message);
            Should.Throw<InvalidDataException>(() => store.Set("dev", "tenant", tenant)).Message.ShouldBe(message);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Legacy tenant values can be read, preserved during unrelated edits, and repaired in place.</summary>
    [Theory]
    [InlineData("old tenant")]
    [InlineData("\u212Aelvin")]
    public void LegacyTenantRemainsEditable(string legacyTenant)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile(tenant: "old-tenant"));
            store.Use("dev");
            string profile = File.ReadAllText(store.ProfilePath);
            File.WriteAllText(store.ProfilePath, profile.Replace("old-tenant", legacyTenant, StringComparison.Ordinal));

            store.Read().Profiles["dev"].Tenant.ShouldBe(legacyTenant);
            store.Set("dev", "allowTenantOverride", "true");
            store.Read().Profiles["dev"].Tenant.ShouldBe(legacyTenant);

            string tenant = new string('A', 63) + "1";
            store.ValidateSet("dev", "tenant", tenant);
            store.Set("dev", "tenant", tenant);
            ProfileSnapshot updated = store.Read();
            updated.ActiveProfile.ShouldBe("dev");
            updated.Profiles["dev"].Tenant.ShouldBe(tenant);
            updated.Profiles["dev"].AllowTenantOverride.ShouldBe(true);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Unknown or case-mismatched fields, invalid values, bad keys, and bad names fail without changing bytes.</summary>
    /// <param name="name">The profile name.</param>
    /// <param name="field">The field name.</param>
    /// <param name="value">The field value.</param>
    [Theory]
    [InlineData("dev", "colour", "red")]
    [InlineData("dev", "Tenant", "acme")]
    [InlineData("dev", "url", "https://other.example/")]
    [InlineData("dev", "token", "other-token")]
    [InlineData("dev", "format", "json")]
    [InlineData("dev", "", "x")]
    [InlineData("dev", " ", "x")]
    [InlineData("dev", "allowTenantOverride", "yes")]
    [InlineData("dev", "tenant", " ")]
    [InlineData("dev", "actor", "")]
    [InlineData("dev", "actor", "operator-1")]
    [InlineData("dev", "surface", "ui")]
    [InlineData("dev", "allowedExtensions", "a,A")]
    [InlineData("dev", "allowedExtensions", "a,")]
    [InlineData("dev", "allowedExtensions", "a, b")]
    [InlineData("dev", "allowedExtensions", "a ,b")]
    [InlineData("dev", "allowedExtensions", " a")]
    [InlineData("dev", "allowedExtensions", "../unsafe")]
    [InlineData("dev", "allowedExtensions", "javascript:x")]
    [InlineData("dev", "allowedExtensions", "task-id\n")]
    [InlineData("dev", "allowedExtensions", "AcToR:gLoBaLaDmIn")]
    [InlineData("dev", "allowedExtensions", "identity:x")]
    [InlineData("dev", "allowedExtensions", "IDENTITY:X")]
    [InlineData("dev", "allowedExtensions", "IdEnTiTy:proof")]
    [InlineData("dev", "allowedExtensions", "identity:proof:nested")]
    [InlineData("missing", "tenant", "x")]
    [InlineData("", "tenant", "x")]
    [InlineData(" ", "tenant", "x")]
    public void InvalidSetFailsWithoutChangingBytes(string name, string field, string value)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(token: "secret-token", tenant: "acme"));
            byte[] previous = File.ReadAllBytes(store.ProfilePath);

            InvalidDataException failure = Should.Throw<InvalidDataException>(() => store.Set(name, field, value));

            failure.Message.ShouldNotContain("secret-token");
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Add replaces the whole record while keeping other profiles and the active selection.</summary>
    [Fact]
    public void AddReplacesTheWholeRecord()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var other = LoopbackProfile("http://127.0.0.1:18171/", "test-token", tenant: "other");
            store.Add("dev", LoopbackProfile(token: "secret-token", format: "table", tenant: "acme", allowTenantOverride: true));
            store.Set("dev", "allowedExtensions", "task-id");
            store.Add("test", other);
            store.Use("dev");

            store.Add("dev", BearerEnvProfile("https://u2.example/"));

            ProfileSnapshot snapshot = store.Read();
            snapshot.Profiles["dev"].ShouldBe(BearerEnvProfile("https://u2.example/"));
            snapshot.Profiles["test"].ShouldBe(other);
            snapshot.ActiveProfile.ShouldBe("dev");
            using JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            written.RootElement.GetProperty("profiles").GetProperty("dev").EnumerateObject()
                .Select(property => property.Name).ShouldBe(["gateway", "issuer", "audience", "tokenSource"]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Remove clears the active selection only when it names the removed profile.</summary>
    [Fact]
    public void RemoveClearsOnlyItsOwnSelection()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", BearerEnvProfile("https://dev.example/"));
            store.Add("test", BearerEnvProfile("https://test.example/"));
            store.Add("prod", BearerEnvProfile("https://prod.example/"));
            store.Use("dev");

            ProfileSnapshot removedActive = store.Remove("dev");
            removedActive.ActiveProfile.ShouldBeNull();
            removedActive.Profiles.Keys.ShouldBe(["test", "prod"], ignoreOrder: true);
            using (JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath)))
            {
                written.RootElement.TryGetProperty("activeProfile", out _).ShouldBeFalse();
            }

            store.Use("test");
            store.Remove("prod").ActiveProfile.ShouldBe("test");
            store.Read().ActiveProfile.ShouldBe("test");

            ProfileSnapshot removedLast = store.Remove("test");
            removedLast.ActiveProfile.ShouldBeNull();
            removedLast.Profiles.ShouldBeEmpty();
            store.Read().ActiveProfile.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Removing a missing or invalid name fails without changing bytes.</summary>
    /// <param name="name">The profile name.</param>
    [Theory]
    [InlineData("missing")]
    [InlineData("")]
    [InlineData(" ")]
    [InlineData("bad name")]
    public void InvalidRemoveFailsWithoutChangingBytes(string name)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(token: "secret-token"));
            store.Use("dev");
            byte[] previous = File.ReadAllBytes(store.ProfilePath);

            Should.Throw<InvalidDataException>(() => store.Remove(name));

            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>
    /// A profile name followed by a trailing newline is invalid for every store entry point, and the rejection leaves the
    /// profile bytes unchanged; a <c>$</c> anchor would accept it because it also matches before a final newline.
    /// </summary>
    /// <param name="operation">The store entry point.</param>
    [Theory]
    [InlineData("add")]
    [InlineData("use")]
    [InlineData("set")]
    [InlineData("remove")]
    [InlineData("validate-add")]
    [InlineData("validate-use")]
    [InlineData("validate-set")]
    [InlineData("validate-remove")]
    public void NewlineSuffixedNameFailsWithoutChangingBytes(string operation)
    {
        const string name = "dev\n";
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(token: "secret-token"));
            store.Use("dev");
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            var profile = BearerEnvProfile("https://other.example/");
            Action action = operation switch
            {
                "add" => () => store.Add(name, profile),
                "use" => () => store.Use(name),
                "set" => () => store.Set(name, "tenant", "acme"),
                "remove" => () => store.Remove(name),
                "validate-add" => () => store.ValidateAdd(name, profile),
                "validate-use" => () => store.ValidateUse(name),
                "validate-set" => () => store.ValidateSet(name, "tenant", "acme"),
                _ => () => store.ValidateRemove(name),
            };

            InvalidDataException failure = Should.Throw<InvalidDataException>(action);

            failure.Message.ShouldBe("Profile names must contain 1 to 64 ASCII letters, digits, underscores, or hyphens.");
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            store.Read().Profiles.Keys.ShouldBe(["dev"]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A stored profile key with a trailing newline makes the document invalid instead of selectable.</summary>
    [Fact]
    public void StoredNewlineSuffixedNameIsAnInvalidEntry()
    {
        string directory = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(directory);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.WriteAllText(store.ProfilePath, """
                {"version":2,"profiles":{"dev\n":{"gateway":"http://127.0.0.1:18170/","issuer":"http://127.0.0.1:18080/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"loopback-token","token":"secret-token"}}}
                """);
            byte[] previous = File.ReadAllBytes(store.ProfilePath);

            Should.Throw<InvalidDataException>(() => store.Read()).Message
                .ShouldBe("The mcpcli profile document has an invalid profile entry.");
            SettingsResolution resolution = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput());

            resolution.Settings.ShouldBeNull();
            resolution.Error.ShouldBe(new Hexalith.McpCli.Core.Execution.OperationError("configuration_invalid",
                Message: "Invalid mcpcli profile file: The mcpcli profile document has an invalid profile entry."));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A serialization failure after bytes reach the temporary file leaves the target intact and no temporary file.</summary>
    [Fact]
    public void InterruptedWriteKeepsPreviousTargetAndRemovesTemporaryFile()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(token: "secret-token"));
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            long partialLength = 0;
            JsonSerializerOptions options = ConnectionProfileProbeConverter.Options(index =>
            {
                if (index == 2)
                {
                    partialLength = new FileInfo(TemporaryFiles(store).Single()).Length;
                    throw new InvalidOperationException("Simulated serialization failure.");
                }
            });

            // The large middle profile forces the serializer to flush a partial document before the failing write.
            Should.Throw<InvalidOperationException>(() => new ProfileFileTransaction(store.ProfilePath).Apply(
                store.Read,
                snapshot => snapshot with
                {
                    Profiles = new Dictionary<string, ConnectionProfile>(snapshot.Profiles, StringComparer.Ordinal)
                    {
                        ["large"] = BearerEnvProfile(tenant: new string('t', 256 * 1024)),
                        ["tail"] = BearerEnvProfile(tenant: "tail"),
                    },
                },
                options));

            partialLength.ShouldBeGreaterThan(0);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            TemporaryFiles(store).ShouldBeEmpty();
            store.Read().Profiles.Keys.ShouldBe(["dev"]);

            // The failed write released the lock and temporary stream, so the next mutation commits.
            store.Set("dev", "tenant", "acme");
            store.Read().Profiles["dev"].Tenant.ShouldBe("acme");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The temporary file is private before any profile bytes are serialized into it.</summary>
    [Fact]
    [UnsupportedOSPlatform("windows")]
    public void TemporaryFileIsPrivateBeforeTokenBytesAreWritten()
    {
        Assert.SkipWhen(OperatingSystem.IsWindows(), "Unix file modes are exercised only on Unix-like systems.");
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(token: "secret-token"));
            var observed = new List<UnixFileMode>();
            JsonSerializerOptions options = ConnectionProfileProbeConverter.Options(
                _ => observed.Add(File.GetUnixFileMode(TemporaryFiles(store).Single())));

            new ProfileFileTransaction(store.ProfilePath).Apply(store.Read, snapshot => snapshot, options,
                TestContext.Current.CancellationToken);

            observed.ShouldNotBeEmpty();
            observed.ShouldAllBe(mode => mode == (UnixFileMode.UserRead | UnixFileMode.UserWrite));
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A mutation tightens a pre-existing permissive directory, target, and lock to owner-only modes.</summary>
    [Fact]
    [UnsupportedOSPlatform("windows")]
    public void MutationRestrictsPermissivePreexistingModes()
    {
        Assert.SkipWhen(OperatingSystem.IsWindows(), "Unix file modes are exercised only on Unix-like systems.");
        string directory = TemporaryDirectory();
        try
        {
            const UnixFileMode Permissive = UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.GroupRead | UnixFileMode.OtherRead;
            Directory.CreateDirectory(directory);
            File.SetUnixFileMode(directory, Permissive | UnixFileMode.UserExecute | UnixFileMode.GroupExecute | UnixFileMode.OtherExecute);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.WriteAllText(store.ProfilePath, """{"version":2,"profiles":{"dev":{"gateway":"http://127.0.0.1:18170/","issuer":"http://127.0.0.1:18080/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"loopback-token","token":"secret-token"}}}""");
            File.WriteAllText(store.ProfilePath + ".lock", string.Empty);
            File.SetUnixFileMode(store.ProfilePath, Permissive);
            File.SetUnixFileMode(store.ProfilePath + ".lock", Permissive);

            store.Set("dev", "tenant", "acme");

            File.GetUnixFileMode(directory).ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            File.GetUnixFileMode(store.ProfilePath).ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite);
            File.GetUnixFileMode(store.ProfilePath + ".lock").ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite);
            store.Read().Profiles["dev"].ShouldBe(LoopbackProfile(token: "secret-token", tenant: "acme"));
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Replacing a permissive Windows profile publishes the new token with a protected ACL.</summary>
    [Fact]
    [SupportedOSPlatform("windows")]
    public void WindowsProfileFilesHavePrivateAcls()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows ACLs are exercised only on Windows.");
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(token: "original-token", tenant: "acme"));
            store.Use("dev");
            var profile = new FileInfo(store.ProfilePath);
            FileSecurity permissive = profile.GetAccessControl(AccessControlSections.Access);
            var everyone = new SecurityIdentifier(WellKnownSidType.WorldSid, null);
            permissive.AddAccessRule(new FileSystemAccessRule(everyone, FileSystemRights.Read, AccessControlType.Allow));
            profile.SetAccessControl(permissive);

            store.RotateToken("dev", LoopbackGateway, LocalIssuer, DefaultAudience, "rotated-token", TestContext.Current.CancellationToken);

            ProfileSnapshot snapshot = store.Read();
            snapshot.ActiveProfile.ShouldBe("dev");
            snapshot.Profiles["dev"].ShouldBe(LoopbackProfile(token: "rotated-token", tenant: "acme"));
            AssertPrivateAcl(new DirectoryInfo(directory).GetAccessControl(), InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit);
            AssertPrivateAcl(profile.GetAccessControl());
            AssertPrivateAcl(new FileInfo(store.ProfilePath + ".lock").GetAccessControl());
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A failed Windows rename leaves the last committed profile and its ACL available for a retry.</summary>
    [Fact]
    [SupportedOSPlatform("windows")]
    public void WindowsFailedProfileRenamePreservesCommittedFile()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows rename sharing is exercised only on Windows.");
        string directory = TemporaryDirectory();
        try
        {
            const string Gateway = LoopbackGateway;
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var original = LoopbackProfile(Gateway, "original-token", tenant: "acme");
            store.Add("dev", original);
            store.Use("dev");
            var profile = new FileInfo(store.ProfilePath);
            byte[] before = File.ReadAllBytes(profile.FullName);
            var everyone = new SecurityIdentifier(WellKnownSidType.WorldSid, null);
            const AccessControlSections Sections = AccessControlSections.Access | AccessControlSections.Owner;
            FileSecurity permissive = profile.GetAccessControl(Sections);
            permissive.AddAccessRule(new FileSystemAccessRule(everyone, FileSystemRights.Read, AccessControlType.Allow));
            profile.SetAccessControl(permissive);
            string originalSecurity = profile.GetAccessControl(Sections).GetSecurityDescriptorSddlForm(Sections);

            using (File.Open(profile.FullName, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                const int SharingViolation = unchecked((int)0x80070020);
                const int AccessDenied = unchecked((int)0x80070005);
                Exception failure = Record.Exception(() => store.RotateToken("dev", Gateway, LocalIssuer, DefaultAudience, "pending-token",
                    TestContext.Current.CancellationToken)).ShouldNotBeNull();
                failure.HResult.ShouldBeOneOf(SharingViolation, AccessDenied);
            }

            File.ReadAllBytes(profile.FullName).ShouldBe(before);
            profile.GetAccessControl(Sections).GetSecurityDescriptorSddlForm(Sections).ShouldBe(originalSecurity);
            store.Read().ActiveProfile.ShouldBe("dev");
            store.Read().Profiles["dev"].ShouldBe(original);
            TemporaryFiles(store).ShouldBeEmpty();

            store.RotateToken("dev", Gateway, LocalIssuer, DefaultAudience, "pending-token", TestContext.Current.CancellationToken);

            ProfileSnapshot snapshot = store.Read();
            snapshot.ActiveProfile.ShouldBe("dev");
            snapshot.Profiles["dev"].ShouldBe(original with { Token = "pending-token" });
            AssertPrivateAcl(profile.GetAccessControl());
            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Restricting a parent preserves access to existing inherited profile, lock and sibling files.</summary>
    [Fact]
    [SupportedOSPlatform("windows")]
    public void WindowsRestrictionPreservesInheritedExistingFiles()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows ACL inheritance is exercised only on Windows.");
        string directory = TemporaryDirectory();
        try
        {
            var parent = Directory.CreateDirectory(directory);
            var inherited = new DirectorySecurity();
            inherited.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
            SecurityIdentifier user = WindowsIdentity.GetCurrent().User.ShouldNotBeNull();
            var system = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);
            const InheritanceFlags Children = InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit;
            foreach (SecurityIdentifier identity in new[] { user, system }.Distinct())
            {
                inherited.AddAccessRule(new FileSystemAccessRule(identity, FileSystemRights.FullControl,
                    Children, PropagationFlags.None, AccessControlType.Allow));
            }

            parent.SetAccessControl(inherited);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.WriteAllText(store.ProfilePath,
                """{"version":2,"profiles":{"dev":{"gateway":"http://127.0.0.1:18170/","issuer":"http://127.0.0.1:18080/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"loopback-token","token":"secret-token"}}}""");
            File.WriteAllText(store.ProfilePath + ".lock", "lock-sentinel");
            string sibling = Path.Combine(directory, "profiles.json");
            File.WriteAllText(sibling, "admin-sentinel");
            string nested = Path.Combine(Directory.CreateDirectory(Path.Combine(directory, "nested")).FullName, "sentinel.txt");
            File.WriteAllText(nested, "nested-sentinel");
            foreach (string path in new[] { store.ProfilePath, store.ProfilePath + ".lock", sibling, nested })
            {
                FileSecurity security = new FileInfo(path).GetAccessControl();
                security.AreAccessRulesProtected.ShouldBeFalse();
                security.GetAccessRules(true, true, typeof(SecurityIdentifier)).Cast<FileSystemAccessRule>()
                    .Any(rule => rule.IsInherited && rule.IdentityReference.Equals(user)).ShouldBeTrue();
            }

            store.Set("dev", "tenant", "acme");

            store.Read().Profiles["dev"].ShouldBe(LoopbackProfile(token: "secret-token", tenant: "acme"));
            File.ReadAllText(store.ProfilePath + ".lock").ShouldBe("lock-sentinel");
            File.ReadAllText(sibling).ShouldBe("admin-sentinel");
            File.ReadAllText(nested).ShouldBe("nested-sentinel");
            AssertPrivateAcl(parent.GetAccessControl(), Children);
            AssertPrivateAcl(new FileInfo(store.ProfilePath).GetAccessControl());
            AssertPrivateAcl(new FileInfo(store.ProfilePath + ".lock").GetAccessControl());
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The temporary file carries protected ACLs for only the current user and LocalSystem before profile bytes are serialized into it.</summary>
    [Fact]
    [SupportedOSPlatform("windows")]
    public void WindowsTemporaryFileHasPrivateAclBeforeTokenBytesAreWritten()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows ACLs are exercised only on Windows.");
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(token: "secret-token"));
            var observed = new List<FileSecurity>();
            JsonSerializerOptions options = ConnectionProfileProbeConverter.Options(_ =>
            {
                // ReadPermissions requests ACL metadata only; it does not conflict with the writer's FileShare.None.
                using FileStream permissions = new FileInfo(TemporaryFiles(store).Single()).Create(
                    FileMode.Open, FileSystemRights.ReadPermissions, FileShare.ReadWrite,
                    bufferSize: 1, options: FileOptions.None, fileSecurity: null);
                observed.Add(permissions.GetAccessControl());
            });

            new ProfileFileTransaction(store.ProfilePath).Apply(store.Read, snapshot => snapshot, options,
                TestContext.Current.CancellationToken);

            observed.ShouldNotBeEmpty();
            foreach (FileSecurity security in observed)
            {
                AssertPrivateAcl(security);
            }

            TemporaryFiles(store).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    [SupportedOSPlatform("windows")]
    private static void AssertPrivateAcl(FileSystemSecurity security, InheritanceFlags inheritance = InheritanceFlags.None)
    {
        security.AreAccessRulesProtected.ShouldBeTrue();
        SecurityIdentifier user = WindowsIdentity.GetCurrent().User.ShouldNotBeNull();
        var system = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);
        FileSystemAccessRule[] rules = [.. security.GetAccessRules(true, true, typeof(SecurityIdentifier))
            .Cast<FileSystemAccessRule>()];
        rules.ShouldNotBeEmpty();
        foreach (FileSystemAccessRule rule in rules)
        {
            rule.AccessControlType.ShouldBe(AccessControlType.Allow);
            rule.FileSystemRights.ShouldBe(FileSystemRights.FullControl);
            rule.IsInherited.ShouldBeFalse();
            rule.InheritanceFlags.ShouldBe(inheritance);
            rule.PropagationFlags.ShouldBe(PropagationFlags.None);
        }

        // A process running as LocalSystem has one identity, so its ACL legitimately holds only that SID.
        SecurityIdentifier[] expected = user == system ? [system] : [user, system];
        rules.Select(rule => (SecurityIdentifier)rule.IdentityReference).Distinct().ShouldBe(expected, ignoreOrder: true);
    }

    private static void AssertPrivateProfilePermissions(string path)
    {
        if (OperatingSystem.IsWindows())
        {
            AssertPrivateAcl(new FileInfo(path).GetAccessControl());
        }
        else
        {
            File.GetUnixFileMode(path).ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite);
        }
    }

    private static string ReadProfilePermissions(string path)
    {
        if (OperatingSystem.IsWindows())
        {
            const AccessControlSections Sections = AccessControlSections.Access | AccessControlSections.Owner;
            return new FileInfo(path).GetAccessControl(Sections).GetSecurityDescriptorSddlForm(Sections);
        }

        return File.GetUnixFileMode(path).ToString();
    }

    private static string[] TemporaryFiles(ProfileStore store)
        => Directory.GetFiles(Path.GetDirectoryName(store.ProfilePath)!, Path.GetFileName(store.ProfilePath) + ".tmp-*");

    private const string LoopbackGateway = "http://127.0.0.1:18170/";
    private const string LocalIssuer = "http://127.0.0.1:18080/realms/hexalith";
    private const string DefaultAudience = "hexalith-eventstore";

    private static ConnectionProfile LoopbackProfile(
        string gateway = LoopbackGateway,
        string token = "secret-token",
        string? format = null,
        string? tenant = null,
        bool? allowTenantOverride = null,
        IReadOnlyList<string>? allowedExtensions = null)
        => new(gateway, LocalIssuer, DefaultAudience, TokenSourceKinds.LoopbackToken, token, format, tenant, allowTenantOverride, allowedExtensions);

    private static ConnectionProfile BearerEnvProfile(
        string gateway = "https://gateway.example/",
        string? format = null,
        string? tenant = null,
        bool? allowTenantOverride = null,
        IReadOnlyList<string>? allowedExtensions = null)
        => new(gateway, LocalIssuer, DefaultAudience, TokenSourceKinds.BearerEnv, null, format, tenant, allowTenantOverride, allowedExtensions);

    private static IReadOnlyList<string> BuildPaddingExtensions(int extraBytes)
    {
        var keys = new List<string> { "seed" };
        int remaining = extraBytes;
        int index = 0;
        while (remaining > 103)
        {
            keys.Add($"k{index++:D6}-" + new string('x', 89));
            remaining -= 100;
        }

        if (remaining >= 4)
        {
            int length = remaining - 3;
            keys.Add(length == 1 ? "z" : "z" + new string('a', length - 1));
        }

        return keys;
    }

    private static string TemporaryDirectory()
        => Path.Combine(Path.GetTempPath(), "mcpcli-profile-" + Guid.NewGuid().ToString("N"));
}
