using Catalog.Routing.Contracts;
using Hexalith.McpCli.Abstractions;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Exercises nested objects, collections, dictionaries, and converter-backed identifiers under String kind.</summary>
public sealed class NestedStringIdentifierCommand
{
    /// <summary>Gets or sets a top-level marked string identifier.</summary>
    [HexalithIdentifier]
    public required string ItemId { get; init; }

    /// <summary>Gets or sets an optional converter-backed marked string identifier.</summary>
    [HexalithIdentifier]
    public EnvelopeValue? ConvertedId { get; init; }

    /// <summary>Gets or sets a required nested object carrying marked identifiers.</summary>
    public required NestedStringIdentifierItem Nested { get; init; }

    /// <summary>Gets or sets a list of nested objects carrying marked identifiers.</summary>
    public List<NestedStringIdentifierItem> Items { get; init; } = [];

    /// <summary>Gets or sets a dictionary of nested objects carrying marked identifiers.</summary>
    public Dictionary<string, NestedStringIdentifierItem>? ByKey { get; init; }
}
