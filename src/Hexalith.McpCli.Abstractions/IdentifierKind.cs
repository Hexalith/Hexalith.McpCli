namespace Hexalith.McpCli.Abstractions;

/// <summary>
/// Specifies how a module validates explicitly marked payload identifiers.
/// </summary>
/// <remarks>
/// Under <see cref="String"/>, non-envelope properties marked with <see cref="HexalithIdentifierAttribute"/>
/// (or bound via <see cref="HexalithCommandAttribute.AggregateIdProperty"/> or
/// <see cref="HexalithQueryAttribute.AggregateIdProperty"/>) emit <c>"minLength": 1</c> in derived JSON Schemas,
/// excluding CLR <c>Ulid</c> properties which always enforce the 26-character canonical uppercase ULID pattern.
/// Nullable properties (such as <c>string?</c>) continue to accept <c>null</c>, and optional nullable properties
/// remain omittable. Under <see cref="String"/>, top-level non-nullable <see cref="string"/> query properties
/// marked with both <see cref="HexalithIdentifierAttribute"/> and <c>[JsonRequired]</c> also reject Unicode
/// whitespace-only strings and require a JSON object payload root, while envelope-filled roles
/// (<see cref="HexalithCommandAttribute.TenantProperty"/>, <see cref="HexalithCommandAttribute.ActorProperty"/>,
/// <see cref="HexalithCommandAttribute.CorrelationProperty"/>,
/// <see cref="HexalithCommandAttribute.IdempotencyKeyProperty"/>, and
/// <see cref="HexalithQueryAttribute.TenantProperty"/>) follow envelope validation rules rather than receiving the
/// payload <c>"minLength": 1</c> constraint. Across both identifier kinds, routing aggregate identifiers also obey
/// the Gateway aggregate identifier syntax.
/// </remarks>
public enum IdentifierKind
{
    /// <summary>Identifiers are canonical uppercase 26-character ULID strings.</summary>
    Ulid,

    /// <summary>Identifiers are non-empty strings.</summary>
    /// <remarks>
    /// Non-envelope marked string identifiers enforce <c>"minLength": 1</c> in derived JSON Schemas while nullable
    /// properties continue to accept <c>null</c> and optional nullable properties remain omittable. Routing aggregate
    /// identifiers also obey the Gateway aggregate identifier syntax, top-level non-nullable <c>[JsonRequired]</c>
    /// query identifiers also reject Unicode whitespace-only strings, and envelope-filled roles follow envelope
    /// validation rules rather than payload identifier rules.
    /// </remarks>
    String,
}
