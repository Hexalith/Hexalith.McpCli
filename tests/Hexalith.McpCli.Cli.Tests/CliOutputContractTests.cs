using System.CommandLine;
using System.ComponentModel;
using System.Diagnostics;
using System.IO.Pipes;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text.Json;
using Hexalith.McpCli.Cli;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.TestFixtures;
using Hexalith.McpCli.Sample.Contracts;
using Microsoft.Win32.SafeHandles;
using Shouldly;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Checks the public CLI output and status contract through the checked entry path.</summary>
public sealed class CliOutputContractTests
{
    private static readonly Assembly[] SampleManifest = [typeof(CreateItemCommand).Assembly];
    private const string ScanMessage = "The command contains an unknown or malformed option. Run with --help for usage.";
    private const string ParseMessage = "The command arguments are missing or invalid. Run with --help for usage.";
    private static readonly string[] AtomicAddFlags =
    [
        "--gateway", "https://gateway.example/",
        "--issuer", "https://auth.example/realms/hexalith",
        "--audience", "hexalith-eventstore",
        "--token-source", TokenSourceKinds.BearerEnv,
    ];
    private static ConnectionProfile TestProfile(string? tenant = null)
        => new("https://gateway.example/", "https://auth.example/realms/hexalith", "hexalith-eventstore",
            TokenSourceKinds.BearerEnv, Tenant: tenant);

    private static ConnectionProfile LoopbackTestProfile(string token, string? format = "json", string gateway = "http://127.0.0.1:18170/")
        => new(gateway, "http://127.0.0.1:18080/realms/hexalith", "hexalith-eventstore",
            TokenSourceKinds.LoopbackToken, token, format);

    private static string[] LoopbackAddFlags(string gateway = "http://127.0.0.1:18170/")
        => ["--gateway", gateway, "--issuer", "http://127.0.0.1:18080/realms/hexalith",
            "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken];

    private static void AssertMetadataOnlyStderr(string stderr, params string[] secrets)
    {
        foreach (string secret in secrets)
        {
            stderr.ShouldNotContain(secret);
        }

        if (string.IsNullOrEmpty(stderr))
        {
            return;
        }

        string[] lines = stderr.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        lines.ShouldAllBe(line =>
            line.StartsWith("info: System.Net.Http.HttpClient.Hexalith.McpCli.GatewayCatalogMetadata.", StringComparison.Ordinal)
            || line.StartsWith("Start processing HTTP request GET ", StringComparison.Ordinal)
            || line.StartsWith("Sending HTTP request GET ", StringComparison.Ordinal)
            || line.StartsWith("Received HTTP response headers after ", StringComparison.Ordinal)
            || line.StartsWith("End processing HTTP request after ", StringComparison.Ordinal), stderr);
    }
    private static ConnectionProfile OtherProfile()
        => new("https://other.example/", "https://auth.example/realms/hexalith", "hexalith-eventstore",
            TokenSourceKinds.BearerEnv);
    private const string HelpMessage = "Help must be requested without arguments or options.";

    /// <summary>A Windows null destination discards a successful result without opening a cwd-relative file.</summary>
    [Theory]
    [InlineData("NUL")]
    [InlineData("nul")]
    [InlineData(@"\\.\NUL")]
    public async Task WindowsNullDeviceDiscardsResultsAsync(string device)
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows null device is required.");
        string directory = NewDirectory();
        string prior = Environment.CurrentDirectory;
        try
        {
            Environment.CurrentDirectory = directory;
            var store = new ProfileStore(Path.Combine(directory, "private", "mcpcli.json"));
            (int exit, string output, string error) = await InvokeAsync(store, ["modules", "--output", device]);
            exit.ShouldBe(0);
            output.ShouldBeEmpty();
            error.ShouldBeEmpty();
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Environment.CurrentDirectory = prior;
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Windows console aliases resolve to the native output buffer name.</summary>
    [Theory]
    [InlineData("CON")]
    [InlineData("conout$")]
    [InlineData(@"\\.\CON")]
    public void WindowsConsoleAliasesSelectConsoleOutput(string name)
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows console device names are required.");
        WindowsOutputDevice.Resolve(name).ShouldBe("CONOUT$");
        WindowsOutputDevice.Resolve(Path.Combine("out", "CON")).ShouldBeNull();
    }

    /// <summary>Malformed input is one safe error with no usage or supplied value.</summary>
    [Fact]
    public async Task ParserFailuresUseSafeDocumentsAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (string[] Arguments, string Argument, string Message)[] cases =
            [
                (["unknown-verb"], "arguments", ParseMessage),
                (["operations", "-x"], "arguments", ScanMessage),
                (["operations", "--clear"], "arguments", ScanMessage),
                (["operations", "--bogus-secret"], "arguments", ScanMessage),
                (["query", "--page-size", "99999999999999999999"], "pageSize", ParseMessage),
                (["query", "--page-size"], "pageSize", ParseMessage),
                (["config", "set", "dev", "tenant", "value", "extra"], "arguments", ParseMessage),
                (["--help=secret"], "arguments", ScanMessage),
                (["/?=secret"], "arguments", ScanMessage),
                (["/h=secret"], "arguments", ScanMessage),
                (["--version=secret"], "arguments", ScanMessage),
                (["modules", "--strict=secret", "--help"], "arguments", ScanMessage),
                (["modules", "--read-only=secret"], "readOnly", ScanMessage),
                (["modules", "--strict=true", "--read-only=bad"], "readOnly", ScanMessage),
                (["modules", "--read-only", "maybe"], "readOnly", ParseMessage),
                (["modules", "--token", "/?=secret"], "arguments", ScanMessage),
                (["operations", "sample", "--kind", "-?=secret"], "arguments", ScanMessage),
                (["query", "--page-size:abc"], "pageSize", ParseMessage),
                (["modules", "--strict:secret"], "strict", ScanMessage),
                (["operations", "--strict=bad"], "strict", ScanMessage),
                (["describe", "--lint=bad"], "lint", ScanMessage),
                (["--version", "--bogus-secret"], "arguments", ScanMessage),
                (["[suggest]", "unknown-verb-secret"], "arguments", ScanMessage),
                (["[suggest:3]", "con"], "arguments", ScanMessage),
                (["[bogus]", "modules"], "arguments", ScanMessage),
                (["[x:secret]", "modules"], "arguments", ScanMessage),
                (["[bogus]", "[suggest]", "config", "current"], "arguments", ScanMessage),
                (["operations", "--read-only", "sample", "extra"], "arguments", ParseMessage),
                (["describe", "--strict", "sample.create-item", "extra"], "arguments", ParseMessage),
            ];
            foreach ((string[] arguments, string expectedArgument, string expectedMessage) in cases)
            {
                (int exit, string output, string error) = await InvokeAsync(store, arguments);
                exit.ShouldBe(2, string.Join(' ', arguments) + output + error);
                error.ShouldBeEmpty();
                output.ShouldNotContain("secret");
                AssertInvalidArguments(output, expectedMessage, expectedArgument);
            }

            foreach (string[] arguments in new[]
                {
                    Array.Empty<string>(), new[] { "config" }, new[] { "config", "profile" },
                    new[] { "unknown-verb" },
                })
            {
                (int exit, string output, string error) = await InvokeAsync(store, arguments);
                exit.ShouldBe(2, output + error);
                error.ShouldBeEmpty();
                AssertInvalidArguments(output, ParseMessage, "arguments");
            }

            (int mcpExit, string mcpOutput, string mcpError) = await InvokeAsync(store,
                ["mcp", "--transport", "-x"]);
            mcpExit.ShouldBe(2);
            mcpOutput.ShouldBeEmpty();
            AssertInvalidArguments(mcpError, ScanMessage, "arguments");

            (int directiveExit, string directiveOutput, string directiveError) = await InvokeAsync(store,
                ["[suggest]", "mcp", "--transport", "http"]);
            directiveExit.ShouldBe(2);
            directiveOutput.ShouldBeEmpty();
            AssertInvalidArguments(directiveError, ScanMessage, "arguments");

            store.Add("dev", TestProfile("original"));
            string rootName = RootCommand.ExecutableName;
            string profilePath = Path.Combine(directory, "mcpcli.json");
            byte[] originalProfile = File.ReadAllBytes(profilePath);
            foreach (string[] arguments in new[]
                {
                    new[] { "[x]", "config", "set", "dev", "tenant", "bracket" },
                    new[] { "[bogus]", "config", "profile", "remove", "dev" },
                    new[] { rootName, "[bogus]", "config", "profile", "remove", "dev" },
                })
            {
                (int exit, string output, string error) = await InvokeAsync(store, arguments);
                exit.ShouldBe(2, string.Join(' ', arguments) + output + error);
                error.ShouldBeEmpty();
                AssertInvalidArguments(output, ScanMessage, "arguments");
                File.ReadAllBytes(profilePath).ShouldBe(originalProfile);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Colon-attached option values accepted by the parser remain valid.</summary>
    [Fact]
    public async Task ColonAttachedOptionsRemainValidAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (int exit, string output, string error) = await InvokeAsync(store,
                ["--tenant:foo", "config", "current", "--read-only:true"]);
            exit.ShouldBe(0, output + error);
            using JsonDocument document = JsonDocument.Parse(output);
            document.RootElement.GetProperty("tenant").GetString().ShouldBe("foo");
            document.RootElement.GetProperty("readOnly").GetBoolean().ShouldBeTrue();
            error.ShouldBeEmpty();

            foreach ((string attached, string masked) in new[]
                {
                    ("--token=--abc", "--ab***"),
                    ("--token:--abc", "--ab***"),
                    ("--token=-h", "***"),
                    ("--token:-h", "***"),
                })
            {
                (int tokenExit, string tokenOutput, string tokenError) = await InvokeAsync(store,
                    [attached, "--gateway", "http://127.0.0.1:18170/", "--issuer", "http://127.0.0.1:18080/realms/hexalith",
                        "--audience", "hexalith-eventstore", "--token-source", TokenSourceKinds.LoopbackToken, "config", "current"]);
                tokenExit.ShouldBe(0, tokenOutput + tokenError);
                tokenError.ShouldBeEmpty();
                using JsonDocument tokenDocument = JsonDocument.Parse(tokenOutput);
                tokenDocument.RootElement.GetProperty("token").GetString().ShouldBe(masked);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Bare help stays successful while supplied invalid operands and settings do not bypass validation.</summary>
    [Fact]
    public async Task HelpAliasesValidateSuppliedInputAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (string[] Arguments, string Description)[] helpCases =
            [
                (["--help"], "Hexalith MCP and CLI gateway tool"),
                (["config", "--help"], "Inspect and manage mcpcli profile settings"),
                (["config", "profile", "add", "-h"], "Add or replace an atomic v2 connection profile."),
                (["operations", "-?"], "List a module's operations"),
                (["operations", "/?"], "List a module's operations"),
                (["operations", "/h"], "List a module's operations"),
                (["--help", "-h"], "Hexalith MCP and CLI gateway tool"),
                (["config", "profile", "add", "-h", "--help", "/?"], "Add or replace an atomic v2 connection profile."),
            ];
            foreach ((string[] arguments, string description) in helpCases)
            {
                (int exit, string output, string error) = await InvokeAsync(store, arguments);
                exit.ShouldBe(0, string.Join(' ', arguments) + output + error);
                output.ShouldContain(description);
                output.ShouldContain("--help");
                error.ShouldBeEmpty();
            }

            string[][] invalid =
            [
                ["operations", "", "--help"],
                ["describe", "", "-h"],
                ["send", "--payload", "{}", "--help"],
                ["query", "--payload", "{}", "-?"],
                ["operations", "sample", "--kind", "bad", "/?"],
                ["config", "set", "dev", "tenant", "--help"],
                ["config", "use", "--clear=false", "--help"],
                ["modules", "--url", "ftp://bad.example/", "--help"],
                ["modules", "--format", "xml", "--help"],
                ["config", "profile", "remove", "missing", "--help"],
                ["config", "use", "missing", "-h"],
                ["config", "set", "dev", "badfield", "x", "--help"],
                ["config", "profile", "add", "dev", "--help"],
                ["--help", "modules"],
                ["config", "--help", "set"],
            ];
            foreach (string[] arguments in invalid)
            {
                (int exit, string output, string error) = await InvokeAsync(store, arguments);
                exit.ShouldBe(2, string.Join(' ', arguments) + output + error);
                error.ShouldBeEmpty();
                AssertInvalidArguments(output, HelpMessage, "arguments");
            }

            (int httpExit, string httpOut, string httpError) = await InvokeAsync(store,
                ["mcp", "--transport", "http", "--help"]);
            httpExit.ShouldBe(2);
            httpOut.ShouldBeEmpty();
            AssertInvalidArguments(httpError, HelpMessage, "arguments");

            (int slashHttpExit, string slashHttpOut, string slashHttpError) = await InvokeAsync(store,
                ["mcp", "--transport", "http", "/h"]);
            slashHttpExit.ShouldBe(2);
            slashHttpOut.ShouldBeEmpty();
            AssertInvalidArguments(slashHttpError, HelpMessage, "arguments");

            (int mcpSettingsExit, string mcpSettingsOut, string mcpSettingsError) = await InvokeAsync(store,
                ["mcp", "--url", "ftp://bad.example/", "--help"]);
            mcpSettingsExit.ShouldBe(2);
            mcpSettingsOut.ShouldBeEmpty();
            AssertInvalidArguments(mcpSettingsError, HelpMessage, "arguments");

            (int mcpFormatExit, string mcpFormatOut, string mcpFormatError) = await InvokeAsync(store,
                ["mcp", "--format", "table", "--help"]);
            mcpFormatExit.ShouldBe(2);
            mcpFormatOut.ShouldBeEmpty();
            AssertInvalidArguments(mcpFormatError, HelpMessage, "arguments");

            foreach (string value in new[] { "--help", "-", "[suggest]", "[suggest:3]", "/h", "/?", "/h:x", "/?=x" })
            {
                string[] args = value.StartsWith('-') || value.StartsWith('/')
                    ? ["describe", "--", value]
                    : ["describe", value];
                (int literalExit, string literalOutput, string literalError) = await InvokeAsync(store, args);
                literalExit.ShouldBe(2, literalOutput + literalError);
                literalError.ShouldBeEmpty();
                using JsonDocument literalDoc = JsonDocument.Parse(literalOutput);
                literalDoc.RootElement.GetProperty("error").GetProperty("code").GetString().ShouldBe("unknown_operation");
                literalDoc.RootElement.GetProperty("error").GetProperty("operation").GetString().ShouldBe(value);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Help exposes settings sources, profile edits, query constraints and the available transport.</summary>
    [Fact]
    public async Task HelpExplainsOperatorInputsAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (string[] arguments, string[] details)[] cases =
            [
                (["--help"], ["--gateway, --url <gateway> Gateway URL (EVENTSTORE_GATEWAY / EVENTSTORE_URL)",
                    "--issuer <issuer> Identity issuer URL (EVENTSTORE_ISSUER)",
                    "--audience <audience> Gateway audience (EVENTSTORE_AUDIENCE)",
                    "--token-source <token-source> Token source (EVENTSTORE_TOKEN_SOURCE) is bearer-env, bearer-stdin, loopback-token, or oidc.",
                    "bearer-env reads EVENTSTORE_TOKEN at runtime.",
                    "An entirely environment-supplied loopback-token connection also uses EVENTSTORE_TOKEN.",
                    "--token <token> Bearer token flag, permitted only with --token-source loopback-token on loopback gateways.",
                    "--tenant <tenant> Session tenant (EVENTSTORE_TENANT)",
                    "--allow-tenant-override Allow MCP per-call tenant overrides (EVENTSTORE_ALLOW_TENANT_OVERRIDE)",
                    "--profile <profile> Connection profile (EVENTSTORE_PROFILE)", "--format <format> Result format, json or table (EVENTSTORE_FORMAT)",
                    "--read-only Disable command submission (EVENTSTORE_READ_ONLY)", "--strict Reject any Catalog diagnostic (EVENTSTORE_STRICT)",
                    "--output <output> Write the result to a file (flag only)", "--read-only false", "--strict false", "--allow-tenant-override false"]),
                (["query", "--help"], ["1-256 ASCII", "letter or digit", "dots, underscores and hyphens",
                    "1 to 200", "0 to 2147483647", "4096 UTF-16 code units", "nonblank cursor excludes --offset, even 0"]),
                (["config", "profile", "add", "--help"], ["Case-sensitive profile name", "1-64 ASCII", "name after --",
                    "Pass --gateway, --issuer, --audience, and --token-source explicitly"]),
                (["config", "profile", "remove", "--help"], ["Removing the active profile clears the selection"]),
                (["config", "use", "--help"], ["Existing case-sensitive profile name to activate", "Omit with --clear"]),
                (["config", "set", "--help"], ["Existing case-sensitive profile", "Profile management uses its own arguments", "1–64 ASCII letters, digits, or hyphens", "start and end with a letter or digit",
                    "true, false, 1 or 0", "comma-separated keys without spaces", "empty string to clear"]),
                (["mcp", "--help"], ["stdio (default)", "HTTP transport is planned for the next release", "Explicit --format table and --output are rejected"]),
            ];

            foreach ((string[] arguments, string[] details) in cases)
            {
                (int exit, string output, string error) = await InvokeAsync(store, arguments);
                exit.ShouldBe(0, string.Join(' ', arguments));
                error.ShouldBeEmpty();
                string help = string.Join(' ', output.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
                if (arguments is ["--help"])
                {
                    help.ShouldNotContain("--actor");
                    help.ShouldNotContain("--surface");
                }

                foreach (string detail in details)
                {
                    help.ShouldContain(detail);
                }
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>HTTP transport is refused before the Catalog manifest is read.</summary>
    [Fact]
    public async Task PlainHttpTransportUsesStderrWithoutCatalogAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            int manifestReads = 0;
            Func<IReadOnlyList<Assembly>> manifest = () =>
            {
                manifestReads++;
                return SampleManifest;
            };

            (int exit, string output, string error) = await InvokeAsync(store,
                ["mcp", "--transport", "http"], manifest);
            exit.ShouldBe(2);
            output.ShouldBeEmpty();
            AssertErrorJson(error,
                """{"error":{"code":"unsupported_transport","message":"Only stdio transport is available; HTTP transport is planned for the next release."}}""");
            manifestReads.ShouldBe(0);

            foreach (string[] malformed in new[]
                {
                    new[] { "mcp", "--transport=--bogus-secret" },
                    new[] { "mcp", "--transport=-x" },
                })
            {
                (int malformedExit, string malformedOutput, string malformedError) = await InvokeAsync(store,
                    malformed, manifest);
                malformedExit.ShouldBe(2);
                malformedOutput.ShouldBeEmpty();
                malformedError.ShouldNotContain("bogus-secret");
                AssertInvalidArguments(malformedError, ScanMessage, "arguments");
                manifestReads.ShouldBe(0);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A version token after the option separator is a literal config value.</summary>
    [Fact]
    public async Task VersionAfterSeparatorIsLiteralProfileValueAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());

            (int exit, string output, string error) = await InvokeAsync(store,
                ["describe", "--", "--version"]);
            exit.ShouldBe(2, output + error);
            error.ShouldBeEmpty();
            using (JsonDocument document = JsonDocument.Parse(output))
            {
                document.RootElement.GetProperty("error").GetProperty("code").GetString().ShouldBe("unknown_operation");
                document.RootElement.GetProperty("error").GetProperty("operation").GetString().ShouldBe("--version");
            }

            (int malformedExit, string malformedOutput, string malformedError) = await InvokeAsync(store,
                ["describe", "--version"]);
            malformedExit.ShouldBe(2);
            malformedError.ShouldBeEmpty();
            AssertInvalidArguments(malformedOutput, "Version must be requested alone.", "arguments");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Neither discovery nor a profile mutation can write to the profile or its transaction files.</summary>
    [Theory]
    [InlineData("profile")]
    [InlineData("lock")]
    [InlineData("temporary")]
    [InlineData("missing-temporary")]
    [InlineData("symlink")]
    [InlineData("hardlink")]
    [InlineData("hardlink-lock")]
    [InlineData("hardlink-temporary")]
    public async Task ResultDestinationCannotAliasProfileTransactionFilesAsync(string target)
    {
        Assert.SkipWhen(OperatingSystem.IsWindows() && target == "symlink",
            "These path fixtures use Unix links.");
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-0123456789abcdef0123456789abcdef";
            string destination = target switch
            {
                "profile" => store.ProfilePath,
                "lock" => store.ProfilePath + ".lock",
                "temporary" or "missing-temporary" => temporary,
                _ => Path.Combine(directory, "alias"),
            };
            if (target == "temporary")
            {
                File.WriteAllText(destination, "active profile transaction");
            }
            else if (target == "symlink")
            {
                File.CreateSymbolicLink(destination, store.ProfilePath);
            }
            else if (target.StartsWith("hardlink", StringComparison.Ordinal))
            {
                string original = target switch
                {
                    "hardlink-lock" => store.ProfilePath + ".lock",
                    "hardlink-temporary" => temporary,
                    _ => store.ProfilePath,
                };
                if (target == "hardlink-temporary")
                {
                    File.WriteAllText(temporary, "active profile transaction");
                }
                await CreateHardLinkAsync(destination, original);
            }

            byte[]? originalTarget = File.Exists(destination) ? File.ReadAllBytes(destination) : null;
            foreach (string[] arguments in new[] { new[] { "modules" }, new[] { "config", "use", "dev" } })
            {
                (int exit, string output, string error) = await InvokeAsync(store, [.. arguments, "--output", destination]);
                exit.ShouldBe(2);
                error.ShouldBeEmpty();
                AssertErrorJson(output, arguments[0] == "modules"
                    ? """{"error":{"code":"internal_error","message":"The result destination belongs to the profile store."}}"""
                    : """{"error":{"code":"internal_error","message":"The result destination cannot be written; no request was sent."}}""");
                File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
                if (originalTarget is null)
                {
                    File.Exists(destination).ShouldBeFalse();
                }
                else
                {
                    File.ReadAllBytes(destination).ShouldBe(originalTarget);
                }
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A destination linked to the profile after staging never reaches truncation.</summary>
    [Fact]
    public async Task OpenedResultFileCannotAliasTheProfileAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());
            byte[] original = File.ReadAllBytes(store.ProfilePath);
            string destination = Path.Combine(directory, "result");
            string alias = Path.Combine(directory, "alias");
            File.WriteAllText(destination, "prior result");
            await CreateHardLinkAsync(alias, store.ProfilePath);
            var settings = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput(Output: destination)).Settings.ShouldNotBeNull();

            await Should.ThrowAsync<ProfileOutputConflictException>(() => CliOutput.WriteAsync(new { result = 1 }, null,
                settings, TestContext.Current.CancellationToken, profilePath: store.ProfilePath,
                beforeExistingDestinationOpen: () => File.Move(alias, destination, overwrite: true)));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A directory swap before staging cannot create a staged file or publish a missing result in the private store.</summary>
    [Fact]
    public async Task MissingResultCannotPublishAfterParentSwapsToProfileDirectoryAsync()
    {
        if (OperatingSystem.IsWindows() || Environment.IsPrivilegedProcess)
        {
            Assert.Skip("Unprivileged Unix directory modes and symlinks are required.");
            return;
        }

        string directory = NewDirectory();
        string profileParent = Path.Combine(directory, "store");
        UnixFileMode originalParentMode = UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute;
        try
        {
            const string token = "s3cret-publish-race-token";
            var store = CreateOutputProtectionProfile(Path.Combine(profileParent, "mcpcli.json"), token);
            originalParentMode = File.GetUnixFileMode(profileParent);
            byte[] profileBytes = File.ReadAllBytes(store.ProfilePath);
            string permissions = CaptureProfilePermissions(store.ProfilePath);
            string resultParent = Directory.CreateDirectory(Path.Combine(directory, "result")).FullName;
            string destination = Path.Combine(resultParent, "mcpcli.json.tmp-missing");
            string reserved = Path.Combine(profileParent, Path.GetFileName(destination));
            string displacedParent = Path.Combine(directory, "displaced");
            var settings = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput(Output: destination)).Settings.ShouldNotBeNull();

            var conflict = await Should.ThrowAsync<ProfileOutputConflictException>(() => CliOutput.WriteAsync(
                new { result = 1 }, null, settings, TestContext.Current.CancellationToken, profilePath: store.ProfilePath,
                beforeNewDestinationStaging: () =>
                {
                    // Make the profile store non-writable so attempting to stage inside it would throw
                    // UnauthorizedAccessException instead of refusing with ProfileOutputConflictException first.
                    if (!OperatingSystem.IsWindows())
                    {
                        File.SetUnixFileMode(profileParent, UnixFileMode.UserRead | UnixFileMode.UserExecute);
                    }

                    Directory.Move(resultParent, displacedParent);
                    Directory.CreateSymbolicLink(resultParent, profileParent);
                }));
            conflict.Message.ShouldBe("The result destination belongs to the profile store.");
            File.SetUnixFileMode(profileParent, originalParentMode);
            AssertProfileAndTargetIntact(store.ProfilePath, profileBytes, permissions, reserved, null, token);
            Directory.EnumerateFiles(profileParent, ".mcpcli-result-*").ShouldBeEmpty();
            Directory.EnumerateFileSystemEntries(displacedParent).ShouldBeEmpty();
        }
        finally
        {
            if (Directory.Exists(profileParent))
            {
                File.SetUnixFileMode(profileParent, originalParentMode);
            }

            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A hard link to a profile file appearing at a missing destination before publish is refused as a profile conflict.</summary>
    [Theory]
    [InlineData("profile")]
    [InlineData("lock")]
    [InlineData("temporary")]
    public async Task MissingResultReplacedByProfileHardLinkBeforePublishThrowsProfileConflictAsync(string reservedKind)
    {
        string directory = NewDirectory();
        try
        {
            const string token = "s3cret-hardlink-publish-race-token";
            string profileParent = Path.Combine(directory, "store");
            var store = CreateOutputProtectionProfile(Path.Combine(profileParent, "mcpcli.json"), token);
            byte[] profileBytes = File.ReadAllBytes(store.ProfilePath);
            string permissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-active";
            if (reservedKind == "temporary")
            {
                File.WriteAllText(temporary, "active transaction");
            }

            string reserved = reservedKind switch
            {
                "lock" => store.ProfilePath + ".lock",
                "temporary" => temporary,
                _ => store.ProfilePath,
            };
            byte[] reservedBytes = File.ReadAllBytes(reserved);
            string resultParent = Directory.CreateDirectory(Path.Combine(directory, "result")).FullName;
            string destination = Path.Combine(resultParent, "ordinary-result.json");
            var settings = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput(Output: destination)).Settings.ShouldNotBeNull();

            var conflict = await Should.ThrowAsync<ProfileOutputConflictException>(() => CliOutput.WriteAsync(
                new { result = 1 }, null, settings, TestContext.Current.CancellationToken, profilePath: store.ProfilePath,
                beforeNewDestinationPublish: () => CreateHardLinkAsync(destination, reserved).GetAwaiter().GetResult()));
            conflict.Message.ShouldBe("The result destination belongs to the profile store.");
            AssertProfileAndTargetIntact(store.ProfilePath, profileBytes, permissions, reserved, reservedBytes, token);
            Directory.EnumerateFiles(resultParent, ".mcpcli-result-*").ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An output linked to a transaction still conflicts after the transaction becomes the profile.</summary>
    [Fact]
    public async Task TemporaryIdentityPromotedDuringScanStillConflictsAsync()
    {
        if (OperatingSystem.IsWindows())
        {
            Assert.Skip("This fixture preserves the Unix private file mode across publication.");
            return;
        }

        string directory = NewDirectory();
        try
        {
            const string token = "s3cret-published-identity-token";
            var store = CreateOutputProtectionProfile(Path.Combine(directory, "store", "mcpcli.json"), token);
            byte[] bytes = File.ReadAllBytes(store.ProfilePath);
            string permissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-publishing";
            File.WriteAllBytes(temporary, bytes);
            File.SetUnixFileMode(temporary, UnixFileMode.UserRead | UnixFileMode.UserWrite);
            string destination = Path.Combine(directory, "alias");
            await CreateHardLinkAsync(destination, temporary);

            Should.Throw<ProfileOutputConflictException>(() => CliOutput.ProtectProfileFiles(
                destination, OutputTargetKind.Regular, store.ProfilePath,
                beforeTemporaryIdentityCheck: () => File.Move(temporary, store.ProfilePath, overwrite: true)));
            File.Exists(temporary).ShouldBeFalse();
            AssertProfileAndTargetIntact(store.ProfilePath, bytes, permissions, destination, bytes, token);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Writing or preflighting an existing result refuses a different file at the same path.</summary>
    [Fact]
    public async Task ReplacedRegularResultIsPreservedAsync()
    {
        string directory = NewDirectory();
        try
        {
            string destination = Path.Combine(directory, "result");
            string replacement = Path.Combine(directory, "replacement");
            File.WriteAllText(destination, "original result");
            File.WriteAllText(replacement, "unrelated result");
            Action replace = () => File.Move(replacement, destination, overwrite: true);
            var store = new ProfileStore(Path.Combine(directory, "profile.json"));
            var settings = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput(Output: destination)).Settings.ShouldNotBeNull();

            IOException failure = await Should.ThrowAsync<IOException>(() => CliOutput.WriteAsync(new { result = 1 }, null,
                settings, TestContext.Current.CancellationToken, beforeExistingDestinationOpen: replace));
            failure.Message.ShouldBe("The result destination changed before it could be opened.");
            File.ReadAllText(destination).ShouldBe("unrelated result");

            File.WriteAllText(replacement, "preflight replacement");
            var preflight = Should.Throw<OutputPreflightException>(() => CliOutput.Preflight(destination,
                beforeExistingDestinationOpen: replace));
            preflight.Message.ShouldBe(CliOutput.PreflightFailureMessage);
            preflight.InnerException!.Message.ShouldBe(failure.Message);
            File.ReadAllText(destination).ShouldBe("preflight replacement");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Windows metadata and the output writer accept the same long filesystem paths.</summary>
    [Fact]
    public async Task WindowsLongOutputPathSupportsCreateAndReplaceAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows long paths are required.");
        string directory = NewDirectory();
        try
        {
            string parent = Path.Combine(directory, new string('a', 140), new string('b', 140));
            Directory.CreateDirectory(parent);
            string destination = Path.Combine(parent, "result.json");
            var store = new ProfileStore(Path.Combine(directory, "profile.json"));
            foreach (string[] command in new[] { new[] { "config", "current" }, new[] { "config", "profile", "list" } })
            {
                (int exit, string stdout, string stderr) = await InvokeAsync(store, [.. command, "--output", destination]);
                exit.ShouldBe(0, stdout + stderr);
                stdout.ShouldBeEmpty();
                stderr.ShouldBeEmpty();
                using JsonDocument result = JsonDocument.Parse(File.ReadAllText(destination));
                result.RootElement.ValueKind.ShouldBe(JsonValueKind.Object);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Replacements between files and FIFOs are refused before any bytes are written.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task SwappedFifoAndRegularResultAreRefusedAsync(bool startWithFifo)
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "The FIFO fixture uses the Linux mkfifo utility.");
        string directory = NewDirectory();
        try
        {
            string destination = Path.Combine(directory, "result");
            string replacement = Path.Combine(directory, "replacement");
            string fifo = startWithFifo ? destination : replacement;
            using Process created = Process.Start(new ProcessStartInfo("mkfifo") { ArgumentList = { fifo }, UseShellExecute = false })
                .ShouldNotBeNull();
            await created.WaitForExitAsync(TestContext.Current.CancellationToken);
            created.ExitCode.ShouldBe(0);
            string regular = startWithFifo ? replacement : destination;
            File.WriteAllText(regular, "keep these bytes");
            string archived = Path.Combine(directory, "archived");
            var store = new ProfileStore(Path.Combine(directory, "profile.json"));
            var settings = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput(Output: destination)).Settings.ShouldNotBeNull();

            IOException failure = await Should.ThrowAsync<IOException>(() => CliOutput.WriteAsync(new { result = 1 }, null,
                settings, TestContext.Current.CancellationToken, beforeExistingDestinationOpen: () =>
                {
                    File.Move(destination, archived);
                    File.Move(replacement, destination);
                }).WaitAsync(TimeSpan.FromSeconds(3), TestContext.Current.CancellationToken));
            failure.Message.ShouldBe("The result destination changed before it could be opened.");
            File.ReadAllText(startWithFifo ? destination : archived).ShouldBe("keep these bytes");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>On Windows a trailing dot aliases the first profile destination.</summary>
    [Fact]
    public async Task WindowsOutputCannotAliasTheFirstProfileFileAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows path normalization is required.");
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (int exit, string output, string error) = await InvokeAsync(store, ["config", "profile", "add", "dev",
                .. AtomicAddFlags, "--output", store.ProfilePath + "."]);
            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            AssertErrorJson(output,
                """{"error":{"code":"internal_error","message":"The result destination cannot be written; no request was sent."}}""");
            File.Exists(store.ProfilePath).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    private static async Task CreateHardLinkAsync(string path, string existing)
    {
        if (OperatingSystem.IsWindows())
        {
            CreateHardLink(path, existing, 0).ShouldBeTrue();
            return;
        }

        var start = new ProcessStartInfo("ln") { UseShellExecute = false };
        start.ArgumentList.Add(existing);
        start.ArgumentList.Add(path);
        using Process link = Process.Start(start).ShouldNotBeNull();
        await link.WaitForExitAsync(TestContext.Current.CancellationToken);
        link.ExitCode.ShouldBe(0);
    }

    [DllImport("kernel32.dll", EntryPoint = "CreateHardLinkW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateHardLink(string path, string existing, nint reserved);

    [DllImport("kernel32.dll", EntryPoint = "CreateFileW", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    private static extern SafeFileHandle OpenWindowsFile(string path, uint access, uint share,
        nint security, uint disposition, uint flags, nint template);

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetFileInformationByHandle(SafeFileHandle handle, int informationClass, in byte information, uint size);

    /// <summary>Known no-result errors win over an unusable destination, while valid mutations are blocked.</summary>
    [Fact]
    public async Task ResultPreflightPreservesErrorPrecedenceAndProfilesAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile("original"));
            byte[] before = File.ReadAllBytes(store.ProfilePath);
            string bad = Path.Combine(directory, "occupied-directory");
            Directory.CreateDirectory(bad);

            (int discoveryExit, string discovery, string discoveryError) = await InvokeAsync(store,
                ["operations", "missing", "--output", bad]);
            discoveryExit.ShouldBe(2);
            discoveryError.ShouldBeEmpty();
            AssertErrorJson(discovery,
                """{"error":{"code":"unknown_module","module":"missing","suggestions":["sample"]}}""");

            foreach (string[] arguments in new[]
                {
                    (string[])["config", "profile", "add", "new", .. AtomicAddFlags],
                    new[] { "config", "profile", "remove", "dev" },
                    new[] { "config", "use", "dev" },
                    new[] { "config", "set", "dev", "tenant", "operator" },
                    new[] { "config", "set", "dev", "tenant", "--clear" },
                })
            {
                (int exit, string output, string error) = await InvokeAsync(store, [.. arguments, "--output", bad]);
                exit.ShouldBe(2, string.Join(' ', arguments) + output);
                error.ShouldBeEmpty();
                using JsonDocument actual = JsonDocument.Parse(output);
                using JsonDocument expected = JsonDocument.Parse("""
                    {"error":{"code":"internal_error","message":"The result destination cannot be written; no request was sent."}}
                    """);
                JsonElement.DeepEquals(actual.RootElement, expected.RootElement).ShouldBeTrue(output);
                File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            }

            foreach ((string[] arguments, string message) in new[]
                {
                    (new[] { "config", "profile", "remove", "missing" }, "The named mcpcli profile does not exist."),
                    (new[] { "config", "use", "missing" }, "The named mcpcli profile does not exist."),
                    ((string[])["config", "profile", "add", "bad name", .. AtomicAddFlags],
                        "Profile names must contain 1 to 64 ASCII letters, digits, underscores, or hyphens."),
                    (new[] { "config", "set", "dev", "allowTenantOverride", "bad" },
                        "allowTenantOverride must be true, false, 1, or 0."),
                    (new[] { "config", "set", "dev", "allowedExtensions", "bad key" },
                        "A profile has invalid allowed extension keys."),
                })
            {
                (int exit, string output, string error) = await InvokeAsync(store, [.. arguments, "--output", bad]);
                exit.ShouldBe(2);
                error.ShouldBeEmpty();
                AssertErrorJson(output, $$$"""{"error":{"code":"configuration_invalid","message":"{{{message}}}"}}""");
                File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            }

            File.WriteAllText(store.ProfilePath, "{");
            foreach (string[] arguments in new[]
                {
                    (string[])["config", "profile", "add", "new", .. AtomicAddFlags],
                    new[] { "config", "use", "--clear" },
                })
            {
                (int exit, string output, string error) = await InvokeAsync(store, [.. arguments, "--output", bad]);
                exit.ShouldBe(2);
                error.ShouldBeEmpty();
                AssertErrorJson(output,
                    """{"error":{"code":"configuration_invalid","message":"The mcpcli profile document is malformed or has unknown or duplicate fields."}}""");
                File.ReadAllText(store.ProfilePath).ShouldBe("{");
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Profile reads report an oversized file through each head's existing error channel.</summary>
    [Fact]
    public async Task ProfileReadsReportTheSizeLimitAsync()
    {
        const int Limit = 1_048_576;
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "profile.json"));
            byte[] oversized = new byte[Limit + 1];
            Array.Fill(oversized, (byte)' ');
            """{"version":2,"profiles":{}}"""u8.CopyTo(oversized);
            byte[] exact = oversized[..Limit];
            File.WriteAllBytes(store.ProfilePath, exact);

            (int exactExit, string exactOutput, string exactError) = await InvokeAsync(store, ["config", "profile", "list"]);
            exactExit.ShouldBe(0, exactOutput);
            exactError.ShouldBeEmpty();
            using (JsonDocument exactDocument = JsonDocument.Parse(exactOutput))
            using (JsonDocument expectedList = JsonDocument.Parse("""{"activeProfile":null,"profiles":[]}"""))
            {
                JsonElement.DeepEquals(exactDocument.RootElement, expectedList.RootElement).ShouldBeTrue(exactOutput);
            }

            File.ReadAllBytes(store.ProfilePath).ShouldBe(exact);

            File.WriteAllBytes(store.ProfilePath, oversized);
            (int exit, string output, string error) = await InvokeAsync(store, ["config", "profile", "list"]);
            exit.ShouldBe(2);
            AssertErrorJson(output,
                """{"error":{"code":"configuration_invalid","message":"The mcpcli profile file exceeds the size limit of 1,048,576 bytes."}}""");
            error.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(oversized);

            const string resolvedError = """
                {"error":{"code":"configuration_invalid","message":"Invalid mcpcli profile file: The mcpcli profile file exceeds the size limit of 1,048,576 bytes."}}
                """;
            (int currentExit, string currentOutput, string currentError) = await InvokeAsync(store, ["config", "current"]);
            currentExit.ShouldBe(2);
            AssertErrorJson(currentOutput, resolvedError);
            currentError.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(oversized);

            (int mcpExit, string mcpOutput, string mcpError) = await InvokeAsync(store, ["mcp", "--transport", "stdio"])
                .WaitAsync(TimeSpan.FromSeconds(5), TestContext.Current.CancellationToken);
            mcpExit.ShouldBe(2);
            mcpOutput.ShouldBeEmpty();
            AssertErrorJson(mcpError, resolvedError);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(oversized);
            Directory.GetFileSystemEntries(directory).ShouldBe([store.ProfilePath]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Existing files and links remain valid result destinations.</summary>
    [Fact]
    public async Task ExistingFileAndLinkReceiveConfigResultsAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string target = Path.Combine(directory, "result.json");
            File.WriteAllText(target, "old result");
            (int exit, string output, string error) = await InvokeAsync(store, ["config", "current", "--output", target]);
            exit.ShouldBe(0, output + error);
            output.ShouldBeEmpty();
            error.ShouldBeEmpty();
            using (JsonDocument document = JsonDocument.Parse(File.ReadAllText(target)))
            {
                document.RootElement.GetProperty("format").GetString().ShouldBe("json");
            }

            if (!OperatingSystem.IsWindows())
            {
                string link = Path.Combine(directory, "result-link");
                File.CreateSymbolicLink(link, target);
                (exit, output, error) = await InvokeAsync(store, ["config", "profile", "list", "--output", link]);
                exit.ShouldBe(0, output + error);
                output.ShouldBeEmpty();
                error.ShouldBeEmpty();
                new FileInfo(link).LinkTarget.ShouldBe(target);
                using JsonDocument document = JsonDocument.Parse(File.ReadAllText(target));
                document.RootElement.GetProperty("profiles").GetArrayLength().ShouldBe(0);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An existing result file can be replaced when its directory cannot create new files.</summary>
    [Fact]
    public async Task ExistingFileWorksInUnwritableDirectoryThroughCliAsync()
    {
        if (OperatingSystem.IsWindows())
        {
            Assert.Skip("Unix file modes are required for this fixture.");
            return;
        }
        string directory = NewDirectory();
        string parent = Path.Combine(directory, "read-only-directory");
        Directory.CreateDirectory(parent);
        string target = Path.Combine(parent, "result.json");
        File.WriteAllText(target, "old result");
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());
            File.SetUnixFileMode(target, UnixFileMode.UserRead | UnixFileMode.UserWrite);
            File.SetUnixFileMode(parent, UnixFileMode.UserRead | UnixFileMode.UserExecute);

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "x", "--output", target]);
            exit.ShouldBe(0, output + error);
            output.ShouldBeEmpty();
            error.ShouldBeEmpty();
            store.Read().Profiles["dev"].Tenant.ShouldBe("x");
            using JsonDocument document = JsonDocument.Parse(File.ReadAllText(target));
            document.RootElement.GetProperty("profile").GetString().ShouldBe("dev");
            document.RootElement.GetProperty("field").GetString().ShouldBe("tenant");
        }
        finally
        {
            File.SetUnixFileMode(parent, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Discovery results, including lint findings, use the selected file and retain their exit code.</summary>
    [Fact]
    public async Task DiscoveryResultsUseOutputFileAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (string[] Arguments, Assembly[] Manifest, int Exit)[] cases =
            [
                (["modules"], SampleManifest, 0),
                (["operations", "sample"], SampleManifest, 0),
                (["describe", "sample.get-item"], SampleManifest, 0),
                (["describe", "lint-fixture.inspect-hollow", "--lint"], [typeof(global::Catalog.Lint.Contracts.Module).Assembly], 1),
            ];

            for (int index = 0; index < cases.Length; index++)
            {
                (string[] arguments, Assembly[] manifest, int expectedExit) = cases[index];
                (int baselineExit, string baselineOutput, string baselineError) = await InvokeAsync(store, arguments, () => manifest);
                baselineExit.ShouldBe(expectedExit);
                baselineError.ShouldBeEmpty();
                string target = Path.Combine(directory, $"result-{index}.json");
                (int exit, string output, string error) = await InvokeAsync(store,
                    [.. arguments, "--output", target], () => manifest);
                exit.ShouldBe(expectedExit, output + error);
                output.ShouldBeEmpty();
                error.ShouldBeEmpty();
                File.ReadAllText(target).ShouldBe(baselineOutput);
                using JsonDocument document = JsonDocument.Parse(File.ReadAllText(target));
                if (expectedExit == 1)
                {
                    document.RootElement.GetProperty("lintFindings").GetArrayLength().ShouldBeGreaterThan(0);
                }
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Successful profile writes leave no preflight probes in either staging location.</summary>
    [Fact]
    public async Task MutationPreflightRemovesProbeFilesAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());
            string[] beforeTemp = Directory.GetFiles(Path.GetTempPath(), ".mcpcli-probe-*");
            string created = Path.Combine(directory, "new-result.json");
            (int newExit, string newOutput, string newError) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "first", "--output", created]);
            newExit.ShouldBe(0, newOutput + newError);
            newOutput.ShouldBeEmpty();
            newError.ShouldBeEmpty();
            File.Exists(created).ShouldBeTrue();
            Directory.GetFiles(directory, ".mcpcli-probe-*").ShouldBeEmpty();
            Directory.GetFiles(Path.GetTempPath(), ".mcpcli-probe-*").ShouldBe(beforeTemp);

            (int existingExit, string existingOutput, string existingError) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "second", "--output", created]);
            existingExit.ShouldBe(0, existingOutput + existingError);
            existingOutput.ShouldBeEmpty();
            existingError.ShouldBeEmpty();
            Directory.GetFiles(directory, ".mcpcli-probe-*").ShouldBeEmpty();
            Directory.GetFiles(Path.GetTempPath(), ".mcpcli-probe-*").ShouldBe(beforeTemp);

            if (!OperatingSystem.IsWindows())
            {
                string link = Path.Combine(directory, "result-link");
                File.CreateSymbolicLink(link, created);
                (int linkExit, string linkOutput, string linkError) = await InvokeAsync(store,
                    ["config", "set", "dev", "tenant", "third", "--output", link]);
                linkExit.ShouldBe(0, linkOutput + linkError);
                linkOutput.ShouldBeEmpty();
                linkError.ShouldBeEmpty();
                new FileInfo(link).LinkTarget.ShouldBe(created);
                Directory.GetFiles(Path.GetTempPath(), ".mcpcli-probe-*").ShouldBe(beforeTemp);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Core failures keep their documents despite a bad path, and a valid query probes before submission.</summary>
    [Fact]
    public async Task QueryPreflightRunsAfterNoResultChecksAsync()
    {
        string directory = NewDirectory();
        try
        {
            await using var harness = new QueryCliHarness();
            string bad = Path.Combine(directory, "occupied-directory");
            Directory.CreateDirectory(bad);

            (int unknownExit, string unknown, string unknownError) = await harness.InvokeAsync(
                ["query", "missing.operation", "--payload", "{}", "--output", bad]);
            unknownExit.ShouldBe(2);
            QueryCliHarness.AssertDiagnostics(unknownError);
            AssertErrorJson(unknown,
                """{"error":{"code":"unknown_operation","operation":"missing.operation","suggestions":["lint-fixture.move-item","string-fixture.lookup","lint-fixture.inspect-item"]}}""");

            (int invalidExit, string invalid, string invalidError) = await harness.InvokeAsync(
                ["query", "string-fixture.list-items", "--payload", "{", "--output", bad]);
            invalidExit.ShouldBe(2);
            QueryCliHarness.AssertDiagnostics(invalidError);
            AssertErrorJson(invalid,
                """{"error":{"code":"validation_failed","operation":"string-fixture.list-items","violations":[{"path":"/","message":"The payload must be valid JSON without duplicate properties."}]}}""");

            (int badExit, string failed, string badError) = await harness.InvokeAsync(
                ["query", "string-fixture.list-items", "--payload", "{}", "--output", bad]);
            badExit.ShouldBe(2);
            QueryCliHarness.AssertDiagnostics(badError);
            AssertPreflightError(failed);
            harness.Calls.ShouldBe(0);

            string target = Path.Combine(directory, "query-result.json");
            File.WriteAllText(target, "old result");
            (int successExit, string successOutput, string successError) = await harness.InvokeAsync(
                ["query", "string-fixture.list-items", "--payload", "{}", "--format", "table", "--output", target]);
            successExit.ShouldBe(0, successOutput + successError);
            successOutput.ShouldBeEmpty();
            const string formatNote = "This result is emitted as JSON; no table view is defined.";
            string noteLine = formatNote + Environment.NewLine;
            successError.Split(Environment.NewLine, StringSplitOptions.None).SkipLast(1)
                .Count(line => string.Equals(line, formatNote, StringComparison.Ordinal)).ShouldBe(1, successError);
            successError.Split(formatNote, StringSplitOptions.None).Length.ShouldBe(2);
            QueryCliHarness.AssertDiagnostics(successError.Remove(successError.IndexOf(noteLine, StringComparison.Ordinal), noteLine.Length));
            harness.Calls.ShouldBe(1);
            using JsonDocument document = JsonDocument.Parse(File.ReadAllText(target));
            document.RootElement.GetProperty("operation").GetString().ShouldBe("string-fixture.list-items");
            document.RootElement.GetProperty("document").GetProperty("items").GetArrayLength().ShouldBe(0);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Late Core paging and aggregate validation wins over destination preflight.</summary>
    [Fact]
    public async Task LaterCoreValidationWinsOverBadOutputPathAsync()
    {
        string directory = NewDirectory();
        try
        {
            await using var harness = new QueryCliHarness();
            string bad = Path.Combine(directory, "occupied-directory");
            Directory.CreateDirectory(bad);
            (string[] Arguments, string Expected)[] cases =
            [
                (["query", "string-fixture.list-items", "--payload", "{}", "--page-size", "0"],
                    """{"error":{"code":"validation_failed","operation":"string-fixture.list-items","violations":[{"path":"/pageSize","message":"Page size must be between 1 and 200."}]}}"""),
                (["query", "string-fixture.list-items", "--payload", "{}", "--aggregate-id", "a/b"],
                    """{"error":{"code":"validation_failed","operation":"string-fixture.list-items","violations":[{"path":"/aggregateId","message":"The aggregate identifier does not match the module and Gateway rules."}]}}"""),
                (["send", "routing-fixture.renamed-aggregate", "--payload",
                    $$"""{"aggregate/~id":"{{QueryCliHarness.ItemId}}"}""", "--aggregate-id",
                    "01ARZ3NDEKTSV4RRFFQ69G5FAW", "--tenant", "session-tenant"],
                    """{"error":{"code":"validation_failed","operation":"routing-fixture.renamed-aggregate","violations":[{"path":"/aggregateId","message":"The explicit aggregate identifier disagrees with the payload."}]}}"""),
            ];

            foreach ((string[] arguments, string expected) in cases)
            {
                (int exit, string output, string error) = await harness.InvokeAsync([.. arguments, "--output", bad]);
                exit.ShouldBe(2, output + error);
                QueryCliHarness.AssertDiagnostics(error);
                AssertErrorJson(output, expected);
                harness.Calls.ShouldBe(0);
                Directory.EnumerateFileSystemEntries(bad).ShouldBeEmpty();
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Command lookup and payload failures keep their Core errors ahead of output-path checks.</summary>
    [Fact]
    public async Task SendNoResultErrorsWinOverBadOutputPathAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string bad = Path.Combine(directory, "occupied-directory");
            Directory.CreateDirectory(bad);
            string[] before = Directory.GetFileSystemEntries(directory);

            (int unknownExit, string unknownOutput, string unknownError) = await InvokeAsync(store,
                ["send", "missing.operation", "--payload", "{}", "--output", bad]);
            unknownExit.ShouldBe(2);
            unknownError.ShouldBeEmpty();
            AssertErrorJson(unknownOutput,
                """{"error":{"code":"unknown_operation","operation":"missing.operation","suggestions":["sample.create-item","sample.get-item","sample.rename-item"]}}""");

            (int invalidExit, string invalidOutput, string invalidError) = await InvokeAsync(store,
                ["send", "sample.create-item", "--payload", "{", "--gateway", "http://127.0.0.1:1/",
                    "--issuer", "http://127.0.0.1:18080/realms/hexalith", "--audience", "hexalith-eventstore",
                    "--token-source", TokenSourceKinds.LoopbackToken, "--token", "contract-token", "--output", bad]);
            invalidExit.ShouldBe(2);
            invalidError.ShouldBeEmpty();
            AssertErrorJson(invalidOutput,
                """{"error":{"code":"validation_failed","operation":"sample.create-item","violations":[{"path":"/","message":"The payload must be valid JSON without duplicate properties."}]}}""");

            Directory.GetFileSystemEntries(directory).ShouldBe(before);
            Directory.EnumerateFileSystemEntries(bad).ShouldBeEmpty();
            File.Exists(store.ProfilePath).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A missing system staging directory is rejected before a profile change.</summary>
    [Fact]
    public async Task MissingExistingFileStagingDirectoryPreventsMutationAsync()
    {
        string directory = NewDirectory();
        try
        {
            string target = Path.Combine(directory, "result.json");
            File.WriteAllText(target, "old result");
            var start = new ProcessStartInfo
            {
                FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
            };
            foreach (string name in start.Environment.Keys
                .Where(name => name.StartsWith("EVENTSTORE_", StringComparison.OrdinalIgnoreCase)).ToArray())
            {
                start.Environment.Remove(name);
            }

            start.Environment["MCPCLI_HOME"] = directory;
            start.Environment["TMPDIR"] = Path.Combine(directory, "missing-temp");
            start.Environment["TEMP"] = Path.Combine(directory, "missing-temp");
            start.Environment["TMP"] = Path.Combine(directory, "missing-temp");
            start.ArgumentList.Add(typeof(CliRunner).Assembly.Location);
            foreach (string argument in (string[])["config", "profile", "add", "dev", .. AtomicAddFlags, "--output", target])
            {
                start.ArgumentList.Add(argument);
            }

            using Process process = Process.Start(start).ShouldNotBeNull();
            Task<string> stdout = process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
            Task<string> stderr = process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
            string output = await stdout;
            string error = await stderr;
            await process.WaitForExitAsync(TestContext.Current.CancellationToken);
            process.ExitCode.ShouldBe(2, output + error);
            error.ShouldBeEmpty();
            AssertPreflightError(output);
            File.ReadAllText(target).ShouldBe("old result");
            File.Exists(Path.Combine(directory, ".eventstore", "mcpcli.json")).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Empty lists have no phantom row, and raw descriptions cannot add columns or rows.</summary>
    [Fact]
    public async Task TableCellsKeepOnePhysicalRowAndConfigJsonEscapesAsync()
    {
        string directory = NewDirectory();
        TextWriter original = Console.Out;
        using var output = new StringWriter();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            ResolvedSettings settings = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput(Format: "table")).Settings.ShouldNotBeNull();
            Console.SetOut(output);
            await CliOutput.WriteAsync(new ModulesDocument([]), null, settings,
                TestContext.Current.CancellationToken, "NAME\tOPERATIONS\tDESCRIPTION");
            output.ToString().ShouldBe("NAME\tOPERATIONS\tDESCRIPTION" + Environment.NewLine);

            output.GetStringBuilder().Clear();
            await CliOutput.WriteAsync(new ModulesDocument([new ModuleSummary("sample", "tab\tand\nline\r\\path", 1)]),
                null, settings, TestContext.Current.CancellationToken, "NAME\tOPERATIONS\tDESCRIPTION");
            output.ToString().ShouldBe("NAME\tOPERATIONS\tDESCRIPTION" + Environment.NewLine
                + "sample\t1\ttab\\tand\\nline\\r\\\\path" + Environment.NewLine);

            output.GetStringBuilder().Clear();
            await CliOutput.WriteAsync(new OperationsDocument("sample", []), null, settings,
                TestContext.Current.CancellationToken, "NAME\tKIND\tEXECUTABLE\tREASON\tDESCRIPTION");
            output.ToString().ShouldBe("NAME\tKIND\tEXECUTABLE\tREASON\tDESCRIPTION" + Environment.NewLine);

            output.GetStringBuilder().Clear();
            await CliOutput.WriteAsync(new OperationsDocument("sample",
                [new OperationSummary("sample.operation", "read", "tab\tand\nline\r\\path", false, NonExecutableReasons.Offline)]), null, settings,
                TestContext.Current.CancellationToken, "NAME\tKIND\tEXECUTABLE\tREASON\tDESCRIPTION");
            output.ToString().ShouldBe("NAME\tKIND\tEXECUTABLE\tREASON\tDESCRIPTION" + Environment.NewLine
                + "sample.operation\tread\tfalse\toffline\ttab\\tand\\nline\\r\\\\path" + Environment.NewLine);

            output.GetStringBuilder().Clear();
            await CliOutput.WriteAsync(new { value = "a\\b" }, null, settings,
                TestContext.Current.CancellationToken, "FIELD\tVALUE");
            string row = output.ToString().Split(Environment.NewLine, StringSplitOptions.RemoveEmptyEntries)[1];
            JsonDocument.Parse(row["value\t".Length..]).RootElement.GetString().ShouldBe("a\\b");
        }
        finally
        {
            Console.SetOut(original);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Unusable links, sockets, and proc descriptors fail before creating a profile.</summary>
    [Fact]
    public async Task SpecialTargetsAreClassifiedBeforeMutationAsync()
    {
        Assert.SkipWhen(OperatingSystem.IsWindows(), "Unix file-type fixtures are required.");
        string directory = NewDirectory();
        string socketPath = Path.Combine("/tmp", "mc-" + Guid.NewGuid().ToString("N")[..8]);
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string link = Path.Combine(directory, "unusable-link");
            File.CreateSymbolicLink(link, Path.Combine(directory, "missing-parent", "result.json"));
            using var socket = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified);
            socket.Bind(new UnixDomainSocketEndPoint(socketPath));

            string[] targets = OperatingSystem.IsLinux()
                ? [link, socketPath, "/proc/self/fd/999999"]
                : [link, socketPath];
            foreach (string target in targets)
            {
                (int exit, string output, string error) = await InvokeAsync(store,
                    ["config", "profile", "add", "dev", .. AtomicAddFlags, "--output", target]);
                exit.ShouldBe(2, target + output + error);
                error.ShouldBeEmpty();
                AssertPreflightError(output);
                File.Exists(store.ProfilePath).ShouldBeFalse();
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
            if (File.Exists(socketPath))
            {
                File.Delete(socketPath);
            }
        }
    }

    /// <summary>CLI file output accepts a character device and a live anonymous pipe.</summary>
    [Theory]
    [InlineData("/proc/self/fd")]
    [InlineData("/proc/thread-self/fd")]
    [InlineData(null)]
    public async Task CliAcceptsDeviceAndProcFdPipeAsync(string? fdDirectory)
    {
        Assert.SkipWhen(!OperatingSystem.IsLinux(), "The device and proc-fd fixtures require Linux.");
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (int deviceExit, string deviceOutput, string deviceError) = await InvokeAsync(store,
                ["config", "current", "--output", "/dev/null"]);
            deviceExit.ShouldBe(0, deviceOutput + deviceError);
            deviceOutput.ShouldBeEmpty();
            deviceError.ShouldBeEmpty();

            store.Add("dev", TestProfile());
            (int mutationExit, string mutationOutput, string mutationError) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "device", "--output", "/dev/null"]);
            mutationExit.ShouldBe(0, mutationOutput + mutationError);
            mutationOutput.ShouldBeEmpty();
            mutationError.ShouldBeEmpty();
            store.Read().Profiles["dev"].Tenant.ShouldBe("device");

            for (int index = 0; index < 2; index++)
            {
                using var server = new AnonymousPipeServerStream(PipeDirection.Out, HandleInheritability.None);
                using var client = new AnonymousPipeClientStream(PipeDirection.In, server.ClientSafePipeHandle);
                string directoryPath = fdDirectory ?? $"/proc/{Environment.ProcessId}/task/{Environment.ProcessId}/fd";
                string path = $"{directoryPath}/{server.SafePipeHandle.DangerousGetHandle().ToInt64()}";
                string[] arguments = index == 0
                    ? ["config", "current", "--output", path]
                    : ["config", "set", "dev", "tenant", "pipe", "--output", path];
                (int pipeExit, string pipeOutput, string pipeError) = await InvokeAsync(store, arguments);
                pipeExit.ShouldBe(0, pipeOutput + pipeError);
                pipeOutput.ShouldBeEmpty();
                pipeError.ShouldBeEmpty();
                server.Dispose();
                using var reader = new StreamReader(client);
                using JsonDocument result = JsonDocument.Parse(
                    await reader.ReadToEndAsync(TestContext.Current.CancellationToken));
                if (index == 0)
                {
                    result.RootElement.GetProperty("format").GetString().ShouldBe("json");
                }
                else
                {
                    result.RootElement.GetProperty("field").GetString().ShouldBe("tenant");
                    store.Read().Profiles["dev"].Tenant.ShouldBe("pipe");
                }
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A FIFO with owner-denied write access fails, while one with write access needs no reader at preflight.</summary>
    [Fact]
    public async Task FifoPreflightChecksAccessWithoutWaitingForReaderAsync()
    {
        if (!OperatingSystem.IsLinux())
        {
            Assert.Skip("The FIFO fixture uses the Linux mkfifo utility.");
            return;
        }
        Assert.SkipWhen(Environment.IsPrivilegedProcess,
            "Root can bypass the owner-denied FIFO fixture and block opening it without a reader.");
        string directory = NewDirectory();
        try
        {
            string fifo = Path.Combine(directory, "result-fifo");
            using (Process created = Process.Start(new ProcessStartInfo("mkfifo")
            {
                ArgumentList = { fifo },
                UseShellExecute = false,
            }).ShouldNotBeNull())
            {
                await created.WaitForExitAsync(TestContext.Current.CancellationToken);
                created.ExitCode.ShouldBe(0);
            }

            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.SetUnixFileMode(fifo, UnixFileMode.OtherWrite);
            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. AtomicAddFlags, "--output", fifo]);
            exit.ShouldBe(2, output + error);
            error.ShouldBeEmpty();
            AssertPreflightError(output);
            File.Exists(store.ProfilePath).ShouldBeFalse();

            File.SetUnixFileMode(fifo, UnixFileMode.UserWrite);
            CliOutput.Preflight(fifo);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Existing-file and new-file permission failures are caught before profile mutation.</summary>
    [Fact]
    public async Task DeniedRegularAndNewFileParentPreventMutationAsync()
    {
        if (OperatingSystem.IsWindows())
        {
            Assert.Skip("Unix file modes are required for this fixture.");
            return;
        }

        string directory = NewDirectory();
        string parent = Path.Combine(directory, "no-write-parent");
        Directory.CreateDirectory(parent);
        string existing = Path.Combine(directory, "read-only-result.json");
        File.WriteAllText(existing, "old result");
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.SetUnixFileMode(existing, UnixFileMode.UserRead);
            File.SetUnixFileMode(parent, UnixFileMode.UserRead | UnixFileMode.UserExecute);
            string[] targets = Environment.IsPrivilegedProcess
                ? [existing]
                : [existing, Path.Combine(parent, "new-result.json")];
            foreach (string target in targets)
            {
                (int exit, string output, string error) = await InvokeAsync(store,
                    ["config", "profile", "add", "dev", .. AtomicAddFlags, "--output", target]);
                exit.ShouldBe(2, target + output + error);
                error.ShouldBeEmpty();
                AssertPreflightError(output);
                File.Exists(store.ProfilePath).ShouldBeFalse();
            }

            File.ReadAllText(existing).ShouldBe("old result");
        }
        finally
        {
            File.SetUnixFileMode(existing, UnixFileMode.UserRead | UnixFileMode.UserWrite);
            File.SetUnixFileMode(parent, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A Windows read-only result file prevents profile mutation and is reset before fixture cleanup.</summary>
    [Fact]
    public async Task WindowsReadOnlyExistingOutputPreventsProfileMutationAsync()
    {
        if (!OperatingSystem.IsWindows())
        {
            Assert.Skip("Windows file attributes are required for this fixture.");
            return;
        }

        string directory = NewDirectory();
        string target = Path.Combine(directory, "read-only-result.json");
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());
            byte[] before = File.ReadAllBytes(store.ProfilePath);
            File.WriteAllText(target, "old result");
            File.SetAttributes(target, FileAttributes.ReadOnly);

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "operator", "--output", target]);
            exit.ShouldBe(2, output + error);
            error.ShouldBeEmpty();
            AssertPreflightError(output);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            File.ReadAllText(target).ShouldBe("old result");
        }
        finally
        {
            if (File.Exists(target))
            {
                File.SetAttributes(target, FileAttributes.Normal);
            }

            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An ACL-denied Windows target is never mistaken for a missing result file.</summary>
    [Fact]
    [SupportedOSPlatform("windows")]
    public async Task WindowsInaccessibleExistingOutputPreventsProfileMutationAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows ACLs are required for this fixture.");
        string directory = NewDirectory();
        string target = Path.Combine(directory, "inaccessible-result.json");
        var file = new FileInfo(target);
        FileSecurity? originalAcl = null;
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());
            byte[] before = File.ReadAllBytes(store.ProfilePath);
            File.WriteAllText(target, "old result");

            originalAcl = file.GetAccessControl();
            FileSecurity denied = file.GetAccessControl();
            SecurityIdentifier user = WindowsIdentity.GetCurrent().User.ShouldNotBeNull();
            denied.AddAccessRule(new FileSystemAccessRule(user,
                FileSystemRights.ReadAttributes | FileSystemRights.ReadData | FileSystemRights.WriteData, AccessControlType.Deny));
            file.SetAccessControl(denied);
            // Attribute lookup can succeed through FindFirstFile despite ReadAttributes denial.
            // Verify the actual read/write access used by preflight is denied instead.
            Should.Throw<UnauthorizedAccessException>(() =>
            {
                using (new FileStream(target, FileMode.Open, FileAccess.ReadWrite, FileShare.Read))
                {
                }
            });

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "operator", "--output", target]);
            exit.ShouldBe(2, output + error);
            error.ShouldBeEmpty();
            AssertPreflightError(output);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);

            RestoreFileAcl(file, originalAcl);
            originalAcl = null;
            File.ReadAllText(target).ShouldBe("old result");
        }
        finally
        {
            if (originalAcl is not null)
            {
                RestoreFileAcl(file, originalAcl);
            }

            Directory.Delete(directory, recursive: true);
        }
    }

    [SupportedOSPlatform("windows")]
    private static void RestoreFileAcl(FileInfo file, FileSecurity original)
    {
        var restored = new FileSecurity();
        restored.SetSecurityDescriptorBinaryForm(original.GetSecurityDescriptorBinaryForm(), AccessControlSections.Access);
        file.SetAccessControl(restored);
    }

    /// <summary>The current build's executable uses the checked parser rather than invoking a raw parse.</summary>
    [Fact]
    public async Task CurrentExecutableRejectsMalformedInputAsync()
    {
        var start = new ProcessStartInfo
        {
            FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        start.ArgumentList.Add(typeof(CliRunner).Assembly.Location);
        start.ArgumentList.Add("--version");
        start.ArgumentList.Add("--bogus-secret");
        using Process process = Process.Start(start).ShouldNotBeNull();
        Task<string> stdout = process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
        Task<string> stderr = process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
        string output = await stdout;
        string error = await stderr;
        await process.WaitForExitAsync(TestContext.Current.CancellationToken);
        process.ExitCode.ShouldBe(2, output + error);
        error.ShouldBeEmpty();
        output.ShouldNotContain("bogus-secret");
        AssertInvalidArguments(output, ScanMessage, "arguments");
    }

    private static async Task<(int Exit, string Output, string Error)> InvokeAsync(ProfileStore store, string[] arguments,
        Func<IReadOnlyList<Assembly>>? manifest = null)
    {
        TextWriter originalOut = Console.Out;
        TextWriter originalError = Console.Error;
        using var output = new StringWriter();
        using var error = new StringWriter();
        try
        {
            Console.SetOut(output);
            Console.SetError(error);
            int exit = await new CliRunner(store, manifest ?? (() => SampleManifest), _ => null)
                .InvokeAsync(arguments, TestContext.Current.CancellationToken);
            return (exit, output.ToString(), error.ToString());
        }
        finally
        {
            Console.SetOut(originalOut);
            Console.SetError(originalError);
        }
    }

    /// <summary>A sharing conflict is refused before the profile or result file changes.</summary>
    [Fact]
    public async Task ExistingOutputSharingConflictPreventsProfileMutationAsync()
    {
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", TestProfile());
            byte[] profileBefore = File.ReadAllBytes(store.ProfilePath);
            string target = Path.Combine(directory, "locked-result.json");
            File.WriteAllText(target, "old result");

            using (new FileStream(target, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            {
                (int exit, string output, string error) = await InvokeAsync(store,
                    ["config", "set", "dev", "tenant", "locked", "--output", target]);
                exit.ShouldBe(2, output + error);
                AssertPreflightError(output);
                error.ShouldBeEmpty();
                File.ReadAllBytes(store.ProfilePath).ShouldBe(profileBefore);
            }

            File.ReadAllText(target).ShouldBe("old result");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    private static void AssertInvalidArguments(string output, string message, string argument)
        => AssertErrorJson(output, JsonSerializer.Serialize(new
        {
            error = new { code = "invalid_arguments", message, argument },
        }));

    private static void AssertPreflightError(string output)
        => AssertErrorJson(output,
            """{"error":{"code":"internal_error","message":"The result destination cannot be written; no request was sent."}}""");

    private static void AssertProfileStoreConflictError(string output)
        => AssertErrorJson(output,
            """{"error":{"code":"internal_error","message":"The result destination belongs to the profile store."}}""");

    /// <summary>Every result-writing CLI verb refuses the profile store, lock, and temporary files across all alias forms.</summary>
    [Theory]
    [InlineData("profile")]
    [InlineData("lock")]
    [InlineData("temporary")]
    [InlineData("missing-temporary")]
    [InlineData("file-symlink-profile")]
    [InlineData("file-symlink-lock")]
    [InlineData("file-symlink-temporary")]
    [InlineData("file-symlink-missing-temporary")]
    [InlineData("parent-symlink-profile")]
    [InlineData("parent-symlink-lock")]
    [InlineData("parent-symlink-temporary")]
    [InlineData("parent-symlink-missing-temporary")]
    [InlineData("hardlink-profile")]
    [InlineData("hardlink-lock")]
    [InlineData("hardlink-temporary")]
    [InlineData("missing-temporary-case-variant")]
    public async Task AllResultWritingVerbsProtectProfileStoreAcrossAliasesAsync(string target)
    {
        Assert.SkipWhen(OperatingSystem.IsWindows() && target.Contains("symlink", StringComparison.Ordinal),
            "Symlink fixtures require Unix symlink creation.");
        Assert.SkipWhen(OperatingSystem.IsFreeBSD() && target == "missing-temporary-case-variant",
            "The case-variant reservation is supported on Linux, macOS, and Windows.");
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-profile-token";
            string offlineRoot = Path.Combine(directory, "offline-case");
            Directory.CreateDirectory(offlineRoot);
            var offlineStore = new ProfileStore(Path.Combine(offlineRoot, "store", "mcpcli.json"));
            offlineStore.Add("dev", LoopbackTestProfile(secretToken));
            offlineStore.Set("dev", "tenant", "acme");
            offlineStore.Add("other", OtherProfile());

            byte[] offlineProfileBytes = File.ReadAllBytes(offlineStore.ProfilePath);
            string offlinePermissions = CaptureProfilePermissions(offlineStore.ProfilePath);
            string offlineTemporary = offlineStore.ProfilePath + ".tmp-0123456789abcdef0123456789abcdef";
            string offlineDestination = await PrepareProfileAliasAsync(offlineRoot, offlineStore, offlineTemporary, target);
            bool missingTarget = target.Contains("missing-temporary", StringComparison.Ordinal);
            string offlineCheckPath = missingTarget ? offlineTemporary : offlineDestination;
            byte[]? offlineTargetBytes = missingTarget ? null : File.ReadAllBytes(offlineCheckPath);

            (string[] Arguments, Assembly[] Manifest)[] discoveryVerbs =
            [
                (["modules"], SampleManifest),
                (["modules", "--format", "table"], SampleManifest),
                (["operations", "sample"], SampleManifest),
                (["operations", "sample", "--format", "table"], SampleManifest),
                (["describe", "sample.get-item"], SampleManifest),
                (["describe", "sample.get-item", "--format", "table"], SampleManifest),
                (["describe", "lint-fixture.inspect-hollow", "--lint"], [typeof(global::Catalog.Lint.Contracts.Module).Assembly]),
            ];

            foreach ((string[] arguments, Assembly[] manifest) in discoveryVerbs)
            {
                (int exit, string output, string error) = await InvokeAsync(offlineStore, [.. arguments, "--output", offlineDestination], () => manifest);
                exit.ShouldBe(2, $"{target} / {string.Join(' ', arguments)}: {output}{error}");
                error.ShouldBeEmpty();
                output.ShouldNotContain(secretToken);
                output.ShouldNotContain(offlineStore.ProfilePath);
                AssertProfileStoreConflictError(output);
                AssertProfileAndTargetIntact(offlineStore.ProfilePath, offlineProfileBytes, offlinePermissions,
                    offlineCheckPath, offlineTargetBytes, secretToken, expectedActiveProfile: null);
            }

            if (target == "missing-temporary-case-variant")
            {
                File.Exists(offlineDestination).ShouldBeFalse();
            }

            string storeDirectory = Path.Combine(directory, "store");
            var store = new ProfileStore(Path.Combine(storeDirectory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-0123456789abcdef0123456789abcdef";
            string destination = await PrepareProfileAliasAsync(directory, store, temporary, target);
            string checkPath = missingTarget ? temporary : destination;
            byte[]? originalTargetBytes = missingTarget ? null : File.ReadAllBytes(checkPath);

            const string inlineSecret = "inline-s3cret-add-token";
            (string[] Arguments, Assembly[] Manifest, bool Preflighted)[] localVerbs =
            [
                (["config", "current"], SampleManifest, false),
                (["config", "current", "--format", "table"], SampleManifest, false),
                (["config", "profile", "list"], SampleManifest, false),
                (["config", "profile", "list", "--format", "table"], SampleManifest, false),
                (["config", "profile", "add", "added", .. LoopbackAddFlags(), "--token", inlineSecret], SampleManifest, true),
                (["config", "profile", "add", "added", .. LoopbackAddFlags(), "--token-input", "stdin"], SampleManifest, true),
                (["config", "profile", "rotate-token", "dev", "--token-input", "stdin"], SampleManifest, true),
                (["config", "profile", "remove", "dev"], SampleManifest, true),
                (["config", "use", "other"], SampleManifest, true),
                (["config", "use", "--clear"], SampleManifest, true),
                (["config", "set", "dev", "tenant", "changed"], SampleManifest, true),
                (["config", "set", "dev", "tenant", "--clear"], SampleManifest, true),
            ];

            foreach ((string[] arguments, Assembly[] manifest, bool preflighted) in localVerbs)
            {
                (int exit, string output, string error) = await InvokeAsync(store, [.. arguments, "--output", destination], () => manifest);
                exit.ShouldBe(2, $"{target} / {string.Join(' ', arguments)}: {output}{error}");
                if (arguments[0] is "modules" or "operations" or "describe")
                {
                    AssertMetadataOnlyStderr(error, secretToken, inlineSecret);
                }
                else
                {
                    error.ShouldBeEmpty();
                }

                output.ShouldNotContain(secretToken);
                output.ShouldNotContain(inlineSecret);
                output.ShouldNotContain(store.ProfilePath);
                if (preflighted)
                {
                    AssertPreflightError(output);
                }
                else
                {
                    AssertProfileStoreConflictError(output);
                }

                AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                    checkPath, originalTargetBytes, secretToken);
            }

            await using var queryHarness = new QueryCliHarness();
            (int queryExit, string queryOutput, string queryError) = await queryHarness.InvokeAsync(
                ["query", "string-fixture.list-items", "--payload", "{}",
                    "--format", "table", "--output", destination],
                store: store);
            queryExit.ShouldBe(2, queryOutput + queryError);
            QueryCliHarness.AssertDiagnostics(queryError);
            queryError.ShouldNotContain("This result is emitted as JSON; no table view is defined.");
            queryOutput.ShouldNotContain(secretToken);
            queryOutput.ShouldNotContain(store.ProfilePath);
            AssertPreflightError(queryOutput);
            queryHarness.Calls.ShouldBe(0);
            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                checkPath, originalTargetBytes, secretToken);

            await using var commandHarness = new QueryCliHarness(commandResponse: true);
            (int sendExit, string sendOutput, string sendError) = await commandHarness.InvokeAsync(
                ["send", "routing-fixture.renamed-aggregate", "--payload",
                    $$"""{"aggregate/~id":"{{QueryCliHarness.ItemId}}"}""", "--tenant", "session-tenant",
                    "--format", "table", "--output", destination],
                store: store);
            sendExit.ShouldBe(2, sendOutput + sendError);
            QueryCliHarness.AssertDiagnostics(sendError);
            sendError.ShouldNotContain("This result is emitted as JSON; no table view is defined.");
            sendOutput.ShouldNotContain(secretToken);
            sendOutput.ShouldNotContain(store.ProfilePath);
            AssertPreflightError(sendOutput);
            commandHarness.Calls.ShouldBe(0);
            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                checkPath, originalTargetBytes, secretToken);
            if (target == "missing-temporary-case-variant")
            {
                File.Exists(destination).ShouldBeFalse();
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An isolated MCPCLI_HOME subprocess refuses profile, lock, and temporary aliases before mutating or reading stdin.</summary>
    [Theory]
    [InlineData("direct-profile")]
    [InlineData("direct-lock")]
    [InlineData("direct-temporary")]
    [InlineData("direct-missing-temporary")]
    [InlineData("symlink-profile")]
    [InlineData("symlink-lock")]
    [InlineData("symlink-temporary")]
    [InlineData("hardlink-profile")]
    [InlineData("hardlink-lock")]
    [InlineData("hardlink-temporary")]
    public async Task IsolatedMcpCliHomeSubprocessRefusesProfileCollisionsAndNeverReadsStdinAsync(string aliasKind)
    {
        Assert.SkipWhen(OperatingSystem.IsWindows() && aliasKind.StartsWith("symlink-", StringComparison.Ordinal),
            "Symlink fixtures require Unix symlink creation.");
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-subprocess-token";
            string profileHome = Path.Combine(directory, "home");
            string profilePath = Path.Combine(profileHome, ".eventstore", "mcpcli.json");
            var store = new ProfileStore(profilePath);
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] originalProfileBytes = File.ReadAllBytes(profilePath);
            string originalPermissions = CaptureProfilePermissions(profilePath);
            string temporary = profilePath + ".tmp-0123456789abcdef0123456789abcdef";
            bool missingTarget = aliasKind == "direct-missing-temporary";
            if (aliasKind is "direct-temporary" or "symlink-temporary" or "hardlink-temporary")
            {
                File.WriteAllText(temporary, "active subprocess transaction");
            }

            string underlying = aliasKind switch
            {
                var kind when kind.EndsWith("-lock", StringComparison.Ordinal) => profilePath + ".lock",
                var kind when kind.EndsWith("-temporary", StringComparison.Ordinal) => temporary,
                _ => profilePath,
            };
            string destination = aliasKind switch
            {
                var kind when kind.StartsWith("direct-", StringComparison.Ordinal) => underlying,
                var kind when kind.StartsWith("symlink-", StringComparison.Ordinal) => Path.Combine(directory, "profile-link"),
                _ => Path.Combine(directory, "profile-hardlink"),
            };
            if (aliasKind.StartsWith("symlink-", StringComparison.Ordinal))
            {
                File.CreateSymbolicLink(destination, underlying);
            }
            else if (aliasKind.StartsWith("hardlink-", StringComparison.Ordinal))
            {
                await CreateHardLinkAsync(destination, underlying);
            }

            byte[]? originalTargetBytes = missingTarget ? null : File.ReadAllBytes(underlying);

            (string[] Arguments, bool Preflighted, bool KeepStdinOpen)[] invocations =
            [
                (["config", "set", "dev", "tenant", "hacked", "--output", destination], true, false),
                (["config", "current", "--output", destination], false, false),
                (["config", "profile", "list", "--output", destination], false, false),
                (["config", "profile", "add", "added", .. LoopbackAddFlags(), "--token-input", "stdin", "--output", destination], true, true),
                (["config", "profile", "rotate-token", "dev", "--token-input", "stdin", "--output", destination], true, true),
            ];

            foreach ((string[] arguments, bool preflighted, bool keepStdinOpen) in invocations)
            {
                (int exit, string output, string error) = await RunCliSubprocessAsync(profileHome, arguments, keepStdinOpen);
                exit.ShouldBe(2, $"{aliasKind} / {string.Join(' ', arguments)}: {output}{error}");
                error.ShouldBeEmpty();
                output.ShouldNotContain(secretToken);
                output.ShouldNotContain(profilePath);
                if (preflighted)
                {
                    AssertPreflightError(output);
                }
                else
                {
                    AssertProfileStoreConflictError(output);
                }

                AssertProfileAndTargetIntact(profilePath, originalProfileBytes, originalPermissions,
                    underlying, originalTargetBytes, secretToken);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A single-link temporary profile file cannot be overwritten through Linux /proc fd aliases.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task SingleLinkTemporaryFileCannotBeOverwrittenViaProcFdAsync(bool unlinkAlias)
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "Linux /proc descriptor paths are required.");
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-procfd-token";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-0123456789abcdef0123456789abcdef";
            File.WriteAllText(temporary, "single-link transaction payload");
            byte[] originalTemporaryBytes = File.ReadAllBytes(temporary);
            var identity = OutputFileType.FileIdentity(temporary).ShouldNotBeNull();
            identity.Links.ShouldBe(1UL);

            string openPath = temporary;
            if (unlinkAlias)
            {
                string outside = Path.Combine(directory, "outside");
                Directory.CreateDirectory(outside);
                openPath = Path.Combine(outside, "output-link");
                await CreateHardLinkAsync(openPath, temporary);
            }

            using FileStream openTemporary = new(openPath, FileMode.Open, FileAccess.ReadWrite, FileShare.ReadWrite);
            if (unlinkAlias)
            {
                File.Delete(openPath);
                OutputFileType.FileIdentity(temporary).ShouldNotBeNull().Links.ShouldBe(1UL);
            }

            long fd = openTemporary.SafeFileHandle.DangerousGetHandle().ToInt64();
            string[] fdPaths =
            [
                $"/proc/{Environment.ProcessId}/fd/{fd}",
                $"/proc/self/fd/{fd}",
                $"/proc/{Environment.ProcessId}/task/{Environment.ProcessId}/fd/{fd}",
                $"/proc/thread-self/fd/{fd}",
            ];
            foreach (string fdPath in fdPaths)
            {
                (int currentExit, string currentOutput, string currentError) = await InvokeAsync(store,
                    ["config", "current", "--output", fdPath]);
                currentExit.ShouldBe(2, currentOutput + currentError);
                currentError.ShouldBeEmpty();
                AssertProfileStoreConflictError(currentOutput);

                (int setExit, string setOutput, string setError) = await InvokeAsync(store,
                    ["config", "set", "dev", "tenant", "changed", "--output", fdPath]);
                setExit.ShouldBe(2, setOutput + setError);
                setError.ShouldBeEmpty();
                AssertPreflightError(setOutput);

                AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                    temporary, originalTemporaryBytes, secretToken);
                if (unlinkAlias)
                {
                    File.Exists(openPath).ShouldBeFalse();
                    File.Exists(openPath + " (deleted)").ShouldBeFalse();
                }
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A single-link temporary profile file cannot be overwritten via a macOS case-variant path.</summary>
    [Fact]
    public async Task SingleLinkTemporaryFileCannotBeOverwrittenViaMacOsCaseVariantAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsMacOS(), "macOS case-insensitive filesystem check is required.");
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-macos-token";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-abc";
            File.WriteAllText(temporary, "single-link transaction payload");
            byte[] originalTemporaryBytes = File.ReadAllBytes(temporary);
            string caseVariant = Path.Combine(directory, "MCPCLI.JSON.TMP-ABC");
            Assert.SkipUnless(File.Exists(caseVariant), "Case-insensitive volume is required.");

            (int currentExit, string currentOutput, string currentError) = await InvokeAsync(store,
                ["config", "current", "--output", caseVariant]);
            currentExit.ShouldBe(2, currentOutput + currentError);
            currentError.ShouldBeEmpty();
            AssertProfileStoreConflictError(currentOutput);

            (int setExit, string setOutput, string setError) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "changed", "--output", caseVariant]);
            setExit.ShouldBe(2, setOutput + setError);
            setError.ShouldBeEmpty();
            AssertPreflightError(setOutput);

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                temporary, originalTemporaryBytes, secretToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Windows comparison path normalization strips extended-length, device, ADS, and non-verbatim trailing dots/spaces.</summary>
    [Theory]
    [InlineData(@"\\?\C:\Users\dev\.eventstore\mcpcli.json", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"\\?\C:\Users\dev\.eventstore\mcpcli.json.lock", @"C:\Users\dev\.eventstore\mcpcli.json.lock")]
    [InlineData(@"\\?\C:\Users\dev\.eventstore\mcpcli.json.tmp-abc", @"C:\Users\dev\.eventstore\mcpcli.json.tmp-abc")]
    [InlineData(@"\\?\UNC\server\share\.eventstore\mcpcli.json", @"\\server\share\.eventstore\mcpcli.json")]
    [InlineData(@"\\?\unc\server\share\.eventstore\mcpcli.json", @"\\server\share\.eventstore\mcpcli.json")]
    [InlineData(@"\\.\C:\Users\dev\.eventstore\mcpcli.json", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"\\.\UNC\server\share\.eventstore\mcpcli.json", @"\\server\share\.eventstore\mcpcli.json")]
    [InlineData(@"//?/C:/Users/dev/.eventstore/mcpcli.json", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"//?/UNC/server/share/.eventstore/mcpcli.json", @"\\server\share\.eventstore\mcpcli.json")]
    [InlineData(@"//./C:/Users/dev/.eventstore/mcpcli.json", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"//./UNC/server/share/.eventstore/mcpcli.json", @"\\server\share\.eventstore\mcpcli.json")]
    [InlineData(@"\\?\C:\Users\dev\.eventstore\mcpcli.json.", @"C:\Users\dev\.eventstore\mcpcli.json.")]
    [InlineData(@"\\?\C:\Users\dev\.eventstore\mcpcli.json ", @"C:\Users\dev\.eventstore\mcpcli.json ")]
    [InlineData(@"C:\Users\dev\.eventstore\mcpcli.json.", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"C:\Users\dev\.eventstore\mcpcli.json . ", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"C:\Users\dev.\.eventstore \mcpcli.json. ", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"C:/Users/dev ./.eventstore./mcpcli.json.", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"C:\Users\dev\.eventstore\mcpcli.json::$DATA", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"C:\Users\dev\.eventstore\mcpcli.json:stream", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"C:\Users\dev\.eventstore\mcpcli.json. :$DATA", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"\\?\C:\Users\dev\.eventstore\mcpcli.json::$DATA", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"\\?\C:\Users\dev\.eventstore\mcpcli.json:stream", @"C:\Users\dev\.eventstore\mcpcli.json")]
    [InlineData(@"C:\Users\dev\.eventstore\mcpcli.json.lock:ads", @"C:\Users\dev\.eventstore\mcpcli.json.lock")]
    [InlineData(@"C:\Users\dev\.eventstore\mcpcli.json.tmp-abc::$DATA", @"C:\Users\dev\.eventstore\mcpcli.json.tmp-abc")]
    [InlineData("C:mcpcli.json", "C:mcpcli.json")]
    [InlineData("C:mcpcli.json:stream", "C:mcpcli.json")]
    [InlineData("C:mcpcli.json.tmp-abc::$DATA", "C:mcpcli.json.tmp-abc")]
    [InlineData("C:", "C:")]
    public void WindowsComparisonPathNormalizesExtendedLengthAndTrailingDotsSpaces(string input, string expected)
        => CliOutput.NormalizeWindowsComparisonPath(input).ShouldBe(expected);

    /// <summary>Windows extended-length and trailing-dot/space missing paths cannot alias profile transaction files.</summary>
    [Fact]
    public async Task WindowsExtendedLengthAndTrailingSpaceMissingTargetsCannotAliasProfileAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows path normalization is required.");
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] candidates =
            [
                @"\\?\" + store.ProfilePath,
                @"\\?\" + store.ProfilePath + ".lock",
                @"\\?\" + store.ProfilePath + ".tmp-abc",
                @"\\.\" + store.ProfilePath,
                "//?/" + (store.ProfilePath + ".lock").Replace('\\', '/'),
                "//./" + (store.ProfilePath + ".tmp-abc").Replace('\\', '/'),
                directory + @" .\mcpcli.json",
                store.ProfilePath + ":stream",
                store.ProfilePath + ".lock::$DATA",
                store.ProfilePath + ".tmp-abc:stream",
                store.ProfilePath + " ",
                store.ProfilePath + ".lock.",
                store.ProfilePath + ".tmp-abc ",
            ];

            foreach (string candidate in candidates)
            {
                (int addExit, string addOutput, string addError) = await InvokeAsync(store,
                    ["config", "profile", "add", "dev", .. AtomicAddFlags, "--output", candidate]);
                addExit.ShouldBe(2, candidate + addOutput + addError);
                addError.ShouldBeEmpty();
                AssertPreflightError(addOutput);

                (int modulesExit, string modulesOutput, string modulesError) = await InvokeAsync(store,
                    ["modules", "--output", candidate]);
                modulesExit.ShouldBe(2, candidate + modulesOutput + modulesError);
                modulesError.ShouldBeEmpty();
                AssertProfileStoreConflictError(modulesOutput);

                File.Exists(store.ProfilePath).ShouldBeFalse();
                File.Exists(store.ProfilePath + ".lock").ShouldBeFalse();
            }

            string extendedProfile = @"\\?\" + store.ProfilePath;
            foreach (string plainTarget in new[]
                {
                    store.ProfilePath,
                    store.ProfilePath + ".lock",
                    store.ProfilePath + ".tmp-abc",
                })
            {
                var reversedProfile = Should.Throw<OutputPreflightException>(() =>
                    CliOutput.Preflight(plainTarget, extendedProfile));
                reversedProfile.InnerException.ShouldBeOfType<ProfileOutputConflictException>();
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Windows preserves exact transaction suffixes and the parent of single-letter stream paths.</summary>
    [Theory]
    [InlineData("mcpcli.json.", ".lock")]
    [InlineData("mcpcli.json.", ".tmp-missing")]
    [InlineData("mcpcli.json ", ".lock")]
    [InlineData("mcpcli.json ", ".tmp-missing")]
    [InlineData("d", ":unused-stream")]
    public async Task WindowsExplicitProfileFileNamesRetainTransactionAndStreamProtectionAsync(string leaf, string suffix)
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows file-name and stream semantics are required.");
        string directory = NewDirectory();
        string previous = Directory.GetCurrentDirectory();
        try
        {
            const string token = "s3cret-explicit-path-token";
            var store = new ProfileStore(Path.Combine(directory, leaf));
            store.Add("dev", LoopbackTestProfile(token));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());
            string target = store.ProfilePath + suffix;
            byte[] profileBytes = File.ReadAllBytes(store.ProfilePath);
            string permissions = CaptureProfilePermissions(store.ProfilePath);
            byte[]? targetBytes = File.Exists(target) ? File.ReadAllBytes(target) : null;
            bool stream = suffix.StartsWith(':');
            Directory.SetCurrentDirectory(directory);
            string[] candidates = stream ? [target, target[..2] + leaf + suffix] : [target];
            foreach (string candidate in candidates)
            {
                (int exit, string output, string error) = await InvokeAsync(store, ["config", "current", "--output", candidate]);
                exit.ShouldBe(2, output + error);
                AssertProfileStoreConflictError(output);
                error.ShouldBeEmpty();
                (exit, output, error) = await InvokeAsync(store,
                    ["config", "set", "dev", "tenant", "changed", "--output", candidate]);
                exit.ShouldBe(2, output + error);
                AssertPreflightError(output);
                error.ShouldBeEmpty();
                AssertProfileAndTargetIntact(store.ProfilePath, profileBytes, permissions, target, targetBytes, token);
            }
        }
        finally
        {
            Directory.SetCurrentDirectory(previous);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Drive-relative and root-relative aliases use the child's current drive and directory.</summary>
    [Fact]
    public async Task WindowsPartiallyQualifiedOutputProtectsProfileFilesAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows drive-relative paths are required.");
        string directory = NewDirectory();
        try
        {
            const string token = "s3cret-relative-token";
            string home = Path.Combine(directory, "home");
            string parent = Path.Combine(home, ".eventstore");
            var store = new ProfileStore(Path.Combine(parent, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(token));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());
            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);

            foreach (string suffix in new[] { "", ".lock", ".tmp-missing" })
            {
                string target = store.ProfilePath + suffix;
                byte[]? originalTargetBytes = File.Exists(target) ? File.ReadAllBytes(target) : null;
                foreach (string alias in new[] { target[..2] + Path.GetFileName(target), target[2..] })
                {
                    (int exit, string output, string error) = await RunCliSubprocessAsync(home,
                        ["config", "current", "--output", alias], workingDirectory: parent);
                    exit.ShouldBe(2, output + error);
                    AssertProfileStoreConflictError(output);
                    error.ShouldBeEmpty();

                    (exit, output, error) = await RunCliSubprocessAsync(home,
                        ["config", "set", "dev", "tenant", "changed", "--output", alias], workingDirectory: parent);
                    exit.ShouldBe(2, output + error);
                    AssertPreflightError(output);
                    error.ShouldBeEmpty();
                    AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                        target, originalTargetBytes, token);
                }
            }

            string ordinary = Path.Combine(parent, "ordinary.json");
            foreach (string alias in new[] { ordinary[..2] + Path.GetFileName(ordinary), ordinary[2..] })
            {
                (int exit, string output, string error) = await RunCliSubprocessAsync(home,
                    ["config", "current", "--output", alias], workingDirectory: parent);
                exit.ShouldBe(0, output + error);
                output.ShouldBeEmpty();
                error.ShouldBeEmpty();
                using JsonDocument result = JsonDocument.Parse(File.ReadAllText(ordinary));
                result.RootElement.GetProperty("profile").GetString().ShouldBe("dev");
                File.Delete(ordinary);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Missing alternate streams still inherit the identity of a hard-linked profile file.</summary>
    [Fact]
    public async Task WindowsMissingAlternateDataStreamOnHardLinkIsProtectedAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "NTFS alternate data streams are required.");
        string directory = NewDirectory();
        try
        {
            const string token = "s3cret-stream-token";
            var store = CreateOutputProtectionProfile(Path.Combine(directory, "store", "mcpcli.json"), token);
            byte[] bytes = File.ReadAllBytes(store.ProfilePath);
            string permissions = CaptureProfilePermissions(store.ProfilePath);
            string alias = Path.Combine(directory, "alias");
            await CreateHardLinkAsync(alias, store.ProfilePath);
            string stream = alias + ":unwritten";
            foreach (string outputPath in new[] { stream, @"\\?\" + stream })
            {
                OutputFileType.Inspect(outputPath).Kind.ShouldBe(OutputTargetKind.Missing);
                (int exit, string output, string error) = await InvokeAsync(store,
                    ["config", "set", "dev", "tenant", "changed", "--output", outputPath]);
                exit.ShouldBe(2, output + error);
                AssertPreflightError(output);
                error.ShouldBeEmpty();

                (exit, output, error) = await InvokeAsync(store, ["config", "current", "--output", outputPath]);
                exit.ShouldBe(2, output + error);
                AssertProfileStoreConflictError(output);
                error.ShouldBeEmpty();
                OutputFileType.Inspect(outputPath).Kind.ShouldBe(OutputTargetKind.Missing);
                AssertProfileAndTargetIntact(store.ProfilePath, bytes, permissions, alias, bytes, token);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Profile path matching resolves only the parent directory symlink and safely handles root parents.</summary>
    [Fact]
    public async Task ProfileParentSymlinkResolutionAnchorsToParentAndHandlesRootDirectoryAsync()
    {
        string directory = NewDirectory();
        try
        {
            string rootProfile = Path.Combine(Path.GetPathRoot(directory)!, "mcpcli-root-profile-" + Guid.NewGuid().ToString("N") + ".json");
            string ordinary = Path.Combine(directory, "ordinary-root-check.json");
            CliOutput.Preflight(ordinary, rootProfile);
            var rootConflict = Should.Throw<OutputPreflightException>(() => CliOutput.Preflight(rootProfile, rootProfile));
            rootConflict.InnerException.ShouldBeOfType<ProfileOutputConflictException>();

            if (!OperatingSystem.IsWindows())
            {
                string realHome = Path.Combine(directory, "real-home");
                string realStoreDir = Path.Combine(realHome, ".eventstore");
                string linkedHome = Path.Combine(directory, "linked-home");
                Directory.CreateDirectory(realStoreDir);
                Directory.CreateSymbolicLink(linkedHome, realHome);
                var linkedStore = new ProfileStore(Path.Combine(linkedHome, ".eventstore", "mcpcli.json"));

                foreach (string target in new[]
                    {
                        Path.Combine(realStoreDir, "mcpcli.json"),
                        Path.Combine(realStoreDir, "mcpcli.json.lock"),
                        Path.Combine(realStoreDir, "mcpcli.json.tmp-abc"),
                    })
                {
                    (int exit, string output, string error) = await InvokeAsync(linkedStore, ["modules", "--output", target]);
                    exit.ShouldBe(2, target + output + error);
                    error.ShouldBeEmpty();
                    AssertProfileStoreConflictError(output);
                    File.Exists(target).ShouldBeFalse();
                }

                string leafStoreDir = Path.Combine(directory, "leaf-symlink-store");
                string outsideDir = Path.Combine(directory, "outside");
                Directory.CreateDirectory(leafStoreDir);
                Directory.CreateDirectory(outsideDir);
                string leafProfilePath = Path.Combine(leafStoreDir, "mcpcli.json");
                File.CreateSymbolicLink(leafProfilePath, Path.Combine(outsideDir, "missing-dir", "elsewhere.json"));

                foreach (string target in new[] { leafProfilePath + ".lock", leafProfilePath + ".tmp-abc" })
                {
                    var conflict = Should.Throw<OutputPreflightException>(() => CliOutput.Preflight(target, leafProfilePath));
                    conflict.InnerException.ShouldBeOfType<ProfileOutputConflictException>();

                    var writeSettings = new ResolvedSettings(null, null, null, null, null, null, false,
                        new HashSet<string>(StringComparer.OrdinalIgnoreCase), "json", target, false, false, null,
                        new Dictionary<string, string>());
                    await Should.ThrowAsync<ProfileOutputConflictException>(() => CliOutput.WriteAsync(
                        new { ok = true }, null, writeSettings, TestContext.Current.CancellationToken, profilePath: leafProfilePath));
                    File.Exists(target).ShouldBeFalse();
                }

                string ordinaryBesideLeaf = Path.Combine(leafStoreDir, "ordinary.json");
                CliOutput.Preflight(ordinaryBesideLeaf, leafProfilePath);
                var ordinarySettings = new ResolvedSettings(null, null, null, null, null, null, false,
                    new HashSet<string>(StringComparer.OrdinalIgnoreCase), "json", ordinaryBesideLeaf, false, false, null,
                    new Dictionary<string, string>());
                (await CliOutput.WriteAsync(new { ok = true }, null, ordinarySettings,
                    TestContext.Current.CancellationToken, profilePath: leafProfilePath)).ShouldBe(0);
                File.Exists(ordinaryBesideLeaf).ShouldBeTrue();
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A FIFO destination swapped to a profile file before open throws ProfileOutputConflictException.</summary>
    [Fact]
    public async Task SwappedFifoToProfileThrowsProfileOutputConflictAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "The FIFO fixture uses the Linux mkfifo utility.");
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-fifo-token";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string destination = Path.Combine(directory, "result-fifo");
            using (Process created = Process.Start(new ProcessStartInfo("mkfifo")
            {
                ArgumentList = { destination },
                UseShellExecute = false,
            }).ShouldNotBeNull())
            {
                await created.WaitForExitAsync(TestContext.Current.CancellationToken);
                created.ExitCode.ShouldBe(0);
            }

            string alias = Path.Combine(directory, "profile-alias");
            await CreateHardLinkAsync(alias, store.ProfilePath);
            ResolvedSettings settings = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput(Output: destination)).Settings.ShouldNotBeNull();

            await Should.ThrowAsync<ProfileOutputConflictException>(() => CliOutput.WriteAsync(new { result = 1 }, null,
                settings, TestContext.Current.CancellationToken, profilePath: store.ProfilePath,
                beforeExistingDestinationOpen: () => File.Move(alias, destination, overwrite: true))
                .WaitAsync(TimeSpan.FromSeconds(3), TestContext.Current.CancellationToken));

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, secretToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Replacing a missing or existing output destination with a profile, lock, or temporary link during a Gateway call refuses the write.</summary>
    [Theory]
    [InlineData(false, "symlink", "profile")]
    [InlineData(true, "symlink", "profile")]
    [InlineData(false, "hardlink", "profile")]
    [InlineData(true, "hardlink", "profile")]
    [InlineData(false, "symlink", "lock")]
    [InlineData(true, "hardlink", "lock")]
    [InlineData(false, "symlink", "temporary")]
    [InlineData(true, "hardlink", "temporary")]
    public async Task PostPreflightSwapDuringGatewayCallRefusesProfileWriteAsync(bool existingDestination, string aliasKind, string reservedTarget)
    {
        Assert.SkipWhen(OperatingSystem.IsWindows() && aliasKind == "symlink",
            "Symlink fixtures require Unix symlink creation.");
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-swap-token";
            const string distinctCorrelationId = "01ARZ3NDEKTSV4RRFFQ69G5FAW";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-swap0123456789abcdef";
            if (reservedTarget == "temporary")
            {
                File.WriteAllText(temporary, "active swap transaction");
            }

            string targetPath = reservedTarget switch
            {
                "lock" => store.ProfilePath + ".lock",
                "temporary" => temporary,
                _ => store.ProfilePath,
            };
            byte[] originalTargetBytes = File.ReadAllBytes(targetPath);

            // Query post-preflight swap
            string queryDestination = Path.Combine(directory, "query-output.json");
            if (existingDestination)
            {
                File.WriteAllText(queryDestination, "prior query result");
            }

            string queryHardLink = Path.Combine(directory, "query-profile-hardlink");
            if (aliasKind == "hardlink")
            {
                await CreateHardLinkAsync(queryHardLink, targetPath);
            }

            await using (var queryHarness = new QueryCliHarness(onRequest: () =>
                SwapDestinationToProfile(queryDestination, targetPath, aliasKind, queryHardLink)))
            {
                (int exit, string output, string error) = await queryHarness.InvokeAsync(
                    ["query", "string-fixture.list-items", "--payload", "{}",
                        "--format", "table", "--output", queryDestination],
                    store: store);
                exit.ShouldBe(2, output + error);
                QueryCliHarness.AssertDiagnostics(error);
                error.ShouldNotContain("This result is emitted as JSON; no table view is defined.");
                output.ShouldNotContain(secretToken);
                output.ShouldNotContain(store.ProfilePath);
                AssertProfileStoreConflictError(output);
                queryHarness.Calls.ShouldBe(1);
            }

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                targetPath, originalTargetBytes, secretToken);

            // Send post-preflight swap (correlationId distinct from messageId, and --format table emits no format note)
            string sendDestination = Path.Combine(directory, "send-output.json");
            if (existingDestination)
            {
                File.WriteAllText(sendDestination, "prior send result");
            }

            string sendHardLink = Path.Combine(directory, "send-profile-hardlink");
            if (aliasKind == "hardlink")
            {
                await CreateHardLinkAsync(sendHardLink, targetPath);
            }

            await using (var commandHarness = new QueryCliHarness(commandResponse: true, onRequest: () =>
                SwapDestinationToProfile(sendDestination, targetPath, aliasKind, sendHardLink)))
            {
                (int exit, string output, string error) = await commandHarness.InvokeAsync(
                    ["send", "routing-fixture.renamed-aggregate", "--payload",
                        $$"""{"aggregate/~id":"{{QueryCliHarness.ItemId}}"}""", "--tenant", "session-tenant",
                        "--correlation-id", distinctCorrelationId,
                        "--format", "table", "--output", sendDestination],
                    store: store);
                exit.ShouldBe(2, output + error);
                QueryCliHarness.AssertDiagnostics(error);
                error.ShouldNotContain("This result is emitted as JSON; no table view is defined.");
                output.ShouldNotContain(secretToken);
                output.ShouldNotContain(store.ProfilePath);
                AssertErrorJson(output,
                    $$$"""{"error":{"code":"internal_error","message":"The Gateway accepted command 01J9MZHXT3RKM0VWXRXGSJDATK, but the result could not be written.","correlationId":"{{{distinctCorrelationId}}}"}}""");
                commandHarness.Calls.ShouldBe(1);
            }

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                targetPath, originalTargetBytes, secretToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Dangling symlinks at reserved profile, lock, or temporary paths are refused without creating their outside target.</summary>
    [Fact]
    public async Task DanglingSymlinkAtReservedProfilePathDoesNotCreateOutsideTargetAsync()
    {
        Assert.SkipWhen(OperatingSystem.IsWindows(), "Symlink fixtures require Unix symlink creation.");
        string directory = NewDirectory();
        try
        {
            string storeDir = Path.Combine(directory, "store");
            string outsideDir = Path.Combine(directory, "outside");
            Directory.CreateDirectory(storeDir);
            Directory.CreateDirectory(outsideDir);
            string profilePath = Path.Combine(storeDir, "mcpcli.json");

            // Case 1: dangling symlink at profilePath itself pointing into existing outside directory
            string outsideProfileTarget = Path.Combine(outsideDir, "created-from-profile-link.json");
            File.CreateSymbolicLink(profilePath, outsideProfileTarget);
            string profileHop = Path.Combine(outsideDir, "profile-hop");
            string profileChain = Path.Combine(outsideDir, "profile-chain");
            File.CreateSymbolicLink(profileHop, profilePath);
            File.CreateSymbolicLink(profileChain, Path.GetFileName(profileHop));
            foreach (string output in new[] { profilePath, profileChain })
            {
                var preflight = Should.Throw<OutputPreflightException>(() => CliOutput.Preflight(output, profilePath));
                preflight.InnerException.ShouldBeOfType<ProfileOutputConflictException>();
                var settings = new ResolvedSettings(null, null, null, null, null, null, false,
                    new HashSet<string>(StringComparer.OrdinalIgnoreCase), "json", output, false, false, null,
                    new Dictionary<string, string>());
                await Should.ThrowAsync<ProfileOutputConflictException>(() => CliOutput.WriteAsync(
                    new { ok = true }, null, settings, TestContext.Current.CancellationToken, profilePath: profilePath));
                File.Exists(outsideProfileTarget).ShouldBeFalse();
            }

            File.Delete(profilePath);

            // Case 2: valid profile store with dangling symlinks at .lock and .tmp-* pointing into existing outside directory
            const string secretToken = "s3cret-dangling-token";
            var store = new ProfileStore(profilePath);
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());
            byte[] originalProfileBytes = File.ReadAllBytes(profilePath);
            string originalPermissions = CaptureProfilePermissions(profilePath);

            File.Delete(profilePath + ".lock");
            string lockLink = profilePath + ".lock";
            string outsideLockTarget = Path.Combine(outsideDir, "created-from-lock-link.json");
            File.CreateSymbolicLink(lockLink, outsideLockTarget);

            string tmpLink = profilePath + ".tmp-dangling123";
            string outsideTmpTarget = Path.Combine(outsideDir, "created-from-tmp-link.json");
            File.CreateSymbolicLink(tmpLink, outsideTmpTarget);

            var destinations = new List<(string Alias, string OutsideTarget)>();
            foreach ((string reservedLink, string outsideTarget) in new[]
                {
                    (lockLink, outsideLockTarget),
                    (tmpLink, outsideTmpTarget),
                })
            {
                string hop = Path.Combine(outsideDir, Path.GetFileName(reservedLink) + "-hop");
                string chain = Path.Combine(outsideDir, Path.GetFileName(reservedLink) + "-chain");
                File.CreateSymbolicLink(hop, Path.Combine("..", "store", Path.GetFileName(reservedLink)));
                File.CreateSymbolicLink(chain, Path.GetFileName(hop));
                destinations.Add((reservedLink, outsideTarget));
                destinations.Add((chain, outsideTarget));
            }

            // Lexically eliminating ".." first would select outside/mcpcli.json.tmp-dangling123.
            string child = Directory.CreateDirectory(Path.Combine(storeDir, "child")).FullName;
            string directoryLink = Path.Combine(outsideDir, "linked-child");
            Directory.CreateSymbolicLink(directoryLink, child);
            destinations.Add((Path.Combine(directoryLink, "..", Path.GetFileName(tmpLink)), outsideTmpTarget));

            foreach ((string alias, string outsideTarget) in destinations)
            {
                (int modExit, string modOut, string modErr) = await InvokeAsync(store, ["modules", "--output", alias]);
                modExit.ShouldBe(2, alias + modOut + modErr);
                AssertMetadataOnlyStderr(modErr, secretToken);
                AssertProfileStoreConflictError(modOut);
                File.Exists(outsideTarget).ShouldBeFalse();

                (int setExit, string setOut, string setErr) = await InvokeAsync(store,
                    ["config", "set", "dev", "tenant", "changed", "--output", alias]);
                setExit.ShouldBe(2, alias + setOut + setErr);
                setErr.ShouldBeEmpty();
                AssertPreflightError(setOut);
                File.Exists(outsideTarget).ShouldBeFalse();
                File.Exists(Path.Combine(outsideDir, Path.GetFileName(tmpLink))).ShouldBeFalse();
            }

            AssertProfileAndTargetIntact(profilePath, originalProfileBytes, originalPermissions,
                profilePath, originalProfileBytes, secretToken, expectedActiveProfile: null);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Linux reserves case variants of absent profile transaction names only in the store directory.</summary>
    [Fact]
    public async Task LinuxMissingProfileTransactionCaseVariantsAreReservedAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "Linux missing-path reservation is required.");
        string directory = NewDirectory();
        try
        {
            string storeDirectory = Directory.CreateDirectory(Path.Combine(directory, "store")).FullName;
            string otherDirectory = Directory.CreateDirectory(Path.Combine(directory, "external")).FullName;
            var store = new ProfileStore(Path.Combine(storeDirectory, "mcpcli.json"));
            (int metadataExit, string expectedModules, string metadataError) = await InvokeAsync(store, ["modules"]);
            metadataExit.ShouldBe(0, expectedModules + metadataError);
            metadataError.ShouldBeEmpty();
            using (JsonDocument document = JsonDocument.Parse(expectedModules))
            {
                document.RootElement.GetProperty("modules").GetArrayLength().ShouldBe(1);
            }

            foreach (string name in new[] { "McpCli.JSON", "MCPCLI.json.LoCk", "mcpCLI.JSON.TmP-Candidate" })
            {
                string candidate = Path.Combine(storeDirectory, name);
                Should.Throw<ProfileOutputConflictException>(
                    () => CliOutput.ProtectProfileFiles(candidate, OutputTargetKind.Missing, store.ProfilePath));
                (int addExit, string addOutput, string addError) = await InvokeAsync(store,
                    ["config", "profile", "add", "dev", .. AtomicAddFlags, "--output", candidate]);
                addExit.ShouldBe(2, name + addOutput + addError);
                AssertPreflightError(addOutput);
                addError.ShouldBeEmpty();

                (int modulesExit, string modulesOutput, string modulesError) = await InvokeAsync(store,
                    ["modules", "--output", candidate]);
                modulesExit.ShouldBe(2, name + modulesOutput + modulesError);
                AssertProfileStoreConflictError(modulesOutput);
                modulesError.ShouldBeEmpty();
                Directory.EnumerateFileSystemEntries(storeDirectory).ShouldBeEmpty();

                string externalOutput = Path.Combine(otherDirectory, name);
                (int externalExit, string externalStdout, string externalError) = await InvokeAsync(store,
                    ["modules", "--output", externalOutput]);
                externalExit.ShouldBe(0, externalStdout + externalError);
                externalStdout.ShouldBeEmpty();
                externalError.ShouldBeEmpty();
                File.ReadAllText(externalOutput).ShouldBe(expectedModules);
            }

            string ordinaryOutput = Path.Combine(storeDirectory, "MCPCLI-DISCOVERY.JSON");
            (int ordinaryExit, string ordinaryStdout, string ordinaryError) = await InvokeAsync(store,
                ["modules", "--output", ordinaryOutput]);
            ordinaryExit.ShouldBe(0, ordinaryStdout + ordinaryError);
            ordinaryStdout.ShouldBeEmpty();
            ordinaryError.ShouldBeEmpty();
            File.ReadAllText(ordinaryOutput).ShouldBe(expectedModules);
            Directory.GetFileSystemEntries(storeDirectory).ShouldBe([ordinaryOutput]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Linux reserves a distinct existing case variant in the store even on a case-sensitive filesystem.</summary>
    [Fact]
    public async Task LinuxDistinctExistingProfileCaseVariantRemainsReservedAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "Linux output reservation is required.");
        string directory = NewDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string variant = Path.Combine(directory, "McPcLi.JSON");
            const string originalResult = "Existing independent file";
            File.WriteAllText(variant, originalResult);
            Assert.SkipWhen(File.Exists(store.ProfilePath), "A case-sensitive fixture directory is required.");

            (int modulesExit, string modulesOutput, string modulesError) = await InvokeAsync(store,
                ["modules", "--output", variant]);
            modulesExit.ShouldBe(2, modulesOutput + modulesError);
            AssertProfileStoreConflictError(modulesOutput);
            modulesError.ShouldBeEmpty();

            (int addExit, string addOutput, string addError) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. AtomicAddFlags, "--output", variant]);
            addExit.ShouldBe(2, addOutput + addError);
            AssertPreflightError(addOutput);
            addError.ShouldBeEmpty();
            File.ReadAllText(variant).ShouldBe(originalResult);
            Directory.GetFileSystemEntries(directory).ShouldBe([variant]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Missing-target parent identity, stale temps, disappearing parents, and wildcard profile names behave safely.</summary>
    [Fact]
    public async Task DirectoryIdentityStaleTempDisappearingParentAndWildcardSafetyAsync()
    {
        string directory = NewDirectory();
        try
        {
            string realDir = Path.Combine(directory, "real-store");
            string otherDir = Path.Combine(directory, "external");
            Directory.CreateDirectory(realDir);
            Directory.CreateDirectory(otherDir);

            // DirectoryIdentity checks
            var realIdentity = OutputFileType.DirectoryIdentity(realDir).ShouldNotBeNull();
            var otherIdentity = OutputFileType.DirectoryIdentity(otherDir).ShouldNotBeNull();
            realIdentity.ShouldNotBe(otherIdentity);
            OutputFileType.DirectoryIdentity(Path.Combine(directory, "missing-dir")).ShouldBeNull();
            string regularFile = Path.Combine(otherDir, "regular.txt");
            File.WriteAllText(regularFile, "not a directory");
            OutputFileType.DirectoryIdentity(regularFile).ShouldBeNull();
            OutputFileType.DirectoryIdentity(regularFile + Path.DirectorySeparatorChar).ShouldBeNull();
            OutputFileType.DirectoryIdentity(Path.Combine(regularFile, "cannot-exist")).ShouldBeNull();

            // Missing-target parent-directory identity check when path strings differ (simulating mount/subst/8.3 alias)
            string linkedDir = Path.Combine(directory, "linked-store");
            if (OperatingSystem.IsWindows())
            {
                var start = new ProcessStartInfo
                {
                    FileName = "cmd.exe",
                    UseShellExecute = false,
                    RedirectStandardError = true,
                    RedirectStandardOutput = true,
                    ArgumentList = { "/d", "/c", "mklink", "/J", linkedDir, realDir },
                };
                using Process junction = Process.Start(start).ShouldNotBeNull();
                Task<string> stdout = junction.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
                Task<string> stderr = junction.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
                await junction.WaitForExitAsync(TestContext.Current.CancellationToken);
                junction.ExitCode.ShouldBe(0, await stdout + await stderr);
            }
            else
            {
                Directory.CreateSymbolicLink(linkedDir, realDir);
            }

            OutputFileType.DirectoryIdentity(linkedDir).ShouldBe(realIdentity);
            string realProfile = Path.Combine(realDir, "mcpcli.json");
            string[] reservedNames = ["mcpcli.json", "mcpcli.json.lock", "mcpcli.json.tmp-missing"];
            foreach (string name in reservedNames)
            {
                string alias = Path.Combine(linkedDir, name);
                Should.Throw<ProfileOutputConflictException>(() =>
                    CliOutput.ProtectProfileFiles(alias, OutputTargetKind.Missing, realProfile));
                (int exit, string output, string error) = await InvokeAsync(new ProfileStore(realProfile),
                    ["modules", "--output", alias]);
                exit.ShouldBe(2, output + error);
                AssertProfileStoreConflictError(output);
                error.ShouldBeEmpty();
                File.Exists(Path.Combine(realDir, name)).ShouldBeFalse();
            }

            CliOutput.ProtectProfileFiles(Path.Combine(linkedDir, "ordinary.json"), OutputTargetKind.Missing, realProfile);
            Directory.Delete(linkedDir);

            // Disappearing parent directory does not fail HasMatchingTemporaryFile
            string vanishedDir = Path.Combine(directory, "vanished");
            CliOutput.HasMatchingTemporaryFile(vanishedDir, "mcpcli.json.tmp-", StringComparison.Ordinal, _ => true)
                .ShouldBeFalse();

            // Overwriting existing ordinary single-link sibling and external output while a stale .tmp-* exists succeeds
            const string secretToken = "s3cret-stale-tmp-token";
            var store = CreateOutputProtectionProfile(realProfile, secretToken);
            byte[] profileBytes = File.ReadAllBytes(realProfile);
            string profilePermissions = CaptureProfilePermissions(realProfile);
            foreach (string name in reservedNames)
            {
                string protectedPath = Path.Combine(realDir, name);
                byte[]? protectedBytes = File.Exists(protectedPath) ? File.ReadAllBytes(protectedPath) : null;
                string unrelatedOutput = Path.Combine(otherDir, name);
                (int exit, string output, string error) = await InvokeAsync(store, ["config", "current", "--output", unrelatedOutput]);
                exit.ShouldBe(0, output + error);
                output.ShouldBeEmpty();
                error.ShouldBeEmpty();
                using JsonDocument result = JsonDocument.Parse(File.ReadAllText(unrelatedOutput));
                result.RootElement.GetProperty("profile").GetString().ShouldBe("dev");
                AssertProfileAndTargetIntact(realProfile, profileBytes, profilePermissions, protectedPath, protectedBytes, secretToken);
            }

            string staleTmp = store.ProfilePath + ".tmp-stale0123456789";
            File.WriteAllText(staleTmp, "stale transaction bytes");

            string existingSibling = Path.Combine(realDir, "ordinary-sibling.json");
            string existingExternal = Path.Combine(otherDir, "ordinary-external.json");
            File.WriteAllText(existingSibling, "prior sibling");
            File.WriteAllText(existingExternal, "prior external");
            OutputFileType.FileIdentity(existingSibling)!.Value.Links.ShouldBe(1UL);
            OutputFileType.FileIdentity(existingExternal)!.Value.Links.ShouldBe(1UL);

            (int curSibExit, string curSibOut, string curSibErr) = await InvokeAsync(store,
                ["config", "current", "--output", existingSibling]);
            curSibExit.ShouldBe(0, curSibOut + curSibErr);
            curSibOut.ShouldBeEmpty();
            curSibErr.ShouldBeEmpty();
            JsonDocument.Parse(File.ReadAllText(existingSibling)).RootElement.GetProperty("profile").GetString().ShouldBe("dev");

            (int setExtExit, string setExtOut, string setExtErr) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "updated-tenant", "--output", existingExternal]);
            setExtExit.ShouldBe(0, setExtOut + setExtErr);
            setExtOut.ShouldBeEmpty();
            setExtErr.ShouldBeEmpty();
            JsonDocument.Parse(File.ReadAllText(existingExternal)).RootElement.GetProperty("field").GetString().ShouldBe("tenant");
            File.ReadAllText(staleTmp).ShouldBe("stale transaction bytes");
            new ProfileStore(store.ProfilePath).Read().Profiles["dev"].Tenant.ShouldBe("updated-tenant");

            // Wildcard metacharacters in profile filename must not cause false matches
            if (!OperatingSystem.IsWindows())
            {
                string wildcardDir = Path.Combine(directory, "wildcard-store");
                Directory.CreateDirectory(wildcardDir);
                string wildcardProfile = Path.Combine(wildcardDir, "my?profile*.json");
                string realWildcardTmp = wildcardProfile + ".tmp-real";
                string falseMatchFile = Path.Combine(wildcardDir, "myXprofileY.json.tmp-other");
                File.WriteAllText(realWildcardTmp, "real tmp");
                File.WriteAllText(falseMatchFile, "unrelated file");

                CliOutput.HasMatchingTemporaryFile(wildcardDir, "my?profile*.json.tmp-", StringComparison.Ordinal,
                    candidate => candidate == falseMatchFile).ShouldBeFalse();
                CliOutput.HasMatchingTemporaryFile(wildcardDir, "my?profile*.json.tmp-", StringComparison.Ordinal,
                    candidate => candidate == realWildcardTmp).ShouldBeTrue();

                var wildcardStore = new ProfileStore(wildcardProfile);
                (int wildExit, string wildOut, string wildErr) = await InvokeAsync(wildcardStore,
                    ["modules", "--output", falseMatchFile]);
                wildExit.ShouldBe(0, wildOut + wildErr);
                wildOut.ShouldBeEmpty();
                wildErr.ShouldBeEmpty();
                JsonDocument.Parse(File.ReadAllText(falseMatchFile)).RootElement.GetProperty("modules").GetArrayLength()
                    .ShouldBeGreaterThan(0);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A traversable but non-listable store cannot conceal a temporary file identity.</summary>
    [Fact]
    public async Task UnlistableProfileStoreRefusesExternalTemporaryAliasAsync()
    {
        if (OperatingSystem.IsWindows() || Environment.IsPrivilegedProcess)
        {
            Assert.Skip("An unprivileged Unix process is required for this fixture.");
            return;
        }

        string directory = NewDirectory();
        string profileParent = Directory.CreateDirectory(Path.Combine(directory, "store")).FullName;
        UnixFileMode originalMode = File.GetUnixFileMode(profileParent);
        try
        {
            const string token = "s3cret-unlistable-profile-token";
            var store = CreateOutputProtectionProfile(Path.Combine(profileParent, "mcpcli.json"), token);
            originalMode = File.GetUnixFileMode(profileParent);
            byte[] profileBytes = File.ReadAllBytes(store.ProfilePath);
            string profilePermissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-active";
            File.WriteAllText(temporary, "private temporary data");
            byte[] temporaryBytes = File.ReadAllBytes(temporary);
            string alias = Path.Combine(directory, "alias");
            await CreateHardLinkAsync(alias, temporary);
            string profileAlias = Path.Combine(directory, "profile-alias");
            await CreateHardLinkAsync(profileAlias, store.ProfilePath);

            File.SetUnixFileMode(profileParent, UnixFileMode.UserExecute);
            Should.Throw<UnauthorizedAccessException>(() => Directory.GetFileSystemEntries(profileParent));
            store.Read().ActiveProfile.ShouldBe("dev");

            (int profileExit, string profileOutput, string profileError) = await InvokeAsync(store,
                ["config", "current", "--output", profileAlias]);
            profileExit.ShouldBe(2, profileOutput + profileError);
            AssertProfileStoreConflictError(profileOutput);
            profileError.ShouldBeEmpty();

            (int exit, string output, string error) = await InvokeAsync(store, ["config", "current", "--output", alias]);
            exit.ShouldBe(2, output + error);
            AssertErrorJson(output, """{"error":{"code":"internal_error","message":"The CLI action failed."}}""");
            error.ShouldBeEmpty();

            (exit, output, error) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "changed", "--output", alias]);
            exit.ShouldBe(2, output + error);
            AssertPreflightError(output);
            error.ShouldBeEmpty();
            File.SetUnixFileMode(profileParent, originalMode);
            AssertProfileAndTargetIntact(store.ProfilePath, profileBytes, profilePermissions, temporary, temporaryBytes, token);
            File.ReadAllBytes(alias).ShouldBe(temporaryBytes);
        }
        finally
        {
            File.SetUnixFileMode(profileParent, originalMode);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A stale transaction entry cannot block an unrelated result.</summary>
    [Fact]
    public async Task OrdinaryOutputIgnoresUninspectableTemporaryEntryAsync()
    {
        string directory = NewDirectory();
        try
        {
            const string token = "s3cret-stale-entry-token";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(token));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());
            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string output = Path.Combine(directory, "ordinary.json");
            File.WriteAllText(output, "previous output");

            string stale = store.ProfilePath + ".tmp-stale";
            using SafeFileHandle? outstanding = OperatingSystem.IsWindows() ? CreateDeletePendingFile(stale) : null;
            if (outstanding is null)
            {
                File.CreateSymbolicLink(stale, Path.GetFileName(stale));
            }

            Directory.EnumerateFiles(directory).ShouldContain(stale);
            Should.Throw<IOException>(() => OutputFileType.FileIdentity(stale));
            (int exit, string stdout, string stderr) = await InvokeAsync(store, ["config", "current", "--output", output]);
            exit.ShouldBe(0, stdout + stderr);
            stdout.ShouldBeEmpty();
            stderr.ShouldBeEmpty();
            using JsonDocument result = JsonDocument.Parse(File.ReadAllText(output));
            result.RootElement.GetProperty("profile").GetString().ShouldBe("dev");
            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, token);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    private static SafeFileHandle CreateDeletePendingFile(string path)
    {
        const uint DeleteAccess = 0x00010000;
        const uint ShareReadWriteDelete = 7;
        const uint CreateNew = 1;
        const int FileDispositionInfo = 4;
        // Request legacy deletion so the name remains visible until this handle closes.
        SafeFileHandle handle = OpenWindowsFile(path, DeleteAccess, ShareReadWriteDelete, 0, CreateNew, 0, 0);
        if (!handle.IsInvalid && SetFileInformationByHandle(handle, FileDispositionInfo, 1, 1))
        {
            return handle;
        }

        int error = Marshal.GetLastPInvokeError();
        handle.Dispose();
        throw new IOException($"Could not create a delete-pending test fixture. Win32 error: {error}.");
    }

    /// <summary>An absent profile parent ancestor does not prevent output to an ordinary existing file.</summary>
    [Fact]
    public async Task OrdinaryOutputWorksWhenProfileParentAncestorHasDisappearedAsync()
    {
        string directory = NewDirectory();
        try
        {
            string ancestor = Directory.CreateDirectory(Path.Combine(directory, "ancestor")).FullName;
            string parent = Directory.CreateDirectory(Path.Combine(ancestor, "store")).FullName;
            var store = new ProfileStore(Path.Combine(parent, "mcpcli.json"));
            string destination = Path.Combine(directory, "ordinary.json");
            File.WriteAllText(destination, "previous output");
            Directory.Delete(ancestor, recursive: true);

            (int exit, string stdout, string stderr) = await InvokeAsync(store, ["modules", "--output", destination]);
            exit.ShouldBe(0, stdout + stderr);
            stdout.ShouldBeEmpty();
            stderr.ShouldBeEmpty();
            using JsonDocument result = JsonDocument.Parse(File.ReadAllText(destination));
            result.RootElement.GetProperty("modules").GetArrayLength().ShouldBeGreaterThan(0);
            Directory.Exists(ancestor).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A reserved transaction entry can identify a target on a different volume from the store.</summary>
    [Fact]
    public async Task TemporaryTransactionAliasOnDifferentVolumeIsProtectedAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "Linux supplies a separate device filesystem.");
        string directory = NewDirectory();
        try
        {
            const string token = "s3cret-cross-volume-token";
            const string destination = "/dev/null";
            OutputFileType.FileIdentity(destination).ShouldNotBeNull().Volume
                .ShouldNotBe(OutputFileType.DirectoryIdentity(directory).ShouldNotBeNull().Volume);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(token));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());
            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = store.ProfilePath + ".tmp-device";
            File.CreateSymbolicLink(temporary, destination);

            (int exit, string stdout, string stderr) = await InvokeAsync(store, ["config", "current", "--output", destination]);
            exit.ShouldBe(2, stdout + stderr);
            AssertProfileStoreConflictError(stdout);
            stderr.ShouldBeEmpty();
            (exit, stdout, stderr) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "changed", "--output", destination]);
            exit.ShouldBe(2, stdout + stderr);
            AssertPreflightError(stdout);
            stderr.ShouldBeEmpty();
            File.ResolveLinkTarget(temporary, returnFinalTarget: false).ShouldNotBeNull().FullName.ShouldBe(destination);
            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, token);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The primary result file must not identify a hidden or differently-cased transaction file.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task TemporaryIdentityScanIncludesHiddenAndCaseVariantEntriesAsync(bool caseVariant)
    {
        Assert.SkipWhen(caseVariant && !OperatingSystem.IsMacOS() && !OperatingSystem.IsWindows(),
            "The case-variant reservation applies to Windows and macOS.");
        string directory = NewDirectory(physical: true);
        try
        {
            const string token = "s3cret-hidden-token";
            var store = new ProfileStore(Path.Combine(directory, ".mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(token));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());
            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);
            string temporary = Path.Combine(directory, caseVariant ? ".MCPCLI.JSON.TMP-ACTIVE" : ".mcpcli.json.tmp-active");
            File.WriteAllText(temporary, "private temporary result");
            if (OperatingSystem.IsWindows() && !caseVariant)
            {
                File.SetAttributes(temporary, File.GetAttributes(temporary) | FileAttributes.Hidden);
            }

            byte[] originalTemporaryBytes = File.ReadAllBytes(temporary);
            string destination = Path.Combine(directory, "ordinary-looking.json");
            await CreateHardLinkAsync(destination, temporary);
            (int exit, string stdout, string stderr) = await InvokeAsync(store, ["config", "current", "--output", destination]);
            exit.ShouldBe(2, stdout + stderr);
            AssertProfileStoreConflictError(stdout);
            stderr.ShouldBeEmpty();
            (exit, stdout, stderr) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "changed", "--output", destination]);
            exit.ShouldBe(2, stdout + stderr);
            AssertPreflightError(stdout);
            stderr.ShouldBeEmpty();
            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                temporary, originalTemporaryBytes, token);

            if (caseVariant)
            {
                // This existing target has no usable file identity. Its reserved name still conflicts.
                string existingDirectory = Directory.CreateDirectory(Path.Combine(directory, ".MCPCLI.JSON.TMP-DIRECTORY")).FullName;
                OutputFileType.Inspect(existingDirectory).Kind.ShouldBe(OutputTargetKind.Unsupported);
                Should.Throw<ProfileOutputConflictException>(() =>
                    CliOutput.ProtectProfileFiles(existingDirectory, OutputTargetKind.Unsupported, store.ProfilePath));
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Windows metadata helpers normalize forward-slash UNC roots and keep long extended or device prefixes intact.</summary>
    [Fact]
    public void WindowsMetadataPathsNormalizeForwardSlashUncRootsAndPreserveLongDevicePrefixes()
    {
        foreach (string unc in new[]
        {
            @"\\server\share",
            @"\\?\UNC\server\share",
            @"\\.\UNC\server\share",
            "//server/share",
            "//?/UNC/server/share",
            "//./UNC/server/share",
        })
        {
            OutputFileType.WindowsDirectoryMetadataPath(unc).ShouldBe(unc + "\\");
            string separator = unc.StartsWith("//", StringComparison.Ordinal) ? "/" : "\\";
            OutputFileType.WindowsDirectoryMetadataPath(unc + separator).ShouldBe(unc + separator);
            OutputFileType.WindowsDirectoryMetadataPath(unc + separator + "ordinary").ShouldBe(unc + separator + "ordinary");
        }

        string longSuffix = new('a', 260);
        OutputFileType.QualifyLongWindowsMetadataPath($@"\\?\C:\{longSuffix}").ShouldBe($@"\\?\C:\{longSuffix}");
        OutputFileType.QualifyLongWindowsMetadataPath($@"\\.\C:\{longSuffix}").ShouldBe($@"\\.\C:\{longSuffix}");
        OutputFileType.QualifyLongWindowsMetadataPath($@"\\?\UNC\server\share\{longSuffix}")
            .ShouldBe($@"\\?\UNC\server\share\{longSuffix}");
        OutputFileType.QualifyLongWindowsMetadataPath($@"\\.\UNC\server\share\{longSuffix}")
            .ShouldBe($@"\\.\UNC\server\share\{longSuffix}");
        OutputFileType.QualifyLongWindowsMetadataPath($@"\\server\share\{longSuffix}")
            .ShouldBe($@"\\?\UNC\server\share\{longSuffix}");
        OutputFileType.QualifyLongWindowsMetadataPath($@"C:\{longSuffix}").ShouldBe($@"\\?\C:\{longSuffix}");
    }

    /// <summary>Windows root-relative symlink targets anchor to the symlink's own drive or share root rather than the CWD drive.</summary>
    [Theory]
    [InlineData(@"\store\mcpcli.json", @"D:\", @"D:\", @"store\mcpcli.json")]
    [InlineData("/store/mcpcli.json", @"D:\", @"D:\", "store/mcpcli.json")]
    [InlineData(@"\", @"D:\", @"D:\", "")]
    [InlineData("/", @"\\?\D:\", @"\\?\D:\", "")]
    [InlineData(@"\store\mcpcli.json", @"\\server\share", @"\\server\share", @"store\mcpcli.json")]
    public void WindowsRootRelativeSymlinkTargetsAnchorToCurrentVolumeRoot(
        string target, string currentRoot, string expectedRoot, string expectedRemaining)
    {
        (string resolvedRoot, string remaining) = CliOutput.ResolveRootedSymlinkTarget(target, currentRoot, isWindows: true);
        resolvedRoot.ShouldBe(expectedRoot);
        remaining.ShouldBe(expectedRemaining);
    }

    /// <summary>A dangling symlink addressed with a Windows ADS suffix resolves the base link before preflight.</summary>
    [Fact]
    public void SymlinkLeafWithAlternateDataStreamResolvesBaseLinkBeforePreflight()
    {
        Assert.SkipWhen(OperatingSystem.IsWindows(), "Symlink fixture uses unprivileged Unix symlinks.");
        string directory = NewDirectory(physical: true);
        try
        {
            string storeDir = Directory.CreateDirectory(Path.Combine(directory, "store")).FullName;
            string otherDir = Directory.CreateDirectory(Path.Combine(directory, "other")).FullName;
            string safeDir = Directory.CreateDirectory(Path.Combine(directory, "safe")).FullName;
            string profilePath = Path.Combine(storeDir, "mcpcli.json");

            string danglingTmpLink = Path.Combine(otherDir, "dangling-tmp-link");
            File.CreateSymbolicLink(danglingTmpLink, Path.Combine("..", "store", "mcpcli.json.tmp-missing"));
            Should.Throw<ProfileOutputConflictException>(
                () => CliOutput.ResolveOutputPath(danglingTmpLink + ":stream", profilePath, windowsLeafStreams: true))
                .Message.ShouldBe("The result destination belongs to the profile store.");

            string hopTwo = Path.Combine(otherDir, "hop-two");
            File.CreateSymbolicLink(hopTwo, Path.Combine("..", "store", "mcpcli.json.lock"));
            string hopOne = Path.Combine(otherDir, "hop-one");
            File.CreateSymbolicLink(hopOne, "hop-two");
            Should.Throw<ProfileOutputConflictException>(
                () => CliOutput.ResolveOutputPath(hopOne + ":stream", profilePath, windowsLeafStreams: true))
                .Message.ShouldBe("The result destination belongs to the profile store.");

            string ordinaryTarget = Path.Combine(safeDir, "ordinary.json");
            string ordinaryLink = Path.Combine(otherDir, "ordinary-link");
            File.CreateSymbolicLink(ordinaryLink, ordinaryTarget);
            CliOutput.ResolveOutputPath(ordinaryLink + ":stream", profilePath, windowsLeafStreams: true)
                .ShouldBe(ordinaryTarget + ":stream");

            string plainPath = Path.Combine(otherDir, "plain:stream");
            CliOutput.ResolveOutputPath(plainPath, profilePath, windowsLeafStreams: true).ShouldBe(plainPath);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Windows metadata opens recognize UNC share roots, long forward-slash device paths, and non-disk handles.</summary>
    [Fact]
    public void WindowsDirectoryIdentityAcceptsUncShareRootSpellingsAndIgnoresNonDiskHandles()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows handle metadata is required.");
        foreach (string unc in new[]
        {
            @"\\server\share",
            @"\\?\UNC\server\share",
            @"\\.\UNC\server\share",
            "//server/share",
            "//?/UNC/server/share",
            "//./UNC/server/share",
        })
        {
            OutputFileType.WindowsDirectoryMetadataPath(unc).ShouldBe(unc + "\\");
            string separator = unc.StartsWith("//", StringComparison.Ordinal) ? "/" : "\\";
            OutputFileType.WindowsDirectoryMetadataPath(unc + separator).ShouldBe(unc + separator);
            OutputFileType.WindowsDirectoryMetadataPath(unc + separator + "ordinary").ShouldBe(unc + separator + "ordinary");
        }

        string longSegment = new('a', 260);
        OutputFileType.WindowsMetadataPath($"//?/C:/{longSegment}").ShouldBe($@"\\?\C:\{longSegment}");
        OutputFileType.WindowsMetadataPath($"//./C:/{longSegment}").ShouldBe($@"\\.\C:\{longSegment}");
        OutputFileType.WindowsMetadataPath($"//?/UNC/server/share/{longSegment}")
            .ShouldBe($@"\\?\UNC\server\share\{longSegment}");
        OutputFileType.WindowsMetadataPath($"//./UNC/server/share/{longSegment}")
            .ShouldBe($@"\\.\UNC\server\share\{longSegment}");

        OutputFileType.DirectoryIdentity(@"\\.\NUL").ShouldBeNull();
        string pipeName = "mcpcli-output-contract-" + Guid.NewGuid().ToString("N");
        using var pipe = new NamedPipeServerStream(pipeName, PipeDirection.InOut);
        OutputFileType.DirectoryIdentity(@"\\.\pipe\" + pipeName).ShouldBeNull();
    }

    /// <summary>A directory-qualified Windows character device succeeds through preflight and write against an initialized store.</summary>
    [Fact]
    public async Task WindowsDirectoryQualifiedNullDeviceSucceedsWithInitializedProfileStoreAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsWindows(), "Windows character device inspection is required.");
        string directory = NewDirectory();
        try
        {
            const string token = "s3cret-windows-device-token";
            var store = CreateOutputProtectionProfile(Path.Combine(directory, "store", "mcpcli.json"), token, useDev: false);
            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);

            string target = Path.Combine(directory, "NUL");
            WindowsOutputDevice.Resolve(target).ShouldBeNull();
            OutputFileType.Inspect(target).Kind.ShouldBe(OutputTargetKind.Device);

            (int modExit, string modOut, string modErr) = await InvokeAsync(store, ["modules", "--output", target]);
            modExit.ShouldBe(0, modOut + modErr);
            modOut.ShouldBeEmpty();
            modErr.ShouldBeEmpty();
            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, token, expectedActiveProfile: null);

            (int setExit, string setOut, string setErr) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "updated-tenant", "--output", target]);
            setExit.ShouldBe(0, setOut + setErr);
            setOut.ShouldBeEmpty();
            setErr.ShouldBeEmpty();
            store.Read().Profiles["dev"].Tenant.ShouldBe("updated-tenant");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A FIFO placed at or hard-linked to a reserved lock or temporary path is refused without blocking.</summary>
    [Fact]
    public async Task FifoAtOrHardLinkedToReservedLockOrTemporaryPathIsRefusedAsync()
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "The FIFO fixture uses the Linux mkfifo utility.");
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-fifo-reserved-token";
            string storeDir = Path.Combine(directory, "store");
            var store = new ProfileStore(Path.Combine(storeDir, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());
            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);

            File.Delete(store.ProfilePath + ".lock");
            string lockFifo = store.ProfilePath + ".lock";
            string tmpFifo = store.ProfilePath + ".tmp-fifo0123";
            foreach (string fifo in new[] { lockFifo, tmpFifo })
            {
                using Process created = Process.Start(new ProcessStartInfo("mkfifo")
                {
                    ArgumentList = { fifo },
                    UseShellExecute = false,
                }).ShouldNotBeNull();
                await created.WaitForExitAsync(TestContext.Current.CancellationToken);
                created.ExitCode.ShouldBe(0);
            }

            string aliasedLockFifo = Path.Combine(directory, "aliased-lock-fifo");
            string aliasedTmpFifo = Path.Combine(directory, "aliased-tmp-fifo");
            await CreateHardLinkAsync(aliasedLockFifo, lockFifo);
            await CreateHardLinkAsync(aliasedTmpFifo, tmpFifo);

            foreach (string candidate in new[] { lockFifo, tmpFifo, aliasedLockFifo, aliasedTmpFifo })
            {
                (int modExit, string modOut, string modErr) = await InvokeAsync(store, ["modules", "--output", candidate])
                    .WaitAsync(TimeSpan.FromSeconds(5), TestContext.Current.CancellationToken);
                modExit.ShouldBe(2, candidate + modOut + modErr);
                AssertMetadataOnlyStderr(modErr, secretToken);
                AssertProfileStoreConflictError(modOut);

                (int setExit, string setOut, string setErr) = await InvokeAsync(store,
                    ["config", "set", "dev", "tenant", "changed", "--output", candidate])
                    .WaitAsync(TimeSpan.FromSeconds(5), TestContext.Current.CancellationToken);
                setExit.ShouldBe(2, candidate + setOut + setErr);
                setErr.ShouldBeEmpty();
                AssertPreflightError(setOut);
            }

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, secretToken, expectedActiveProfile: null);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Argument, validation, read-only, and MCP errors take precedence over profile-colliding output paths.</summary>
    [Fact]
    public async Task ErrorPrecedenceWinsOverProfileCollisionOutputAsync()
    {
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-precedence-token";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Use("dev");
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);

            (int argExit, string argOutput, string argError) = await InvokeAsync(store,
                ["modules", "--bogus-flag", "--output", store.ProfilePath]);
            argExit.ShouldBe(2);
            argError.ShouldBeEmpty();
            AssertInvalidArguments(argOutput, ScanMessage, "arguments");

            (int readOnlyExit, string readOnlyOutput, string readOnlyError) = await InvokeAsync(store,
                ["send", "sample.create-item", "--read-only", "--output", store.ProfilePath]);
            readOnlyExit.ShouldBe(2);
            readOnlyError.ShouldBeEmpty();
            AssertErrorJson(readOnlyOutput,
                """{"error":{"code":"read_only","message":"Command submission is disabled in read-only mode."}}""");

            (int validateExit, string validateOutput, string validateError) = await InvokeAsync(store,
                ["config", "profile", "remove", "missing", "--output", store.ProfilePath]);
            validateExit.ShouldBe(2);
            validateError.ShouldBeEmpty();
            AssertErrorJson(validateOutput,
                """{"error":{"code":"configuration_invalid","message":"The named mcpcli profile does not exist."}}""");

            (int mcpExit, string mcpOutput, string mcpError) = await InvokeAsync(store,
                ["mcp", "--output", store.ProfilePath]);
            mcpExit.ShouldBe(2);
            mcpOutput.ShouldBeEmpty();
            AssertInvalidArguments(mcpError, "MCP stdio cannot write protocol output to a file.", "output");

            await using var harness = new QueryCliHarness();
            (int coreExit, string coreOutput, string coreError) = await harness.InvokeAsync(
                ["query", "string-fixture.list-items", "--payload", "{", "--output", store.ProfilePath],
                store: store);
            coreExit.ShouldBe(2);
            QueryCliHarness.AssertDiagnostics(coreError);
            AssertErrorJson(coreOutput,
                """{"error":{"code":"validation_failed","operation":"string-fixture.list-items","violations":[{"path":"/","message":"The payload must be valid JSON without duplicate properties."}]}}""");
            harness.Calls.ShouldBe(0);

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, secretToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Ordinary destinations, including siblings beside mcpcli.json, receive results without disturbing the profile.</summary>
    [Fact]
    public async Task OrdinaryDestinationsIncludingProfileSiblingsSucceedAsync()
    {
        string directory = NewDirectory();
        try
        {
            const string secretToken = "s3cret-ordinary-token";
            string storeDirectory = Path.Combine(directory, ".eventstore");
            var store = new ProfileStore(Path.Combine(storeDirectory, "mcpcli.json"));
            store.Add("dev", LoopbackTestProfile(secretToken));
            store.Set("dev", "tenant", "acme");
            store.Add("other", OtherProfile());

            byte[] offlineProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string offlinePermissions = CaptureProfilePermissions(store.ProfilePath);

            string siblingOutput = Path.Combine(storeDirectory, "mcpcli.json.out");
            string externalOutput = Path.Combine(directory, "ordinary-result.json");

            (int modExit, string modOut, string modErr) = await InvokeAsync(store, ["modules", "--output", siblingOutput]);
            modExit.ShouldBe(0, modOut + modErr);
            modOut.ShouldBeEmpty();
            AssertMetadataOnlyStderr(modErr, secretToken);
            JsonDocument.Parse(File.ReadAllText(siblingOutput)).RootElement.GetProperty("modules").GetArrayLength().ShouldBeGreaterThan(0);
            AssertProfileAndTargetIntact(store.ProfilePath, offlineProfileBytes, offlinePermissions,
                store.ProfilePath, offlineProfileBytes, secretToken, expectedActiveProfile: null);

            store.Use("dev");
            byte[] originalProfileBytes = File.ReadAllBytes(store.ProfilePath);
            string originalPermissions = CaptureProfilePermissions(store.ProfilePath);

            (int curExit, string curOut, string curErr) = await InvokeAsync(store, ["config", "current", "--output", externalOutput]);
            curExit.ShouldBe(0, curOut + curErr);
            curOut.ShouldBeEmpty();
            curErr.ShouldBeEmpty();
            JsonDocument.Parse(File.ReadAllText(externalOutput)).RootElement.GetProperty("profile").GetString().ShouldBe("dev");

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, secretToken);

            await using var queryHarness = new QueryCliHarness();
            string querySibling = Path.Combine(storeDirectory, "query-sibling.json");
            (int qExit, string qOut, string qErr) = await queryHarness.InvokeAsync(
                ["query", "string-fixture.list-items", "--payload", "{}", "--output", querySibling], store: store);
            qExit.ShouldBe(0, qOut + qErr);
            qOut.ShouldBeEmpty();
            QueryCliHarness.AssertDiagnostics(qErr);
            queryHarness.Calls.ShouldBe(1);
            JsonDocument.Parse(File.ReadAllText(querySibling)).RootElement.GetProperty("operation").GetString()
                .ShouldBe("string-fixture.list-items");

            await using var commandHarness = new QueryCliHarness(commandResponse: true);
            string sendSibling = Path.Combine(storeDirectory, "send-sibling.json");
            (int sExit, string sOut, string sErr) = await commandHarness.InvokeAsync(
                ["send", "routing-fixture.renamed-aggregate", "--payload",
                    $$"""{"aggregate/~id":"{{QueryCliHarness.ItemId}}"}""", "--tenant", "session-tenant",
                    "--output", sendSibling], store: store);
            sExit.ShouldBe(0, sOut + sErr);
            sOut.ShouldBeEmpty();
            QueryCliHarness.AssertDiagnostics(sErr);
            commandHarness.Calls.ShouldBe(1);
            JsonDocument.Parse(File.ReadAllText(sendSibling)).RootElement.GetProperty("messageId").GetString()
                .ShouldBe("01J9MZHXT3RKM0VWXRXGSJDATK");

            AssertProfileAndTargetIntact(store.ProfilePath, originalProfileBytes, originalPermissions,
                store.ProfilePath, originalProfileBytes, secretToken);

            string setSibling = Path.Combine(storeDirectory, "set-sibling.json");
            (int setExit, string setOut, string setErr) = await InvokeAsync(store,
                ["config", "set", "dev", "tenant", "updated-tenant", "--output", setSibling]);
            setExit.ShouldBe(0, setOut + setErr);
            setOut.ShouldBeEmpty();
            setErr.ShouldBeEmpty();
            JsonDocument.Parse(File.ReadAllText(setSibling)).RootElement.GetProperty("field").GetString().ShouldBe("tenant");
            new ProfileStore(store.ProfilePath).Read().Profiles["dev"].Tenant.ShouldBe("updated-tenant");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    private static async Task<string> PrepareProfileAliasAsync(string directory, ProfileStore store, string temporary, string target)
    {
        if (target is "temporary" or "file-symlink-temporary" or "parent-symlink-temporary" or "hardlink-temporary")
        {
            File.WriteAllText(temporary, "active profile transaction");
        }

        if (target == "profile")
        {
            return store.ProfilePath;
        }

        if (target == "lock")
        {
            return store.ProfilePath + ".lock";
        }

        if (target is "temporary" or "missing-temporary")
        {
            return temporary;
        }

        if (target == "missing-temporary-case-variant")
        {
            return Path.Combine(Path.GetDirectoryName(temporary)!, Path.GetFileName(temporary).ToUpperInvariant());
        }

        if (target.StartsWith("file-symlink-", StringComparison.Ordinal))
        {
            string link = Path.Combine(directory, "file-link");
            string linkTarget = target switch
            {
                "file-symlink-lock" => store.ProfilePath + ".lock",
                "file-symlink-temporary" or "file-symlink-missing-temporary" => temporary,
                _ => store.ProfilePath,
            };
            File.CreateSymbolicLink(link, linkTarget);
            return link;
        }

        if (target.StartsWith("parent-symlink-", StringComparison.Ordinal))
        {
            string parentLink = Path.Combine(directory, "parent-link");
            Directory.CreateSymbolicLink(parentLink, Path.GetDirectoryName(store.ProfilePath)!);
            string fileName = target switch
            {
                "parent-symlink-lock" => Path.GetFileName(store.ProfilePath) + ".lock",
                "parent-symlink-temporary" or "parent-symlink-missing-temporary" => Path.GetFileName(temporary),
                _ => Path.GetFileName(store.ProfilePath),
            };
            return Path.Combine(parentLink, fileName);
        }

        string hardLink = Path.Combine(directory, "hardlink");
        string original = target switch
        {
            "hardlink-lock" => store.ProfilePath + ".lock",
            "hardlink-temporary" => temporary,
            _ => store.ProfilePath,
        };
        await CreateHardLinkAsync(hardLink, original);
        return hardLink;
    }

    private static void SwapDestinationToProfile(string destination, string profilePath, string aliasKind, string preparedHardLink)
    {
        if (aliasKind == "symlink")
        {
            if (File.Exists(destination))
            {
                File.Delete(destination);
            }

            File.CreateSymbolicLink(destination, profilePath);
            return;
        }

        File.Move(preparedHardLink, destination, overwrite: true);
    }

    private static ProfileStore CreateOutputProtectionProfile(string path, string token, bool useDev = true)
    {
        var store = new ProfileStore(path);
        store.Add("dev", LoopbackTestProfile(token));
        if (useDev)
        {
            store.Use("dev");
        }

        store.Set("dev", "tenant", "acme");
        store.Add("other", OtherProfile());
        return store;
    }

    private static string CaptureProfilePermissions(string profilePath)
    {
        if (OperatingSystem.IsWindows())
        {
            return new FileInfo(profilePath)
                .GetAccessControl(AccessControlSections.Access)
                .GetSecurityDescriptorSddlForm(AccessControlSections.Access);
        }

        UnixFileMode mode = File.GetUnixFileMode(profilePath);
        mode.ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite);
        return mode.ToString();
    }

    private static void AssertProfileAndTargetIntact(string profilePath, byte[] expectedProfileBytes,
        string expectedPermissions, string targetPath, byte[]? expectedTargetBytes, string expectedToken,
        string? expectedActiveProfile = "dev")
    {
        File.ReadAllBytes(profilePath).ShouldBe(expectedProfileBytes);
        CaptureProfilePermissions(profilePath).ShouldBe(expectedPermissions);
        ProfileSnapshot reopened = new ProfileStore(profilePath).Read();
        reopened.ActiveProfile.ShouldBe(expectedActiveProfile);
        reopened.Profiles.Count.ShouldBe(2);
        ConnectionProfile dev = reopened.Profiles["dev"];
        dev.Gateway.ShouldStartWith("http://127.0.0.1:");
        dev.Token.ShouldBe(expectedToken);
        dev.Tenant.ShouldBe("acme");
        if (expectedTargetBytes is null)
        {
            File.Exists(targetPath).ShouldBeFalse();
        }
        else
        {
            File.ReadAllBytes(targetPath).ShouldBe(expectedTargetBytes);
        }
    }

    private static async Task<(int Exit, string Output, string Error)> RunCliSubprocessAsync(
        string mcpCliHome, string[] arguments, bool keepStdinOpen = false, string? workingDirectory = null)
    {
        var start = new ProcessStartInfo
        {
            FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
            WorkingDirectory = workingDirectory ?? string.Empty,
            RedirectStandardInput = keepStdinOpen,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        foreach (string name in start.Environment.Keys
            .Where(name => name.StartsWith("EVENTSTORE_", StringComparison.OrdinalIgnoreCase)).ToArray())
        {
            start.Environment.Remove(name);
        }

        start.Environment["MCPCLI_HOME"] = mcpCliHome;
        start.ArgumentList.Add(typeof(CliRunner).Assembly.Location);
        foreach (string argument in arguments)
        {
            start.ArgumentList.Add(argument);
        }

        using Process process = Process.Start(start).ShouldNotBeNull();
        Task<string> stdout = process.StandardOutput.ReadToEndAsync();
        Task<string> stderr = process.StandardError.ReadToEndAsync();
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        timeout.CancelAfter(TimeSpan.FromSeconds(15));
        try
        {
            await process.WaitForExitAsync(timeout.Token);
        }
        catch (OperationCanceledException)
        {
            try
            {
                process.Kill(entireProcessTree: true);
            }
            catch (Exception exception) when (exception is InvalidOperationException or Win32Exception or AggregateException)
            {
                // The child or a descendant exited between cancellation and the kill request,
                // or part of the process tree could not be terminated.
            }

            using var teardown = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            try
            {
                await process.WaitForExitAsync(teardown.Token);
            }
            catch (OperationCanceledException)
            {
                // Do not hang test teardown if a killed child remains uninterruptible.
            }

            try
            {
                await Task.WhenAll(stdout, stderr).WaitAsync(TimeSpan.FromSeconds(5), CancellationToken.None);
            }
            catch (TimeoutException)
            {
                // Do not hang test teardown if a surviving descendant holds inherited pipes open.
            }

            throw;
        }

        return (process.ExitCode, await stdout, await stderr);
    }

    private static void AssertErrorJson(string output, string expected)
    {
        using JsonDocument actualDocument = JsonDocument.Parse(output);
        using JsonDocument expectedDocument = JsonDocument.Parse(expected);
        JsonElement.DeepEquals(actualDocument.RootElement, expectedDocument.RootElement).ShouldBeTrue(output);
    }

    private static string NewDirectory(bool physical = false)
    {
        string root = physical ? PhysicalFixturePath.TemporaryDirectory : Path.GetTempPath();
        string path = Path.Combine(root, "mcpcli-output-contract-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(path);
        return path;
    }
    /// <summary>JSON ignores a Windows-style writer terminator and writes identical LF bytes to files and stdout.</summary>
    [Fact]
    public async Task JsonUsesLfRegardlessOfWriterNewlineAsync()
    {
        string directory = NewDirectory();
        TextWriter original = Console.Out;
        TextWriter originalError = Console.Error;
        try
        {
            var output = new StringWriter { NewLine = "\r\n" };
            var error = new StringWriter { NewLine = "\r\n" };
            Console.SetOut(output);
            Console.SetError(error);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var runner = new CliRunner(store, () => SampleManifest);
            (await runner.InvokeAsync(["modules"], TestContext.Current.CancellationToken)).ShouldBe(0);
            string expected = output.ToString();
            expected.ShouldContain("\n");
            expected.ShouldNotContain("\r");
            expected.EndsWith("}\n", StringComparison.Ordinal).ShouldBeTrue();
            error.ToString().ShouldBeEmpty();
            output.GetStringBuilder().Clear();
            string file = Path.Combine(directory, "result.json");
            (await runner.InvokeAsync(["modules", "--output", file], TestContext.Current.CancellationToken)).ShouldBe(0);
            output.ToString().ShouldBeEmpty();
            File.ReadAllBytes(file).ShouldBe(System.Text.Encoding.UTF8.GetBytes(expected));
            (await runner.InvokeAsync(["unknown-verb"], TestContext.Current.CancellationToken)).ShouldBe(2);
            output.ToString().ShouldNotContain("\r");
            output.ToString().EndsWith("}\n", StringComparison.Ordinal).ShouldBeTrue();
            error.ToString().ShouldBeEmpty();
        }
        finally
        {
            Console.SetOut(original);
            Console.SetError(originalError);
            Directory.Delete(directory, recursive: true);
        }
    }

}
