namespace Hexalith.McpCli.Core.Settings;

/// <summary>Version-two atomic connection and operator settings stored for one named profile.</summary>
/// <param name="Gateway">The required absolute HTTP(S) gateway URL.</param>
/// <param name="Issuer">The required absolute HTTP(S) identity issuer URL.</param>
/// <param name="Audience">The required target gateway audience.</param>
/// <param name="TokenSource">The required token acquisition source.</param>
/// <param name="Token">The loopback-only plaintext bearer token, permitted only when <paramref name="TokenSource" /> is <c>loopback-token</c>.</param>
/// <param name="Format">The optional CLI output format.</param>
/// <param name="Tenant">The optional session tenant.</param>
/// <param name="Actor">The optional trusted operator actor.</param>
/// <param name="AllowTenantOverride">Whether per-call MCP tenant selection is allowed.</param>
/// <param name="AllowedExtensions">The allowed command extension keys.</param>
public sealed record ConnectionProfile(
    string? Gateway = null,
    string? Issuer = null,
    string? Audience = null,
    string? TokenSource = null,
    string? Token = null,
    string? Format = null,
    string? Tenant = null,
    string? Actor = null,
    bool? AllowTenantOverride = null,
    IReadOnlyList<string>? AllowedExtensions = null)
{
    /// <summary>Formats the profile without exposing any bearer token.</summary>
    /// <returns>A redacted diagnostic representation.</returns>
    public override string ToString()
        => $"{nameof(ConnectionProfile)} {{ Gateway = {Gateway}, Issuer = {Issuer}, Audience = {Audience}, "
            + $"TokenSource = {TokenSource}, Token = {ProfileStore.MaskToken(Token)}, Format = {Format}, "
            + $"Tenant = {Tenant}, Actor = {Actor}, AllowTenantOverride = {AllowTenantOverride} }}";
}
