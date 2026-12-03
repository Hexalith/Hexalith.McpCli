using System.Collections.Frozen;
using System.Collections.ObjectModel;
using System.Net;
using System.Text;
using Hexalith.McpCli.Core.Execution;

namespace Hexalith.McpCli.Core.Settings;

/// <summary>Resolves one atomic settings snapshot from explicit options, environment, or one profile read.</summary>
public sealed class SettingsResolver
{
    /// <summary>The safe refusal message when a plaintext token targets a non-loopback gateway.</summary>
    internal const string HostedPlaintextTokenMessage =
        "Plaintext bearer tokens are forbidden for non-loopback gateways; use a non-plaintext tokenSource (bearer-env, bearer-stdin, or oidc).";

    private const int MaximumAudienceLength = 256;

    /// <summary>The safe validation requirements for an audience.</summary>
    internal static readonly string AudienceRequirements =
        $"must contain 1 to {MaximumAudienceLength} printable ASCII characters without leading or trailing whitespace.";

    private readonly IReadOnlyDictionary<string, string?> _environment;
    private readonly Func<ProfileSnapshot> _readProfile;

    /// <summary>Initializes a resolver for one profile store and captured environment.</summary>
    /// <param name="store">The private mcpcli profile store.</param>
    /// <param name="environment">The captured supported environment values.</param>
    public SettingsResolver(ProfileStore store, IReadOnlyDictionary<string, string?> environment)
        : this((store ?? throw new ArgumentNullException(nameof(store))).Read, environment)
    {
    }

    /// <summary>Initializes a testable resolver from a single snapshot reader.</summary>
    /// <param name="readProfile">The function that reads one profile snapshot.</param>
    /// <param name="environment">The captured supported environment values.</param>
    internal SettingsResolver(Func<ProfileSnapshot> readProfile, IReadOnlyDictionary<string, string?> environment)
    {
        ArgumentNullException.ThrowIfNull(readProfile);
        ArgumentNullException.ThrowIfNull(environment);
        _readProfile = readProfile;
        _environment = environment;
    }

    /// <summary>Resolves settings atomically without requiring a gateway connection for offline discovery.</summary>
    /// <param name="input">Explicit global options.</param>
    /// <returns>The immutable settings or a source-specific configuration error.</returns>
    public SettingsResolution Resolve(SettingsInput input)
        => Resolve(input, deferNonAsciiTenantValidation: false);

    /// <summary>Validates that no forbidden actor or surface override was supplied via flags or environment.</summary>
    /// <param name="input">Explicit global CLI options.</param>
    /// <param name="environment">Optional captured environment variables.</param>
    /// <returns>A <c>configuration_invalid</c> error when an actor or surface override is present; otherwise <see langword="null" />.</returns>
    public static OperationError? ValidateDisallowedOverrides(
        SettingsInput input,
        IReadOnlyDictionary<string, string?>? environment = null)
    {
        ArgumentNullException.ThrowIfNull(input);
        if (input.Actor is not null)
        {
            return new OperationError("configuration_invalid",
                Message: "Actor override via --actor is forbidden; actor identity is derived from the authenticated token subject.");
        }

        if (input.Surface is not null)
        {
            return new OperationError("configuration_invalid",
                Message: "Surface override via --surface is forbidden; execution surface is attested by the gateway and realm.");
        }

        if (environment is not null)
        {
            if (environment.TryGetValue("EVENTSTORE_ACTOR", out string? envActor) && envActor is not null)
            {
                return new OperationError("configuration_invalid",
                    Message: "Actor override via EVENTSTORE_ACTOR is forbidden; actor identity is derived from the authenticated token subject.");
            }

            if (environment.TryGetValue("EVENTSTORE_SURFACE", out string? envSurface) && envSurface is not null)
            {
                return new OperationError("configuration_invalid",
                    Message: "Surface override via EVENTSTORE_SURFACE is forbidden; execution surface is attested by the gateway and realm.");
            }
        }

        return null;
    }

    /// <summary>Resolves settings, optionally leaving non-ASCII tenant text for scope-aware execution.</summary>
    internal SettingsResolution Resolve(SettingsInput input, bool deferNonAsciiTenantValidation)
    {
        ArgumentNullException.ThrowIfNull(input);
        OperationError? overrideError = ValidateDisallowedOverrides(input, _environment);
        if (overrideError is not null)
        {
            return new SettingsResolution(null, overrideError);
        }

        try
        {
            var sources = new Dictionary<string, string>(StringComparer.Ordinal);
            string? envGateway = GetEnvironment("EVENTSTORE_GATEWAY");
            string? envUrl = GetEnvironment("EVENTSTORE_URL");
            if (envGateway is not null && envUrl is not null)
            {
                return Failure("Set either EVENTSTORE_GATEWAY or EVENTSTORE_URL, not both.");
            }

            string? resolvedEnvGateway = envGateway ?? envUrl;
            string envGatewaySource = envGateway is not null ? "EVENTSTORE_GATEWAY" : "EVENTSTORE_URL";
            string? envIssuer = GetEnvironment("EVENTSTORE_ISSUER");
            string? envAudience = GetEnvironment("EVENTSTORE_AUDIENCE");
            string? envTokenSource = GetEnvironment("EVENTSTORE_TOKEN_SOURCE");
            string? envToken = GetEnvironment("EVENTSTORE_TOKEN");
            string? envProfile = GetEnvironment("EVENTSTORE_PROFILE");

            bool hasFlagConnection = input.Gateway is not null || input.Issuer is not null
                || input.Audience is not null || input.TokenSource is not null || input.Token is not null;
            bool hasEnvConnection = resolvedEnvGateway is not null || envIssuer is not null
                || envAudience is not null || envTokenSource is not null;
            bool hasExplicitProfile = input.Profile is not null || envProfile is not null;

            if (hasFlagConnection && hasEnvConnection)
            {
                return Failure("Connection settings (gateway, issuer, audience, tokenSource) cannot mix flags and environment variables.");
            }

            if ((hasFlagConnection || hasEnvConnection) && hasExplicitProfile)
            {
                return Failure("Connection settings (gateway, issuer, audience, tokenSource) cannot combine a profile selection with flag or environment overrides.");
            }

            string? profileName = null;
            ConnectionProfile? profile = null;
            Uri? gateway = null;
            Uri? issuer = null;
            string? audience = null;
            string? tokenSource = null;
            string? token = null;

            if (hasFlagConnection)
            {
                sources["profile"] = "default";
                SettingsResolution? flagFailure = ResolveAtomicConnection(
                    "flag",
                    input.Gateway, "flag",
                    input.Issuer, "flag",
                    input.Audience, "flag",
                    input.TokenSource, "flag",
                    flagToken: input.Token,
                    envToken: envToken,
                    profileToken: null,
                    sources,
                    out gateway, out issuer, out audience, out tokenSource, out token);
                if (flagFailure is not null)
                {
                    return flagFailure;
                }
            }
            else if (hasEnvConnection)
            {
                sources["profile"] = "default";
                SettingsResolution? envFailure = ResolveAtomicConnection(
                    "environment",
                    resolvedEnvGateway, envGatewaySource,
                    envIssuer, "EVENTSTORE_ISSUER",
                    envAudience, "EVENTSTORE_AUDIENCE",
                    envTokenSource, "EVENTSTORE_TOKEN_SOURCE",
                    flagToken: null,
                    envToken: envToken,
                    profileToken: null,
                    sources,
                    out gateway, out issuer, out audience, out tokenSource, out token);
                if (envFailure is not null)
                {
                    return envFailure;
                }
            }
            else
            {
                ProfileSnapshot snapshot;
                try
                {
                    snapshot = _readProfile();
                }
                catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
                {
                    return Failure("Unable to read the mcpcli profile file.");
                }
                catch (Exception exception) when (exception is InvalidDataException
                    or System.Text.Json.JsonException or FormatException)
                {
                    return Failure("Invalid mcpcli profile file: " + exception.Message);
                }

                profileName = Select(input.Profile, "EVENTSTORE_PROFILE", null, null, "profile", sources);
                if (profileName is null)
                {
                    profileName = snapshot.ActiveProfile;
                    sources["profile"] = profileName is null ? "default" : "activeProfile";
                }

                if (profileName is not null)
                {
                    if (!snapshot.Profiles.TryGetValue(profileName, out profile))
                    {
                        return Failure($"The selected profile '{profileName}' from {sources["profile"]} does not exist.");
                    }

                    SettingsResolution? profileFailure = ResolveAtomicConnection(
                        "profile",
                        profile.Gateway, "profile",
                        profile.Issuer, "profile",
                        profile.Audience, "profile",
                        profile.TokenSource, "profile",
                        flagToken: null,
                        envToken: envToken,
                        profileToken: profile.Token,
                        sources,
                        out gateway, out issuer, out audience, out tokenSource, out token);
                    if (profileFailure is not null)
                    {
                        return profileFailure;
                    }
                }
                else
                {
                    if (envToken is not null)
                    {
                        return Failure("EVENTSTORE_TOKEN cannot be set without atomic connection settings (gateway, issuer, audience, tokenSource) from the same source.");
                    }

                    sources["gateway"] = "default";
                    sources["issuer"] = "default";
                    sources["audience"] = "default";
                    sources["tokenSource"] = "default";
                    sources["token"] = "default";
                }
            }

            string? tenant = Select(input.Tenant, "EVENTSTORE_TENANT", profile?.Tenant, null, "tenant", sources);
            string format = Select(input.Format, "EVENTSTORE_FORMAT", profile?.Format, "json", "format", sources)!;
            if (format is not ("json" or "table"))
            {
                return Failure($"Invalid format from {sources["format"]}; expected json or table.");
            }

            SettingsResolution? textFailure = ValidateText(tenant, "tenant", sources, allowNonAsciiBlank: deferNonAsciiTenantValidation);
            if (textFailure is not null)
            {
                return textFailure;
            }

            bool? allowOverride = SelectBoolean(input.AllowTenantOverride, "EVENTSTORE_ALLOW_TENANT_OVERRIDE",
                profile?.AllowTenantOverride, "allowTenantOverride", sources);
            bool? readOnly = SelectBoolean(input.ReadOnly, "EVENTSTORE_READ_ONLY", null, "readOnly", sources);
            bool? strict = SelectBoolean(input.Strict, "EVENTSTORE_STRICT", null, "strict", sources);
            string? output = input.Output;
            sources["output"] = output is null ? "default" : "flag";
            if (output is not null && string.IsNullOrWhiteSpace(output))
            {
                return Failure($"Invalid output from {sources["output"]}; the value cannot be blank.");
            }

            var allowed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string extension in profile?.AllowedExtensions ?? [])
            {
                if (extension is null || !allowed.Add(extension))
                {
                    return Failure("The selected profile contains a duplicate or null allowed extension key.");
                }
            }

            if (allowed.Any(extension => !ExtensionValidator.IsValidKey(extension)))
            {
                return Failure("The selected profile contains an invalid allowed extension key from profile.");
            }

            sources["allowedExtensions"] = profile?.AllowedExtensions is null ? "default" : "profile";
            var settings = new ResolvedSettings(gateway, issuer, audience, tokenSource, token, tenant,
                allowOverride ?? false, allowed.ToFrozenSet(StringComparer.OrdinalIgnoreCase), format, output,
                readOnly ?? false, strict ?? false, profileName, new ReadOnlyDictionary<string, string>(sources));
            return new SettingsResolution(settings, null);
        }
        catch (FormatException exception)
        {
            return Failure(exception.Message);
        }
    }

    private static SettingsResolution? ResolveAtomicConnection(
        string sourceLabel,
        string? rawGateway, string gatewaySource,
        string? rawIssuer, string issuerSource,
        string? rawAudience, string audienceSource,
        string? rawTokenSource, string tokenSourceOrigin,
        string? flagToken,
        string? envToken,
        string? profileToken,
        Dictionary<string, string> sources,
        out Uri? gateway,
        out Uri? issuer,
        out string? audience,
        out string? tokenSource,
        out string? token)
    {
        gateway = null;
        issuer = null;
        audience = null;
        tokenSource = null;
        token = null;

        var missing = new List<string>(4);
        if (rawGateway is null)
        {
            missing.Add("gateway");
        }

        if (rawIssuer is null)
        {
            missing.Add("issuer");
        }

        if (rawAudience is null)
        {
            missing.Add("audience");
        }

        if (rawTokenSource is null)
        {
            missing.Add("tokenSource");
        }

        if (missing.Count > 0)
        {
            return Failure($"Connection settings from {sourceLabel} must supply gateway, issuer, audience, and tokenSource atomically; missing: {string.Join(", ", missing)}.");
        }

        if (!IsAbsoluteHttpUri(rawGateway, out gateway))
        {
            return Failure($"Invalid gateway URL from {gatewaySource}.");
        }

        if (!IsAbsoluteHttpUri(rawIssuer, out issuer))
        {
            return Failure($"Invalid issuer URL from {issuerSource}.");
        }

        if (!IsValidAudience(rawAudience))
        {
            return Failure($"Invalid audience from {audienceSource}; the value {AudienceRequirements}");
        }

        if (!TokenSourceKinds.IsValid(rawTokenSource))
        {
            return Failure($"Invalid tokenSource from {tokenSourceOrigin}; expected bearer-env, bearer-stdin, loopback-token, or oidc.");
        }

        if (RequiresHttps(gateway))
        {
            return Failure("A gateway URL must use HTTPS or a loopback IP address.");
        }

        if (RequiresHttps(issuer))
        {
            return Failure("An issuer URL must use HTTPS or a loopback IP address.");
        }

        audience = rawAudience;
        tokenSource = rawTokenSource;
        sources["gateway"] = gatewaySource;
        sources["issuer"] = issuerSource;
        sources["audience"] = audienceSource;
        sources["tokenSource"] = tokenSourceOrigin;

        switch (tokenSource)
        {
            case TokenSourceKinds.LoopbackToken:
                if (!IsLoopbackTokenAllowed(gateway))
                {
                    return Failure(HostedPlaintextTokenMessage);
                }

                if (sourceLabel == "flag")
                {
                    if (envToken is not null)
                    {
                        return Failure("Connection settings from flag cannot mix EVENTSTORE_TOKEN from environment.");
                    }

                    if (string.IsNullOrWhiteSpace(flagToken))
                    {
                        return Failure("Token source loopback-token from flag requires a non-blank --token value.");
                    }

                    if (!TokenSourceKinds.IsValidBearerToken(flagToken))
                    {
                        return Failure($"Invalid token from flag; {TokenSourceKinds.InvalidBearerTokenMessage}");
                    }

                    token = flagToken;
                    sources["token"] = "flag";
                }
                else if (sourceLabel == "environment")
                {
                    if (string.IsNullOrWhiteSpace(envToken))
                    {
                        return Failure("Token source loopback-token from environment requires a non-blank EVENTSTORE_TOKEN value.");
                    }

                    if (!TokenSourceKinds.IsValidBearerToken(envToken))
                    {
                        return Failure($"Invalid token from EVENTSTORE_TOKEN; {TokenSourceKinds.InvalidBearerTokenMessage}");
                    }

                    token = envToken;
                    sources["token"] = "EVENTSTORE_TOKEN";
                }
                else
                {
                    if (envToken is not null)
                    {
                        return Failure("A loopback-token profile cannot mix EVENTSTORE_TOKEN from environment.");
                    }

                    if (string.IsNullOrWhiteSpace(profileToken))
                    {
                        return Failure("A loopback-token profile requires a non-blank stored token.");
                    }

                    if (!TokenSourceKinds.IsValidBearerToken(profileToken))
                    {
                        return Failure($"Invalid token from profile; {TokenSourceKinds.InvalidBearerTokenMessage}");
                    }

                    token = profileToken;
                    sources["token"] = "profile";
                }

                break;

            case TokenSourceKinds.BearerEnv:
                if (flagToken is not null || profileToken is not null)
                {
                    return Failure("Token source bearer-env forbids plaintext --token or stored profile token values.");
                }

                if (envToken is not null)
                {
                    if (string.IsNullOrWhiteSpace(envToken))
                    {
                        return Failure("Invalid token from EVENTSTORE_TOKEN; the value cannot be blank.");
                    }

                    if (!TokenSourceKinds.IsValidBearerToken(envToken))
                    {
                        return Failure($"Invalid token from EVENTSTORE_TOKEN; {TokenSourceKinds.InvalidBearerTokenMessage}");
                    }
                }

                token = envToken;
                sources["token"] = envToken is null ? "default" : "EVENTSTORE_TOKEN";
                break;

            case TokenSourceKinds.BearerStdin:
            case TokenSourceKinds.Oidc:
                if (flagToken is not null || profileToken is not null || envToken is not null)
                {
                    return Failure($"Token source {tokenSource} forbids --token, EVENTSTORE_TOKEN, and stored profile tokens.");
                }

                token = null;
                sources["token"] = "default";
                break;
        }

        return null;
    }

    /// <summary>Validates an absolute HTTP(S) URI without whitespace, controls, userinfo, query, or fragment.</summary>
    internal static bool IsAbsoluteHttpUri(string? value, out Uri? uri)
    {
        uri = null;
        if (string.IsNullOrEmpty(value)
            || value.Any(character => char.IsWhiteSpace(character) || char.IsControl(character))
            || !Uri.TryCreate(value, UriKind.Absolute, out Uri? parsed)
            || parsed.Scheme is not ("http" or "https")
            || parsed.UserInfo.Length > 0
            || parsed.Query.Length > 0
            || parsed.Fragment.Length > 0)
        {
            return false;
        }

        ReadOnlySpan<char> afterScheme = value.AsSpan(parsed.Scheme.Length);
        if (!afterScheme.StartsWith(Uri.SchemeDelimiter, StringComparison.Ordinal))
        {
            return false;
        }

        // Uri.UserInfo cannot distinguish no userinfo from an empty userinfo followed by '@'.
        ReadOnlySpan<char> authority = afterScheme[Uri.SchemeDelimiter.Length..];
        int pathStart = authority.IndexOfAny('/', '\\');
        if ((pathStart < 0 ? authority : authority[..pathStart]).Contains('@'))
        {
            return false;
        }

        uri = parsed;
        return true;
    }

    /// <summary>Validates that an audience is bounded printable ASCII with no surrounding whitespace.</summary>
    internal static bool IsValidAudience(string? value)
        => value is { Length: > 0 and <= MaximumAudienceLength }
            && !char.IsWhiteSpace(value[0])
            && !char.IsWhiteSpace(value[^1])
            && value.All(character => character is >= ' ' and <= '~');

    /// <summary>Determines whether a bearer token would use unencrypted remote HTTP.</summary>
    internal static bool RequiresHttps(Uri? url)
    {
        if (url is not { Scheme: "http" })
        {
            return false;
        }

        return !IsLoopbackIp(url);
    }

    /// <summary>Determines whether a gateway URL is a loopback address permitted to use a plaintext loopback token.</summary>
    internal static bool IsLoopbackTokenAllowed(Uri? url)
    {
        if (url is null)
        {
            return false;
        }

        if (url.Scheme == "http")
        {
            return IsLoopbackIp(url);
        }

        return url.Scheme == "https"
            && (IsLoopbackIp(url) || string.Equals(url.IdnHost, "localhost", StringComparison.OrdinalIgnoreCase));
    }

    private static bool IsLoopbackIp(Uri url)
    {
        if (!IPAddress.TryParse(url.IdnHost, out IPAddress? address))
        {
            return false;
        }

        if (address.IsIPv4MappedToIPv6)
        {
            address = address.MapToIPv4();
        }

        return IPAddress.IsLoopback(address);
    }

    private string? GetEnvironment(string name)
        => _environment.TryGetValue(name, out string? value) ? value : null;

    private string? Select(string? flag, string environmentName, string? profile, string? fallback,
        string field, Dictionary<string, string> sources)
    {
        if (flag is not null)
        {
            sources[field] = "flag";
            return flag;
        }

        if (_environment.TryGetValue(environmentName, out string? value) && value is not null)
        {
            sources[field] = environmentName;
            return value;
        }

        sources[field] = profile is null ? "default" : "profile";
        return profile ?? fallback;
    }

    private bool? SelectBoolean(bool? flag, string environmentName, bool? profile,
        string field, Dictionary<string, string> sources)
    {
        if (flag is not null)
        {
            sources[field] = "flag";
            return flag;
        }

        if (_environment.TryGetValue(environmentName, out string? raw) && raw is not null)
        {
            sources[field] = environmentName;
            bool parsed = raw switch
            {
                "true" or "1" => true,
                "false" or "0" => false,
                _ => throw new FormatException($"{environmentName} must be true, false, 1, or 0."),
            };

            return parsed;
        }

        sources[field] = profile is null ? "default" : "profile";
        return profile;
    }

    private static SettingsResolution? ValidateText(
        string? value,
        string field,
        IReadOnlyDictionary<string, string> sources,
        bool allowNonAsciiBlank = false)
        => value is not null && string.IsNullOrWhiteSpace(value) && (!allowNonAsciiBlank || Ascii.IsValid(value))
            ? Failure($"Invalid {field} from {sources[field]}; the value cannot be blank.")
            : null;

    private static SettingsResolution Failure(string message)
        => new(null, new OperationError("configuration_invalid", Message: message));
}
