namespace Hexalith.McpCli.Core.Catalog;

/// <summary>Reports session-level execution availability and evaluates connected discovery executability.</summary>
/// <param name="ReadOnly">Whether writes are disabled.</param>
/// <param name="HasGatewayUrl">Whether a gateway connection is bound.</param>
public sealed record ExecutionAvailability(bool ReadOnly, bool HasGatewayUrl)
{
    /// <summary>Gets the session-level execution refusal code, if any.</summary>
    public string? ReasonFor(OperationKind kind)
        => kind == OperationKind.Command && ReadOnly ? "read_only" : !HasGatewayUrl ? "configuration_invalid" : null;

    /// <summary>Evaluates connected executability for a gateway-served public operation.</summary>
    /// <param name="kind">The operation kind (<c>command</c> or <c>query</c>).</param>
    /// <param name="hasLocalContract">Whether the operation matched a loaded local Contracts descriptor.</param>
    /// <param name="localDigest">The verified local <c>RouteOperationContract.Digest</c>, when available.</param>
    /// <param name="served">The gateway-served public operation metadata.</param>
    /// <returns>The resolved executability flags and reason.</returns>
    public OperationExecutability EvaluateConnected(
        OperationKind kind,
        bool hasLocalContract,
        string? localDigest,
        GatewayServedOperation served)
    {
        ArgumentNullException.ThrowIfNull(served);
        if (!hasLocalContract)
        {
            return new OperationExecutability(
                Executable: false,
                NonExecutableReason: NonExecutableReasons.UnknownOperation,
                ServedEligibility: served.Eligibility,
                ContractDigestMatch: false);
        }

        bool digestMatch = localDigest is not null && string.Equals(served.Digest, localDigest, StringComparison.Ordinal);
        if (!string.Equals(served.Eligibility, ServedEligibilityKinds.AgentEligible, StringComparison.Ordinal))
        {
            return new OperationExecutability(
                Executable: false,
                NonExecutableReason: NonExecutableReasons.EligibilityDenied,
                ServedEligibility: served.Eligibility,
                ContractDigestMatch: digestMatch);
        }

        if (!digestMatch)
        {
            return new OperationExecutability(
                Executable: false,
                NonExecutableReason: NonExecutableReasons.DigestMismatch,
                ServedEligibility: served.Eligibility,
                ContractDigestMatch: false);
        }

        if (kind == OperationKind.Command && ReadOnly)
        {
            return new OperationExecutability(
                Executable: false,
                NonExecutableReason: NonExecutableReasons.ReadOnly,
                ServedEligibility: served.Eligibility,
                ContractDigestMatch: true);
        }

        return new OperationExecutability(
            Executable: true,
            NonExecutableReason: null,
            ServedEligibility: served.Eligibility,
            ContractDigestMatch: true);
    }

    /// <summary>Gets the offline executability verdict (always non-executable with reason <c>offline</c>).</summary>
    public static OperationExecutability Offline { get; } = new(false, NonExecutableReasons.Offline, null, null);

    /// <summary>Gets the unserved executability verdict for a bundled operation absent from connected gateway metadata.</summary>
    public static OperationExecutability NotServed { get; } = new(false, NonExecutableReasons.NotServed, null, null);
}

/// <summary>The reconciled executability fields projected onto discovery summaries and descriptions.</summary>
/// <param name="Executable">Whether the operation is currently executable by this McpCli session.</param>
/// <param name="NonExecutableReason">The closed non-executable reason when <paramref name="Executable" /> is <see langword="false" />.</param>
/// <param name="ServedEligibility">The gateway-served surface eligibility when connected and served.</param>
/// <param name="ContractDigestMatch">Whether the gateway-served contract digest matched the verified local digest.</param>
public sealed record OperationExecutability(
    bool Executable,
    string? NonExecutableReason,
    string? ServedEligibility,
    bool? ContractDigestMatch);
