using Hexalith.McpCli.Core.Settings;

namespace Hexalith.McpCli.Hosting;

/// <summary>Captures process environment once and resolves the immutable settings used to build a host.</summary>
/// <param name="profileStore">The private mcpcli profile store.</param>
/// <param name="readEnvironment">The environment reader, or the process environment by default.</param>
internal sealed class SettingsBootstrap(ProfileStore profileStore, Func<string, string?>? readEnvironment = null)
{
    private static readonly string[] EnvironmentNames =
    [
        "EVENTSTORE_PROFILE",
        "EVENTSTORE_GATEWAY",
        "EVENTSTORE_URL",
        "EVENTSTORE_ISSUER",
        "EVENTSTORE_AUDIENCE",
        "EVENTSTORE_TOKEN_SOURCE",
        "EVENTSTORE_TOKEN",
        "EVENTSTORE_TENANT",
        "EVENTSTORE_ACTOR",
        "EVENTSTORE_SURFACE",
        "EVENTSTORE_ALLOW_TENANT_OVERRIDE",
        "EVENTSTORE_FORMAT",
        "EVENTSTORE_READ_ONLY",
        "EVENTSTORE_STRICT",
    ];

    private readonly Func<string, string?> _readEnvironment = readEnvironment ?? Environment.GetEnvironmentVariable;

    /// <summary>Resolves one snapshot before any host or Catalog service is constructed.</summary>
    /// <param name="input">The explicit command-line settings.</param>
    /// <param name="deferNonAsciiTenantValidation">Whether execution will validate non-ASCII tenant text in context.</param>
    /// <returns>The resolved settings or their canonical configuration error.</returns>
    internal SettingsResolution Resolve(SettingsInput input, bool deferNonAsciiTenantValidation)
        => new SettingsResolver(profileStore, CaptureEnvironment()).Resolve(input, deferNonAsciiTenantValidation);

    /// <summary>
    /// Resolves presentation settings for profile-management verbs without selecting a profile or reading the store.
    /// </summary>
    /// <remarks>
    /// Connection tuple inputs and profile selection are excluded here because profile-management verbs validate their
    /// own atomic connection arguments directly against <see cref="ProfileStore" />.
    /// </remarks>
    /// <param name="input">The explicit command-line settings.</param>
    /// <returns>The resolved settings or their canonical configuration error.</returns>
    internal SettingsResolution ResolvePresentation(SettingsInput input)
    {
        ArgumentNullException.ThrowIfNull(input);
        Dictionary<string, string?> environment = CaptureEnvironment();
        _ = environment.Remove("EVENTSTORE_PROFILE");
        _ = environment.Remove("EVENTSTORE_GATEWAY");
        _ = environment.Remove("EVENTSTORE_URL");
        _ = environment.Remove("EVENTSTORE_ISSUER");
        _ = environment.Remove("EVENTSTORE_AUDIENCE");
        _ = environment.Remove("EVENTSTORE_TOKEN_SOURCE");
        _ = environment.Remove("EVENTSTORE_TOKEN");
        return new SettingsResolver(EmptySnapshot, environment).Resolve(input with
        {
            Gateway = null,
            Issuer = null,
            Audience = null,
            TokenSource = null,
            Token = null,
            Profile = null,
        });
    }

    private static ProfileSnapshot EmptySnapshot()
        => new(ProfileSnapshot.CurrentVersion, null, new Dictionary<string, ConnectionProfile>(StringComparer.Ordinal));

    private Dictionary<string, string?> CaptureEnvironment()
    {
        var environment = new Dictionary<string, string?>(StringComparer.Ordinal);
        foreach (string name in EnvironmentNames)
        {
            environment[name] = _readEnvironment(name);
        }

        return environment;
    }
}
