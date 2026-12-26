namespace Hexalith.McpCli.Abstractions;

/// <summary>
/// Marks a payload property as an identifier governed by its module's identifier kind.
/// </summary>
/// <remarks>
/// Under <see cref="IdentifierKind.Ulid"/>, or for CLR <c>Ulid</c> properties under any module kind, derived JSON
/// Schemas enforce the 26-character canonical uppercase ULID pattern. Under <see cref="IdentifierKind.String"/>,
/// non-envelope marked properties (other than CLR <c>Ulid</c>) emit <c>"minLength": 1</c> in derived JSON Schemas;
/// nullable properties continue to accept <c>null</c>, and optional nullable properties remain omittable.
/// Under <see cref="IdentifierKind.String"/>, top-level non-nullable <see cref="string"/> query properties carrying
/// both <see cref="HexalithIdentifierAttribute"/> and <c>[JsonRequired]</c> also reject Unicode whitespace-only
/// strings and require a JSON object payload root, while envelope-filled roles
/// (<see cref="HexalithCommandAttribute.TenantProperty"/>, <see cref="HexalithCommandAttribute.ActorProperty"/>,
/// <see cref="HexalithCommandAttribute.CorrelationProperty"/>,
/// <see cref="HexalithCommandAttribute.IdempotencyKeyProperty"/>, and
/// <see cref="HexalithQueryAttribute.TenantProperty"/>) follow envelope validation rules rather than receiving the
/// payload <c>"minLength": 1</c> constraint. Across both identifier kinds, routing aggregate identifiers also obey
/// the Gateway aggregate identifier syntax.
/// </remarks>
[AttributeUsage(AttributeTargets.Property, AllowMultiple = false, Inherited = true)]
public sealed class HexalithIdentifierAttribute : Attribute;
