using ByteAether.Ulid;
using Hexalith.McpCli.Abstractions;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Represents a nested object combining marked, optional, unmarked, and CLR ULID identifiers.</summary>
public sealed class NestedStringIdentifierItem
{
    /// <summary>Gets or sets a required marked nested string identifier.</summary>
    [HexalithIdentifier]
    public required string ReferenceId { get; init; }

    /// <summary>Gets or sets an optional nullable marked nested string identifier.</summary>
    [HexalithIdentifier]
    public string? OptionalReferenceId { get; init; }

    /// <summary>Gets or sets an unmarked identifier-like string property.</summary>
    public string UnmarkedId { get; init; } = string.Empty;

    /// <summary>Gets or sets a CLR ULID property inside a nested object.</summary>
    public Ulid NativeUlid { get; init; }
}
