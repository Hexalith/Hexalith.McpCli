using Hexalith.McpCli.Abstractions;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Declares marked identifiers bound to every envelope role alongside an aggregate identifier.</summary>
public sealed class MarkedEnvelopeRolesCommand
{
    /// <summary>Gets or sets the aggregate identifier.</summary>
    [HexalithIdentifier]
    public required string ItemId { get; init; }

    /// <summary>Gets or sets the envelope-bound tenant identifier.</summary>
    [HexalithIdentifier]
    public string? Tenant { get; init; }

    /// <summary>Gets or sets the envelope-bound actor identifier.</summary>
    [HexalithIdentifier]
    public string? Actor { get; init; }

    /// <summary>Gets or sets the envelope-bound correlation identifier.</summary>
    [HexalithIdentifier]
    public string? Correlation { get; init; }

    /// <summary>Gets or sets the envelope-bound idempotency key identifier.</summary>
    [HexalithIdentifier]
    public string? IdempotencyKey { get; init; }
}
