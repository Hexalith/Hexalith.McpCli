using System.Text.Json.Serialization;

namespace Hexalith.McpCli.Core.Settings;

/// <summary>Explicit global CLI options before atomic settings resolution.</summary>
/// <param name="Gateway">The explicit gateway URL.</param>
/// <param name="Issuer">The explicit identity issuer URL.</param>
/// <param name="Audience">The explicit target audience.</param>
/// <param name="TokenSource">The explicit token source kind.</param>
/// <param name="Token">The explicit loopback-only bearer token.</param>
/// <param name="Tenant">The explicit session tenant.</param>
/// <param name="Actor">Disallowed actor override flag captured only for refusal.</param>
/// <param name="Surface">Disallowed surface override flag captured only for refusal.</param>
/// <param name="AllowTenantOverride">The explicit tenant override gate.</param>
/// <param name="Profile">The explicit profile name.</param>
/// <param name="Format">The explicit output format.</param>
/// <param name="Output">The explicit output file.</param>
/// <param name="ReadOnly">The explicit read-only flag.</param>
/// <param name="Strict">The explicit strict Catalog flag.</param>
public sealed record SettingsInput(
    string? Gateway = null,
    string? Issuer = null,
    string? Audience = null,
    string? TokenSource = null,
    [property: JsonIgnore] string? Token = null,
    string? Tenant = null,
    string? Actor = null,
    bool? AllowTenantOverride = null,
    string? Profile = null,
    string? Format = null,
    string? Output = null,
    bool? ReadOnly = null,
    bool? Strict = null,
    string? Surface = null)
{
    /// <summary>Formats explicit settings without exposing any bearer token.</summary>
    /// <returns>A redacted diagnostic representation.</returns>
    public override string ToString()
        => $"{nameof(SettingsInput)} {{ Gateway = {Gateway}, Issuer = {Issuer}, Audience = {Audience}, "
            + $"TokenSource = {TokenSource}, Token = {ProfileStore.MaskToken(Token)}, Tenant = {Tenant}, "
            + $"Actor = {Actor}, Surface = {Surface}, AllowTenantOverride = {AllowTenantOverride}, Profile = {Profile}, Format = {Format}, "
            + $"Output = {Output}, ReadOnly = {ReadOnly}, Strict = {Strict} }}";
}
