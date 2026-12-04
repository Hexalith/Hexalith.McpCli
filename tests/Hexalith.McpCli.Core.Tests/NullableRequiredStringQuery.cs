using System.Text.Json.Serialization;
using Hexalith.McpCli.Abstractions;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Represents a query whose identifier member must be present but can deliberately be null.</summary>
public sealed record NullableRequiredStringQuery
{
    /// <summary>Gets the explicitly nullable identifier.</summary>
    [HexalithIdentifier]
    [JsonRequired]
    public string? Subject { get; init; }
}
