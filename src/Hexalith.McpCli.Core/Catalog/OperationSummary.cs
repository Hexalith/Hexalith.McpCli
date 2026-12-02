using System.Text.Json.Serialization;

namespace Hexalith.McpCli.Core.Catalog;

/// <summary>An operation row in the public discovery document.</summary>
/// <param name="Name">The canonical operation name.</param>
/// <param name="Kind">The public read or write kind.</param>
/// <param name="Description">The operation description.</param>
/// <param name="Executable">Whether this session can execute the operation.</param>
/// <param name="NonExecutableReason">The closed reason execution is unavailable when <paramref name="Executable" /> is <see langword="false" />.</param>
/// <param name="ServedEligibility">The gateway-served surface eligibility when connected and served.</param>
/// <param name="ContractDigestMatch">Whether the served digest matches the verified local contract digest when connected and served.</param>
public sealed record OperationSummary(
    string Name,
    string Kind,
    string Description,
    bool Executable,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] string? NonExecutableReason = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] string? ServedEligibility = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] bool? ContractDigestMatch = null);
