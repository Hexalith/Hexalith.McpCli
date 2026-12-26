using System.ComponentModel;
using Hexalith.McpCli.Abstractions;

namespace Catalog.String.Contracts;

/// <summary>Assigns a member to a group using String identifiers.</summary>
[HexalithCommand("Assign a member to a group using String identifiers.", Domain = "string-fixture",
    AggregateIdProperty = nameof(GroupId), TenantProperty = nameof(Tenant),
    Example = """{"GroupId":"group-1","MemberId":"member-1"}""")]
public sealed record AssignMemberCommand
{
    /// <summary>Gets the group aggregate identifier.</summary>
    [Description("The target group identifier.")]
    [HexalithIdentifier]
    public required string GroupId { get; init; }

    /// <summary>Gets the non-routing member identifier.</summary>
    [Description("The member identifier to assign.")]
    [HexalithIdentifier]
    public required string MemberId { get; init; }

    /// <summary>Gets an optional non-routing reference identifier.</summary>
    [Description("An optional reference identifier.")]
    [HexalithIdentifier]
    public string? ReferenceId { get; init; }

    /// <summary>Gets the envelope-filled tenant identifier.</summary>
    [Description("The tenant supplied by the envelope.")]
    [HexalithIdentifier]
    public string? Tenant { get; init; }
}
