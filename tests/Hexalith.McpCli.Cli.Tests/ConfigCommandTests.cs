using System.Diagnostics;
using System.Reflection;
using System.Text;
using System.Text.Json;
using Hexalith.McpCli.Cli;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Hosting;
using Hexalith.McpCli.Sample.Contracts;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using ModelContextProtocol.Server;
using NSubstitute;
using Shouldly;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Checks the CLI's profile verbs through the actual command parser.</summary>
public sealed class ConfigCommandTests
{
    private const string SuppliedToken = "supplied-secret-value";

    private const string StoredToken = "stored-secret-value";

    private const string SampleItemId = "01ARZ3NDEKTSV4RRFFQ69G5FAV";

    private const string SampleCommand = """{"ItemId":"01ARZ3NDEKTSV4RRFFQ69G5FAV","Title":"Hello"}""";

    private const string SampleQuery = """{"ItemId":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}""";

    private const string LoopbackGateway = "http://127.0.0.1:18170/";

    private const string LoopbackIssuer = "http://127.0.0.1:18080/realms/hexalith";

    private const string HostedGateway = "https://gateway.example/";

    private const string HostedIssuer = "https://auth.example/realms/hexalith";

    private const string DefaultAudience = "hexalith-eventstore";

    private static ConnectionProfile HostedProfile(
        string gateway = HostedGateway,
        string? format = null,
        string? tenant = null,
        bool? allowTenantOverride = null,
        IReadOnlyList<string>? allowedExtensions = null)
        => new(gateway, HostedIssuer, DefaultAudience, TokenSourceKinds.BearerEnv, null, format, tenant, allowTenantOverride, allowedExtensions);

    private static ConnectionProfile LoopbackProfile(
        string? token = StoredToken,
        string gateway = LoopbackGateway,
        string? format = null,
        string? tenant = null,
        bool? allowTenantOverride = null,
        IReadOnlyList<string>? allowedExtensions = null)
        => new(gateway, LoopbackIssuer, DefaultAudience, TokenSourceKinds.LoopbackToken, token, format, tenant, allowTenantOverride, allowedExtensions);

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

    private static string[] HostedAddFlags(string gateway = HostedGateway) =>
        ["--gateway", gateway, "--issuer", HostedIssuer, "--audience", DefaultAudience, "--token-source", TokenSourceKinds.BearerEnv];

    private static string[] LoopbackAddFlags(string gateway = LoopbackGateway) =>
        ["--gateway", gateway, "--issuer", LoopbackIssuer, "--audience", DefaultAudience, "--token-source", TokenSourceKinds.LoopbackToken];

    /// <summary>A profile can be added, selected, edited, listed, and removed without printing its secret.</summary>
    [Fact]
    public async Task ProfileCommandsRoundTripWithoutExposingTokenAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (int addExit, string added, _) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", "secret-value"]);
            addExit.ShouldBe(0);
            added.ShouldNotContain("secret-value");

            (int useExit, string selected, _) = await InvokeAsync(store, "config", "use", "dev");
            useExit.ShouldBe(0);
            JsonDocument.Parse(selected).RootElement.GetProperty("activeProfile").GetString().ShouldBe("dev");

            (int setExit, _, _) = await InvokeAsync(store, "config", "set", "dev", "tenant", "acme");
            setExit.ShouldBe(0);
            (int currentExit, string current, _) = await InvokeAsync(store, "config", "current");
            currentExit.ShouldBe(0);
            current.ShouldContain("secr***");
            current.ShouldNotContain("secret-value");
            JsonDocument.Parse(current).RootElement.GetProperty("tenant").GetString().ShouldBe("acme");

            (int listExit, string listing, _) = await InvokeAsync(store, "config", "profile", "list");
            listExit.ShouldBe(0);
            listing.ShouldContain("secr***");
            listing.ShouldNotContain("secret-value");

            (int removeExit, _, _) = await InvokeAsync(store, "config", "profile", "remove", "dev");
            removeExit.ShouldBe(0);
            store.Read().Profiles.ShouldBeEmpty();
            store.Read().ActiveProfile.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Profile selection uses the flag, environment, and active profile in that order.</summary>
    [Fact]
    public async Task CurrentUsesProfileSelectionPrecedenceAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("active", HostedProfile(tenant: "active-tenant"));
            store.Add("environment", HostedProfile(tenant: "environment-tenant"));
            store.Add("flag", HostedProfile(tenant: "flag-tenant"));
            store.Use("active");
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_PROFILE"] = "environment" };

            (int flagExit, string flagOutput, _) = await InvokeAsync(store, environment, null,
                "config", "current", "--profile", "flag");
            (int environmentExit, string environmentOutput, _) = await InvokeAsync(store, environment, null,
                "config", "current");
            (int activeExit, string activeOutput, _) = await InvokeAsync(store, new Dictionary<string, string?>(), null,
                "config", "current");

            flagExit.ShouldBe(0);
            environmentExit.ShouldBe(0);
            activeExit.ShouldBe(0);
            AssertCurrent(flagOutput, "flag", "flag-tenant", "flag");
            AssertCurrent(environmentOutput, "environment", "environment-tenant", "EVENTSTORE_PROFILE");
            AssertCurrent(activeOutput, "active", "active-tenant", "activeProfile");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Every supported environment setting flows through bootstrap with its exact source.</summary>
    [Fact]
    public async Task CurrentResolvesEverySupportedEnvironmentSettingAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("environment", LoopbackProfile(
                token: "profile-token", format: "table", tenant: "profile-tenant", allowTenantOverride: false));
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_GATEWAY"] = "https://environment.example/",
                ["EVENTSTORE_ISSUER"] = "https://auth.environment.example/realms/hexalith",
                ["EVENTSTORE_AUDIENCE"] = "hexalith-eventstore",
                ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv,
                ["EVENTSTORE_TOKEN"] = "environment-token",
                ["EVENTSTORE_TENANT"] = "environment-tenant",
                ["EVENTSTORE_ALLOW_TENANT_OVERRIDE"] = "true",
                ["EVENTSTORE_FORMAT"] = "json",
                ["EVENTSTORE_READ_ONLY"] = "true",
                ["EVENTSTORE_STRICT"] = "true",
            };

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "current");

            exit.ShouldBe(0, output + error);
            error.ShouldBeEmpty();
            output.ShouldNotContain("environment-token");
            JsonElement current = JsonDocument.Parse(output).RootElement;
            current.GetProperty("profile").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("gateway").GetString().ShouldBe("https://environment.example/");
            current.GetProperty("issuer").GetString().ShouldBe("https://auth.environment.example/realms/hexalith");
            current.GetProperty("audience").GetString().ShouldBe("hexalith-eventstore");
            current.GetProperty("tokenSource").GetString().ShouldBe(TokenSourceKinds.BearerEnv);
            current.GetProperty("token").GetString().ShouldBe("envi***");
            current.GetProperty("tenant").GetString().ShouldBe("environment-tenant");
            current.TryGetProperty("actor", out _).ShouldBeFalse();
            current.GetProperty("allowTenantOverride").GetBoolean().ShouldBeTrue();
            current.GetProperty("format").GetString().ShouldBe("json");
            current.GetProperty("readOnly").GetBoolean().ShouldBeTrue();
            current.GetProperty("strict").GetBoolean().ShouldBeTrue();
            current.GetProperty("allowedExtensions").GetArrayLength().ShouldBe(0);
            JsonElement sources = current.GetProperty("sources");
            foreach (string name in environment.Keys)
            {
                string field = name switch
                {
                    "EVENTSTORE_GATEWAY" => "gateway",
                    "EVENTSTORE_ISSUER" => "issuer",
                    "EVENTSTORE_AUDIENCE" => "audience",
                    "EVENTSTORE_TOKEN_SOURCE" => "tokenSource",
                    "EVENTSTORE_TOKEN" => "token",
                    "EVENTSTORE_TENANT" => "tenant",
                    "EVENTSTORE_ALLOW_TENANT_OVERRIDE" => "allowTenantOverride",
                    "EVENTSTORE_FORMAT" => "format",
                    "EVENTSTORE_READ_ONLY" => "readOnly",
                    _ => "strict",
                };
                sources.GetProperty(field).GetString().ShouldBe(name);
            }

            sources.GetProperty("profile").GetString().ShouldBe("default");
            sources.GetProperty("allowedExtensions").GetString().ShouldBe("default");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The executable uses the production environment reader when resolving current settings.</summary>
    [Fact]
    public async Task CurrentExecutableReadsProcessEnvironmentAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var startInfo = new ProcessStartInfo
            {
                FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
                RedirectStandardError = true,
                RedirectStandardOutput = true,
                UseShellExecute = false,
            };
            foreach (string name in startInfo.Environment.Keys
                .Where(name => name.StartsWith("EVENTSTORE_", StringComparison.Ordinal)).ToArray())
            {
                startInfo.Environment.Remove(name);
            }

            startInfo.Environment["MCPCLI_HOME"] = directory;
            startInfo.Environment["USERPROFILE"] = directory;
            startInfo.Environment["EVENTSTORE_TENANT"] = "process-tenant";
            startInfo.Environment["EVENTSTORE_READ_ONLY"] = "true";
            startInfo.ArgumentList.Add(typeof(CliRunner).Assembly.Location);
            startInfo.ArgumentList.Add("config");
            startInfo.ArgumentList.Add("current");

            using Process process = Process.Start(startInfo).ShouldNotBeNull();
            Task<string> output = process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
            Task<string> error = process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
            await process.WaitForExitAsync(TestContext.Current.CancellationToken);

            process.ExitCode.ShouldBe(0);
            (await error).ShouldBeEmpty();
            JsonElement current = JsonDocument.Parse(await output).RootElement;
            current.GetProperty("tenant").GetString().ShouldBe("process-tenant");
            current.GetProperty("readOnly").GetBoolean().ShouldBeTrue();
            JsonElement sources = current.GetProperty("sources");
            sources.GetProperty("tenant").GetString().ShouldBe("EVENTSTORE_TENANT");
            sources.GetProperty("readOnly").GetString().ShouldBe("EVENTSTORE_READ_ONLY");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The executable never expands an <c>@</c>-prefixed token as a response file or echoes it.</summary>
    [Fact]
    public async Task ExecutableStoresAtPrefixedTokenVerbatimAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string token = "@s3cretTokValue";
            var startInfo = new ProcessStartInfo
            {
                FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
                RedirectStandardError = true,
                RedirectStandardOutput = true,
                UseShellExecute = false,
            };
            foreach (string name in startInfo.Environment.Keys
                .Where(name => name.StartsWith("EVENTSTORE_", StringComparison.Ordinal)).ToArray())
            {
                startInfo.Environment.Remove(name);
            }

            startInfo.Environment["MCPCLI_HOME"] = directory;
            startInfo.Environment["USERPROFILE"] = directory;
            startInfo.ArgumentList.Add(typeof(CliRunner).Assembly.Location);
            foreach (string argument in (string[])["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", token])
            {
                startInfo.ArgumentList.Add(argument);
            }

            using Process process = Process.Start(startInfo).ShouldNotBeNull();
            Task<string> output = process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
            Task<string> error = process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
            await process.WaitForExitAsync(TestContext.Current.CancellationToken);

            string standardOutput = await output;
            string standardError = await error;
            process.ExitCode.ShouldBe(0, standardOutput + standardError);
            AssertNoSecret(standardOutput, standardError, token, token[1..], "Response file");
            new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json")).Read()
                .Profiles["dev"].Token.ShouldBe(token);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Redirected input creates and rotates credentials while a failed rotation preserves private state.</summary>
    [Fact]
    public async Task PrivateTokenInputPreservesProfileAndPermissionsAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string initial = "first-synthetic-private-token";
            string replacement = new string('a', 16_384);
            var environment = new Dictionary<string, string>();
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            string success = McpCliJson.SerializeText(new { name = "dev", activeProfile = (string?)null }) + "\n";

            (int exit, string output, string error) = await RunExecutableWithInputAsync(directory, environment,
                initial + "\r\n", ["config", "profile", "add", "dev", .. LoopbackAddFlags("http://127.0.0.1:18170"),
                "--token-input", "stdin"]);
            (exit, output, error).ShouldBe((0, success, ""));
            store.Read().Profiles["dev"].Token.ShouldBe(initial);
            store.Set("dev", "tenant", "acme");
            store.Set("dev", "allowTenantOverride", "true");
            store.Set("dev", "allowedExtensions", "trace-label");
            store.Use("dev");
            byte[] original = await File.ReadAllBytesAsync(store.ProfilePath, TestContext.Current.CancellationToken);
            UnixFileMode? mode = OperatingSystem.IsWindows() ? null : File.GetUnixFileMode(store.ProfilePath);

            (exit, output, error) = await RunExecutableWithInputAsync(directory, environment,
                "\n", "config", "profile", "rotate-token", "dev", "--token-input", "stdin");
            (exit, output, error).ShouldBe((2, McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                    Message: "Token input must contain one nonempty line of visible ASCII characters.") }) + "\n", ""));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
            if (!OperatingSystem.IsWindows())
            {
                File.GetUnixFileMode(store.ProfilePath).ShouldBe(mode!.Value);
            }

            (exit, output, error) = await RunExecutableWithInputAsync(directory, environment,
                "", "config", "profile", "rotate-token", "dev", "--token-input", "prompt");
            (exit, output, error).ShouldBe((2, McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                    Message: "A token prompt requires an interactive terminal.") }) + "\n", ""));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);

            (exit, output, error) = await RunExecutableWithInputAsync(directory, environment,
                replacement + "\r\n", "config", "profile", "rotate-token", "dev", "--token-input", "stdin");
            (exit, output, error).ShouldBe((0, McpCliJson.SerializeText(new { name = "dev", activeProfile = "dev" }) + "\n", ""));
            ProfileSnapshot snapshot = store.Read();
            snapshot.ActiveProfile.ShouldBe("dev");
            ConnectionProfile profile = snapshot.Profiles["dev"];
            profile.Token.ShouldBe(replacement);
            profile.Gateway.ShouldBe("http://127.0.0.1:18170");
            profile.Tenant.ShouldBe("acme");
            profile.AllowTenantOverride.ShouldBe(true);
            profile.AllowedExtensions.ShouldBe(["trace-label"]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Private and argument-based token sources cannot both be supplied.</summary>
    [Fact]
    public async Task ConflictingTokenInputsFailBeforeCreatingProfileAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            (int exit, string output, string error) = await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(),
                "", ["config", "profile", "add", "dev", .. LoopbackAddFlags(),
                "--token", SuppliedToken, "--token-input", "stdin"]);
            (exit, output, error).ShouldBe((2,
                McpCliJson.SerializeText(new { error = new OperationError("invalid_arguments", Argument: "token",
                    Message: "provide --token or --token-input") }) + "\n", ""));
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Private token input on non-loopback sources is refused before prompting, reading, or writing.</summary>
    [Theory]
    [InlineData(TokenSourceKinds.BearerEnv, "prompt")]
    [InlineData(TokenSourceKinds.BearerEnv, "stdin")]
    [InlineData(TokenSourceKinds.BearerStdin, "prompt")]
    [InlineData(TokenSourceKinds.BearerStdin, "stdin")]
    [InlineData(TokenSourceKinds.Oidc, "prompt")]
    [InlineData(TokenSourceKinds.Oidc, "stdin")]
    public async Task ProfileAddRejectsPrivateInputForNonLoopbackSourcesAsync(string tokenSource, string mode)
    {
        string directory = TemporaryDirectory();
        try
        {
            string failure = McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                Message: "Plaintext tokens are only permitted with tokenSource 'loopback-token' on a loopback gateway.") }) + "\n";

            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "",
                "config", "profile", "add", "dev", "--gateway", LoopbackGateway, "--issuer", LoopbackIssuer,
                "--audience", DefaultAudience, "--token-source", tokenSource, "--token-input", mode)).ShouldBe((2, failure, ""));
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Profiles without a stored loopback token cannot be rotated or open an input prompt.</summary>
    [Theory]
    [InlineData(TokenSourceKinds.BearerEnv, "stdin")]
    [InlineData(TokenSourceKinds.BearerEnv, "prompt")]
    [InlineData(TokenSourceKinds.BearerStdin, "stdin")]
    [InlineData(TokenSourceKinds.BearerStdin, "prompt")]
    [InlineData(TokenSourceKinds.Oidc, "stdin")]
    [InlineData(TokenSourceKinds.Oidc, "prompt")]
    public async Task RotationRejectsNonLoopbackTokenSourcesBeforeInputAsync(string tokenSource, string mode)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            store.Add("dev", new ConnectionProfile(LoopbackGateway, LoopbackIssuer, DefaultAudience, tokenSource));
            store.Use("dev");
            byte[] original = File.ReadAllBytes(store.ProfilePath);
            const string failure = """{"error":{"code":"configuration_invalid","message":"Token rotation applies only to loopback-token profiles."}}""";

            ProcessStartInfo startInfo = CreateExecutableStartInfo(directory, new Dictionary<string, string>(), redirectInput: true,
                ["config", "profile", "rotate-token", "dev", "--token-input", mode]);
            using Process process = Process.Start(startInfo).ShouldNotBeNull();
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
            timeout.CancelAfter(TimeSpan.FromSeconds(10));
            try
            {
                Task<string> output = process.StandardOutput.ReadToEndAsync(timeout.Token);
                Task<string> error = process.StandardError.ReadToEndAsync(timeout.Token);
                // Leave redirected stdin idle and open so an accidental read cannot see EOF.
                await Task.WhenAll(process.WaitForExitAsync(timeout.Token), output, error);
                process.ExitCode.ShouldBe(2);
                BothHeads.AssertJson(await output, failure);
                (await error).ShouldBeEmpty();
            }
            finally
            {
                if (!process.HasExited)
                {
                    process.Kill(entireProcessTree: true);
                    using var cleanup = new CancellationTokenSource(TimeSpan.FromSeconds(5));
                    await process.WaitForExitAsync(cleanup.Token);
                }
            }

            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Invalid stdin data cannot be stored or disclosed by a failed rotation.</summary>
    [Theory]
    [InlineData("first\nsecond")]
    [InlineData("first\r\nsecond")]
    [InlineData("first\n\n")]
    [InlineData("first\rsecond\n")]
    [InlineData("synthetic\r")]
    [InlineData("synthetic\tvalue\n")]
    [InlineData("synthetic\0value\n")]
    [InlineData("synthetic value\n")]
    [InlineData("synthetic\u007fvalue\n")]
    [InlineData("synthetic\u00e9\n")]
    [InlineData("\ufeffsynthetic\n")]
    [InlineData("over-limit", "Token input exceeds 16384 characters.")]
    [InlineData("invalid-utf8", "Stdin token input must use UTF-8.")]
    public async Task InvalidStdinTokenDoesNotChangeProfileAsync(string input, string? message = null)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            store.Add("dev", LoopbackProfile(SuppliedToken));
            byte[] original = File.ReadAllBytes(store.ProfilePath);
            byte[] inputBytes = input switch
            {
                "over-limit" => Encoding.UTF8.GetBytes(new string('t', 16_385)),
                "invalid-utf8" => [0xff, 0x0a],
                _ => Encoding.UTF8.GetBytes(input),
            };
            string failure = McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                Message: message ?? "Token input must contain one nonempty line of visible ASCII characters.") }) + "\n";

            (await RunExecutableWithBytesAsync(directory, new Dictionary<string, string>(), inputBytes,
                "config", "profile", "rotate-token", "dev", "--token-input", "stdin")).ShouldBe((2, failure, ""));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Rotation reports invalid arguments before consuming input or updating the stored profile.</summary>
    [Theory]
    [InlineData("name", "profile name is required", "--token-input", "stdin")]
    [InlineData("token", "provide --token-input for rotation without --token", "dev")]
    [InlineData("token", "provide --token-input for rotation without --token", "dev", "--token-input", "stdin", "--token", SuppliedToken)]
    [InlineData("tokenInput", "Token input must be prompt or stdin.", "missing", "--token-input", "unknown")]
    [InlineData("gateway", "config profile rotate-token does not accept --gateway/--url; use config profile add to change the Gateway URL", "dev", "--token-input", "stdin", "--url", "https://other.example/")]
    [InlineData("gateway", "config profile rotate-token does not accept --gateway/--url; use config profile add to change the Gateway URL", "dev", "--token-input", "stdin", "--gateway", "https://other.example/")]
    [InlineData("issuer", "config profile rotate-token does not accept --issuer; use config profile add to change connection settings", "dev", "--token-input", "stdin", "--issuer", "https://other.example/realms/x")]
    [InlineData("audience", "config profile rotate-token does not accept --audience; use config profile add to change connection settings", "dev", "--token-input", "stdin", "--audience", "other-aud")]
    [InlineData("tokenSource", "config profile rotate-token does not accept --token-source; use config profile add to change connection settings", "dev", "--token-input", "stdin", "--token-source", "bearer-env")]
    [InlineData("tenant", "config profile rotate-token does not accept --tenant and wrote nothing; rerun it without --tenant, then run config set PROFILE tenant VALUE", "dev", "--token-input", "stdin", "--tenant", "acme")]
    [InlineData("allowTenantOverride", "config profile rotate-token does not accept --allow-tenant-override and wrote nothing; rerun it without --allow-tenant-override, then run config set PROFILE allowTenantOverride VALUE", "dev", "--token-input", "stdin", "--allow-tenant-override=false")]
    public async Task InvalidRotationArgumentsDoNotChangeProfileAsync(string argument, string message, params string[] args)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            store.Add("dev", LoopbackProfile(SuppliedToken));
            byte[] original = File.ReadAllBytes(store.ProfilePath);
            string failure = McpCliJson.SerializeText(new { error = new OperationError("invalid_arguments",
                Argument: argument, Message: message) }) + "\n";

            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "",
                ["config", "profile", "rotate-token", .. args])).ShouldBe((2, failure, ""));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Invalid mode takes precedence over an invalid profile name and output destination on add.</summary>
    [Fact]
    public async Task AddRejectsUnknownTokenModeBeforePreflightAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            string failure = McpCliJson.SerializeText(new { error = new OperationError("invalid_arguments", Argument: "tokenInput",
                Message: "Token input must be prompt or stdin.") }) + "\n";
            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "",
                "config", "profile", "add", "invalid name", "--url", "https://gateway.example/", "--token-input", "unknown",
                "--output", Path.Combine(directory, "missing", "result.json"))).ShouldBe((2, failure, ""));
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Private profile mutations refuse unwritable and protected result destinations before opening the prompt.</summary>
    [Theory]
    [InlineData("add", false)]
    [InlineData("add", true)]
    [InlineData("rotate-token", false)]
    [InlineData("rotate-token", true)]
    public async Task ProfileMutationPreflightsOutputBeforeReadingInputAsync(string verb, bool outputIsProfilePath)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            store.Add("dev", LoopbackProfile(SuppliedToken));
            byte[] original = File.ReadAllBytes(store.ProfilePath);
            string failure = McpCliJson.SerializeText(new { error = new OperationError("internal_error",
                Message: "The result destination cannot be written; no request was sent.") }) + "\n";

            string[] options = verb == "add" ? LoopbackAddFlags() : [];
            string outputPath = outputIsProfilePath ? store.ProfilePath : Path.Combine(directory, "missing", "result.json");
            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "",
                ["config", "profile", verb, "dev", .. options, "--token-input", "prompt", "--output", outputPath]))
                .ShouldBe((2, failure, ""));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Private rotation renders the profile name and active selection as a table.</summary>
    [Fact]
    public async Task RotateTokenRendersFieldValueTableAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string replacement = "synthetic-rotation";
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            store.Add("dev", LoopbackProfile(SuppliedToken));
            store.Use("dev");

            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), replacement + "\n",
                "config", "profile", "rotate-token", "dev", "--token-input", "stdin", "--format", "table"))
                .ShouldBe((0, TableOutput("name\t\"dev\"", "activeProfile\t\"dev\""), ""));
            store.Read().Profiles["dev"].Token.ShouldBe(replacement);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Both private mutation commands observe caller cancellation after a competing lock forces a retry.</summary>
    [Theory]
    [InlineData("add")]
    [InlineData("rotate-token")]
    public async Task ProfileMutationCancelsWhileWaitingForLockAsync(string verb)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(StoredToken));
            byte[] original = File.ReadAllBytes(store.ProfilePath);
            string[] options = verb == "add" ? LoopbackAddFlags() : [];
            var environment = new Dictionary<string, string> { ["MCPCLI_STDIO_CANCEL_ON_LOCK_RETRY"] = "1" };
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
            deadline.CancelAfter(TimeSpan.FromSeconds(20));

            using (File.Open(store.ProfilePath + ".lock", FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            using (Process process = McpStdioProcessTests.Start(directory, environment,
                ["config", "profile", verb, "dev", .. options, "--token-input", "stdin"]))
            {
                try
                {
                    Task<string> output = process.StandardOutput.ReadToEndAsync(deadline.Token);
                    Task<string> error = process.StandardError.ReadToEndAsync(deadline.Token);
                    await process.StandardInput.BaseStream.WriteAsync("new-token\n"u8.ToArray(), deadline.Token);
                    process.StandardInput.Close();
                    await process.WaitForExitAsync(deadline.Token);

                    (process.ExitCode, await output, await error).ShouldBe((130, "", ""));
                }
                finally
                {
                    if (!process.HasExited)
                    {
                        process.Kill(entireProcessTree: true);
                        using var cleanup = new CancellationTokenSource(TimeSpan.FromSeconds(5));
                        await process.WaitForExitAsync(cleanup.Token);
                    }
                }
            }

            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
            Directory.EnumerateFiles(directory, "mcpcli.json.tmp-*").ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Remote HTTP gateways are refused on profile mutation and before either head starts.</summary>
    [Theory]
    [InlineData("http://gateway.example/")]
    [InlineData("http://loopback/")]
    [InlineData("http://localhost/")]
    public async Task BothHeadsAndProfileMutationRequireHttpsForRemoteTokensAsync(string remote)
    {
        string directory = TemporaryDirectory();
        try
        {
            string failure = McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                Message: "A gateway URL must use HTTPS or a loopback IP address.") }) + "\n";
            string[] remoteFlags = ["--gateway", remote, "--issuer", HostedIssuer, "--audience", DefaultAudience,
                "--token-source", TokenSourceKinds.LoopbackToken, "--token", SuppliedToken];
            (await RunExecutableAsync(directory, ["config", "profile", "add", "dev", .. remoteFlags]))
                .ShouldBe((2, failure, ""));
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
            (await RunExecutableAsync(directory, ["modules", .. remoteFlags]))
                .ShouldBe((2, failure, ""));
            (await RunExecutableAsync(directory, ["mcp", .. remoteFlags]))
                .ShouldBe((2, "", failure));
            // Even with bearer-env (no plaintext token in file), remote HTTP gateway is refused.
            (await RunExecutableAsync(directory, ["config", "profile", "add", "dev", .. HostedAddFlags(remote)]))
                .ShouldBe((2, failure, ""));
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Both private input modes validate remote HTTP before trying to read a credential.</summary>
    [Theory]
    [InlineData("stdin")]
    [InlineData("prompt")]
    public async Task AddRejectsRemoteHttpBeforeReadingPrivateInputAsync(string mode)
    {
        string directory = TemporaryDirectory();
        try
        {
            string failure = McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                Message: "A gateway URL must use HTTPS or a loopback IP address.") }) + "\n";

            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "",
                ["config", "profile", "add", "dev", .. LoopbackAddFlags("http://gateway.example/"), "--token-input", mode]))
                .ShouldBe((2, failure, ""));
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A legacy v1 profile is rejected on every read and a hosted plaintext-token profile is refused.</summary>
    [Theory]
    [InlineData("http://gateway.example/")]
    [InlineData("http://localhost:18170/")]
    public async Task LegacyProfileCanBeReplacedAndReconfiguredAsync(string oldUrl)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            Directory.CreateDirectory(Path.GetDirectoryName(store.ProfilePath)!);
            File.WriteAllText(store.ProfilePath, $$"""
                {"version":1,"activeProfile":"dev","profiles":{"dev":{"url":"{{oldUrl}}","token":"old-token","tenant":"acme","actor":"operator"} } }
                """);
            byte[] original = File.ReadAllBytes(store.ProfilePath);

            const string retired = "The mcpcli v1 profile format is retired. Move the old file aside privately or choose a fresh absolute MCPCLI_HOME, "
                + "then run config profile add NAME --gateway URL --issuer URL --audience AUDIENCE --token-source SOURCE.";
            string failure = McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid", Message: retired) }) + "\n";
            string readFailure = McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                Message: "Invalid mcpcli profile file: " + retired) }) + "\n";
            (await RunExecutableAsync(directory, "config", "current")).ShouldBe((2, readFailure, ""));
            (await RunExecutableAsync(directory, "config", "set", "dev", "tenant", "another")).ShouldBe((2, failure, ""));
            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "new-token",
                "config", "profile", "rotate-token", "dev", "--token-input", "stdin")).ShouldBe((2, failure, ""));
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);

            (int explicitExit, string explicitOutput, string explicitError) = await RunExecutableAsync(directory,
                ["config", "current", .. HostedAddFlags()]);
            (explicitExit, explicitError).ShouldBe((0, ""));
            using JsonDocument current = JsonDocument.Parse(explicitOutput);
            current.RootElement.GetProperty("gateway").GetString().ShouldBe(HostedGateway);
            current.RootElement.GetProperty("profile").ValueKind.ShouldBe(JsonValueKind.Null);
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);

            // Hosted HTTPS gateway with plaintext loopback-token is refused too.
            File.Delete(store.ProfilePath);
            (int hostedPlaintextExit, string hostedPlaintextOutput, _) = await RunExecutableWithInputAsync(directory,
                new Dictionary<string, string>(), "new-token",
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(HostedGateway), "--token-input", "stdin"]);
            hostedPlaintextExit.ShouldBe(2);
            AssertError(hostedPlaintextOutput, "configuration_invalid").GetProperty("message").GetString()
                .ShouldBe("Plaintext bearer tokens are forbidden for non-loopback gateways; use a non-plaintext tokenSource (bearer-env, bearer-stdin, or oidc).");

            // Replacing with a valid v2 loopback-token profile succeeds and can be configured with config set.
            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "new-token",
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token-input", "stdin"]))
                .ShouldBe((0, McpCliJson.SerializeText(new { name = "dev", activeProfile = (string?)null }) + "\n", ""));
            store.Read().Profiles["dev"].ShouldBe(LoopbackProfile("new-token"));
            foreach ((string field, string value) in new[] { ("tenant", "acme"), ("allowTenantOverride", "true") })
            {
                (await RunExecutableAsync(directory, "config", "set", "dev", field, value))
                    .ShouldBe((0, McpCliJson.SerializeText(new { profile = "dev", field }) + "\n", ""));
            }

            store.Read().Profiles["dev"].ShouldBe(LoopbackProfile("new-token", tenant: "acme", allowTenantOverride: true));
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A numeric IPv6 loopback URL can be saved and resolved with a credential.</summary>
    [Fact]
    public async Task CredentialedIpv6LoopbackIsAllowedAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string url = "http://[::1]:18170/";
            string success = McpCliJson.SerializeText(new { name = "dev", activeProfile = (string?)null }) + "\n";
            (await RunExecutableWithInputAsync(directory, new Dictionary<string, string>(), "ipv6-token\n",
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(url), "--token-input", "stdin"])).ShouldBe((0, success, ""));
            (int exit, string output, string error) = await RunExecutableAsync(directory, "config", "current", "--profile", "dev");
            (exit, error).ShouldBe((0, ""));
            using var current = JsonDocument.Parse(output);
            current.RootElement.GetProperty("gateway").GetString().ShouldBe(url);
            current.RootElement.GetProperty("token").GetString().ShouldBe("ipv6***");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Refused localhost credentials produce no requests even when a real Gateway can accept them.</summary>
    [Fact]
    public async Task RefusedLocalhostCredentialsSendNoGatewayRequestsAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            string url = new UriBuilder(gateway.Url) { Host = "localhost" }.Uri.ToString();
            string failure = McpCliJson.SerializeText(new { error = new OperationError("configuration_invalid",
                Message: "A gateway URL must use HTTPS or a loopback IP address.") }) + "\n";
            const string payload = """{"PartyId":"private-forward","Type":"Person","PersonDetails":{"FirstName":"Private","LastName":"Forward"}}""";

            (await RunExecutableAsync(directory, ["send", "parties.create-party", "--tenant", "tenant-a", "--payload", payload,
                .. LoopbackAddFlags(url), "--token", SuppliedToken])).ShouldBe((2, failure, ""));
            gateway.Requests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Only the private forward receives a bearer token even when a proxy is configured.</summary>
    [Fact]
    public async Task CredentialedLoopbackBypassesHttpProxyAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(ScriptedGateway.AcceptCommand));
            await using var proxy = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            var environment = new Dictionary<string, string>
            {
                ["http_proxy"] = proxy.Url,
                ["HTTP_PROXY"] = proxy.Url,
                ["no_proxy"] = "",
                ["NO_PROXY"] = "",
            };
            const string payload = """{"PartyId":"private-forward","Type":"Person","PersonDetails":{"FirstName":"Private","LastName":"Forward"}}""";
            (int exit, string output, string error) = await RunExecutableAsync(directory, environment,
                ["send", "parties.create-party", "--tenant", "tenant-a", "--payload", payload,
                .. LoopbackAddFlags(gateway.Url), "--token", SuppliedToken]);
            exit.ShouldBe(0, output + error);
            AssertNoSecret(output, error, SuppliedToken);
            gateway.PostRequests.ShouldHaveSingleItem().Headers["Authorization"].ShouldBe("Bearer " + SuppliedToken);
            proxy.Requests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The HTTPS gateway handler disables proxies for loopback only, irrespective of token provider.</summary>
    [Theory]
    [InlineData("https://127.0.0.1:18170/", TokenSourceKinds.LoopbackToken, false)]
    [InlineData("https://localhost:18170/", TokenSourceKinds.LoopbackToken, false)]
    [InlineData("https://[::1]:18170/", TokenSourceKinds.BearerEnv, false)]
    [InlineData(HostedGateway, TokenSourceKinds.BearerEnv, true)]
    public void HttpsGatewayPrimaryHandlerUsesProxiesOnlyForNonLoopback(string gateway, string tokenSource, bool useProxy)
    {
        var input = new SettingsInput(Gateway: gateway, Issuer: HostedIssuer, Audience: DefaultAudience,
            TokenSource: tokenSource, Token: tokenSource == TokenSourceKinds.LoopbackToken ? SuppliedToken : null);
        using IHost host = HostFactory.Create(input, new ProfileStore(), out OperationError? error, readEnvironment: _ => null)
            .ShouldNotBeNull();
        error.ShouldBeNull();
        IHttpMessageHandlerFactory factory = host.Services.GetRequiredService<IHttpMessageHandlerFactory>();

        HttpMessageHandler handler = factory.CreateHandler(GatewayCatalogMetadataClient.HttpClientName);
        while (handler is DelegatingHandler delegatingHandler)
        {
            handler = delegatingHandler.InnerHandler.ShouldNotBeNull();
        }

        handler.ShouldBeOfType<SocketsHttpHandler>().UseProxy.ShouldBe(useProxy);
    }

    /// <summary>Bare boolean flags are explicit true values and the current document is complete.</summary>
    [Fact]
    public async Task CurrentBindsBareFlagsAndEmitsAllValuesAndSourcesAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, string error) = await InvokeAsync(store,
                "config", "current", "--allow-tenant-override", "--read-only", "--strict");

            exit.ShouldBe(0);
            error.ShouldBeEmpty();
            JsonElement current = JsonDocument.Parse(output).RootElement;
            current.GetProperty("profile").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("gateway").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("issuer").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("audience").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("tokenSource").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("token").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("tenant").ValueKind.ShouldBe(JsonValueKind.Null);
            current.TryGetProperty("actor", out _).ShouldBeFalse();
            current.GetProperty("allowTenantOverride").GetBoolean().ShouldBeTrue();
            current.GetProperty("allowedExtensions").GetArrayLength().ShouldBe(0);
            current.GetProperty("format").GetString().ShouldBe("json");
            current.GetProperty("output").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("readOnly").GetBoolean().ShouldBeTrue();
            current.GetProperty("strict").GetBoolean().ShouldBeTrue();
            JsonElement sources = current.GetProperty("sources");
            sources.GetProperty("allowTenantOverride").GetString().ShouldBe("flag");
            sources.GetProperty("readOnly").GetString().ShouldBe("flag");
            sources.GetProperty("strict").GetString().ShouldBe("flag");
            sources.GetProperty("output").GetString().ShouldBe("default");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Explicit false boolean flags override inherited true values.</summary>
    [Fact]
    public async Task CurrentFalseFlagsOverrideInheritedTrueValuesAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile(allowTenantOverride: true));
            store.Use("dev");
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_READ_ONLY"] = "true",
                ["EVENTSTORE_STRICT"] = "true",
            };

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "current", "--allow-tenant-override", "false", "--read-only", "false", "--strict", "false");

            exit.ShouldBe(0);
            error.ShouldBeEmpty();
            JsonElement current = JsonDocument.Parse(output).RootElement;
            current.GetProperty("allowTenantOverride").GetBoolean().ShouldBeFalse();
            current.GetProperty("readOnly").GetBoolean().ShouldBeFalse();
            current.GetProperty("strict").GetBoolean().ShouldBeFalse();
            JsonElement sources = current.GetProperty("sources");
            sources.GetProperty("allowTenantOverride").GetString().ShouldBe("flag");
            sources.GetProperty("readOnly").GetString().ShouldBe("flag");
            sources.GetProperty("strict").GetString().ShouldBe("flag");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Allowed extension output is deterministic regardless of stored order.</summary>
    [Fact]
    public async Task CurrentOrdersAllowedExtensionsAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile(allowedExtensions: ["zeta", "Alpha", "beta"]));
            store.Use("dev");

            (int exit, string output, string error) = await InvokeAsync(store, "config", "current");

            exit.ShouldBe(0);
            error.ShouldBeEmpty();
            JsonElement extensions = JsonDocument.Parse(output).RootElement.GetProperty("allowedExtensions");
            extensions.EnumerateArray().Select(item => item.GetString()).ShouldBe(["Alpha", "beta", "zeta"]);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Current can report and use its explicit output path.</summary>
    [Fact]
    public async Task CurrentIncludesOutputSettingAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string resultPath = Path.Combine(directory, "current.json");

            (int exit, string output, string error) = await InvokeAsync(store,
                "config", "current", "--output", resultPath);

            exit.ShouldBe(0);
            output.ShouldBeEmpty();
            error.ShouldBeEmpty();
            JsonElement current = JsonDocument.Parse(File.ReadAllText(resultPath)).RootElement;
            current.GetProperty("output").GetString().ShouldBe(resultPath);
            current.GetProperty("sources").GetProperty("output").GetString().ShouldBe("flag");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Configuration table values and result files keep HTML-sensitive ASCII readable and escape non-ASCII text.</summary>
    [Fact]
    public async Task ConfigurationTextKeepsHtmlSensitiveCharactersReadableAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string audience = "O'Brien+<ops>&aud";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", new ConnectionProfile("https://gateway.example/", "https://auth.example/realms/hexalith",
                audience, TokenSourceKinds.BearerEnv, null, "json", "acme", false, []));
            store.Use("dev");
            string target = Path.Combine(directory, "current.json");

            (int tableExit, string table, string tableError) = await InvokeAsync(store, "config", "current", "--format", "table", "--tenant", "caf\u00E9");
            (int fileExit, string fileOutput, string fileError) = await InvokeAsync(store, "config", "current", "--output", target, "--tenant", "caf\u00E9");

            (tableExit, tableError, fileExit, fileOutput, fileError).ShouldBe((0, string.Empty, 0, string.Empty, string.Empty));
            const string escapedAudience = "\"O'Brien+<ops>&aud\"";
            table.Split(Environment.NewLine).ShouldContain("audience\t" + escapedAudience);
            table.Split(Environment.NewLine).ShouldContain("tenant\t\"caf\\u00E9\"");
            table.All(char.IsAscii).ShouldBeTrue();
            string written = await File.ReadAllTextAsync(target, TestContext.Current.CancellationToken);
            written.ShouldContain("\"audience\": " + escapedAudience);
            written.ShouldContain("\"tenant\": \"caf\\u00E9\"");
            written.All(char.IsAscii).ShouldBeTrue();
            JsonDocument.Parse(written).RootElement.GetProperty("audience").GetString().ShouldBe(audience);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Table output includes every resolved field, all sources, and only the masked token.</summary>
    [Fact]
    public async Task CurrentTableIncludesEveryValueAndSourceWithoutRawTokenAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string token = "secret-value";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", new ConnectionProfile(
                "http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/hexalith", "hexalith-eventstore",
                TokenSourceKinds.LoopbackToken, token, "json", "acme", true, ["trace-id"]));
            store.Use("dev");
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_READ_ONLY"] = "true",
                ["EVENTSTORE_STRICT"] = "true",
            };

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "current", "--format", "table");

            exit.ShouldBe(0);
            error.ShouldBeEmpty();
            output.ShouldContain("secr***");
            output.ShouldNotContain(token);
            string[] rows = output.Split(Environment.NewLine, StringSplitOptions.RemoveEmptyEntries);
            rows[0].ShouldBe("FIELD\tVALUE");
            rows.Length.ShouldBe(15);
            rows.Skip(1).ShouldAllBe(row => row.Count(character => character == '\t') == 1);
            rows.Skip(1).Select(row => row[..row.IndexOf('\t')]).ShouldBe([
                "profile", "gateway", "issuer", "audience", "tokenSource", "token", "tenant",
                "allowTenantOverride", "allowedExtensions", "format", "output", "readOnly", "strict", "sources",
            ]);
            rows.ShouldContain("profile\t\"dev\"");
            rows.ShouldContain("gateway\t\"http://127.0.0.1:18170/\"");
            rows.ShouldContain("issuer\t\"http://127.0.0.1:18080/realms/hexalith\"");
            rows.ShouldContain("audience\t\"hexalith-eventstore\"");
            rows.ShouldContain("tokenSource\t\"loopback-token\"");
            rows.ShouldContain("token\t\"secr***\"");
            rows.ShouldContain("tenant\t\"acme\"");
            rows.ShouldContain("allowTenantOverride\ttrue");
            rows.ShouldContain("allowedExtensions\t[\"trace-id\"]");
            rows.ShouldContain("format\t\"table\"");
            rows.ShouldContain("output\tnull");
            rows.ShouldContain("readOnly\ttrue");
            rows.ShouldContain("strict\ttrue");
            string sourceRow = rows.Single(row => row.StartsWith("sources\t", StringComparison.Ordinal));
            JsonElement sources = JsonDocument.Parse(sourceRow["sources\t".Length..]).RootElement;
            sources.EnumerateObject().Select(property => property.Name).ShouldBe([
                "profile", "gateway", "issuer", "audience", "tokenSource", "token", "tenant", "format",
                "allowTenantOverride", "readOnly", "strict", "output", "allowedExtensions",
            ], ignoreOrder: true);
            sources.GetProperty("profile").GetString().ShouldBe("activeProfile");
            sources.GetProperty("format").GetString().ShouldBe("flag");
            sources.GetProperty("output").GetString().ShouldBe("default");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Whitespace-only output is rejected before any file can be created.</summary>
    [Fact]
    public async Task CurrentRejectsWhitespaceOutputWithoutWritingAsync()
    {
        string directory = TemporaryDirectory();
        string originalDirectory = Environment.CurrentDirectory;
        try
        {
            Environment.CurrentDirectory = directory;
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, string error) = await InvokeAsync(store,
                "config", "current", "--output", " ");

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            JsonElement document = JsonDocument.Parse(output).RootElement;
            document.EnumerateObject().Select(property => property.Name).ShouldBe(["error"]);
            JsonElement configurationError = document.GetProperty("error");
            configurationError.GetProperty("code").GetString().ShouldBe("configuration_invalid");
            configurationError.GetProperty("message").GetString().ShouldNotBeNull().ShouldContain("flag");
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Environment.CurrentDirectory = originalDirectory;
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Known malformed sources produce only the canonical configuration error.</summary>
    [Theory]
    [InlineData("EVENTSTORE_URL", "not-a-url")]
    [InlineData("EVENTSTORE_GATEWAY", "not-a-url")]
    [InlineData("EVENTSTORE_ISSUER", "not-an-issuer")]
    [InlineData("EVENTSTORE_AUDIENCE", " ")]
    [InlineData("EVENTSTORE_TOKEN_SOURCE", "unknown")]
    [InlineData("EVENTSTORE_FORMAT", "yaml")]
    [InlineData("EVENTSTORE_TOKEN", " ")]
    [InlineData("EVENTSTORE_TENANT", " ")]
    [InlineData("EVENTSTORE_ACTOR", " ")]
    [InlineData("EVENTSTORE_READ_ONLY", "yes")]
    public async Task CurrentNamesInvalidEnvironmentSourceAsync(string name, string value)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string?> { [name] = value };
            if (name is "EVENTSTORE_URL" or "EVENTSTORE_GATEWAY" or "EVENTSTORE_ISSUER" or "EVENTSTORE_AUDIENCE"
                or "EVENTSTORE_TOKEN_SOURCE" or "EVENTSTORE_TOKEN")
            {
                if (name != "EVENTSTORE_URL")
                {
                    environment.TryAdd("EVENTSTORE_GATEWAY", HostedGateway);
                }

                environment.TryAdd("EVENTSTORE_ISSUER", HostedIssuer);
                environment.TryAdd("EVENTSTORE_AUDIENCE", DefaultAudience);
                environment.TryAdd("EVENTSTORE_TOKEN_SOURCE", TokenSourceKinds.BearerEnv);
            }

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "current");

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            JsonElement document = JsonDocument.Parse(output).RootElement;
            document.EnumerateObject().Select(property => property.Name).ShouldBe(["error"]);
            JsonElement configurationError = document.GetProperty("error");
            configurationError.GetProperty("code").GetString().ShouldBe("configuration_invalid");
            configurationError.GetProperty("message").GetString().ShouldNotBeNull().ShouldContain(name);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The legacy URL flag still supplies the gateway in a complete v2 connection tuple.</summary>
    [Fact]
    public async Task CurrentAcceptsUrlFlagAliasInAtomicConnectionAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (int exit, string output, string error) = await InvokeAsync(store, "config", "current",
                "--url", HostedGateway, "--issuer", HostedIssuer, "--audience", DefaultAudience,
                "--token-source", TokenSourceKinds.BearerEnv);

            exit.ShouldBe(0);
            error.ShouldBeEmpty();
            using JsonDocument document = JsonDocument.Parse(output);
            document.RootElement.GetProperty("gateway").GetString().ShouldBe(HostedGateway);
            document.RootElement.GetProperty("sources").GetProperty("gateway").GetString().ShouldBe("flag");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A missing environment-selected profile returns the canonical source-specific error.</summary>
    [Fact]
    public async Task CurrentNamesMissingEnvironmentProfileSourceAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_PROFILE"] = "missing" };

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "current");

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            JsonElement document = JsonDocument.Parse(output).RootElement;
            document.EnumerateObject().Select(property => property.Name).ShouldBe(["error"]);
            JsonElement configurationError = document.GetProperty("error");
            configurationError.GetProperty("code").GetString().ShouldBe("configuration_invalid");
            configurationError.GetProperty("message").GetString()
                .ShouldBe("The selected profile 'missing' from EVENTSTORE_PROFILE does not exist.");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A missing flag-selected profile returns the canonical flag-source error.</summary>
    [Fact]
    public async Task CurrentNamesMissingFlagProfileSourceAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, string error) = await InvokeAsync(store,
                "config", "current", "--profile", "missing");

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            JsonElement document = JsonDocument.Parse(output).RootElement;
            document.EnumerateObject().Select(property => property.Name).ShouldBe(["error"]);
            JsonElement configurationError = document.GetProperty("error");
            configurationError.GetProperty("code").GetString().ShouldBe("configuration_invalid");
            configurationError.GetProperty("message").GetString()
                .ShouldBe("The selected profile 'missing' from flag does not exist.");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An invalid stored allowlist returns the canonical profile-source error.</summary>
    [Fact]
    public async Task CurrentNamesInvalidProfileAllowlistSourceAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            File.WriteAllText(store.ProfilePath, """
                {"version":2,"activeProfile":"dev","profiles":{"dev":{"gateway":"https://gateway.example/","issuer":"https://auth.example/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"bearer-env","allowedExtensions":["../unsafe"]}}}
                """);

            (int exit, string output, string error) = await InvokeAsync(store, "config", "current");

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            JsonElement document = JsonDocument.Parse(output).RootElement;
            document.EnumerateObject().Select(property => property.Name).ShouldBe(["error"]);
            JsonElement configurationError = document.GetProperty("error");
            configurationError.GetProperty("code").GetString().ShouldBe("configuration_invalid");
            configurationError.GetProperty("message").GetString()
                .ShouldBe("Invalid mcpcli profile file: A profile has invalid allowed extension keys.");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Inspection ignores the admin profile path and environment namespace.</summary>
    [Fact]
    public async Task CurrentDoesNotReadAdminConfigurationAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            Directory.CreateDirectory(directory);
            const string adminSecret = "admin-secret-value";
            File.WriteAllText(Path.Combine(directory, "profiles.json"), JsonSerializer.Serialize(new
            {
                activeProfile = "admin",
                profiles = new { admin = new { url = "https://admin.example/", token = adminSecret } },
            }));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_ADMIN_URL"] = "https://admin-environment.example/",
                ["EVENTSTORE_ADMIN_TOKEN"] = adminSecret,
            };

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "current");

            exit.ShouldBe(0);
            output.ShouldNotContain(adminSecret);
            error.ShouldNotContain(adminSecret);
            JsonElement current = JsonDocument.Parse(output).RootElement;
            current.GetProperty("profile").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("gateway").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("issuer").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("audience").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("tokenSource").ValueKind.ShouldBe(JsonValueKind.Null);
            current.GetProperty("token").ValueKind.ShouldBe(JsonValueKind.Null);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Inspection is offline and never evaluates the Contracts manifest.</summary>
    [Fact]
    public async Task CurrentWithoutUrlDoesNotBuildCatalogAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            int manifestReads = 0;
            IReadOnlyList<Assembly> ThrowingManifest()
            {
                manifestReads++;
                throw new InvalidOperationException("The manifest must remain lazy.");
            }

            (int exit, string output, string error) = await InvokeAsync(store,
                new Dictionary<string, string?>(), ThrowingManifest, "config", "current");

            exit.ShouldBe(0);
            error.ShouldBeEmpty();
            JsonDocument.Parse(output).RootElement.GetProperty("gateway").ValueKind.ShouldBe(JsonValueKind.Null);
            manifestReads.ShouldBe(0);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Read-only settings resolved by the MCP verb remove the command tool from advertisement.</summary>
    [Fact]
    public async Task McpReadOnlyOmitsSendCommandAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            int hostRuns = 0;
            Task<int> InspectMcpAsync(IHost host, CancellationToken cancellationToken)
            {
                cancellationToken.ThrowIfCancellationRequested();
                hostRuns++;
                host.Services.GetRequiredService<ResolvedSettings>().ReadOnly.ShouldBeTrue();
                McpServerPrimitiveCollection<McpServerTool> tools = host.Services
                    .GetRequiredService<IOptions<McpServerOptions>>().Value.ToolCollection.ShouldNotBeNull();
                tools.Select(tool => tool.ProtocolTool.Name).ShouldNotContain("send_command");
                tools.Select(tool => tool.ProtocolTool.Name).ShouldContain("run_query");
                return Task.FromResult(0);
            }

            int exit = await new CliRunner(
                store,
                () => [typeof(CreateItemCommand).Assembly],
                _ => null,
                InspectMcpAsync)
                .InvokeAsync(["mcp", "--read-only"], TestContext.Current.CancellationToken);

            exit.ShouldBe(0);
            hostRuns.ShouldBe(1);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>MCP configuration failures emit only a canonical stderr document and never start the host.</summary>
    [Fact]
    public async Task McpNamesInvalidEnvironmentSourceOnStandardErrorAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_URL"] = "not-a-url",
                ["EVENTSTORE_ISSUER"] = HostedIssuer,
                ["EVENTSTORE_AUDIENCE"] = DefaultAudience,
                ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv,
            };
            int hostRuns = 0;
            Task<int> FailIfRunAsync(IHost _, CancellationToken __)
            {
                hostRuns++;
                return Task.FromException<int>(new InvalidOperationException("MCP must not start."));
            }

            (int exit, string output, string error) = await InvokeAsync(
                store, environment, () => [typeof(CreateItemCommand).Assembly], FailIfRunAsync, "mcp");

            exit.ShouldBe(2);
            output.ShouldBeEmpty();
            hostRuns.ShouldBe(0);
            error.ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError("configuration_invalid", Message: "Invalid gateway URL from EVENTSTORE_URL."),
            }) + "\n");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A faulted hosted service must not look like a clean shutdown.</summary>
    [Fact]
    public async Task McpHostServingFaultExitsTwoAsync()
    {
        TextWriter originalOut = Console.Out;
        TextWriter originalError = Console.Error;
        using var output = new StringWriter();
        using var error = new StringWriter();
        try
        {
            Console.SetOut(output);
            Console.SetError(error);
            HostApplicationBuilder builder = Host.CreateApplicationBuilder();
            builder.Logging.ClearProviders();
            _ = builder.Services.AddHostedService<FaultingService>();
            using IHost host = builder.Build();
            await host.StartAsync(TestContext.Current.CancellationToken);

            int exit = await CliRunner.RunMcpHostAsync(host, TestContext.Current.CancellationToken);

            exit.ShouldBe(2);
            output.ToString().ShouldBeEmpty();
            error.ToString().ShouldBe("MCP server stopped unexpectedly." + Environment.NewLine);
        }
        finally
        {
            Console.SetOut(originalOut);
            Console.SetError(originalError);
        }
    }

    /// <summary>A fault in the session run by the SDK's registered hosted service produces the serving diagnostic.</summary>
    [Fact]
    public async Task SdkHostedSessionFaultExitsTwoAsync()
    {
        string directory = TemporaryDirectory();
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        timeout.CancelAfter(TimeSpan.FromSeconds(15));
        var session = Substitute.For<McpServer>();
        var serving = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        session.RunAsync(Arg.Any<CancellationToken>()).Returns(serving.Task);
        TextWriter originalOut = Console.Out;
        TextWriter originalError = Console.Error;
        using var output = new StringWriter();
        using var error = new StringWriter();
        try
        {
            Console.SetOut(output);
            Console.SetError(error);
            var runner = new CliRunner(new ProfileStore(Path.Combine(directory, "mcpcli.json")),
                () => [typeof(CreateItemCommand).Assembly], _ => null, runMcp: null,
                startMcp: async (host, token) =>
                {
                    await host.StartAsync(token);
                    serving.SetException(new IOException("test session fault"));
                },
                configureMcpServices: services => services.AddSingleton(session));
            int exit = await runner.InvokeAsync(["mcp"], timeout.Token);

            exit.ShouldBe(2);
            timeout.IsCancellationRequested.ShouldBeFalse();
            output.ToString().ShouldBeEmpty();
            string[] lines = error.ToString().Split(Environment.NewLine, StringSplitOptions.RemoveEmptyEntries);
            lines.Count(line => line == "MCP server stopped unexpectedly.").ShouldBe(1);
            error.ToString().ShouldNotContain("\"error\"");
        }
        finally
        {
            Console.SetOut(originalOut);
            Console.SetError(originalError);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A serving failure does not get misreported as a second startup error document.</summary>
    [Fact]
    public async Task McpHostIoFailureDoesNotWriteStartupErrorAsync()
    {
        string directory = TemporaryDirectory();
        TextWriter originalOut = Console.Out;
        TextWriter originalError = Console.Error;
        using var output = new StringWriter();
        using var error = new StringWriter();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            int hostRuns = 0;
            Task<int> FailDuringHostRunAsync(IHost _, CancellationToken __)
            {
                hostRuns++;
                return Task.FromException<int>(new IOException("token-secret /private/mcp-host.log"));
            }

            Console.SetOut(output);
            Console.SetError(error);
            int exit = await new CliRunner(
                store, () => [typeof(CreateItemCommand).Assembly], _ => null, FailDuringHostRunAsync)
                .InvokeAsync(["mcp"], TestContext.Current.CancellationToken);
            exit.ShouldBe(2, error.ToString());
            output.ToString().ShouldBeEmpty();
            hostRuns.ShouldBe(1);
            error.ToString().ShouldBe("MCP server stopped unexpectedly." + Environment.NewLine);
        }
        finally
        {
            Console.SetOut(originalOut);
            Console.SetError(originalError);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Only caller cancellation exits cleanly when startup is interrupted.</summary>
    [Theory]
    [InlineData("io")]
    [InlineData("caller-cancellation")]
    [InlineData("unrelated-cancellation")]
    public async Task McpStartupDistinguishesCancellationFromFailureAsync(string cause)
    {
        string directory = TemporaryDirectory();
        TextWriter originalOut = Console.Out;
        TextWriter originalError = Console.Error;
        using var output = new StringWriter();
        using var error = new StringWriter();
        using var stop = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        try
        {
            int servingRuns = 0;
            Task FailStartAsync(IHost _, CancellationToken token)
            {
                if (cause == "caller-cancellation")
                {
                    stop.Cancel();
                    token.ThrowIfCancellationRequested();
                }

                return cause == "unrelated-cancellation"
                    ? Task.FromCanceled(new CancellationToken(canceled: true))
                    : Task.FromException(new IOException("secret startup path"));
            }
            Task<int> FailIfServingAsync(IHost _, CancellationToken __)
            {
                servingRuns++;
                return Task.FromResult(0);
            }

            Console.SetOut(output);
            Console.SetError(error);
            int exit = await new CliRunner(new ProfileStore(Path.Combine(directory, "mcpcli.json")),
                () => [typeof(CreateItemCommand).Assembly], _ => null, FailIfServingAsync, FailStartAsync)
                .InvokeAsync(["mcp"], stop.Token);
            bool canceled = cause == "caller-cancellation";
            exit.ShouldBe(canceled ? 0 : 2);
            output.ToString().ShouldBeEmpty();
            servingRuns.ShouldBe(0);
            error.ToString().ShouldBe(canceled ? string.Empty : McpCliJson.SerializeText(new
            {
                error = new OperationError("internal_error", Message: "MCP server failed."),
            }) + "\n");
        }
        finally
        {
            Console.SetOut(originalOut);
            Console.SetError(originalError);
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Content-root application settings never change a verb's documents, channels or exit code.</summary>
    [Theory]
    [InlineData("modules", 0)]
    [InlineData("describe sample.get-item", 0)]
    [InlineData("config profile list", 0)]
    [InlineData("config current", 0)]
    [InlineData("config use dev", 2)]
    [InlineData("config set dev tenant t", 2)]
    [InlineData("mcp", 0)]
    public async Task ApplicationConfigurationFilesAreIgnoredAsync(string command, int expectedExit)
    {
        string clean = TemporaryDirectory();
        string configured = TemporaryDirectory();
        string stores = TemporaryDirectory();
        string originalDirectory = Directory.GetCurrentDirectory();
        try
        {
            foreach (string name in new[] { "appsettings.json", "appsettings.Production.json" })
            {
                await File.WriteAllTextAsync(Path.Combine(configured, name), "{", TestContext.Current.CancellationToken);
            }

            // Only the working directory differs; one store keeps documents free of differing paths.
            var store = new ProfileStore(Path.Combine(stores, "mcpcli.json"));
            var results = new List<(int Exit, string Output, string Error)>();
            IConfiguration? configuration = null;
            foreach (string directory in new[] { clean, configured })
            {
                Directory.SetCurrentDirectory(directory);
                results.Add(await InvokeAsync(store, new Dictionary<string, string?>(),
                    () => [typeof(CreateItemCommand).Assembly],
                    (host, _) =>
                    {
                        configuration = host.Services.GetRequiredService<IConfiguration>();
                        return Task.FromResult(0);
                    },
                    command.Split(' ')));
            }

            results[0].Exit.ShouldBe(expectedExit, results[0].Output + results[0].Error);
            results[1].ShouldBe(results[0]);
            if (command == "mcp")
            {
                results[1].Output.ShouldBeEmpty();
                results[1].Error.ShouldBeEmpty();
                Environment.GetEnvironmentVariable("PATH").ShouldNotBeNull();
                configuration.ShouldNotBeNull()["PATH"].ShouldBeNull();
                configuration.AsEnumerable().ShouldBeEmpty();
            }
            else
            {
                JsonDocument.Parse(results[1].Output).RootElement.TryGetProperty("error", out _).ShouldBe(expectedExit != 0);
            }
        }
        finally
        {
            Directory.SetCurrentDirectory(originalDirectory);
            foreach (string directory in new[] { clean, configured, stores })
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>The built CLI ignores a Development settings file even when .NET host variables select and configure it.</summary>
    [Fact]
    public async Task HostEnvironmentVariablesCannotSelectApplicationSettingsAsync()
    {
        string clean = TemporaryDirectory();
        string configured = TemporaryDirectory();
        try
        {
            await File.WriteAllTextAsync(Path.Combine(configured, "appsettings.Development.json"), "{",
                TestContext.Current.CancellationToken);
            var hostVariables = new Dictionary<string, string>
            {
                ["DOTNET_ENVIRONMENT"] = "Development",
                ["Logging__LogLevel__Default"] = "Trace",
            };

            (int Exit, string Output, string Error) baseline = await RunExecutableAsync(clean, "config", "current");
            (int Exit, string Output, string Error) selected = await RunExecutableAsync(configured, hostVariables, "config", "current");

            baseline.Exit.ShouldBe(0, baseline.Output + baseline.Error);
            baseline.Error.ShouldBeEmpty();
            selected.ShouldBe(baseline);
        }
        finally
        {
            Directory.Delete(clean, recursive: true);
            Directory.Delete(configured, recursive: true);
        }
    }

    /// <summary>A missing Contracts assembly is a generic MCP setup failure.</summary>
    [Fact]
    public async Task MissingMcpContractsAssemblyUsesSafeInternalErrorAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Func<IReadOnlyList<Assembly>> missing = () => throw new FileNotFoundException(
                "secret token in missing Contracts path", "/private/secret-contracts.dll");
            (int exit, string output, string error) = await InvokeAsync(
                store, new Dictionary<string, string?>(), missing, "mcp");

            exit.ShouldBe(2);
            output.ShouldBeEmpty();
            error.ShouldContain("\"internal_error\"");
            error.ShouldContain("MCP server failed.");
            error.ShouldNotContain("secret");
            error.ShouldNotContain("/private/");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Explicit MCP format and output errors are deterministic before settings resolution.</summary>
    [Fact]
    public async Task McpValidatesExplicitOptionsBeforeSettingsResolutionAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var invalidEnvironment = new Dictionary<string, string?> { ["EVENTSTORE_URL"] = "not-a-url" };
            string target = Path.Combine(directory, "untouched.json");
            await File.WriteAllTextAsync(target, "sentinel", TestContext.Current.CancellationToken);
            int manifestReads = 0;
            IReadOnlyList<Assembly> ReadManifest()
            {
                manifestReads++;
                throw new InvalidOperationException("Manifest must not be read.");
            }

            (int formatExit, string formatOutput, string formatError) = await InvokeAsync(
                store, invalidEnvironment, ReadManifest, "mcp", "--format", "table", "--output", target);
            formatExit.ShouldBe(2);
            formatOutput.ShouldBeEmpty();
            formatError.ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError("invalid_arguments",
                    Message: "MCP stdio accepts only explicit json format.", Argument: "format"),
            }) + "\n");

            (int outputExit, string output, string outputError) = await InvokeAsync(
                store, invalidEnvironment, ReadManifest, "mcp", "--output", target);
            outputExit.ShouldBe(2);
            output.ShouldBeEmpty();
            outputError.ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError("invalid_arguments",
                    Message: "MCP stdio cannot write protocol output to a file.", Argument: "output"),
            }) + "\n");
            manifestReads.ShouldBe(0);
            (await File.ReadAllTextAsync(target, TestContext.Current.CancellationToken)).ShouldBe("sentinel");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The MCP startup uses one environment snapshot and accepts inherited table format.</summary>
    [Fact]
    public async Task McpResolvesSettingsOnceBeforeServingAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var reads = new Dictionary<string, int>(StringComparer.Ordinal);
            int hostRuns = 0;
            string? ReadEnvironment(string name)
            {
                reads[name] = reads.GetValueOrDefault(name) + 1;
                return name == "EVENTSTORE_FORMAT" ? "table" : null;
            }

            Task<int> InspectMcpAsync(IHost host, CancellationToken _)
            {
                hostRuns++;
                host.Services.GetRequiredService<ResolvedSettings>().Format.ShouldBe("table");
                return Task.FromResult(0);
            }

            (int exit, string output, string error) = await InvokeAsync(store,
                new Dictionary<string, string?> { ["EVENTSTORE_FORMAT"] = "table" },
                () => [typeof(CreateItemCommand).Assembly], InspectMcpAsync, "mcp");
            exit.ShouldBe(0);
            output.ShouldBeEmpty();
            error.ShouldBeEmpty();
            hostRuns.ShouldBe(1);

            int directHostRuns = 0;
            int catalogBuilds = 0;
            IReadOnlyList<Assembly> ReadManifest()
            {
                catalogBuilds++;
                return [typeof(CreateItemCommand).Assembly];
            }

            Task<int> InspectDirectAsync(IHost host, CancellationToken _)
            {
                directHostRuns++;
                catalogBuilds.ShouldBe(1);
                reads.Count.ShouldBe(14);
                reads.Values.ShouldAllBe(count => count == 1);
                host.Services.GetRequiredService<ResolvedSettings>().Format.ShouldBe("table");
                return Task.FromResult(0);
            }

            int directExit = await new CliRunner(store, ReadManifest,
                ReadEnvironment, InspectDirectAsync).InvokeAsync(["mcp"], TestContext.Current.CancellationToken);
            directExit.ShouldBe(0);
            directHostRuns.ShouldBe(1);
            catalogBuilds.ShouldBe(1);
            reads.Count.ShouldBe(14);
            reads.Values.ShouldAllBe(count => count == 1);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Explicit JSON format overrides an inherited table format in the resolved session.</summary>
    [Fact]
    public async Task McpExplicitJsonOverridesInheritedTableAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Task<int> InspectMcpAsync(IHost host, CancellationToken _)
            {
                ResolvedSettings settings = host.Services.GetRequiredService<ResolvedSettings>();
                settings.Format.ShouldBe("json");
                settings.Sources["format"].ShouldBe("flag");
                return Task.FromResult(0);
            }

            (int exit, string output, string error) = await InvokeAsync(store,
                new Dictionary<string, string?> { ["EVENTSTORE_FORMAT"] = "table" },
                () => [typeof(CreateItemCommand).Assembly], InspectMcpAsync, "mcp", "--format", "json");
            exit.ShouldBe(0);
            output.ShouldBeEmpty();
            error.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Catalog failure returns one complete document and never starts request serving.</summary>
    [Theory]
    [InlineData(false, "catalog_empty", "The Catalog exposes no valid Operations.")]
    [InlineData(true, "catalog_invalid", "Strict mode rejects the Catalog because it has 1 diagnostic(s).")]
    public async Task McpCatalogGatePreventsServingAsync(bool strict, string code, string message)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            int hostStarts = 0;
            Task FailIfStartedAsync(IHost _, CancellationToken __)
            {
                hostStarts++;
                return Task.CompletedTask;
            }

            int hostRuns = 0;
            Task<int> FailIfRunAsync(IHost _, CancellationToken __)
            {
                hostRuns++;
                return Task.FromResult(0);
            }

            Func<IReadOnlyList<Assembly>> manifest = strict
                ? () => [typeof(Catalog.InvalidProvider.Contracts.Module).Assembly]
                : () => [typeof(Manifest.MarkedEmpty.Contracts.Module).Assembly];
            (int exit, string output, string error) = await InvokeAsync(store,
                new Dictionary<string, string?>(), manifest, FailIfRunAsync, FailIfStartedAsync,
                strict ? ["mcp", "--strict"] : ["mcp"]);
            exit.ShouldBe(2);
            output.ShouldBeEmpty();
            hostStarts.ShouldBe(0);
            hostRuns.ShouldBe(0);
            string marker = "{\n  \"error\"";
            int start = error.IndexOf(marker, StringComparison.Ordinal);
            start.ShouldBeGreaterThanOrEqualTo(0);
            error.IndexOf(marker, start + marker.Length, StringComparison.Ordinal).ShouldBe(-1);
            error[start..].ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError(code, Message: message),
            }) + "\n");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The executable version path succeeds before settings, host, or Catalog construction.</summary>
    [Fact]
    public async Task VersionUsesEarlyOfflineEntryPointAsync()
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            UseShellExecute = false,
        };
        startInfo.ArgumentList.Add(typeof(CliRunner).Assembly.Location);
        startInfo.ArgumentList.Add("--version");
        startInfo.Environment["EVENTSTORE_READ_ONLY"] = "yes";
        startInfo.Environment["EVENTSTORE_URL"] = "not-a-url";
        startInfo.Environment["MCPCLI_HOME"] = "relative-secret-home";

        using Process process = Process.Start(startInfo).ShouldNotBeNull();
        Task<string> output = process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
        Task<string> error = process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
        await process.WaitForExitAsync(TestContext.Current.CancellationToken);

        process.ExitCode.ShouldBe(0);
        string version = typeof(CliRunner).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()
            .ShouldNotBeNull().InformationalVersion;
        (await output).ShouldBe(version + Environment.NewLine);
        (await error).ShouldBeEmpty();
    }

    /// <summary>Long and short tokens stay masked in both current and profile list output.</summary>
    [Theory]
    [InlineData("secret-value", "secr***")]
    [InlineData("tiny", "***")]
    public async Task ConfigDisplayMasksTokensAsync(string token, string masked)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_GATEWAY"] = HostedGateway,
                ["EVENTSTORE_ISSUER"] = HostedIssuer,
                ["EVENTSTORE_AUDIENCE"] = DefaultAudience,
                ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv,
                ["EVENTSTORE_TOKEN"] = token,
            };

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "current");

            exit.ShouldBe(0);
            using JsonDocument current = JsonDocument.Parse(output);
            current.RootElement.GetProperty("token").GetString().ShouldBe(masked);
            output.ShouldNotContain(token);
            error.ShouldBeEmpty();

            store.Add("dev", LoopbackProfile(token));
            (exit, output, error) = await InvokeAsync(store, "config", "profile", "list");
            exit.ShouldBe(0);
            using JsonDocument listing = JsonDocument.Parse(output);
            listing.RootElement.GetProperty("profiles")[0].GetProperty("token").GetString().ShouldBe(masked);
            output.ShouldNotContain(token);
            error.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Invalid profile input returns the shared error document and leaves no target.</summary>
    [Fact]
    public async Task InvalidProfileAddDoesNotWriteAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (int exit, string output, _) = await InvokeAsync(store,
                ["config", "profile", "add", "bad name", .. HostedAddFlags()]);
            exit.ShouldBe(2);
            JsonDocument.Parse(output).RootElement.GetProperty("error").GetProperty("code").GetString()
                .ShouldBe("configuration_invalid");
            File.Exists(store.ProfilePath).ShouldBeFalse();
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>The first add creates a private version-2 file with only the supplied atomic fields and leaves the admin file alone.</summary>
    [Fact]
    public async Task FirstAddStoresOnlySuppliedFieldsAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string token = "first-secret-value";
            string adminPath = Path.Combine(directory, "profiles.json");
            File.WriteAllText(adminPath, "{\"activeProfile\":\"dev\",\"profiles\":{}}");
            byte[] adminBytes = File.ReadAllBytes(adminPath);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", token]);

            exit.ShouldBe(0);
            AssertNoSecret(output, error, token);
            JsonDocument.Parse(output).RootElement.GetProperty("name").GetString().ShouldBe("dev");
            using JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            written.RootElement.GetProperty("version").GetInt32().ShouldBe(2);
            written.RootElement.TryGetProperty("activeProfile", out _).ShouldBeFalse();
            JsonElement profile = written.RootElement.GetProperty("profiles").GetProperty("dev");
            profile.EnumerateObject().Select(property => property.Name).ShouldBe(["gateway", "issuer", "audience", "tokenSource", "token"]);
            profile.GetProperty("gateway").GetString().ShouldBe(LoopbackGateway);
            profile.GetProperty("issuer").GetString().ShouldBe(LoopbackIssuer);
            profile.GetProperty("audience").GetString().ShouldBe(DefaultAudience);
            profile.GetProperty("tokenSource").GetString().ShouldBe(TokenSourceKinds.LoopbackToken);
            profile.GetProperty("token").GetString().ShouldBe(token);
            File.ReadAllBytes(adminPath).ShouldBe(adminBytes);
            if (!OperatingSystem.IsWindows())
            {
                File.GetUnixFileMode(store.ProfilePath).ShouldBe(UnixFileMode.UserRead | UnixFileMode.UserWrite);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An explicit format is stored, while the presentation format never leaks from the environment.</summary>
    [Fact]
    public async Task AddStoresOnlyExplicitFormatAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_FORMAT"] = "table" };

            (int implicitExit, string implicitOutput, string implicitError) = await InvokeAsync(store, environment, null,
                ["config", "profile", "add", "implicit", .. HostedAddFlags()]);
            (int explicitExit, string explicitOutput, string explicitError) = await InvokeAsync(store,
                ["config", "profile", "add", "explicit", .. HostedAddFlags(), "--format", "table"]);

            implicitExit.ShouldBe(0);
            explicitExit.ShouldBe(0);
            implicitError.ShouldBeEmpty();
            explicitError.ShouldBeEmpty();
            implicitOutput.ShouldBe(TableOutput("name\t\"implicit\"", "activeProfile\tnull"));
            explicitOutput.ShouldBe(TableOutput("name\t\"explicit\"", "activeProfile\tnull"));
            ProfileSnapshot snapshot = store.Read();
            snapshot.Profiles["implicit"].Format.ShouldBeNull();
            snapshot.Profiles["implicit"].Token.ShouldBeNull();
            snapshot.Profiles["explicit"].Format.ShouldBe("table");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Adding the profile that a missing environment selection names creates it.</summary>
    [Fact]
    public async Task AddCreatesMissingSelectedProfileAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, _) = await InvokeAsync(store,
                new Dictionary<string, string?> { ["EVENTSTORE_PROFILE"] = "staging" }, null,
                ["config", "profile", "add", "staging", .. HostedAddFlags("https://staging.example/")]);

            exit.ShouldBe(0, output);
            store.Read().Profiles["staging"].Gateway.ShouldBe("https://staging.example/");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A selected profile that never exists blocks none of the management verbs.</summary>
    /// <param name="useEnvironment">Whether the missing profile is selected by environment rather than flag.</param>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task ManagementVerbsIgnoreMissingSelectionAsync(bool useEnvironment)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            Dictionary<string, string?> environment = useEnvironment
                ? new() { ["EVENTSTORE_PROFILE"] = "ghost" }
                : [];
            string[] selection = useEnvironment ? [] : ["--profile", "ghost"];
            string[][] verbs =
            [
                ["config", "profile", "add", "staging", .. HostedAddFlags("https://staging.example/")],
                ["config", "profile", "list"],
                ["config", "use", "staging"],
                ["config", "set", "staging", "tenant", "acme"],
                ["config", "use", "--clear"],
                ["config", "profile", "remove", "staging"],
            ];

            foreach (string[] verb in verbs)
            {
                (int exit, string output, _) = await InvokeAsync(store, environment, null, [.. verb, .. selection]);
                exit.ShouldBe(0, string.Join(' ', verb) + ": " + output);
            }

            ProfileSnapshot snapshot = store.Read();
            snapshot.Profiles.ContainsKey("staging").ShouldBeFalse();
            snapshot.Profiles.ContainsKey("ghost").ShouldBeFalse();
            snapshot.ActiveProfile.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A token beginning with <c>@</c> is never expanded as a response file or echoed on either channel.</summary>
    [Fact]
    public async Task AtPrefixedTokenIsNeverExpandedOrEchoedAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string token = "@s3cretTokValue";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", token]);

            exit.ShouldBe(0, output + error);
            AssertNoSecret(output, error, token, token[1..]);
            store.Read().Profiles["dev"].Token.ShouldBe(token);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>List is sorted and masked; use selects and clears the active profile.</summary>
    [Fact]
    public async Task ListUseAndClearMaskEveryTokenAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string devToken = "dev-secret-value";
            const string prodToken = "prod-secret-value";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (int prodExit, string prodOutput, string prodError) = await InvokeAsync(store,
                ["config", "profile", "add", "prod", .. LoopbackAddFlags("http://127.0.0.1:18171/"), "--token", prodToken]);
            (int devExit, string devOutput, string devError) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. LoopbackAddFlags("http://127.0.0.1:18170/"), "--token", devToken]);
            prodExit.ShouldBe(0);
            devExit.ShouldBe(0);
            AssertNoSecret(prodOutput + devOutput, prodError + devError, devToken, prodToken);

            (int listExit, string listing, string listError) = await InvokeAsync(store, "config", "profile", "list");
            listExit.ShouldBe(0);
            AssertNoSecret(listing, listError, devToken, prodToken);
            JsonElement document = JsonDocument.Parse(listing).RootElement;
            document.GetProperty("activeProfile").ValueKind.ShouldBe(JsonValueKind.Null);
            JsonElement[] profiles = [.. document.GetProperty("profiles").EnumerateArray()];
            profiles.Select(profile => profile.GetProperty("name").GetString()).ShouldBe(["dev", "prod"]);
            profiles[0].GetProperty("token").GetString().ShouldBe(ProfileStore.MaskToken(devToken));
            profiles[1].GetProperty("token").GetString().ShouldBe(ProfileStore.MaskToken(prodToken));

            (int useExit, string selected, string useError) = await InvokeAsync(store, "config", "use", "dev");
            useExit.ShouldBe(0);
            AssertNoSecret(selected, useError, devToken, prodToken);
            JsonDocument.Parse(selected).RootElement.GetProperty("activeProfile").GetString().ShouldBe("dev");
            store.Read().ActiveProfile.ShouldBe("dev");

            (int tableExit, string table, string tableError) = await InvokeAsync(store,
                "config", "profile", "list", "--format", "table");
            tableExit.ShouldBe(0);
            AssertNoSecret(table, tableError, devToken, prodToken);
            table.ShouldStartWith("FIELD\tVALUE");

            (int clearExit, string cleared, string clearError) = await InvokeAsync(store, "config", "use", "--clear");
            clearExit.ShouldBe(0);
            AssertNoSecret(cleared, clearError, devToken, prodToken);
            JsonDocument.Parse(cleared).RootElement.GetProperty("activeProfile").ValueKind.ShouldBe(JsonValueKind.Null);
            store.Read().ActiveProfile.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Management output uses the flag, environment, or JSON default, never the active profile's format.</summary>
    [Fact]
    public async Task ManagementOutputIgnoresActiveProfileFormatAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile(format: "table"));
            store.Use("dev");

            (int listExit, string listing, _) = await InvokeAsync(store, "config", "profile", "list");
            (int useExit, string selected, _) = await InvokeAsync(store, "config", "use", "dev");
            (int environmentExit, string environmentListing, _) = await InvokeAsync(store,
                new Dictionary<string, string?> { ["EVENTSTORE_FORMAT"] = "table" }, null, "config", "profile", "list");

            listExit.ShouldBe(0);
            useExit.ShouldBe(0);
            environmentExit.ShouldBe(0);
            JsonDocument.Parse(listing).RootElement.GetProperty("activeProfile").GetString().ShouldBe("dev");
            JsonDocument.Parse(selected).RootElement.GetProperty("activeProfile").GetString().ShouldBe("dev");
            environmentListing.ShouldStartWith("FIELD\tVALUE");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Every profile-management verb renders its result as FIELD/VALUE rows without a format note.</summary>
    [Fact]
    public async Task ManagementVerbsRenderFieldValueTablesAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string token = "secret-value";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            (string[] Args, string Expected)[] steps =
            [
                (["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", token],
                    TableOutput("name\t\"dev\"", "activeProfile\tnull")),
                (["config", "use", "dev"], TableOutput("activeProfile\t\"dev\"")),
                (["config", "set", "dev", "tenant", "acme"], TableOutput("profile\t\"dev\"", "field\t\"tenant\"")),
                (["config", "profile", "list"], TableOutput("activeProfile\t\"dev\"",
                    "profiles\t[{\"name\":\"dev\",\"gateway\":\"http://127.0.0.1:18170/\",\"issuer\":\"http://127.0.0.1:18080/realms/hexalith\","
                    + "\"audience\":\"hexalith-eventstore\",\"tokenSource\":\"loopback-token\",\"token\":\"secr***\",\"format\":\"table\","
                    + "\"tenant\":\"acme\",\"allowTenantOverride\":null,\"allowedExtensions\":[]}]")),
                (["config", "use", "--clear"], TableOutput("activeProfile\tnull")),
                (["config", "profile", "remove", "dev"], TableOutput("name\t\"dev\"", "activeProfile\tnull")),
            ];

            foreach ((string[] args, string expected) in steps)
            {
                (int exit, string output, string error) = await InvokeAsync(store, [.. args, "--format", "table"]);
                exit.ShouldBe(0, string.Join(' ', args));
                error.ShouldBeEmpty(string.Join(' ', args));
                output.ShouldBe(expected, string.Join(' ', args));
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Gets invalid profile-management inputs that must fail as configuration errors.</summary>
    public static TheoryData<string[], bool> InvalidManagementInputs
    {
        get
        {
            string[][] inputs =
            [
                ["config", "profile", "add", "bad name", .. LoopbackAddFlags(), "--token", SuppliedToken],
                ["config", "profile", "add", "", .. LoopbackAddFlags(), "--token", SuppliedToken],
                ["config", "profile", "add", new string('a', 65), .. LoopbackAddFlags(), "--token", SuppliedToken],
                ["config", "profile", "add", "dev", .. LoopbackAddFlags("ftp://x"), "--token", SuppliedToken],
                ["config", "profile", "add", "dev", .. LoopbackAddFlags("not-a-url"), "--token", SuppliedToken],
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--format", "xml", "--token", SuppliedToken],
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", " "],
                ["config", "profile", "add", " ", .. LoopbackAddFlags(), "--token", SuppliedToken],
                ["config", "profile", "add", "dev", .. HostedAddFlags(), "--token", SuppliedToken],
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(HostedGateway), "--token", SuppliedToken],
                ["config", "profile", "add", "dev", "--gateway", HostedGateway, "--issuer", "not-a-url", "--audience", DefaultAudience, "--token-source", TokenSourceKinds.BearerEnv],
                ["config", "profile", "add", "dev", "--gateway", HostedGateway, "--issuer", HostedIssuer, "--audience", " ", "--token-source", TokenSourceKinds.BearerEnv],
                ["config", "profile", "add", "dev", "--gateway", HostedGateway, "--issuer", HostedIssuer, "--audience", DefaultAudience, "--token-source", "bad-source"],
                ["config", "use", "missing"],
                ["config", "use", "bad name"],
                ["config", "use", ""],
                ["config", "use", " "],
                ["config", "set", "dev", "colour", "red"],
                ["config", "set", "dev", "Tenant", "acme"],
                ["config", "set", "dev", "format", "json"],
                ["config", "set", "dev", "token", SuppliedToken],
                ["config", "set", "dev", "allowTenantOverride", "yes"],
                ["config", "set", "dev", "tenant", " "],
                ["config", "set", "dev", "tenant", ""],
                ["config", "set", "dev", "actor", ""],
                ["config", "set", "dev", "actor", " "],
                ["config", "set", "dev", "allowedExtensions", "a,A"],
                ["config", "set", "dev", "allowedExtensions", "a,"],
                ["config", "set", "dev", "allowedExtensions", "a, b"],
                ["config", "set", "dev", "allowedExtensions", "a ,b"],
                ["config", "set", "missing", "tenant", "x"],
                ["config", "set", "", "tenant", "x"],
                ["config", "set", " ", "tenant", "x"],
                ["config", "set", "dev", "", "x"],
                ["config", "set", "dev", " ", "x"],
                ["config", "profile", "remove", "missing"],
                ["config", "profile", "remove", ""],
                ["config", "profile", "remove", " "],
                ["config", "profile", "rotate-token", "bad name", "--token-input", "prompt"],
                ["config", "profile", "rotate-token", "", "--token-input", "prompt"],
                ["config", "profile", "rotate-token", " ", "--token-input", "prompt"],
                ["config", "profile", "rotate-token", "missing", "--token-input", "prompt"],
            ];
            var data = new TheoryData<string[], bool>();
            foreach (string[] input in inputs)
            {
                data.Add(input, true);
                data.Add(input, false);
            }

            return data;
        }
    }

    /// <summary>Invalid names, URLs, formats, tokens, fields, values, and targets fail as configuration errors without a write.</summary>
    /// <param name="args">The command-line arguments.</param>
    /// <param name="existing">Whether a profile file exists before the command.</param>
    [Theory]
    [MemberData(nameof(InvalidManagementInputs))]
    public async Task InvalidManagementInputFailsWithoutMutationAsync(string[] args, bool existing)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            byte[]? previous = null;
            if (existing)
            {
                store.Add("dev", LoopbackProfile(StoredToken));
                previous = File.ReadAllBytes(store.ProfilePath);
            }

            (int exit, string output, string error) = await InvokeAsync(store, args);

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            AssertError(output, "configuration_invalid");
            if (args[2] == "rotate-token")
            {
                string message = args[3] == "missing" ? "The named mcpcli profile does not exist."
                    : "Profile names must contain 1 to 64 ASCII letters, digits, underscores, or hyphens.";
                output.ShouldBe(McpCliJson.SerializeText(new
                {
                    error = new OperationError("configuration_invalid", Message: message),
                }) + "\n");
            }

            AssertNoSecret(output, error, SuppliedToken, StoredToken);
            if (previous is null)
            {
                File.Exists(store.ProfilePath).ShouldBeFalse();
            }
            else
            {
                File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Absent required arguments remain usage errors and never touch the store.</summary>
    /// <param name="args">The command-line arguments.</param>
    /// <param name="argument">The reported argument name.</param>
    [Theory]
    [InlineData(new[] { "config", "profile", "add", "--gateway", "https://gateway.example/", "--issuer", "https://auth.example/realms/hexalith", "--audience", "hexalith-eventstore", "--token-source", "bearer-env" }, "name")]
    [InlineData(new[] { "config", "use" }, "name")]
    [InlineData(new[] { "config", "profile", "remove" }, "name")]
    [InlineData(new[] { "config", "profile", "rotate-token", "--token-input", "prompt" }, "name")]
    [InlineData(new[] { "config", "set" }, "set")]
    [InlineData(new[] { "config", "set", "dev" }, "set")]
    [InlineData(new[] { "config", "set", "dev", "tenant" }, "set")]
    public async Task MissingRequiredArgumentIsInvalidArgumentsAsync(string[] args, string argument)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, string error) = await InvokeAsync(store, args);

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            AssertError(output, "invalid_arguments").GetProperty("argument").GetString().ShouldBe(argument);
            File.Exists(store.ProfilePath).ShouldBeFalse();
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An incomplete v2 tuple is a configuration error and never changes the store.</summary>
    [Theory]
    [InlineData("--gateway")]
    [InlineData("--issuer")]
    [InlineData("--audience")]
    [InlineData("--token-source")]
    public async Task ProfileAddRefusesEachMissingConnectionFieldAsync(string missing)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string[] tuple = ["--gateway", HostedGateway, "--issuer", HostedIssuer, "--audience", DefaultAudience,
                "--token-source", "bearer-env"];
            int index = Array.IndexOf(tuple, missing);
            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. tuple[..index], .. tuple[(index + 2)..]]);

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            JsonElement refusal = AssertError(output, "configuration_invalid");
            refusal.GetProperty("message").GetString().ShouldBe($"{missing} is required for profile add");
            refusal.TryGetProperty("argument", out _).ShouldBeFalse();
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Gets hostile target states crossed with the profile-management verbs they must block.</summary>
    public static TheoryData<string, string[]> HostileTargets
    {
        get
        {
            string[][] mutations =
            [
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", SuppliedToken],
                ["config", "use", "dev"],
                ["config", "use", "--clear"],
            ];
            string[] list = ["config", "profile", "list"];
            var data = new TheoryData<string, string[]>();
            foreach (string kind in new[] { "symlink-target", "malformed", "version-1", "version-3", "unknown-field", "duplicate-key" })
            {
                foreach (string[] mutation in mutations)
                {
                    data.Add(kind, mutation);
                }

                data.Add(kind, list);
            }

            foreach (string[] mutation in mutations)
            {
                data.Add("symlink-lock", mutation);
            }

            return data;
        }
    }

    /// <summary>Symlinked, malformed, unsupported, and unknown-field targets fail without following links or rewriting.</summary>
    /// <param name="kind">The hostile target kind.</param>
    /// <param name="args">The command-line arguments.</param>
    [Theory]
    [MemberData(nameof(HostileTargets))]
    public async Task HostileTargetFailsWithoutMutationAsync(string kind, string[] args)
    {
        Assert.SkipWhen(OperatingSystem.IsWindows() && kind.StartsWith("symlink", StringComparison.Ordinal),
            "Symbolic-link targets are exercised only on Unix-like systems.");

        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string external = Path.Combine(directory, "external.json");
            string stored = "{\"version\":2,\"activeProfile\":\"dev\",\"profiles\":{\"dev\":{\"gateway\":\"http://127.0.0.1:18170/\",\"issuer\":\"http://127.0.0.1:18080/realms/hexalith\",\"audience\":\"hexalith-eventstore\",\"tokenSource\":\"loopback-token\",\"token\":\"" + StoredToken + "\"}}}";
            string content = kind switch
            {
                "malformed" => "{\"version\":2,\"profiles\":{\"dev\":{\"token\":\"" + StoredToken + "\"",
                "version-1" => stored.Replace("\"version\":2", "\"version\":1", StringComparison.Ordinal),
                "version-3" => stored.Replace("\"version\":2", "\"version\":3", StringComparison.Ordinal),
                "unknown-field" => stored.Replace("\"token\"", "\"colour\":\"red\",\"token\"", StringComparison.Ordinal),
                "duplicate-key" => stored.Replace("\"profiles\"", "\"version\":2,\"profiles\"", StringComparison.Ordinal),
                _ => stored,
            };
            string linkPath = kind == "symlink-lock" ? store.ProfilePath + ".lock" : store.ProfilePath;
            if (kind.StartsWith("symlink", StringComparison.Ordinal))
            {
                File.WriteAllText(external, content);
                File.CreateSymbolicLink(linkPath, external);
            }
            else
            {
                File.WriteAllText(store.ProfilePath, content);
            }

            byte[] previous = File.ReadAllBytes(kind.StartsWith("symlink", StringComparison.Ordinal) ? external : store.ProfilePath);

            (int exit, string output, string error) = await InvokeAsync(store, args);

            exit.ShouldBe(2);
            AssertError(output, "configuration_invalid");
            AssertNoSecret(output, error, SuppliedToken, StoredToken);
            if (kind.StartsWith("symlink", StringComparison.Ordinal))
            {
                File.ReadAllBytes(external).ShouldBe(previous);
                new FileInfo(linkPath).LinkTarget.ShouldBe(external);
                if (kind == "symlink-lock")
                {
                    File.Exists(store.ProfilePath).ShouldBeFalse();
                }
            }
            else
            {
                File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>A stale temporary file from an interrupted write is ignored.</summary>
    [Fact]
    public async Task AddIgnoresStaleTemporaryFileAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile());
            string stale = store.ProfilePath + ".tmp-0123456789abcdef";
            File.WriteAllText(stale, "{broken");

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "test", .. LoopbackAddFlags("http://127.0.0.1:18171/"), "--token", SuppliedToken]);

            exit.ShouldBe(0);
            AssertNoSecret(output, error, SuppliedToken);
            store.Read().Profiles.Keys.ShouldBe(["dev", "test"], ignoreOrder: true);
            File.ReadAllText(stale).ShouldBe("{broken");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The CLI reports an oversized profile update on stdout and keeps the selected profile readable.</summary>
    [Fact]
    public async Task ProfileSizeOverflowReturnsConfigurationErrorAsync()
    {
        const int Limit = 1_048_576;
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile(allowedExtensions: ["seed"]));
            store.Use("dev");
            store.Add("filler", HostedProfile(allowedExtensions: ["seed"]));
            int padding = Limit - (int)new FileInfo(store.ProfilePath).Length;
            IReadOnlyList<string> exactFiller = BuildPaddingExtensions(padding);
            store.Set("filler", "allowedExtensions", string.Join(',', exactFiller));
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            previous.Length.ShouldBe(Limit);

            (int exit, string output, string error) = await InvokeAsync(store, "config", "set", "dev", "allowedExtensions", "seedx");

            exit.ShouldBe(2);
            output.ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError("configuration_invalid",
                    Message: "The mcpcli profile file would exceed 1,048,576 bytes. Shorten profile values or remove an unused profile and retry."),
            }) + "\n");
            error.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            ProfileSnapshot reopened = new ProfileStore(store.ProfilePath).Read();
            reopened.ActiveProfile.ShouldBe("dev");
            reopened.Profiles["dev"].AllowedExtensions.ShouldBe(["seed"]);
            Directory.GetFiles(directory, "mcpcli.json.tmp-*").ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>The CLI refuses an oversized profile addition without modifying the file and accepts the exact limit.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ProfileCreationSizeBoundaryEnforcesLimitThroughCliAsync(bool rawUtf8)
    {
        const int Limit = 1_048_576;
        const string Gateway = LoopbackGateway;
        const string TokenPrefix = "tok-";
        string sizingDirectory = TemporaryDirectory();
        string directory = TemporaryDirectory();
        try
        {
            IReadOnlyList<string> fillerExtensions = BuildPaddingExtensions(1_040_000);
            var sizingStore = new ProfileStore(Path.Combine(sizingDirectory, "sizing.json"));
            sizingStore.Add("filler", HostedProfile(allowedExtensions: fillerExtensions) with { Issuer = HostedIssuer + "/caf\u00E9" });
            sizingStore.Add("dev", LoopbackProfile(TokenPrefix, Gateway));
            int padding = Limit - (int)new FileInfo(sizingStore.ProfilePath).Length;
            padding.ShouldBeInRange(1, TokenSourceKinds.MaximumTokenLength - TokenPrefix.Length - 1);
            string exactToken = TokenPrefix + new string('x', padding);

            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("filler", HostedProfile(allowedExtensions: fillerExtensions) with { Issuer = HostedIssuer + "/caf\u00E9" });
            if (rawUtf8)
            {
                string escaped = File.ReadAllText(store.ProfilePath);
                escaped.ShouldContain(@"caf\u00E9");
                File.WriteAllText(store.ProfilePath, escaped.Replace(@"caf\u00E9", "caf\u00E9", StringComparison.Ordinal));
            }

            byte[] before = File.ReadAllBytes(store.ProfilePath);
            (before.AsSpan().IndexOf("caf\u00E9"u8) >= 0).ShouldBe(rawUtf8);

            (int exit, string output, string error) = await InvokeAsync(
                store, ["config", "profile", "add", "dev", .. LoopbackAddFlags(Gateway), "--token", exactToken + "x"]);

            exit.ShouldBe(2);
            output.ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError("configuration_invalid",
                    Message: "The mcpcli profile file would exceed 1,048,576 bytes. Shorten profile values or remove an unused profile and retry."),
            }) + "\n");
            error.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(before);
            Directory.GetFiles(directory, "mcpcli.json.tmp-*").ShouldBeEmpty();

            (int acceptExit, string acceptOutput, string acceptError) = await InvokeAsync(
                store, ["config", "profile", "add", "dev", .. LoopbackAddFlags(Gateway), "--token", exactToken]);

            acceptExit.ShouldBe(0, acceptOutput);
            acceptError.ShouldBeEmpty();
            new FileInfo(store.ProfilePath).Length.ShouldBe(Limit);
            File.ReadAllText(store.ProfilePath).ShouldContain(@"caf\u00E9");
            ProfileSnapshot reopened = new ProfileStore(store.ProfilePath).Read();
            reopened.ActiveProfile.ShouldBeNull();
            reopened.Profiles["dev"].Gateway.ShouldBe(Gateway);
            reopened.Profiles["dev"].Token.ShouldBe(exactToken);
            reopened.Profiles["filler"].Issuer.ShouldBe(HostedIssuer + "/caf\u00E9");
            Directory.GetFiles(directory, "mcpcli.json.tmp-*").ShouldBeEmpty();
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

    /// <summary>Setting one field through the parser changes only that field.</summary>
    [Fact]
    public async Task SetChangesOnlyTheNamedFieldAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var original = LoopbackProfile(StoredToken, tenant: "acme");
            var other = HostedProfile("https://test.example/", tenant: "tester");
            store.Add("dev", original);
            store.Add("test", other);
            store.Use("test");

            (int exit, string output, string error) = await InvokeAsync(store, "config", "set", "dev", "allowTenantOverride", "true");

            exit.ShouldBe(0, output);
            error.ShouldBeEmpty();
            AssertNoSecret(output, error, StoredToken);
            JsonElement document = JsonDocument.Parse(output).RootElement;
            document.GetProperty("profile").GetString().ShouldBe("dev");
            document.GetProperty("field").GetString().ShouldBe("allowTenantOverride");
            ProfileSnapshot snapshot = store.Read();
            snapshot.Profiles["dev"].ShouldBe(original with { AllowTenantOverride = true });
            snapshot.Profiles["test"].ShouldBe(other);
            snapshot.ActiveProfile.ShouldBe("test");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Clearing a stored identity field preserves the rest of the profile.</summary>
    [Theory]
    [InlineData("tenant")]
    public async Task SetClearRemovesOnlyTheNamedIdentityFieldAsync(string field)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var original = LoopbackProfile(StoredToken, format: "table",
                tenant: "acme", allowTenantOverride: true, allowedExtensions: ["task-id"]);
            store.Add("dev", original);
            store.Add("test", HostedProfile(tenant: "tester"));
            store.Use("test");

            string expected = McpCliJson.SerializeText(new { profile = "dev", field }) + "\n";
            (int exit, string output, string error) = await InvokeAsync(store, "config", "set", "dev", field, "--clear");

            exit.ShouldBe(0, output);
            output.ShouldBe(expected);
            error.ShouldBeEmpty();
            ProfileSnapshot snapshot = store.Read();
            snapshot.ActiveProfile.ShouldBe("test");
            snapshot.Profiles["test"].Tenant.ShouldBe("tester");
            snapshot.Profiles["dev"].AllowedExtensions.ShouldBe(["task-id"]);
            ConnectionProfile identity = original with { Tenant = null };
            (snapshot.Profiles["dev"] with { AllowedExtensions = original.AllowedExtensions }).ShouldBe(identity);
            using JsonDocument stored = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            stored.RootElement.GetProperty("profiles").GetProperty("dev").TryGetProperty(field, out _).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Invalid field clearing leaves the stored profile untouched.</summary>
    [Theory]
    [InlineData("dev", "tenant", "other", "invalid_arguments", "provide a profile, a field, and either a value or --clear")]
    [InlineData("dev", "actor", "true", "invalid_arguments", "provide a profile, a field, and either a value or --clear")]
    [InlineData("dev", "allowedExtensions", null, "configuration_invalid", "Only tenant can be cleared with --clear.")]
    [InlineData("dev", "actor", null, "configuration_invalid", "Profile field 'actor' is forbidden; actor identity is derived from the authenticated token subject.")]
    [InlineData("dev", "surface", null, "configuration_invalid", "Profile field 'surface' is forbidden; execution surface is attested by the gateway and realm.")]
    [InlineData("missing", "tenant", null, "configuration_invalid", "The named mcpcli profile does not exist.")]
    public async Task SetRejectsInvalidClearWithoutWritingAsync(string profile, string field, string? value,
        string code, string message)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile(tenant: "acme"));
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            string[] arguments = value is null ? ["config", "set", profile, field, "--clear"]
                : ["config", "set", profile, field, "--clear", value];

            (int exit, string output, string error) = await InvokeAsync(store, arguments);

            exit.ShouldBe(2, output);
            output.ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError(code, Message: message, Argument: value is null ? null : "set"),
            }) + "\n");
            error.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An invalid tenant returns a stable error before changing the profile.</summary>
    [Theory]
    [InlineData("invalid tenant", false)]
    [InlineData("\u212Aelvin", false)]
    [InlineData("\u212Aelvin", true)]
    public async Task ProfileCommandsRejectInvalidTenantWithoutWritingAsync(string tenant, bool add)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile(tenant: "acme"));
            store.Use("dev");
            byte[] previous = File.ReadAllBytes(store.ProfilePath);

            await using var gateway = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            string[] arguments = add
                ? ["config", "profile", "add", "dev", .. LoopbackAddFlags(gateway.Url), "--token", StoredToken, "--tenant", tenant]
                : ["config", "set", "dev", "tenant", tenant];
            (int exit, string output, string error) = await InvokeAsync(store, arguments);
            string expected = McpCliJson.SerializeText(new
            {
                error = new
                {
                    code = "configuration_invalid",
                    message = "A lowercased profile tenant must contain 1 to 64 ASCII letters, digits, or hyphens and start and end with a letter or digit.",
                },
            }) + "\n";
            exit.ShouldBe(2);
            output.ShouldBe(expected);
            error.ShouldBeEmpty();
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            gateway.Requests.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Discovery and profile verbs keep the existing blank-setting error for an environment tenant.</summary>
    [Fact]
    public async Task NonExecutionVerbsRejectUnicodeWhitespaceTenantAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string url = "https://gateway.example/";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile(url, tenant: "acme"));
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_TENANT"] = "\u00A0" };
            string expected = McpCliJson.SerializeText(new
            {
                error = new
                {
                    code = "configuration_invalid",
                    message = "Invalid tenant from EVENTSTORE_TENANT; the value cannot be blank.",
                },
            }) + "\n";

            string[][] invocations =
            [
                ["modules"],
                ["operations", "parties"],
                ["describe", "parties.get-party"],
                ["config", "current"],
                ["config", "profile", "add", "dev", .. HostedAddFlags(url)],
                ["config", "set", "dev", "tenant", "other"],
            ];
            foreach (string[] arguments in invocations)
            {
                (int exit, string output, string error) = await InvokeAsync(store, environment, null, arguments);

                exit.ShouldBe(2);
                output.ShouldBe(expected);
                error.ShouldBeEmpty();
                File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Allowed extensions are stored as a list, and an empty argument stores an empty list.</summary>
    [Theory]
    [InlineData(2)]
    [InlineData(40)]
    public async Task SetStoresAllowedExtensionsListAsync(int count)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(StoredToken));

            string[] keys = [.. Enumerable.Range(0, count).Select(index => "task-" + index)];
            (int listExit, string listOutput, string listError) = await InvokeAsync(store,
                "config", "set", "dev", "allowedExtensions", string.Join(',', keys));
            listExit.ShouldBe(0, listOutput);
            listError.ShouldBeEmpty();
            AssertNoSecret(listOutput, listError, StoredToken);
            JsonElement listDocument = JsonDocument.Parse(listOutput).RootElement;
            listDocument.GetProperty("profile").GetString().ShouldBe("dev");
            listDocument.GetProperty("field").GetString().ShouldBe("allowedExtensions");
            store.Read().Profiles["dev"].AllowedExtensions.ShouldBe(keys);

            (int emptyExit, string emptyOutput, string emptyError) = await InvokeAsync(store,
                "config", "set", "dev", "allowedExtensions", string.Empty);
            emptyExit.ShouldBe(0, emptyOutput);
            emptyError.ShouldBeEmpty();
            AssertNoSecret(emptyOutput, emptyError, StoredToken);
            JsonElement emptyDocument = JsonDocument.Parse(emptyOutput).RootElement;
            emptyDocument.GetProperty("profile").GetString().ShouldBe("dev");
            emptyDocument.GetProperty("field").GetString().ShouldBe("allowedExtensions");
            using JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            JsonElement extensions = written.RootElement.GetProperty("profiles").GetProperty("dev").GetProperty("allowedExtensions");
            extensions.ValueKind.ShouldBe(JsonValueKind.Array);
            extensions.GetArrayLength().ShouldBe(0);
            store.Read().Profiles["dev"].Token.ShouldBe(StoredToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Remove clears the active selection only when it names the removed profile.</summary>
    [Fact]
    public async Task RemoveClearsOnlyItsOwnSelectionAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(StoredToken));
            store.Add("test", HostedProfile("https://test.example/"));
            store.Add("prod", HostedProfile("https://prod.example/"));
            store.Use("dev");

            (int devExit, string devOutput, string devError) = await InvokeAsync(store, "config", "profile", "remove", "dev");
            devExit.ShouldBe(0, devOutput);
            devError.ShouldBeEmpty();
            AssertNoSecret(devOutput, devError, StoredToken);
            JsonElement removedDev = JsonDocument.Parse(devOutput).RootElement;
            removedDev.GetProperty("name").GetString().ShouldBe("dev");
            removedDev.GetProperty("activeProfile").ValueKind.ShouldBe(JsonValueKind.Null);
            store.Read().Profiles.Keys.ShouldBe(["test", "prod"], ignoreOrder: true);
            using (JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath)))
            {
                written.RootElement.TryGetProperty("activeProfile", out _).ShouldBeFalse();
            }

            (int useExit, _, string useError) = await InvokeAsync(store, "config", "use", "test");
            useExit.ShouldBe(0);
            useError.ShouldBeEmpty();
            (int prodExit, string prodOutput, string prodError) = await InvokeAsync(store, "config", "profile", "remove", "prod");
            prodExit.ShouldBe(0, prodOutput);
            prodError.ShouldBeEmpty();
            JsonDocument.Parse(prodOutput).RootElement.GetProperty("activeProfile").GetString().ShouldBe("test");
            store.Read().ActiveProfile.ShouldBe("test");

            (int testExit, string testOutput, string testError) = await InvokeAsync(store, "config", "profile", "remove", "test");
            testExit.ShouldBe(0, testOutput);
            testError.ShouldBeEmpty();
            JsonDocument.Parse(testOutput).RootElement.GetProperty("activeProfile").ValueKind.ShouldBe(JsonValueKind.Null);
            store.Read().Profiles.ShouldBeEmpty();
            store.Read().ActiveProfile.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Adding an existing name replaces the whole record while keeping other profiles and the selection.</summary>
    [Fact]
    public async Task AddReplacesTheWholeRecordAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var other = new ConnectionProfile("http://127.0.0.1:18171/", "http://127.0.0.1:18080/realms/hexalith",
                "hexalith-eventstore", TokenSourceKinds.LoopbackToken, "test-secret-value", Tenant: "other");
            store.Add("dev", new ConnectionProfile("http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/hexalith",
                "hexalith-eventstore", TokenSourceKinds.LoopbackToken, StoredToken, "table", "acme", true));
            store.Set("dev", "allowedExtensions", "task-id");
            store.Add("test", other);
            store.Use("dev");

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. HostedAddFlags("https://u2.example/")]);

            exit.ShouldBe(0, output);
            error.ShouldBeEmpty();
            AssertNoSecret(output, error, StoredToken, "test-secret-value");
            JsonDocument.Parse(output).RootElement.GetProperty("activeProfile").GetString().ShouldBe("dev");
            ProfileSnapshot snapshot = store.Read();
            snapshot.Profiles["dev"].ShouldBe(HostedProfile("https://u2.example/"));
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

    /// <summary>Gets explicit operator flags for profile add with the first offending argument they must report.</summary>
    public static TheoryData<string[], string, bool> AddOperatorFlags
    {
        get
        {
            (string[] Flags, string Argument)[] inputs =
            [
                (["--tenant", "acme"], "tenant"),
                (["--allow-tenant-override"], "allowTenantOverride"),
                (["--allow-tenant-override", "false"], "allowTenantOverride"),
                (["--allow-tenant-override", "--tenant", "acme"], "tenant"),
                (["--tenant", " "], "tenant"),
                (["--tenant", ""], "tenant"),
            ];
            var data = new TheoryData<string[], string, bool>();
            foreach ((string[] flags, string argument) in inputs)
            {
                data.Add(flags, argument, true);
                data.Add(flags, argument, false);
            }

            return data;
        }
    }

    /// <summary>Explicit tenant, actor, or tenant-override flags on add fail as usage errors and write nothing.</summary>
    /// <param name="flags">The operator flags supplied to add.</param>
    /// <param name="argument">The first offending argument.</param>
    /// <param name="existing">Whether a profile file exists before the command.</param>
    [Theory]
    [MemberData(nameof(AddOperatorFlags))]
    public async Task AddRejectsOperatorFlagsWithoutWritingAsync(string[] flags, string argument, bool existing)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            byte[]? previous = null;
            if (existing)
            {
                store.Add("dev", LoopbackProfile(StoredToken));
                previous = File.ReadAllBytes(store.ProfilePath);
            }

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", SuppliedToken, .. flags]);

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            AssertNoSecret(output, error, SuppliedToken, StoredToken);
            output.ShouldNotContain("\\u00");
            JsonElement failure = AssertError(output, "invalid_arguments");
            failure.GetProperty("argument").GetString().ShouldBe(argument);
            string message = failure.GetProperty("message").GetString().ShouldNotBeNull();
            string flag = argument == "allowTenantOverride" ? "--allow-tenant-override" : "--" + argument;
            message.ShouldContain(flag);
            message.ShouldStartWith("config profile add does not accept ");
            message.ShouldContain("wrote nothing");
            message.ShouldContain($"config set PROFILE {argument} VALUE", Case.Sensitive);
            if (previous is null)
            {
                Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();
            }
            else
            {
                File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Add help explains private entry, stored connection flags, and operator fields.</summary>
    [Fact]
    public async Task AddHelpLimitsStoredFlagsAndPointsOperatorFieldsToSetAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            (int exit, string output, string error) = await InvokeAsync(
                store, "config", "profile", "add", "--help");

            exit.ShouldBe(0, output + error);
            error.ShouldBeEmpty();
            string normalizedOutput = string.Join(' ', output.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
            normalizedOutput.ShouldContain("Pass --gateway, --issuer, --audience, and --token-source explicitly.");
            normalizedOutput.ShouldContain("Use --token-input for loopback-token credentials.");
            normalizedOutput.ShouldContain("Set operator fields with config set.");
            normalizedOutput.ShouldContain("Must be bound atomically with --issuer, --audience, and --token-source from one source.");
            normalizedOutput.ShouldContain("Use --token-input when saving a loopback profile.");
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Add stores only explicit connection fields, refuses a flag URL beside an inherited token, and ignores environment operator settings.</summary>
    [Fact]
    public async Task AddIgnoresEnvironmentOperatorSettingsAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string environmentToken = "environment-secret-value";
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            var environment = new Dictionary<string, string?>
            {
                ["EVENTSTORE_URL"] = "https://environment.example/",
                ["EVENTSTORE_TOKEN"] = environmentToken,
                ["EVENTSTORE_TENANT"] = "environment-tenant",
                ["EVENTSTORE_ALLOW_TENANT_OVERRIDE"] = "true",
            };

            (int exit, string output, string error) = await InvokeAsync(store, environment, null,
                "config", "profile", "add", "dev");

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            AssertNoSecret(output, error, environmentToken);
            AssertError(output, "configuration_invalid").GetProperty("message").GetString()
                .ShouldBe("--gateway is required for profile add");
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();

            // Partial flag connection settings are refused before writing anything.
            (exit, output, error) = await InvokeAsync(store, environment, null,
                "config", "profile", "add", "dev", "--gateway", HostedGateway);

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            AssertError(output, "configuration_invalid").GetProperty("message").GetString()
                .ShouldBe("--issuer is required for profile add");
            AssertNoSecret(output, error, environmentToken, ProfileStore.MaskToken(environmentToken)!);
            Directory.EnumerateFileSystemEntries(directory).ShouldBeEmpty();

            (exit, output, error) = await InvokeAsync(store, environment, null,
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", SuppliedToken]);

            exit.ShouldBe(0, output);
            error.ShouldBeEmpty();
            AssertNoSecret(output, error, environmentToken, SuppliedToken);
            JsonDocument.Parse(output).RootElement.TryGetProperty("error", out _).ShouldBeFalse();
            ConnectionProfile profile = store.Read().Profiles["dev"];
            profile.Gateway.ShouldBe(LoopbackGateway);
            profile.Issuer.ShouldBe(LoopbackIssuer);
            profile.Audience.ShouldBe(DefaultAudience);
            profile.TokenSource.ShouldBe(TokenSourceKinds.LoopbackToken);
            profile.Token.ShouldBe(SuppliedToken);
            profile.Tenant.ShouldBeNull();
            profile.AllowTenantOverride.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Add accepts the other global options and writes its result to the requested output file.</summary>
    [Fact]
    public async Task AddAcceptsOtherGlobalOptionsAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            string resultPath = Path.Combine(directory, "result.json");

            (int exit, string output, string error) = await InvokeAsync(store,
                ["config", "profile", "add", "dev", .. HostedAddFlags(),
                "--read-only", "--strict", "--output", resultPath]);

            exit.ShouldBe(0, output);
            output.ShouldBeEmpty();
            error.ShouldBeEmpty();
            store.Read().Profiles["dev"].ShouldBe(HostedProfile());
            using JsonDocument written = JsonDocument.Parse(File.ReadAllText(store.ProfilePath));
            written.RootElement.GetProperty("profiles").GetProperty("dev").EnumerateObject()
                .Select(property => property.Name).ShouldBe(["gateway", "issuer", "audience", "tokenSource"]);
            using JsonDocument result = JsonDocument.Parse(File.ReadAllText(resultPath));
            result.RootElement.EnumerateObject().Select(property => property.Name)
                .ShouldBe(["name", "activeProfile"], ignoreOrder: true);
            result.RootElement.GetProperty("name").GetString().ShouldBe("dev");
            result.RootElement.GetProperty("activeProfile").ValueKind.ShouldBe(JsonValueKind.Null);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Two concurrent processes setting different fields both persist their values.</summary>
    [Fact]
    public async Task ConcurrentSetProcessesPreserveBothValuesAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            store.Add("dev", LoopbackProfile(StoredToken));

            // Holding the transaction lock forces both processes to queue on it, so they contend when it is released.
            Task<(int Exit, string Output, string Error)> tenant;
            Task<(int Exit, string Output, string Error)> overrideFlag;
            using (new FileStream(store.ProfilePath + ".lock", FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
            {
                tenant = RunExecutableAsync(directory, "config", "set", "dev", "tenant", "a");
                overrideFlag = RunExecutableAsync(directory, "config", "set", "dev", "allowTenantOverride", "true");
                await Task.Delay(TimeSpan.FromSeconds(2), TestContext.Current.CancellationToken);

                // A set that skipped the lock would already have finished; both must still be waiting on it.
                tenant.IsCompleted.ShouldBeFalse("`set dev tenant a` finished while the transaction lock was held.");
                overrideFlag.IsCompleted.ShouldBeFalse("`set dev allowTenantOverride true` finished while the transaction lock was held.");
            }

            (int Exit, string Output, string Error)[] results = await Task.WhenAll(tenant, overrideFlag);

            foreach ((int exit, string output, string error) in results)
            {
                exit.ShouldBe(0, output + error);
                error.ShouldBeEmpty();
                AssertNoSecret(output, error, StoredToken);
            }

            ConnectionProfile profile = store.Read().Profiles["dev"];
            profile.Tenant.ShouldBe("a");
            profile.AllowTenantOverride.ShouldBe(true);
            profile.Token.ShouldBe(StoredToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Every verb succeeds when the admin CLI's profile path cannot be opened and its environment is hostile.</summary>
    [Fact]
    public async Task VerbsNeverOpenAdminProfilesAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            const string adminSecret = "admin-secret-value";
            string adminPath = Path.Combine(directory, ".eventstore", "profiles.json");
            Directory.CreateDirectory(adminPath);
            var adminEnvironment = new Dictionary<string, string>
            {
                ["EVENTSTORE_ADMIN_URL"] = "not-a-url",
                ["EVENTSTORE_ADMIN_TOKEN"] = adminSecret,
                ["EVENTSTORE_ADMIN_PROFILE"] = "admin",
                ["EVENTSTORE_ADMIN_FORMAT"] = "yaml",
            };
            string[][] verbs =
            [
                ["config", "profile", "add", "dev", .. LoopbackAddFlags(), "--token", SuppliedToken],
                ["config", "profile", "list"],
                ["config", "use", "dev"],
                ["config", "set", "dev", "tenant", "acme"],
                ["config", "set", "dev", "allowedExtensions", "task-id"],
                ["config", "current"],
                ["config", "use", "--clear"],
                ["config", "current"],
                ["config", "profile", "add", "dev", .. HostedAddFlags("https://u2.example/")],
                ["config", "profile", "remove", "dev"],
            ];

            foreach (string[] verb in verbs)
            {
                (int exit, string output, string error) = await RunExecutableAsync(directory, adminEnvironment, verb);
                exit.ShouldBe(0, string.Join(' ', verb) + ": " + output + error);
                error.ShouldBeEmpty();
                AssertNoSecret(output, error, SuppliedToken, adminSecret, ProfileStore.MaskToken(adminSecret)!);
            }

            Directory.Exists(adminPath).ShouldBeTrue();
            Directory.EnumerateFileSystemEntries(adminPath).ShouldBeEmpty();
            new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json")).Read().Profiles.ShouldBeEmpty();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>
    /// G6: a Gateway URL and token from different sources fail as <c>configuration_invalid</c> on every executing verb,
    /// on <c>mcp</c>, on discovery and on <c>config current</c>, before any host or Gateway call, without exposing either
    /// token on any channel.
    /// </summary>
    /// <param name="urlSource">The source supplying the Gateway URL.</param>
    /// <param name="tokenSource">The source supplying the token.</param>
    /// <param name="verb">The verb that resolves settings.</param>
    [Theory]
    [InlineData("flag", "profile", "send")]
    [InlineData("flag", "profile", "query")]
    [InlineData("flag", "profile", "mcp")]
    [InlineData("environment", "profile", "send")]
    [InlineData("environment", "profile", "query")]
    [InlineData("environment", "profile", "mcp")]
    [InlineData("flag", "environment", "send")]
    [InlineData("flag", "environment", "query")]
    [InlineData("flag", "environment", "mcp")]
    [InlineData("profile", "flag", "send")]
    [InlineData("profile", "environment", "query")]
    [InlineData("environment", "flag", "mcp")]
    [InlineData("flag", "profile", "modules")]
    [InlineData("flag", "environment", "modules")]
    [InlineData("environment", "profile", "config-current")]
    [InlineData("profile", "flag", "config-current")]
    public async Task MixedGatewayUrlAndTokenSourcesFailBeforeTheGatewayAsync(string urlSource, string tokenSource, string verb)
    {
        const string environmentToken = "environment-secret-value";
        string expectedMessage = (urlSource, tokenSource) switch
        {
            ("flag", "profile") => "Token source loopback-token from flag requires a non-blank --token value.",
            ("environment", "profile") => "Token source loopback-token from environment requires a non-blank EVENTSTORE_TOKEN value.",
            ("flag", "environment") => "Connection settings from flag cannot mix EVENTSTORE_TOKEN from environment.",
            ("profile", "flag") => "Connection settings from flag must supply gateway, issuer, audience, and tokenSource atomically; missing: gateway, issuer, audience, tokenSource.",
            ("profile", "environment") => "A loopback-token profile cannot mix EVENTSTORE_TOKEN from environment.",
            ("environment", "flag") => "Connection settings (gateway, issuer, audience, tokenSource) cannot mix flags and environment variables.",
            _ => throw new ArgumentOutOfRangeException(nameof(tokenSource)),
        };
        string directory = TemporaryDirectory();
        try
        {
            await using var profileGateway = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            await using var otherGateway = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(StoredToken, profileGateway.Url));
            store.Use("dev");
            var environment = new Dictionary<string, string?>();
            var globals = new List<string>();
            if (urlSource == "flag")
            {
                globals.AddRange(["--gateway", otherGateway.Url, "--issuer", LoopbackIssuer, "--audience", DefaultAudience,
                    "--token-source", TokenSourceKinds.LoopbackToken]);
            }
            else if (urlSource == "environment")
            {
                environment["EVENTSTORE_GATEWAY"] = otherGateway.Url;
                environment["EVENTSTORE_ISSUER"] = LoopbackIssuer;
                environment["EVENTSTORE_AUDIENCE"] = DefaultAudience;
                environment["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.LoopbackToken;
            }

            if (tokenSource == "flag")
            {
                globals.AddRange(["--token", SuppliedToken]);
            }
            else if (tokenSource == "environment")
            {
                environment["EVENTSTORE_TOKEN"] = environmentToken;
            }

            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(CreateItemCommand).Assembly];
            bool served = false;
            HeadResult result;
            if (verb == "mcp")
            {
                result = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, "send_command",
                    new Dictionary<string, object?> { ["operation"] = "sample.create-item", ["payload"] = SampleCommand },
                    _ => served = true);
                result.Exit.ShouldBe(2);
                result.Output.ShouldBeEmpty();
                AssertError(result.Error, "configuration_invalid").GetProperty("message").GetString().ShouldBe(expectedMessage);
                result.Tool.ShouldBeNull();
                served.ShouldBeFalse();
            }
            else
            {
                string[] call = verb switch
                {
                    "send" => ["send", "sample.create-item", "--payload", SampleCommand],
                    "query" => ["query", "sample.get-item", "--payload", SampleQuery],
                    "modules" => ["modules"],
                    _ => ["config", "current"],
                };
                result = await BothHeads.InvokeCliAsync(store, manifest, environment, [.. call, .. globals]);
                result.Exit.ShouldBe(2);
                AssertError(result.Output, "configuration_invalid").GetProperty("message").GetString().ShouldBe(expectedMessage);
                result.Error.ShouldBeEmpty();
            }

            profileGateway.Requests.ShouldBeEmpty();
            otherGateway.Requests.ShouldBeEmpty();
            AssertNoSecret(result.Output, result.Error, StoredToken, SuppliedToken, environmentToken,
                ProfileStore.MaskToken(StoredToken)!, ProfileStore.MaskToken(SuppliedToken)!, ProfileStore.MaskToken(environmentToken)!);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>
    /// G6: both heads bind the v2 connection tuple from one source and send the supplied credential only to that
    /// gateway. A bearer-env source without a credential fails locally without falling back to another profile.
    /// </summary>
    /// <param name="source">The single source supplying the connection values.</param>
    /// <param name="withToken">Whether the selected binding has a credential available.</param>
    /// <param name="verb">The executing verb.</param>
    [Theory]
    [InlineData("flag", true, "send")]
    [InlineData("flag", true, "query")]
    [InlineData("flag", true, "mcp")]
    [InlineData("environment", true, "send")]
    [InlineData("environment", true, "query")]
    [InlineData("environment", true, "mcp")]
    [InlineData("profile", true, "send")]
    [InlineData("profile", true, "query")]
    [InlineData("profile", true, "mcp")]
    [InlineData("flag", false, "send")]
    [InlineData("environment", false, "query")]
    [InlineData("profile", false, "mcp")]
    public async Task OneSourceGatewayUrlAndTokenReachOnlyThatGatewayAsync(string source, bool withToken, string verb)
    {
        const string correlationId = "01J9MZHXT3RKM0VWXRXGSJDATK";
        const string decoyToken = "decoy-secret-value";
        string token = source switch { "flag" => SuppliedToken, "environment" => "environment-secret-value", _ => StoredToken };
        string directory = TemporaryDirectory();
        try
        {
            static byte[] Respond(GatewayRequest request) => request.Path == "/api/v1/commands"
                ? ScriptedGateway.AcceptCommand(request)
                : ScriptedGateway.Response(200, "OK", "application/json",
                    """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{"title":"Hello"},"success":true}""");
            await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(Respond));
            await using var decoy = new ScriptedGateway(ScriptedGateway.WithCatalog(Respond));
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", source == "profile"
                ? (withToken ? LoopbackProfile(token, gateway.Url) : HostedProfile(gateway.Url))
                : LoopbackProfile(decoyToken, decoy.Url));
            store.Use("dev");
            var environment = new Dictionary<string, string?>();
            var globals = new List<string>();
            if (source == "flag")
            {
                globals.AddRange(withToken
                    ? [.. LoopbackAddFlags(gateway.Url), "--token", token]
                    : HostedAddFlags(gateway.Url));
            }
            else if (source == "environment")
            {
                environment["EVENTSTORE_GATEWAY"] = gateway.Url;
                environment["EVENTSTORE_ISSUER"] = withToken ? LoopbackIssuer : HostedIssuer;
                environment["EVENTSTORE_AUDIENCE"] = DefaultAudience;
                environment["EVENTSTORE_TOKEN_SOURCE"] = withToken ? TokenSourceKinds.LoopbackToken : TokenSourceKinds.BearerEnv;
                if (withToken)
                {
                    environment["EVENTSTORE_TOKEN"] = token;
                }
            }

            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(CreateItemCommand).Assembly];
            bool command = verb != "query";
            string expected = command
                ? JsonSerializer.Serialize(new
                {
                    operation = "sample.create-item", messageId = "<generated>", correlationId, tenant = "sample-tenant",
                    aggregateId = SampleItemId, status = "accepted",
                })
                : """{"operation":"sample.get-item","tenant":"sample-tenant","document":{"title":"Hello"}}""";
            HeadResult result;
            if (verb == "mcp")
            {
                ResolvedSettings? settings = null;
                result = await BothHeads.InvokeMcpAsync(store, manifest, environment, globals, "send_command",
                    new Dictionary<string, object?>
                    {
                        ["operation"] = "sample.create-item", ["payload"] = SampleCommand, ["correlationId"] = correlationId,
                    },
                    host => settings = host.Services.GetRequiredService<ResolvedSettings>());
                ResolvedSettings resolved = settings.ShouldNotBeNull();
                resolved.Gateway.ShouldBe(new Uri(gateway.Url));
                resolved.Token.ShouldBe(withToken ? token : null);
                resolved.Sources["gateway"].ShouldBe(source == "environment" ? "EVENTSTORE_GATEWAY" : source);
                resolved.Sources["token"].ShouldBe(!withToken ? "default" : source == "environment" ? "EVENTSTORE_TOKEN" : source);
            }
            else
            {
                string[] call = command
                    ? ["send", "sample.create-item", "--payload", SampleCommand, "--correlation-id", correlationId]
                    : ["query", "sample.get-item", "--payload", SampleQuery];
                result = await BothHeads.InvokeCliAsync(store, manifest, environment, [.. call, .. globals]);
            }

            if (!withToken)
            {
                BothHeads.AssertDocument(result,
                    """{"error":{"code":"unauthorized","message":"Token source bearer-env requires a non-empty EVENTSTORE_TOKEN environment variable."}}""",
                    isError: true);
                HeadDiagnostics.AssertNoGateway(result);
                result.AllChannels.ShouldNotContain(decoyToken);
                result.AllChannels.ShouldNotContain(ProfileStore.MaskToken(decoyToken)!);
                gateway.Requests.ShouldBeEmpty();
                decoy.Requests.ShouldBeEmpty();
                return;
            }

            BothHeads.AssertDocument(result, expected, isError: false, "messageId");
            HeadDiagnostics.AssertGatewayOnly(result, gateway.Url, command ? "/api/v1/commands" : "/api/v1/queries", command ? 202 : 200);
            GatewayRequest request = gateway.PostRequests.ShouldHaveSingleItem();
            request.Headers["Authorization"].ShouldBe("Bearer " + token);

            decoy.Requests.ShouldBeEmpty();
            AssertNoSecret(result.Output, result.Error, token, ProfileStore.MaskToken(token)!, decoyToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>
    /// Host-building verbs behave identically with and without a hostile admin <c>profiles.json</c> and
    /// <c>EVENTSTORE_ADMIN_*</c> environment, never contact the admin URL, and ask the environment only for the
    /// supported <c>EVENTSTORE_*</c> names.
    /// </summary>
    /// <param name="verb">The host-building verb.</param>
    [Theory]
    [InlineData("modules")]
    [InlineData("operations")]
    [InlineData("describe")]
    [InlineData("send")]
    [InlineData("query")]
    [InlineData("mcp")]
    public async Task HostBuildingVerbsIgnoreAdminStateAndReadOnlySupportedVariablesAsync(string verb)
    {
        const string adminSecret = "admin-secret-value";
        string[] supported =
        [
            "EVENTSTORE_ACTOR", "EVENTSTORE_ALLOW_TENANT_OVERRIDE", "EVENTSTORE_AUDIENCE", "EVENTSTORE_FORMAT",
            "EVENTSTORE_GATEWAY", "EVENTSTORE_ISSUER", "EVENTSTORE_PROFILE", "EVENTSTORE_READ_ONLY",
            "EVENTSTORE_STRICT", "EVENTSTORE_SURFACE", "EVENTSTORE_TENANT", "EVENTSTORE_TOKEN",
            "EVENTSTORE_TOKEN_SOURCE", "EVENTSTORE_URL",
        ];
        string clean = TemporaryDirectory();
        string hostile = TemporaryDirectory();
        try
        {
            await using var adminGateway = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            Directory.CreateDirectory(Path.Combine(hostile, ".eventstore"));
            string adminProfiles = Path.Combine(hostile, ".eventstore", "profiles.json");
            File.WriteAllText(adminProfiles, JsonSerializer.Serialize(new
            {
                version = 1,
                activeProfile = "admin",
                profiles = new { admin = new { url = adminGateway.Url, token = adminSecret, format = "table" } },
            }));
            byte[] adminBytes = File.ReadAllBytes(adminProfiles);
            var admin = new Dictionary<string, string?>
            {
                ["EVENTSTORE_ADMIN_URL"] = adminGateway.Url,
                ["EVENTSTORE_ADMIN_TOKEN"] = adminSecret,
                ["EVENTSTORE_ADMIN_PROFILE"] = "admin",
                ["EVENTSTORE_ADMIN_FORMAT"] = "table",
            };
            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(CreateItemCommand).Assembly];

            async Task<(HeadResult Result, List<string> Requested)> RunAsync(string home, IReadOnlyDictionary<string, string?> environment)
            {
                var requested = new List<string>();
                string? Read(string name)
                {
                    requested.Add(name);
                    return environment.TryGetValue(name, out string? value) ? value : null;
                }

                var store = new ProfileStore(Path.Combine(home, ".eventstore", "mcpcli.json"));
                HeadResult result = verb == "mcp"
                    ? await BothHeads.InvokeMcpAsync(store, manifest, Read, [], "send_command",
                        new Dictionary<string, object?> { ["operation"] = "sample.create-item", ["payload"] = SampleCommand })
                    : await BothHeads.InvokeCliAsync(store, manifest, Read, verb switch
                    {
                        "modules" => ["modules"],
                        "operations" => ["operations", "sample"],
                        "describe" => ["describe", "sample.create-item"],
                        "send" => ["send", "sample.create-item", "--payload", SampleCommand],
                        _ => ["query", "sample.get-item", "--payload", SampleQuery],
                    });
                return (result, requested);
            }

            (HeadResult baseline, List<string> baselineNames) = await RunAsync(clean, new Dictionary<string, string?>());
            (HeadResult observed, List<string> observedNames) = await RunAsync(hostile, admin);

            observed.Exit.ShouldBe(baseline.Exit);
            observed.Output.ShouldBe(baseline.Output);
            Normalize(observed.Error).ShouldBe(Normalize(baseline.Error));
            observed.Document.ShouldBe(baseline.Document);
            if (verb is "send" or "query" or "mcp")
            {
                BothHeads.AssertDocument(observed, """{"error":{"code":"configuration_invalid","message":"Gateway URL is not configured."}}""",
                    isError: true);
            }
            else
            {
                observed.Exit.ShouldBe(0, observed.Output);
                JsonDocument.Parse(observed.Output).RootElement.TryGetProperty("error", out _).ShouldBeFalse();
            }

            observedNames.Distinct().Order(StringComparer.Ordinal).ShouldBe(supported);
            observedNames.ShouldBe(baselineNames);
            adminGateway.Requests.ShouldBeEmpty();
            AssertNoSecret(observed.AllChannels, string.Empty, adminSecret, ProfileStore.MaskToken(adminSecret)!, adminGateway.Url);
            File.ReadAllBytes(adminProfiles).ShouldBe(adminBytes);
            File.Exists(Path.Combine(hostile, ".eventstore", "mcpcli.json")).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(clean, recursive: true);
            Directory.Delete(hostile, recursive: true);
        }

        // Independent MCP sessions may interleave request diagnostics differently; retain every complete record.
        static string[] Normalize(string text) => System.Text.RegularExpressions.Regex.Split(
            System.Text.RegularExpressions.Regex.Replace(text, @"[0-9]+(\.[0-9]+)?ms", "Nms"),
            @"(?=^[a-z]+: )", System.Text.RegularExpressions.RegexOptions.Multiline)
            .Order(StringComparer.Ordinal).ToArray();
    }

    /// <summary>
    /// The built executable's host-building verbs ignore a hostile admin <c>profiles.json</c> in the same
    /// <c>.eventstore</c> directory and a hostile <c>EVENTSTORE_ADMIN_*</c> process environment.
    /// </summary>
    [Fact]
    public async Task ExecutableHostBuildingVerbsIgnoreAdminStateAsync()
    {
        const string adminSecret = "admin-secret-value";
        string directory = TemporaryDirectory();
        try
        {
            await using var adminGateway = new ScriptedGateway(ScriptedGateway.AcceptCommand);
            Directory.CreateDirectory(Path.Combine(directory, ".eventstore"));
            File.WriteAllText(Path.Combine(directory, ".eventstore", "profiles.json"), JsonSerializer.Serialize(new
            {
                version = 1,
                activeProfile = "admin",
                profiles = new { admin = new { url = adminGateway.Url, token = adminSecret, format = "table" } },
            }));
            var adminEnvironment = new Dictionary<string, string>
            {
                ["HOME"] = directory,
                ["EVENTSTORE_ADMIN_URL"] = adminGateway.Url,
                ["EVENTSTORE_ADMIN_TOKEN"] = adminSecret,
                ["EVENTSTORE_ADMIN_PROFILE"] = "admin",
                ["EVENTSTORE_ADMIN_FORMAT"] = "table",
            };
            const string unavailable = """{"error":{"code":"configuration_invalid","message":"Gateway URL is not configured."}}""";
            (string[] Arguments, int Exit)[] verbs =
            [
                (["modules"], 0),
                (["describe", "parties.get-party"], 0),
                (["send", "parties.deactivate-party", "--payload", """{"PartyId":"party-admin"}""", "--tenant", "tenant-a"], 2),
                (["query", "parties.get-party", "--payload", """{"PartyId":"party-admin"}""", "--tenant", "tenant-a"], 2),
            ];

            foreach ((string[] arguments, int expectedExit) in verbs)
            {
                (int exit, string output, string error) = await RunExecutableAsync(directory, adminEnvironment, arguments);
                exit.ShouldBe(expectedExit, string.Join(' ', arguments) + ": " + output + error);
                error.ShouldBeEmpty();
                AssertNoSecret(output, error, adminSecret, ProfileStore.MaskToken(adminSecret)!, adminGateway.Url);
                JsonElement document = JsonDocument.Parse(output).RootElement;
                if (expectedExit == 2)
                {
                    BothHeads.AssertJson(output, unavailable);
                }
                else if (arguments[0] == "describe")
                {
                    document.GetProperty("executable").GetBoolean().ShouldBeFalse();
                    document.GetProperty("nonExecutableReason").GetString().ShouldBe("offline");
                }
                else
                {
                    document.GetProperty("modules").EnumerateArray().Select(module => module.GetProperty("name").GetString())
                        .ShouldBe(["parties", "projects", "tenants"]);
                }
            }

            adminGateway.Requests.ShouldBeEmpty();
            File.Exists(Path.Combine(directory, ".eventstore", "mcpcli.json")).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>
    /// A profile name with a trailing newline is refused by every naming profile verb with the store's name rule and
    /// leaves the profile bytes unchanged.
    /// </summary>
    /// <param name="verb">The profile verb.</param>
    [Theory]
    [InlineData("add")]
    [InlineData("use")]
    [InlineData("set")]
    [InlineData("remove")]
    [InlineData("rotate-token")]
    public async Task NewlineSuffixedProfileNameIsRejectedWithoutChangesAsync(string verb)
    {
        const string name = "dev\n";
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", LoopbackProfile(StoredToken));
            store.Use("dev");
            byte[] previous = File.ReadAllBytes(store.ProfilePath);
            string[] arguments = verb switch
            {
                "add" => ["config", "profile", "add", name, .. HostedAddFlags("https://other.example/")],
                "use" => ["config", "use", name],
                "set" => ["config", "set", name, "tenant", "acme"],
                "rotate-token" => ["config", "profile", "rotate-token", name, "--token-input", "prompt"],
                _ => ["config", "profile", "remove", name],
            };

            (int exit, string output, string error) = await InvokeAsync(store, arguments);

            exit.ShouldBe(2);
            error.ShouldBeEmpty();
            output.ShouldBe(McpCliJson.SerializeText(new
            {
                error = new OperationError("configuration_invalid",
                    Message: "Profile names must contain 1 to 64 ASCII letters, digits, underscores, or hyphens."),
            }) + "\n");
            File.ReadAllBytes(store.ProfilePath).ShouldBe(previous);
            AssertNoSecret(output, error, StoredToken);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    private static JsonElement AssertError(string output, string code)
    {
        JsonElement document = JsonDocument.Parse(output).RootElement;
        document.EnumerateObject().Select(property => property.Name).ShouldBe(["error"]);
        JsonElement error = document.GetProperty("error");
        error.GetProperty("code").GetString().ShouldBe(code);
        return error;
    }

    private static void AssertNoSecret(string output, string error, params string[] tokens)
    {
        foreach (string token in tokens)
        {
            output.ShouldNotContain(token);
            error.ShouldNotContain(token);
        }
    }

    private static Task<(int Exit, string Output, string Error)> InvokeAsync(ProfileStore store, params string[] args)
        => InvokeAsync(store, new Dictionary<string, string?>(), null, args);

    private static async Task<(int Exit, string Output, string Error)> InvokeAsync(
        ProfileStore store,
        IReadOnlyDictionary<string, string?> environment,
        Func<IReadOnlyList<Assembly>>? manifest,
        params string[] args)
        => await InvokeAsync(store, environment, manifest, null, args);

    private static Task<(int Exit, string Output, string Error)> InvokeAsync(
        ProfileStore store,
        IReadOnlyDictionary<string, string?> environment,
        Func<IReadOnlyList<Assembly>>? manifest,
        Func<IHost, CancellationToken, Task<int>>? runMcp,
        params string[] args)
        => InvokeAsync(store, environment, manifest, runMcp, null, args);

    private static async Task<(int Exit, string Output, string Error)> InvokeAsync(
        ProfileStore store,
        IReadOnlyDictionary<string, string?> environment,
        Func<IReadOnlyList<Assembly>>? manifest,
        Func<IHost, CancellationToken, Task<int>>? runMcp,
        Func<IHost, CancellationToken, Task>? startMcp,
        params string[] args)
    {
        TextWriter originalOut = Console.Out;
        TextWriter originalError = Console.Error;
        using var output = new StringWriter();
        using var error = new StringWriter();
        try
        {
            Console.SetOut(output);
            Console.SetError(error);
            int exit = await new CliRunner(store, manifest,
                name => environment.TryGetValue(name, out string? value) ? value : null, runMcp, startMcp)
                .InvokeAsync(args);
            return (exit, output.ToString(), error.ToString());
        }
        finally
        {
            Console.SetOut(originalOut);
            Console.SetError(originalError);
        }
    }

    private static Task<(int Exit, string Output, string Error)> RunExecutableAsync(string home, params string[] args)
        => RunExecutableAsync(home, new Dictionary<string, string>(), args);

    private static Task<(int Exit, string Output, string Error)> RunExecutableAsync(
        string home,
        IReadOnlyDictionary<string, string> environment,
        params string[] args)
        => RunExecutableWithInputAsync(home, environment, null, args);

    private static Task<(int Exit, string Output, string Error)> RunExecutableWithInputAsync(
        string home,
        IReadOnlyDictionary<string, string> environment,
        string? input,
        params string[] args)
        => RunExecutableWithBytesAsync(home, environment, input is null ? null : Encoding.UTF8.GetBytes(input), args);

    private static async Task<(int Exit, string Output, string Error)> RunExecutableWithBytesAsync(
        string home,
        IReadOnlyDictionary<string, string> environment,
        byte[]? input,
        params string[] args)
    {
        ProcessStartInfo startInfo = CreateExecutableStartInfo(home, environment, input is not null, args);
        using Process process = Process.Start(startInfo).ShouldNotBeNull();
        Task<string> output = process.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
        Task<string> error = process.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
        if (input is not null)
        {
            await process.StandardInput.BaseStream.WriteAsync(input, TestContext.Current.CancellationToken);
            process.StandardInput.Close();
        }

        await process.WaitForExitAsync(TestContext.Current.CancellationToken);
        return (process.ExitCode, await output, await error);
    }

    private static ProcessStartInfo CreateExecutableStartInfo(
        string home, IReadOnlyDictionary<string, string> environment, bool redirectInput, string[] args)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH") ?? "dotnet",
            RedirectStandardInput = redirectInput,
            StandardInputEncoding = redirectInput ? new UTF8Encoding(encoderShouldEmitUTF8Identifier: false) : null,
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            UseShellExecute = false,
            WorkingDirectory = home,
        };
        foreach (string name in startInfo.Environment.Keys
            .Where(name => name.StartsWith("EVENTSTORE_", StringComparison.Ordinal)).ToArray())
        {
            startInfo.Environment.Remove(name);
        }

        startInfo.Environment["MCPCLI_HOME"] = home;
        startInfo.Environment["USERPROFILE"] = home;
        foreach ((string name, string value) in environment)
        {
            startInfo.Environment[name] = value;
        }

        startInfo.ArgumentList.Add(typeof(CliRunner).Assembly.Location);
        foreach (string argument in args)
        {
            startInfo.ArgumentList.Add(argument);
        }

        return startInfo;
    }

    private static string TableOutput(params string[] rows)
        => string.Join(Environment.NewLine, ["FIELD\tVALUE", .. rows, string.Empty]);

    private static string TemporaryDirectory()
    {
        string path = Path.Combine(Path.GetTempPath(), "mcpcli-cli-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(path);
        return path;
    }

    private static void AssertCurrent(string json, string profile, string tenant, string source)
    {
        JsonElement current = JsonDocument.Parse(json).RootElement;
        current.GetProperty("profile").GetString().ShouldBe(profile);
        current.GetProperty("tenant").GetString().ShouldBe(tenant);
        current.GetProperty("sources").GetProperty("profile").GetString().ShouldBe(source);
    }
    /// <summary>Management verbs reject explicit connection flags before mutating a profile.</summary>
    [Theory]
    [InlineData("gateway", "--gateway", "https://other.example/")]
    [InlineData("gateway", "--url", "https://other.example/")]
    [InlineData("issuer", "--issuer", "https://auth.other.example/realms/x")]
    [InlineData("audience", "--audience", "other-aud")]
    [InlineData("tokenSource", "--token-source", "bearer-env")]
    [InlineData("token", "--token", "secret-token")]
    public async Task ManagementVerbsRejectExplicitConnectionFlagsAsync(string expectedArg, string flag, string value)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile());
            byte[] original = File.ReadAllBytes(store.ProfilePath);

            string[][] verbs =
            [
                ["config", "profile", "list"],
                ["config", "profile", "remove", "dev"],
                ["config", "use", "dev"],
                ["config", "set", "dev", "tenant", "acme"],
            ];

            foreach (string[] verb in verbs)
            {
                (int exit, string output, string error) = await InvokeAsync(store, [.. verb, flag, value]);
                exit.ShouldBe(2, string.Join(' ', verb));
                error.ShouldBeEmpty();
                AssertError(output, "invalid_arguments").GetProperty("argument").GetString().ShouldBe(expectedArg);
                File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
            }

        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Invalid individual connection environment values never block local profile management and repair.</summary>
    [Theory]
    [InlineData("EVENTSTORE_GATEWAY", "not-a-gateway-url")]
    [InlineData("EVENTSTORE_URL", "not-a-legacy-gateway-url")]
    [InlineData("EVENTSTORE_ISSUER", "not-an-issuer-url")]
    [InlineData("EVENTSTORE_AUDIENCE", " invalid-audience ")]
    [InlineData("EVENTSTORE_TOKEN_SOURCE", "not-a-token-source")]
    [InlineData("EVENTSTORE_TOKEN", "orphan-synthetic-token")]
    public async Task ManagementVerbsIgnoreInvalidConnectionEnvironmentAsync(string name, string value)
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("dev", HostedProfile());
            var brokenEnv = new Dictionary<string, string?> { [name] = value };
            string[][] verbs =
            [
                ["config", "profile", "list"],
                ["config", "use", "dev"],
                ["config", "set", "dev", "tenant", "acme"],
                ["config", "profile", "remove", "dev"],
            ];

            foreach (string[] verb in verbs)
            {
                (int exit, string output, string error) = await InvokeAsync(store, brokenEnv, null, verb);
                exit.ShouldBe(0, output + error);
                error.ShouldBeEmpty();
                output.ShouldNotContain(value);
            }

            ProfileSnapshot final = store.Read();
            final.Profiles.ShouldBeEmpty();
            final.ActiveProfile.ShouldBeNull();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>tokenSource bearer-stdin is rejected upfront on mcp stdio and when paired with --payload -.</summary>
    [Fact]
    public async Task BearerStdinIsRejectedOnMcpStdioAndStdinPayloadAsync()
    {
        string directory = TemporaryDirectory();
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            store.Add("stdin-profile", new ConnectionProfile(HostedGateway, HostedIssuer, DefaultAudience, TokenSourceKinds.BearerStdin));
            store.Use("stdin-profile");
            Func<IReadOnlyList<Assembly>> manifest = () => [typeof(CreateItemCommand).Assembly];

            // MCP stdio fails upfront on stderr with configuration_invalid and 0 stdout bytes.
            (int mcpExit, string mcpOut, string mcpErr) = await InvokeAsync(
                store, new Dictionary<string, string?>(), manifest, "mcp");
            mcpExit.ShouldBe(2);
            mcpOut.ShouldBeEmpty();
            AssertError(mcpErr, "configuration_invalid");

            // send --payload - and query --payload - fail with invalid_arguments (payload).
            foreach (string[] args in new[]
            {
                new[] { "send", "sample.create-item", "--payload", "-" },
                new[] { "query", "sample.get-item", "--payload", "-" },
            })
            {
                (int exit, string output, string error) = await InvokeAsync(
                    store, new Dictionary<string, string?>(), manifest, args);
                exit.ShouldBe(2, string.Join(' ', args));
                error.ShouldBeEmpty();
                AssertError(output, "invalid_arguments").GetProperty("argument").GetString().ShouldBe("payload");
            }
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>An explicit connection needs the profile path only to protect an output destination.</summary>
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task InvalidHomeDoesNotAffectExplicitDiscoveryUntilOutputIsRequestedAsync(bool withOutput)
    {
        const string relativeHome = "relative-secret-home";
        await using var gateway = new ScriptedGateway(_ => ScriptedGateway.Response(200, "OK", "application/json",
            """{"schemaVersion":3,"generation":1,"rootDigest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","operations":[]}"""));
        string directory = TemporaryDirectory();
        try
        {
            string target = Path.Combine(directory, "result.json");
            var env = new Dictionary<string, string>
            {
                ["HOME"] = directory,
                ["MCPCLI_HOME"] = relativeHome,
                ["EVENTSTORE_TOKEN"] = SuppliedToken,
            };
            string[] args = ["modules", "--gateway", gateway.Url, "--issuer", "http://127.0.0.1:8080/realms/smoke",
                "--audience", "discovery", "--token-source", "bearer-env"];
            if (withOutput)
            {
                args = [.. args, "--output", target];
            }

            (int exit, string output, string error) = await RunExecutableAsync(directory, env, args);
            exit.ShouldBe(withOutput ? 2 : 0);
            if (withOutput)
            {
                error.ShouldBeEmpty();
            }

            AssertNoSecret(output, error, relativeHome, SuppliedToken);
            BothHeads.AssertJson(output, withOutput
                ? """{"error":{"code":"configuration_invalid","message":"Invalid mcpcli profile file: MCPCLI_HOME must be an absolute directory path."}}"""
                : """{"modules":[]}""");
            gateway.Requests.Count.ShouldBe(withOutput ? 0 : 1);
            File.Exists(target).ShouldBeFalse();
            Directory.Exists(Path.Combine(directory, ".eventstore")).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Execution callbacks protect the profile path only when a result file is requested.</summary>
    [Theory]
    [InlineData(true, false)]
    [InlineData(true, true)]
    [InlineData(false, false)]
    [InlineData(false, true)]
    public async Task InvalidHomeDoesNotAffectExplicitExecutionUntilOutputIsRequestedAsync(bool command, bool withOutput)
    {
        const string relativeHome = "relative-secret-home";
        string operation = command ? "parties.deactivate-party" : "parties.get-party";
        string gatewayPath = command ? "/api/v1/commands" : "/api/v1/queries";
        await using var gateway = new ScriptedGateway(ScriptedGateway.WithCatalog(request =>
        {
            request.Method.ShouldBe("POST");
            request.Path.ShouldBe(gatewayPath);
            request.Headers["Authorization"].ShouldBe("Bearer " + SuppliedToken);
            return command ? ScriptedGateway.AcceptCommand(request) : ScriptedGateway.Response(200, "OK", "application/json",
                """{"correlationId":"01J9MZHXT3RKM0VWXRXGSJDATK","payload":{"id":"party-output"},"success":true}""");
        }));
        string directory = TemporaryDirectory();
        try
        {
            string target = Path.Combine(directory, "result.json");
            var env = new Dictionary<string, string>
            {
                ["HOME"] = directory,
                ["MCPCLI_HOME"] = relativeHome,
                ["EVENTSTORE_TOKEN"] = SuppliedToken,
            };
            string[] args = [command ? "send" : "query", operation, "--payload", """{"PartyId":"party-output"}""",
                "--tenant", "tenant-a", "--gateway", gateway.Url, "--issuer", "http://127.0.0.1:8080/realms/smoke",
                "--audience", "discovery", "--token-source", "bearer-env"];
            if (withOutput)
            {
                args = [.. args, "--output", target];
            }

            (int exit, string output, string error) = await RunExecutableAsync(directory, env, args);
            exit.ShouldBe(withOutput ? 2 : 0, output + error);
            AssertNoSecret(output, error, relativeHome, SuppliedToken);
            if (withOutput)
            {
                error.ShouldBeEmpty();
                BothHeads.AssertJson(output,
                    """{"error":{"code":"configuration_invalid","message":"Invalid mcpcli profile file: MCPCLI_HOME must be an absolute directory path."}}""");
                gateway.Requests.ShouldBeEmpty();
            }
            else
            {
                using var result = JsonDocument.Parse(output);
                result.RootElement.GetProperty("operation").GetString().ShouldBe(operation);
                result.RootElement.GetProperty("tenant").GetString().ShouldBe("tenant-a");
                if (command)
                {
                    result.RootElement.GetProperty("status").GetString().ShouldBe("accepted");
                }
                else
                {
                    result.RootElement.GetProperty("document").GetProperty("id").GetString().ShouldBe("party-output");
                }

                gateway.Requests.Count.ShouldBe(2);
                gateway.PostRequests.ShouldHaveSingleItem();
            }

            File.Exists(target).ShouldBeFalse();
            Directory.Exists(Path.Combine(directory, ".eventstore")).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>Invalid home overrides produce one safe error document on the correct channel without writing a profile.</summary>
    [Theory]
    [InlineData("config", "current")]
    [InlineData("modules")]
    [InlineData("operations", "sample")]
    [InlineData("describe", "sample.create-item")]
    [InlineData("send", "sample.create-item", "--payload", SampleCommand)]
    [InlineData("query", "sample.get-item", "--payload", SampleQuery)]
    [InlineData("config", "set", "dev", "tenant", "acme")]
    [InlineData("mcp")]
    public async Task InvalidHomeIsAConfigurationErrorAsync(params string[] arguments)
    {
        string directory = TemporaryDirectory();
        try
        {
            const string relativeHome = "relative-secret-home";
            string profileName = Path.GetFileName(directory);
            var fallback = new ProfileStore(Path.Combine(directory, ".eventstore", "mcpcli.json"));
            fallback.Add(profileName, HostedProfile(tenant: "original"));
            fallback.Use(profileName);
            byte[] previous = File.ReadAllBytes(fallback.ProfilePath);

            bool settingTenant = arguments is ["config", "set", ..];
            string[] command = settingTenant ? ["config", "set", profileName, .. arguments[3..]] : arguments;
            (int exit, string output, string error) = await RunExecutableAsync(directory,
                new Dictionary<string, string> { ["HOME"] = directory, ["MCPCLI_HOME"] = relativeHome }, command);

            const string invalidHome = "MCPCLI_HOME must be an absolute directory path.";
            string message = settingTenant ? invalidHome : $"Invalid mcpcli profile file: {invalidHome}";
            string expected = McpCliJson.SerializeText(new
            {
                error = new { code = "configuration_invalid", message },
            }) + "\n";
            exit.ShouldBe(2);
            if (arguments[0] == "mcp")
            {
                output.ShouldBeEmpty();
                error.ShouldBe(expected);
            }
            else
            {
                output.ShouldBe(expected);
                error.ShouldBeEmpty();
            }

            File.ReadAllBytes(fallback.ProfilePath).ShouldBe(previous);
            Directory.Exists(Path.Combine(directory, relativeHome)).ShouldBeFalse();
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

}
