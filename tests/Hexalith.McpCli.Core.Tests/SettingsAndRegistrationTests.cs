using System.Text.Json;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Settings;
using Microsoft.Extensions.DependencyInjection;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Checks atomic v2 settings resolution, loopback token policy, and the DI boundary.</summary>
public sealed class SettingsAndRegistrationTests
{
    private const string LocalGateway = "http://127.0.0.1:18170/";
    private const string LocalIssuer = "http://127.0.0.1:18080/realms/hexalith";
    private const string HostedGateway = "https://gateway.example/";
    private const string HostedIssuer = "https://auth.example/realms/hexalith";
    private const string DefaultAudience = "hexalith-eventstore";

    /// <summary>Only explicit loopback IP addresses qualify for credentialed HTTP.</summary>
    [Theory]
    [InlineData("http://127.0.0.2:18170/", false)]
    [InlineData("http://[::ffff:127.0.0.2]:18170/", false)]
    [InlineData("http://[::ffff:10.0.0.1]:18170/", true)]
    [InlineData("http://0.0.0.0:18170/", true)]
    [InlineData("http://[::]:18170/", true)]
    public void HttpBearerExceptionRequiresALoopbackAddress(string url, bool requiresHttps)
        => SettingsResolver.RequiresHttps(new Uri(url)).ShouldBe(requiresHttps);

    /// <summary>Plaintext loopback tokens are permitted only for loopback gateways.</summary>
    [Theory]
    [InlineData("http://127.0.0.1:18170/", true)]
    [InlineData("http://[::1]:18170/", true)]
    [InlineData("https://127.0.0.1:18170/", true)]
    [InlineData("https://localhost:18170/", true)]
    [InlineData("http://localhost:18170/", false)]
    [InlineData("https://gateway.example/", false)]
    [InlineData("http://gateway.example/", false)]
    public void PlaintextLoopbackTokensAreRestrictedToLoopbackGateways(string url, bool allowed)
        => SettingsResolver.IsLoopbackTokenAllowed(new Uri(url)).ShouldBe(allowed);

    /// <summary>
    /// Atomic connection settings (gateway, issuer, audience, tokenSource) resolve from one source: flags, environment, or profile.
    /// </summary>
    /// <param name="source">The single source supplying all four atomic connection fields.</param>
    [Theory]
    [InlineData("flag")]
    [InlineData("environment")]
    [InlineData("profile")]
    public void ResolvesAtomicConnectionFromOneSource(string source)
    {
        string path = TemporaryPath();
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.WriteAllText(path, """
                {"version":2,"activeProfile":"dev","profiles":{"dev":{"gateway":"http://127.0.0.1:18170/","issuer":"http://127.0.0.1:18080/realms/profile","audience":"profile-aud","tokenSource":"loopback-token","token":"profile-token","tenant":"profile-tenant","allowedExtensions":["task-id"]}}}
                """);
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_TENANT"] = "environment-tenant" };
            if (source == "environment")
            {
                environment["EVENTSTORE_GATEWAY"] = "http://127.0.0.1:18171/";
                environment["EVENTSTORE_ISSUER"] = "http://127.0.0.1:18080/realms/environment";
                environment["EVENTSTORE_AUDIENCE"] = "environment-aud";
                environment["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.LoopbackToken;
                environment["EVENTSTORE_TOKEN"] = "environment-token";
            }

            SettingsInput input = source == "flag"
                ? new SettingsInput(
                    Gateway: "http://127.0.0.1:18172/",
                    Issuer: "http://127.0.0.1:18080/realms/flag",
                    Audience: "flag-aud",
                    TokenSource: TokenSourceKinds.LoopbackToken,
                    Token: "flag-token")
                : new SettingsInput();
            SettingsResolution resolution = new SettingsResolver(new ProfileStore(path), environment).Resolve(input);

            resolution.Error.ShouldBeNull();
            ResolvedSettings settings = resolution.Settings.ShouldNotBeNull();
            string expectedGateway = source switch
            {
                "flag" => "http://127.0.0.1:18172/",
                "environment" => "http://127.0.0.1:18171/",
                _ => "http://127.0.0.1:18170/",
            };
            settings.Gateway.ShouldBe(new Uri(expectedGateway));
            settings.Issuer.ShouldBe(new Uri($"http://127.0.0.1:18080/realms/{source}"));
            settings.Audience.ShouldBe(source + "-aud");
            settings.TokenSource.ShouldBe(TokenSourceKinds.LoopbackToken);
            settings.Token.ShouldBe(source + "-token");
            settings.Tenant.ShouldBe("environment-tenant");
            settings.Sources["gateway"].ShouldBe(source == "environment" ? "EVENTSTORE_GATEWAY" : source);
            settings.Sources["issuer"].ShouldBe(source == "environment" ? "EVENTSTORE_ISSUER" : source);
            settings.Sources["audience"].ShouldBe(source == "environment" ? "EVENTSTORE_AUDIENCE" : source);
            settings.Sources["tokenSource"].ShouldBe(source == "environment" ? "EVENTSTORE_TOKEN_SOURCE" : source);
            settings.Sources["token"].ShouldBe(source == "environment" ? "EVENTSTORE_TOKEN" : source);
            if (source == "profile")
            {
                settings.AllowedExtensions.Contains("TASK-ID").ShouldBeTrue();
                settings.Sources["allowedExtensions"].ShouldBe("profile");
            }
            else
            {
                // Flag/env atomic overrides never borrow profile state from activeProfile.
                settings.Profile.ShouldBeNull();
                settings.AllowedExtensions.ShouldBeEmpty();
            }
        }
        finally
        {
            Directory.Delete(Path.GetDirectoryName(path)!, recursive: true);
        }
    }

    /// <summary>Partial flag or environment connection inputs refuse to fall back to the active profile.</summary>
    [Theory]
    [InlineData("flag-gateway-only")]
    [InlineData("flag-missing-audience")]
    [InlineData("env-gateway-only")]
    [InlineData("env-missing-token-source")]
    [InlineData("flag-and-env-mix")]
    [InlineData("flag-and-explicit-profile")]
    [InlineData("env-and-explicit-profile")]
    [InlineData("profile-loopback-and-env-token")]
    [InlineData("hosted-plaintext-flag")]
    [InlineData("hosted-plaintext-env")]
    public void RejectsPartialMixedOrHostedPlaintextConnections(string scenario)
    {
        const string secret = "super-secret-bearer-token-value";
        var profiles = new Dictionary<string, ConnectionProfile>(StringComparer.Ordinal)
        {
            ["dev"] = new(LocalGateway, LocalIssuer, DefaultAudience, TokenSourceKinds.LoopbackToken, secret),
        };
        var environment = new Dictionary<string, string?>();
        SettingsInput input = new();

        switch (scenario)
        {
            case "flag-gateway-only":
                input = new SettingsInput(Gateway: LocalGateway);
                break;
            case "flag-missing-audience":
                input = new SettingsInput(Gateway: LocalGateway, Issuer: LocalIssuer, TokenSource: TokenSourceKinds.BearerEnv);
                break;
            case "env-gateway-only":
                environment["EVENTSTORE_GATEWAY"] = LocalGateway;
                break;
            case "env-missing-token-source":
                environment["EVENTSTORE_GATEWAY"] = LocalGateway;
                environment["EVENTSTORE_ISSUER"] = LocalIssuer;
                environment["EVENTSTORE_AUDIENCE"] = DefaultAudience;
                break;
            case "flag-and-env-mix":
                input = new SettingsInput(Gateway: LocalGateway, Issuer: LocalIssuer, Audience: DefaultAudience, TokenSource: TokenSourceKinds.BearerEnv);
                environment["EVENTSTORE_ISSUER"] = HostedIssuer;
                break;
            case "flag-and-explicit-profile":
                input = new SettingsInput(Gateway: LocalGateway, Issuer: LocalIssuer, Audience: DefaultAudience, TokenSource: TokenSourceKinds.BearerEnv, Profile: "dev");
                break;
            case "env-and-explicit-profile":
                environment["EVENTSTORE_PROFILE"] = "dev";
                environment["EVENTSTORE_GATEWAY"] = LocalGateway;
                environment["EVENTSTORE_ISSUER"] = LocalIssuer;
                environment["EVENTSTORE_AUDIENCE"] = DefaultAudience;
                environment["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv;
                break;
            case "profile-loopback-and-env-token":
                environment["EVENTSTORE_TOKEN"] = secret;
                break;
            case "hosted-plaintext-flag":
                input = new SettingsInput(Gateway: HostedGateway, Issuer: HostedIssuer, Audience: DefaultAudience, TokenSource: TokenSourceKinds.LoopbackToken, Token: secret);
                break;
            case "hosted-plaintext-env":
                environment["EVENTSTORE_GATEWAY"] = HostedGateway;
                environment["EVENTSTORE_ISSUER"] = HostedIssuer;
                environment["EVENTSTORE_AUDIENCE"] = DefaultAudience;
                environment["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.LoopbackToken;
                environment["EVENTSTORE_TOKEN"] = secret;
                break;
        }

        SettingsResolution resolution = new SettingsResolver(() => new ProfileSnapshot(ProfileSnapshot.CurrentVersion, "dev", profiles), environment)
            .Resolve(input);

        resolution.Settings.ShouldBeNull();
        OperationError error = resolution.Error.ShouldNotBeNull();
        error.Code.ShouldBe("configuration_invalid");
        error.Message.ShouldBe(scenario switch
        {
            "flag-gateway-only" => "Connection settings from flag must supply gateway, issuer, audience, and tokenSource atomically; missing: issuer, audience, tokenSource.",
            "flag-missing-audience" => "Connection settings from flag must supply gateway, issuer, audience, and tokenSource atomically; missing: audience.",
            "env-gateway-only" => "Connection settings from environment must supply gateway, issuer, audience, and tokenSource atomically; missing: issuer, audience, tokenSource.",
            "env-missing-token-source" => "Connection settings from environment must supply gateway, issuer, audience, and tokenSource atomically; missing: tokenSource.",
            "flag-and-env-mix" => "Connection settings (gateway, issuer, audience, tokenSource) cannot mix flags and environment variables.",
            "flag-and-explicit-profile" or "env-and-explicit-profile" => "Connection settings (gateway, issuer, audience, tokenSource) cannot combine a profile selection with flag or environment overrides.",
            "profile-loopback-and-env-token" => "A loopback-token profile cannot mix EVENTSTORE_TOKEN from environment.",
            _ => "Plaintext bearer tokens are forbidden for non-loopback gateways; use a non-plaintext tokenSource (bearer-env, bearer-stdin, or oidc).",
        });
        string serialized = JsonSerializer.Serialize(error);
        serialized.ShouldNotContain(secret);
        serialized.ShouldNotContain(ProfileStore.MaskToken(secret)!);
    }

    /// <summary>Self-contained connection flags or environment variables never try to read on-disk profiles.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void AtomicConnectionDoesNotReadProfile(bool useFlags)
    {
        const string token = "captured-environment-token";
        var environment = new Dictionary<string, string?> { ["EVENTSTORE_TOKEN"] = token };
        if (!useFlags)
        {
            environment["EVENTSTORE_URL"] = HostedGateway;
            environment["EVENTSTORE_ISSUER"] = HostedIssuer;
            environment["EVENTSTORE_AUDIENCE"] = DefaultAudience;
            environment["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv;
        }

        SettingsInput input = useFlags
            ? new(Gateway: HostedGateway, Issuer: HostedIssuer, Audience: DefaultAudience, TokenSource: TokenSourceKinds.BearerEnv)
            : new();
        var resolver = new SettingsResolver(
            () => throw new InvalidDataException("A legacy or corrupt profile should not be read."), environment);

        SettingsResolution resolution = resolver.Resolve(input);

        resolution.Error.ShouldBeNull();
        ResolvedSettings settings = resolution.Settings.ShouldNotBeNull();
        settings.Gateway.ShouldBe(new Uri(HostedGateway));
        settings.Issuer.ShouldBe(new Uri(HostedIssuer));
        settings.Audience.ShouldBe(DefaultAudience);
        settings.TokenSource.ShouldBe(TokenSourceKinds.BearerEnv);
        settings.Token.ShouldBe(token);
        settings.Profile.ShouldBeNull();
        settings.Sources["gateway"].ShouldBe(useFlags ? "flag" : "EVENTSTORE_URL");
        settings.Sources["token"].ShouldBe("EVENTSTORE_TOKEN");
    }

    /// <summary>Raw URI whitespace, controls, and empty userinfo are refused without rejecting '@' in a path.</summary>
    [Theory]
    [InlineData(" https://gateway.example/", false)]
    [InlineData("https://gateway.example/ ", false)]
    [InlineData("https://gateway.example/realms/a b", false)]
    [InlineData("https://gateway.example/realms/a\t", false)]
    [InlineData("https://gateway.example/realms/a\r\n", false)]
    [InlineData("https://gateway.example/realms/a\u007f", false)]
    [InlineData("https://@gateway.example/", false)]
    [InlineData("https://@127.0.0.1:18170/", false)]
    [InlineData("https://user@gateway.example/", false)]
    [InlineData("https://gateway.example/realms/test@local", true)]
    [InlineData("https://gateway.example/realms/test%20local", true)]
    public void GatewayAndIssuerValidateOriginalUriText(string url, bool accepted)
    {
        const string expectedCode = "configuration_invalid";
        var baseline = new SettingsInput(Gateway: HostedGateway, Issuer: HostedIssuer, Audience: DefaultAudience,
            TokenSource: TokenSourceKinds.BearerEnv);
        var resolver = new SettingsResolver(new ProfileStore(TemporaryPath()), new Dictionary<string, string?>());
        SettingsResolution gatewayResolution = resolver.Resolve(baseline with { Gateway = url });
        SettingsResolution issuerResolution = resolver.Resolve(baseline with { Issuer = url });

        if (accepted)
        {
            gatewayResolution.Error.ShouldBeNull();
            issuerResolution.Error.ShouldBeNull();
            gatewayResolution.Settings.ShouldNotBeNull().Gateway.ShouldBe(new Uri(url));
            issuerResolution.Settings.ShouldNotBeNull().Issuer.ShouldBe(new Uri(url));
        }
        else
        {
            gatewayResolution.Settings.ShouldBeNull();
            issuerResolution.Settings.ShouldBeNull();
            gatewayResolution.Error.ShouldBe(new OperationError(expectedCode, Message: "Invalid gateway URL from flag."));
            issuerResolution.Error.ShouldBe(new OperationError(expectedCode, Message: "Invalid issuer URL from flag."));
        }
    }

    /// <summary>Audience text is printable ASCII, bounded to 256 characters, and never silently trimmed.</summary>
    [Theory]
    [InlineData(" audience", false)]
    [InlineData("audience ", false)]
    [InlineData("audience\t", false)]
    [InlineData("audience\u00e9", false)]
    [InlineData("dev audience", true)]
    [InlineData("limit", true)]
    [InlineData("over-limit", false)]
    public void AudienceRejectsPaddingAndEnforcesItsInclusiveLimit(string value, bool accepted)
    {
        string audience = value switch
        {
            "limit" => new string('a', 256),
            "over-limit" => new string('a', 257),
            _ => value,
        };
        var resolver = new SettingsResolver(new ProfileStore(TemporaryPath()), new Dictionary<string, string?>());
        var input = new SettingsInput(Gateway: HostedGateway, Issuer: HostedIssuer, Audience: audience,
            TokenSource: TokenSourceKinds.BearerEnv);

        SettingsResolution resolution = resolver.Resolve(input);

        if (accepted)
        {
            resolution.Error.ShouldBeNull();
            resolution.Settings.ShouldNotBeNull().Audience.ShouldBe(audience);
        }
        else
        {
            resolution.Settings.ShouldBeNull();
            resolution.Error.ShouldBe(new OperationError("configuration_invalid",
                Message: "Invalid audience from flag; the value must contain 1 to 256 printable ASCII characters without leading or trailing whitespace."));
        }
    }

    /// <summary>Profile selection uses flag, environment, then active profile.</summary>
    [Fact]
    public void ResolvesProfileSelectionPrecedence()
    {
        string path = TemporaryPath();
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.WriteAllText(path, """
                {"version":2,"activeProfile":"active","profiles":{
                  "active":{"gateway":"http://127.0.0.1:18170/","issuer":"http://127.0.0.1:18080/realms/a","audience":"aud-a","tokenSource":"bearer-env","tenant":"active-tenant"},
                  "environment":{"gateway":"http://127.0.0.1:18171/","issuer":"http://127.0.0.1:18080/realms/e","audience":"aud-e","tokenSource":"bearer-env","tenant":"environment-tenant"},
                  "flag":{"gateway":"http://127.0.0.1:18172/","issuer":"http://127.0.0.1:18080/realms/f","audience":"aud-f","tokenSource":"bearer-env","tenant":"flag-tenant"}
                }}
                """);
            var environment = new Dictionary<string, string?> { ["EVENTSTORE_PROFILE"] = "environment" };

            ResolvedSettings flagged = new SettingsResolver(new ProfileStore(path), environment)
                .Resolve(new SettingsInput(Profile: "flag")).Settings.ShouldNotBeNull();
            ResolvedSettings fromEnvironment = new SettingsResolver(new ProfileStore(path), environment)
                .Resolve(new SettingsInput()).Settings.ShouldNotBeNull();
            ResolvedSettings active = new SettingsResolver(new ProfileStore(path), new Dictionary<string, string?>())
                .Resolve(new SettingsInput()).Settings.ShouldNotBeNull();

            flagged.Profile.ShouldBe("flag");
            flagged.Tenant.ShouldBe("flag-tenant");
            flagged.Gateway.ShouldBe(new Uri("http://127.0.0.1:18172/"));
            flagged.Sources["profile"].ShouldBe("flag");
            fromEnvironment.Profile.ShouldBe("environment");
            fromEnvironment.Tenant.ShouldBe("environment-tenant");
            fromEnvironment.Gateway.ShouldBe(new Uri("http://127.0.0.1:18171/"));
            fromEnvironment.Sources["profile"].ShouldBe("EVENTSTORE_PROFILE");
            active.Profile.ShouldBe("active");
            active.Tenant.ShouldBe("active-tenant");
            active.Gateway.ShouldBe(new Uri("http://127.0.0.1:18170/"));
            active.Sources["profile"].ShouldBe("activeProfile");
        }
        finally
        {
            Directory.Delete(Path.GetDirectoryName(path)!, recursive: true);
        }
    }

    /// <summary>Documented defaults are explicit values with default source attribution in offline mode.</summary>
    [Fact]
    public void ResolvesDefaultsAndRecordsEverySource()
    {
        SettingsResolution resolution = new SettingsResolver(
            () => new ProfileSnapshot(ProfileSnapshot.CurrentVersion, null, new Dictionary<string, ConnectionProfile>()),
            new Dictionary<string, string?>()).Resolve(new SettingsInput());

        resolution.Error.ShouldBeNull();
        ResolvedSettings settings = resolution.Settings.ShouldNotBeNull();
        settings.Gateway.ShouldBeNull();
        settings.Issuer.ShouldBeNull();
        settings.Audience.ShouldBeNull();
        settings.TokenSource.ShouldBeNull();
        settings.Token.ShouldBeNull();
        settings.Tenant.ShouldBeNull();
        settings.AllowTenantOverride.ShouldBeFalse();
        settings.AllowedExtensions.ShouldBeEmpty();
        settings.Format.ShouldBe("json");
        settings.Output.ShouldBeNull();
        settings.ReadOnly.ShouldBeFalse();
        settings.Strict.ShouldBeFalse();
        settings.Profile.ShouldBeNull();
        settings.Sources.Keys.ShouldBe([
            "profile", "gateway", "issuer", "audience", "tokenSource", "token", "tenant", "format",
            "allowTenantOverride", "readOnly", "strict", "output", "allowedExtensions",
        ], ignoreOrder: true);
        settings.Sources.Values.ShouldAllBe(source => source == "default");
    }

    /// <summary>Legacy v1, malformed, extra-field, and duplicate-field profile documents fail before a host is built.</summary>
    [Theory]
    [InlineData("{\"version\":1,\"profiles\":{}}", "configuration_invalid")]
    [InlineData("{\"version\":3,\"profiles\":{}}", "configuration_invalid")]
    [InlineData("{\"version\":2,\"profiles\":{},\"unexpected\":1}", "configuration_invalid")]
    [InlineData("{\"version\":2,\"profiles\":{},\"version\":2}", "configuration_invalid")]
    public void RejectsMalformedOrLegacyProfile(string json, string expectedCode)
    {
        string path = TemporaryPath();
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.WriteAllText(path, json);

            SettingsResolution resolution = new SettingsResolver(new ProfileStore(path),
                new Dictionary<string, string?>()).Resolve(new SettingsInput());

            resolution.Settings.ShouldBeNull();
            resolution.Error.ShouldNotBeNull().Code.ShouldBe(expectedCode);
        }
        finally
        {
            Directory.Delete(Path.GetDirectoryName(path)!, recursive: true);
        }
    }

    /// <summary>The shared registration adds one EventStore client, metadata client, and no authentication handler.</summary>
    [Fact]
    public void RegistersOneGatewayClientWithoutHeadAuthentication()
    {
        ResolvedSettings settings = new SettingsResolver(new ProfileStore(TemporaryPath()),
            new Dictionary<string, string?>()).Resolve(new SettingsInput()).Settings.ShouldNotBeNull();
        var services = new ServiceCollection();
        services.AddLogging();

        services.AddMcpCliCore(settings, () => [], _ => { });

        services.Count(descriptor => descriptor.ServiceType == typeof(IEventStoreGatewayClient)).ShouldBe(1);
        services.Count(descriptor => descriptor.ServiceType == typeof(IGatewayCatalogMetadataClient)).ShouldBe(1);
        services.Count(descriptor => typeof(DelegatingHandler).IsAssignableFrom(descriptor.ServiceType)).ShouldBe(0);
        using ServiceProvider provider = services.BuildServiceProvider();
        provider.GetRequiredService<ResolvedSettings>().ShouldBeSameAs(settings);
        provider.GetRequiredService<IOperationExecutor>().ShouldNotBeNull();
    }

    /// <summary>Each environment boolean accepts both word and numeric spellings.</summary>
    [Theory]
    [InlineData("EVENTSTORE_ALLOW_TENANT_OVERRIDE", "true", true)]
    [InlineData("EVENTSTORE_ALLOW_TENANT_OVERRIDE", "false", false)]
    [InlineData("EVENTSTORE_ALLOW_TENANT_OVERRIDE", "1", true)]
    [InlineData("EVENTSTORE_ALLOW_TENANT_OVERRIDE", "0", false)]
    [InlineData("EVENTSTORE_READ_ONLY", "true", true)]
    [InlineData("EVENTSTORE_READ_ONLY", "false", false)]
    [InlineData("EVENTSTORE_READ_ONLY", "1", true)]
    [InlineData("EVENTSTORE_READ_ONLY", "0", false)]
    [InlineData("EVENTSTORE_STRICT", "true", true)]
    [InlineData("EVENTSTORE_STRICT", "false", false)]
    [InlineData("EVENTSTORE_STRICT", "1", true)]
    [InlineData("EVENTSTORE_STRICT", "0", false)]
    public void ResolvesEnvironmentBoolean(string name, string raw, bool expected)
    {
        var environment = new Dictionary<string, string?> { [name] = raw };
        SettingsResolution resolution = new SettingsResolver(new ProfileStore(TemporaryPath()), environment)
            .Resolve(new SettingsInput());

        resolution.Error.ShouldBeNull();
        ResolvedSettings settings = resolution.Settings.ShouldNotBeNull();
        bool actual = name switch
        {
            "EVENTSTORE_ALLOW_TENANT_OVERRIDE" => settings.AllowTenantOverride,
            "EVENTSTORE_READ_ONLY" => settings.ReadOnly,
            _ => settings.Strict,
        };
        actual.ShouldBe(expected);
    }

    /// <summary>Invalid environment booleans identify their exact source.</summary>
    [Theory]
    [InlineData("EVENTSTORE_ALLOW_TENANT_OVERRIDE", "yes")]
    [InlineData("EVENTSTORE_READ_ONLY", "TRUE")]
    [InlineData("EVENTSTORE_STRICT", "False")]
    public void RejectsInvalidEnvironmentBooleanWithSource(string name, string raw)
    {
        var environment = new Dictionary<string, string?> { [name] = raw };

        SettingsResolution resolution = new SettingsResolver(new ProfileStore(TemporaryPath()), environment)
            .Resolve(new SettingsInput());

        resolution.Settings.ShouldBeNull();
        OperationError error = resolution.Error.ShouldNotBeNull();
        error.Code.ShouldBe("configuration_invalid");
        error.Message.ShouldNotBeNull().ShouldContain(name);
    }

    /// <summary>Stored allowlists apply key rules without inheriting one-call count limits.</summary>
    [Fact]
    public void AllowsProfileAllowlistLargerThanSubmissionLimit()
    {
        string path = TemporaryPath();
        try
        {
            IReadOnlyList<string> keys = Enumerable.Range(0, 40).Select(index => "key-" + index).ToArray();
            var store = new ProfileStore(path);
            store.Add("dev", new ConnectionProfile(LocalGateway, LocalIssuer, DefaultAudience, TokenSourceKinds.BearerEnv, AllowedExtensions: keys));
            store.Use("dev");

            SettingsResolution resolution = new SettingsResolver(store, new Dictionary<string, string?>())
                .Resolve(new SettingsInput());

            resolution.Error.ShouldBeNull();
            resolution.Settings.ShouldNotBeNull().AllowedExtensions.Count.ShouldBe(40);
        }
        finally
        {
            Directory.Delete(Path.GetDirectoryName(path)!, recursive: true);
        }
    }

    /// <summary>Invalid stored allowlist keys identify the profile source.</summary>
    [Fact]
    public void RejectsInvalidProfileAllowlistKeyWithSource()
    {
        string path = TemporaryPath();
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.WriteAllText(path, """
                {"version":2,"activeProfile":"dev","profiles":{"dev":{"gateway":"http://127.0.0.1:18170/","issuer":"http://127.0.0.1:18080/realms/hexalith","audience":"hexalith-eventstore","tokenSource":"bearer-env","allowedExtensions":["../unsafe"]}}}
                """);

            SettingsResolution resolution = new SettingsResolver(new ProfileStore(path),
                new Dictionary<string, string?>()).Resolve(new SettingsInput());

            resolution.Settings.ShouldBeNull();
            OperationError error = resolution.Error.ShouldNotBeNull();
            error.Code.ShouldBe("configuration_invalid");
            error.Message.ShouldNotBeNull().ShouldStartWith("Invalid mcpcli profile file:");
        }
        finally
        {
            Directory.Delete(Path.GetDirectoryName(path)!, recursive: true);
        }
    }

    /// <summary>Profile mutation rejects an invalid allowlist key without changing the stored profile.</summary>
    [Fact]
    public void SetRejectsInvalidAllowlistKeyWithoutMutation()
    {
        string path = TemporaryPath();
        try
        {
            var store = new ProfileStore(path);
            store.Add("dev", new ConnectionProfile(LocalGateway, LocalIssuer, DefaultAudience, TokenSourceKinds.BearerEnv, AllowedExtensions: ["safe-key"]));

            Should.Throw<InvalidDataException>(() => store.Set("dev", "allowedExtensions", "../unsafe"));

            ConnectionProfile profile = store.Read().Profiles["dev"];
            profile.AllowedExtensions.ShouldBe(["safe-key"]);
        }
        finally
        {
            Directory.Delete(Path.GetDirectoryName(path)!, recursive: true);
        }
    }

    /// <summary>Resolver validation identifies the profile source even when the store seam supplies invalid data.</summary>
    [Fact]
    public void ResolverRejectsInvalidAllowlistKeyWithExactSourceMessage()
    {
        var profiles = new Dictionary<string, ConnectionProfile>(StringComparer.Ordinal)
        {
            ["dev"] = new(LocalGateway, LocalIssuer, DefaultAudience, TokenSourceKinds.BearerEnv, AllowedExtensions: ["../unsafe"]),
        };
        var resolver = new SettingsResolver(
            () => new ProfileSnapshot(ProfileSnapshot.CurrentVersion, "dev", profiles),
            new Dictionary<string, string?>());

        SettingsResolution resolution = resolver.Resolve(new SettingsInput());

        resolution.Settings.ShouldBeNull();
        OperationError error = resolution.Error.ShouldNotBeNull();
        error.Code.ShouldBe("configuration_invalid");
        error.Message.ShouldBe("The selected profile contains an invalid allowed extension key from profile.");
    }

    /// <summary>Profile read I/O omits exception paths while expected profile validation stays specific.</summary>
    [Fact]
    public void ProfileReadIoHidesPaths()
    {
        var resolver = new SettingsResolver(
            () => throw new IOException("secret-token /private/profile.json"), new Dictionary<string, string?>());

        OperationError error = resolver.Resolve(new SettingsInput()).Error.ShouldNotBeNull();

        error.Code.ShouldBe("configuration_invalid");
        error.Message.ShouldBe("Unable to read the mcpcli profile file.");
        var denied = new SettingsResolver(
            () => throw new UnauthorizedAccessException("secret-token /private/profile.json"),
            new Dictionary<string, string?>());
        OperationError deniedError = denied.Resolve(new SettingsInput()).Error.ShouldNotBeNull();
        deniedError.Code.ShouldBe("configuration_invalid");
        deniedError.Message.ShouldBe("Unable to read the mcpcli profile file.");
        var invalid = new SettingsResolver(
            () => throw new InvalidDataException("The mcpcli profile document has an unsupported version."),
            new Dictionary<string, string?>());
        invalid.Resolve(new SettingsInput()).Error.ShouldNotBeNull().Message
            .ShouldBe("Invalid mcpcli profile file: The mcpcli profile document has an unsupported version.");
    }

    /// <summary>Resolution performs exactly one profile read.</summary>
    [Fact]
    public void ReadsProfileSnapshotOnce()
    {
        int reads = 0;
        var snapshot = new ProfileSnapshot(ProfileSnapshot.CurrentVersion, null, new Dictionary<string, ConnectionProfile>());
        var resolver = new SettingsResolver(() =>
        {
            reads++;
            return snapshot;
        }, new Dictionary<string, string?>());

        resolver.Resolve(new SettingsInput()).Error.ShouldBeNull();

        reads.ShouldBe(1);
    }

    /// <summary>Every diagnostic token display hides short secrets and redacts long ones.</summary>
    [Theory]
    [InlineData("abcd", "***")]
    [InlineData("abc", "***")]
    [InlineData("abcdefgh", "abcd***")]
    public void RedactsTokensInDisplayAndSettingsText(string token, string expected)
    {
        var input = new SettingsInput(Gateway: LocalGateway, Issuer: LocalIssuer, Audience: DefaultAudience,
            TokenSource: TokenSourceKinds.LoopbackToken, Token: token);
        var profile = new ConnectionProfile(LocalGateway, LocalIssuer, DefaultAudience,
            TokenSourceKinds.LoopbackToken, token);
        ResolvedSettings settings = new SettingsResolver(new ProfileStore(TemporaryPath()),
            new Dictionary<string, string?>()).Resolve(input).Settings.ShouldNotBeNull();

        input.ToString().ShouldContain($"Token = {expected}");
        input.ToString().ShouldNotContain(token);
        profile.ToString().ShouldContain($"Token = {expected}");
        profile.ToString().ShouldNotContain(token);
        settings.ToString().ShouldContain($"Token = {expected}");
        settings.ToString().ShouldNotContain(token);
        foreach (string json in new[] { JsonSerializer.Serialize(input), JsonSerializer.Serialize(settings) })
        {
            using JsonDocument document = JsonDocument.Parse(json);
            document.RootElement.TryGetProperty("Token", out _).ShouldBeFalse();
            json.ShouldNotContain(token);
        }
    }

    /// <summary>Remote cleartext HTTP issuers are refused while HTTPS and loopback IP issuers are accepted.</summary>
    [Theory]
    [InlineData("http://auth.example/realms/hexalith", false)]
    [InlineData("http://localhost:18080/realms/hexalith", false)]
    [InlineData("http://127.0.0.1:18080/realms/hexalith", true)]
    [InlineData("http://[::1]:18080/realms/hexalith", true)]
    [InlineData("https://auth.example/realms/hexalith", true)]
    public void IssuerRequiresHttpsOrLoopbackIp(string issuer, bool allowed)
    {
        var input = new SettingsInput(Gateway: "https://gateway.example/", Issuer: issuer,
            Audience: DefaultAudience, TokenSource: TokenSourceKinds.BearerEnv);
        SettingsResolution result = new SettingsResolver(new ProfileStore(TemporaryPath()),
            new Dictionary<string, string?>()).Resolve(input);

        if (allowed)
        {
            result.Error.ShouldBeNull();
            result.Settings.ShouldNotBeNull().Issuer.ShouldBe(new Uri(issuer));
        }
        else
        {
            result.Settings.ShouldBeNull();
            result.Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");
            result.Error.Message.ShouldBe("An issuer URL must use HTTPS or a loopback IP address.");
        }
    }

    /// <summary>Invalid bearer token characters and over-length tokens are rejected during settings resolution.</summary>
    [Theory]
    [InlineData("tok\ren")]
    [InlineData("tok\nen")]
    [InlineData("tok en")]
    [InlineData("tok\u00e9n")]
    [InlineData("over-length")]
    public void RejectsInvalidBearerTokenCharactersAndLength(string raw)
    {
        string token = raw == "over-length" ? new string('t', TokenSourceKinds.MaximumTokenLength + 1) : raw;
        var flagInput = new SettingsInput(Gateway: LocalGateway, Issuer: LocalIssuer,
            Audience: DefaultAudience, TokenSource: TokenSourceKinds.LoopbackToken, Token: token);
        new SettingsResolver(new ProfileStore(TemporaryPath()), new Dictionary<string, string?>())
            .Resolve(flagInput).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");

        var env = new Dictionary<string, string?>
        {
            ["EVENTSTORE_GATEWAY"] = "https://gateway.example/",
            ["EVENTSTORE_ISSUER"] = "https://auth.example/realms/hexalith",
            ["EVENTSTORE_AUDIENCE"] = DefaultAudience,
            ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv,
            ["EVENTSTORE_TOKEN"] = token,
        };
        new SettingsResolver(new ProfileStore(TemporaryPath()), env)
            .Resolve(new SettingsInput()).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");
    }

    /// <summary>Token-source conflicts, duplicate gateway env vars, and orphan EVENTSTORE_TOKEN fail closed.</summary>
    [Fact]
    public void RejectsTokenSourceConflictsDuplicateGatewayVarsAndOrphanToken()
    {
        var emptySnapshot = new ProfileSnapshot(ProfileSnapshot.CurrentVersion, null, new Dictionary<string, ConnectionProfile>());

        // bearer-stdin and oidc forbid --token, EVENTSTORE_TOKEN, and stored profile tokens
        foreach (string tokenSource in new[] { TokenSourceKinds.BearerStdin, TokenSourceKinds.Oidc })
        {
            var flagWithToken = new SettingsInput(Gateway: "https://gateway.example/", Issuer: "https://auth.example/realms/x",
                Audience: DefaultAudience, TokenSource: tokenSource, Token: "forbidden-token");
            new SettingsResolver(() => emptySnapshot, new Dictionary<string, string?>())
                .Resolve(flagWithToken).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");

            var envWithToken = new Dictionary<string, string?>
            {
                ["EVENTSTORE_GATEWAY"] = "https://gateway.example/",
                ["EVENTSTORE_ISSUER"] = "https://auth.example/realms/x",
                ["EVENTSTORE_AUDIENCE"] = DefaultAudience,
                ["EVENTSTORE_TOKEN_SOURCE"] = tokenSource,
                ["EVENTSTORE_TOKEN"] = "forbidden-token",
            };
            new SettingsResolver(() => emptySnapshot, envWithToken)
                .Resolve(new SettingsInput()).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");

            var profileSnapshot = new ProfileSnapshot(ProfileSnapshot.CurrentVersion, "dev",
                new Dictionary<string, ConnectionProfile>
                {
                    ["dev"] = new("https://gateway.example/", "https://auth.example/realms/x", DefaultAudience, tokenSource, "forbidden-token"),
                });
            new SettingsResolver(() => profileSnapshot, new Dictionary<string, string?>())
                .Resolve(new SettingsInput()).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");
        }

        // bearer-env forbids --token and stored profile token
        var bearerEnvWithFlagToken = new SettingsInput(Gateway: "https://gateway.example/", Issuer: "https://auth.example/realms/x",
            Audience: DefaultAudience, TokenSource: TokenSourceKinds.BearerEnv, Token: "forbidden-token");
        new SettingsResolver(() => emptySnapshot, new Dictionary<string, string?>())
            .Resolve(bearerEnvWithFlagToken).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");

        var bearerEnvProfileWithToken = new ProfileSnapshot(ProfileSnapshot.CurrentVersion, "dev",
            new Dictionary<string, ConnectionProfile>
            {
                ["dev"] = new("https://gateway.example/", "https://auth.example/realms/x", DefaultAudience, TokenSourceKinds.BearerEnv, "forbidden-token"),
            });
        new SettingsResolver(() => bearerEnvProfileWithToken, new Dictionary<string, string?>())
            .Resolve(new SettingsInput()).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");

        // EVENTSTORE_GATEWAY + EVENTSTORE_URL both set
        var bothGatewayVars = new Dictionary<string, string?>
        {
            ["EVENTSTORE_GATEWAY"] = "https://a.example/",
            ["EVENTSTORE_URL"] = "https://b.example/",
            ["EVENTSTORE_ISSUER"] = "https://auth.example/realms/x",
            ["EVENTSTORE_AUDIENCE"] = DefaultAudience,
            ["EVENTSTORE_TOKEN_SOURCE"] = TokenSourceKinds.BearerEnv,
        };
        new SettingsResolver(() => emptySnapshot, bothGatewayVars)
            .Resolve(new SettingsInput()).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");

        // Orphan EVENTSTORE_TOKEN with no atomic connection settings
        var orphanToken = new Dictionary<string, string?> { ["EVENTSTORE_TOKEN"] = "orphan-secret" };
        new SettingsResolver(() => emptySnapshot, orphanToken)
            .Resolve(new SettingsInput()).Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");
    }

    private static string TemporaryPath()
        => Path.Combine(Path.GetTempPath(), "mcpcli-settings-" + Guid.NewGuid().ToString("N"), "mcpcli.json");
}
