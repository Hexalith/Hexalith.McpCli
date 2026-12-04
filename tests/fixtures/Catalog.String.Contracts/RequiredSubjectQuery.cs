using System.ComponentModel;
using System.Text.Json.Serialization;
using Hexalith.McpCli.Abstractions;

namespace Catalog.String.Contracts;

/// <summary>Looks up a caller-supplied subject without treating it as the aggregate identifier.</summary>
[HexalithQuery("Look up a required String subject identifier.", Domain = "string-fixture", ProjectionType = "string-items",
    AggregateId = "items-index", Example = """{"subject":"subject-1"}""")]
public sealed record RequiredSubjectQuery
{
    /// <summary>Gets the required identity subject.</summary>
    [Description("The subject identifier issued by the identity provider.")]
    [HexalithIdentifier]
    [JsonPropertyName("subject")]
    [JsonRequired]
    public string Subject { get; init; } = string.Empty;

    /// <summary>Gets an optional test identifier.</summary>
    [Description("An optional caller reference.")]
    [HexalithIdentifier]
    public string? OptionalKey { get; init; }
}
