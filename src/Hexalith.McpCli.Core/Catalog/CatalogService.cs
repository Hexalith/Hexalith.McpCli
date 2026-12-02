using System.Text;
using System.Text.Json.Nodes;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Execution;

namespace Hexalith.McpCli.Core.Catalog;

/// <summary>Projects the immutable local Catalog and optional connected gateway metadata into the public discovery contract.</summary>
public sealed class CatalogService(
    CatalogProvider provider,
    ExecutionAvailability availability,
    bool strict,
    IGatewayCatalogMetadataClient? metadataClient = null) : ICatalog
{
    private const string UnknownModuleDescription = "Gateway-served module without loaded local contracts.";
    private const string UnknownOperationDescription = "Gateway-served operation without loaded local contracts.";

    /// <inheritdoc />
    public async Task<CatalogLookupResult<ModulesDocument>> ListModulesAsync(CancellationToken cancellationToken = default)
    {
        CatalogAccess access = provider.Get(strict);
        if (access.Catalog is null)
        {
            return new(null, AccessError(access));
        }

        if (!availability.HasGatewayUrl)
        {
            IReadOnlyList<ModuleSummary> offlineModules = Array.AsReadOnly(access.Catalog.Modules
                .Select(module => new ModuleSummary(module.Name, module.Description, module.Operations.Count)).ToArray());
            return new(new ModulesDocument(offlineModules), null);
        }

        (IReadOnlyList<ReconciledOperation>? served, OperationError? error) =
            await FetchAndReconcileAsync(access.Catalog, cancellationToken).ConfigureAwait(false);
        if (error is not null)
        {
            return new(null, error);
        }

        Dictionary<string, ModuleDescriptor> localModules = access.Catalog.Modules
            .ToDictionary(module => module.Name, StringComparer.Ordinal);
        IReadOnlyList<ModuleSummary> connectedModules = Array.AsReadOnly(served!
            .GroupBy(item => item.ModuleName, StringComparer.Ordinal)
            .OrderBy(group => group.Key, StringComparer.Ordinal)
            .Select(group => new ModuleSummary(
                group.Key,
                localModules.TryGetValue(group.Key, out ModuleDescriptor? local)
                    ? local.Description
                    : UnknownModuleDescription,
                group.Count()))
            .ToArray());
        return new(new ModulesDocument(connectedModules), null);
    }

    /// <inheritdoc />
    public async Task<CatalogLookupResult<OperationsDocument>> ListOperationsAsync(
        string module,
        string? kind = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(module);
        if (kind is not null && kind is not ("read" or "write"))
        {
            throw new ArgumentException("Kind must be read or write.", nameof(kind));
        }

        CatalogAccess access = provider.Get(strict);
        if (access.Catalog is null)
        {
            return new(null, AccessError(access));
        }

        if (!availability.HasGatewayUrl)
        {
            ModuleDescriptor? selected = access.Catalog.Modules
                .FirstOrDefault(item => string.Equals(item.Name, module, StringComparison.Ordinal));
            if (selected is null)
            {
                return new(null, new OperationError("unknown_module", Module: module,
                    Suggestions: Suggest(module, access.Catalog.Modules.Select(item => item.Name))));
            }

            IReadOnlyList<OperationSummary> offlineOperations = Array.AsReadOnly(selected.Operations
                .Where(item => kind is null || string.Equals(PublicKind(item.Kind), kind, StringComparison.Ordinal))
                .Select(item => ToSummary(item.Name, PublicKind(item.Kind), item.Description, ExecutionAvailability.Offline))
                .ToArray());
            return new(new OperationsDocument(selected.Name, offlineOperations), null);
        }

        (IReadOnlyList<ReconciledOperation>? served, OperationError? error) =
            await FetchAndReconcileAsync(access.Catalog, cancellationToken).ConfigureAwait(false);
        if (error is not null)
        {
            return new(null, error);
        }

        ReconciledOperation[] moduleOperations = served!
            .Where(item => string.Equals(item.ModuleName, module, StringComparison.Ordinal))
            .OrderBy(item => item.Name, StringComparer.Ordinal)
            .ToArray();
        if (moduleOperations.Length == 0)
        {
            string[] servedModuleNames = served!
                .Select(item => item.ModuleName)
                .Distinct(StringComparer.Ordinal)
                .ToArray();
            return new(null, new OperationError("unknown_module", Module: module,
                Suggestions: Suggest(module, servedModuleNames)));
        }

        IReadOnlyList<OperationSummary> connectedOperations = Array.AsReadOnly(moduleOperations
            .Where(item => kind is null || string.Equals(item.Kind, kind, StringComparison.Ordinal))
            .Select(item => ToSummary(item.Name, item.Kind, item.Description, item.Executability))
            .ToArray());
        return new(new OperationsDocument(module, connectedOperations), null);
    }

    /// <inheritdoc />
    public async Task<CatalogLookupResult<OperationDescriptionDocument>> DescribeAsync(
        string operation,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(operation);
        CatalogAccess access = provider.Get(strict);
        if (access.Catalog is null)
        {
            return new(null, AccessError(access));
        }

        if (!availability.HasGatewayUrl)
        {
            (ModuleDescriptor Module, OperationDescriptor Operation) selected = FindLocalOperation(access.Catalog, operation);
            if (selected.Operation is null)
            {
                return new(null, UnknownOperationError(access.Catalog, operation));
            }

            return new(BuildLocalDescription(selected.Module, selected.Operation, ExecutionAvailability.Offline), null);
        }

        (IReadOnlyList<ReconciledOperation>? served, OperationError? error) =
            await FetchAndReconcileAsync(access.Catalog, cancellationToken).ConfigureAwait(false);
        if (error is not null)
        {
            return new(null, error);
        }

        ReconciledOperation? matchedServed = served!
            .FirstOrDefault(item => string.Equals(item.Name, operation, StringComparison.Ordinal));
        if (matchedServed is not null)
        {
            OperationDescriptionDocument document = matchedServed.LocalModule is not null && matchedServed.LocalOperation is not null
                ? BuildLocalDescription(matchedServed.LocalModule, matchedServed.LocalOperation, matchedServed.Executability)
                : BuildUnknownServedDescription(matchedServed);
            return new(document, null);
        }

        (ModuleDescriptor Module, OperationDescriptor Operation) localFallback = FindLocalOperation(access.Catalog, operation);
        if (localFallback.Operation is not null)
        {
            return new(BuildLocalDescription(localFallback.Module, localFallback.Operation, ExecutionAvailability.NotServed), null);
        }

        IEnumerable<string> candidateNames = served!.Select(item => item.Name)
            .Concat(access.Catalog.Modules.SelectMany(item => item.Operations).Select(item => item.Name))
            .Distinct(StringComparer.Ordinal);
        return new(null, new OperationError("unknown_operation", Operation: operation,
            Suggestions: Suggest(operation, candidateNames)));
    }

    /// <summary>Creates a canonical <c>unknown_operation</c> error with up to three nearest suggestions.</summary>
    internal static OperationError UnknownOperationError(CatalogSnapshot catalog, string operation)
        => new("unknown_operation", Operation: operation,
            Suggestions: Suggest(operation, catalog.Modules.SelectMany(item => item.Operations).Select(item => item.Name)));

    private async Task<(IReadOnlyList<ReconciledOperation>? Operations, OperationError? Error)> FetchAndReconcileAsync(
        CatalogSnapshot catalog,
        CancellationToken cancellationToken)
    {
        if (metadataClient is null)
        {
            return (null, new OperationError("gateway_unavailable",
                Message: "No gateway catalog metadata client is configured for connected discovery."));
        }

        GatewayCatalogMetadataResult metadata = await metadataClient.FetchAsync(cancellationToken).ConfigureAwait(false);
        if (metadata.Error is not null || metadata.Document is null)
        {
            return (null, metadata.Error ?? new OperationError("invalid_metadata",
                Message: "Gateway routing catalog metadata was empty."));
        }

        var localByRouteKey = new Dictionary<(string Kind, string Domain, string MessageType), (ModuleDescriptor Module, OperationDescriptor Operation)>();
        var ambiguousRouteKeys = new HashSet<(string Kind, string Domain, string MessageType)>();
        var localByFallbackKey = new Dictionary<(string Kind, string Domain, string MessageType), (ModuleDescriptor Module, OperationDescriptor Operation)>();
        var ambiguousFallbackKeys = new HashSet<(string Kind, string Domain, string MessageType)>();
        var usedNames = new HashSet<string>(StringComparer.Ordinal);
        foreach (ModuleDescriptor module in catalog.Modules)
        {
            foreach (OperationDescriptor op in module.Operations)
            {
                (string Kind, string Domain, string MessageType) routeKey = RouteKeyMatcher.PrimaryKey(
                    op.Kind, op.Routing.Domain, op.Routing.WireType);
                if (!ambiguousRouteKeys.Contains(routeKey) && !localByRouteKey.TryAdd(routeKey, (module, op)))
                {
                    localByRouteKey.Remove(routeKey);
                    ambiguousRouteKeys.Add(routeKey);
                }

                (string Kind, string Domain, string MessageType)? fallbackKey = RouteKeyMatcher.ShortNameFallbackKey(
                    op.Kind, op.Routing.Domain, op.Routing.WireType, op.ContractType);
                if (fallbackKey is not null
                    && !ambiguousFallbackKeys.Contains(fallbackKey.Value)
                    && !localByFallbackKey.TryAdd(fallbackKey.Value, (module, op)))
                {
                    localByFallbackKey.Remove(fallbackKey.Value);
                    ambiguousFallbackKeys.Add(fallbackKey.Value);
                }

                usedNames.Add(op.Name);
            }
        }

        var servedKeys = new HashSet<(string Kind, string Domain, string MessageType)>(
            metadata.Document.Operations.Select(item => (item.Kind, item.Domain, item.MessageType)));
        var reconciled = new List<ReconciledOperation>(metadata.Document.Operations.Count);
        foreach (GatewayServedOperation served in metadata.Document.Operations
            .OrderBy(item => item.RouteId, StringComparer.Ordinal))
        {
            OperationKind opKind = string.Equals(served.Kind, "command", StringComparison.Ordinal)
                ? OperationKind.Command
                : OperationKind.Query;
            (string Kind, string Domain, string MessageType) servedKey = (served.Kind, served.Domain, served.MessageType);
            (ModuleDescriptor Module, OperationDescriptor Operation)? matched = null;
            if (!ambiguousRouteKeys.Contains(servedKey))
            {
                if (localByRouteKey.TryGetValue(servedKey, out var exact))
                {
                    matched = exact;
                }
                else if (!ambiguousFallbackKeys.Contains(servedKey) && localByFallbackKey.TryGetValue(servedKey, out var fallback))
                {
                    (string Kind, string Domain, string MessageType) fallbackPrimary = RouteKeyMatcher.PrimaryKey(
                        fallback.Operation.Kind, fallback.Operation.Routing.Domain, fallback.Operation.Routing.WireType);
                    if (!servedKeys.Contains(fallbackPrimary))
                    {
                        matched = fallback;
                    }
                }
            }

            if (matched is { } local)
            {
                OperationExecutability exec = availability.EvaluateConnected(
                    local.Operation.Kind,
                    hasLocalContract: true,
                    local.Operation.ContractDigest,
                    served);
                reconciled.Add(new ReconciledOperation(
                    local.Module.Name,
                    local.Operation.Name,
                    PublicKind(local.Operation.Kind),
                    local.Operation.Description,
                    exec,
                    served,
                    local.Module,
                    local.Operation));
            }
            else
            {
                OperationExecutability exec = availability.EvaluateConnected(
                    opKind,
                    hasLocalContract: false,
                    localDigest: null,
                    served);
                string canonicalName = DeriveUnknownOperationName(served, usedNames);
                reconciled.Add(new ReconciledOperation(
                    served.Domain,
                    canonicalName,
                    PublicKind(opKind),
                    UnknownOperationDescription,
                    exec,
                    served,
                    null,
                    null));
            }
        }

        return (Array.AsReadOnly(reconciled.ToArray()), null);
    }

    private static string DeriveUnknownOperationName(GatewayServedOperation served, HashSet<string> usedNames)
    {
        string part = CanonicalPartFromMessageType(served.MessageType, served.RouteId);
        string candidate = served.Domain + "." + part;
        if (usedNames.Add(candidate))
        {
            return candidate;
        }

        for (int suffix = 2; ; suffix++)
        {
            string numbered = $"{served.Domain}.{part}-{suffix}";
            if (usedNames.Add(numbered))
            {
                return numbered;
            }
        }
    }

    private static string CanonicalPartFromMessageType(string messageType, string routeId)
    {
        if (CatalogBuilder.IsCanonicalPart(messageType))
        {
            return messageType;
        }

        string shortName = messageType.Contains('.', StringComparison.Ordinal)
            ? messageType[(messageType.LastIndexOf('.') + 1)..]
            : messageType;
        try
        {
            string kebab = KebabCase.FromTypeName(shortName);
            if (CatalogBuilder.IsCanonicalPart(kebab))
            {
                return kebab;
            }
        }
        catch (ArgumentException)
        {
        }

        string sanitized = SanitizeCanonicalPart(shortName);
        if (CatalogBuilder.IsCanonicalPart(sanitized))
        {
            return sanitized;
        }

        sanitized = SanitizeCanonicalPart(routeId);
        return CatalogBuilder.IsCanonicalPart(sanitized) ? sanitized : "unknown-operation";
    }

    private static string SanitizeCanonicalPart(string value)
    {
        var builder = new StringBuilder(value.Length);
        bool previousHyphen = false;
        foreach (char character in value)
        {
            char lower = char.ToLowerInvariant(character);
            if (lower is (>= 'a' and <= 'z') or (>= '0' and <= '9'))
            {
                builder.Append(lower);
                previousHyphen = false;
            }
            else if (builder.Length > 0 && !previousHyphen)
            {
                builder.Append('-');
                previousHyphen = true;
            }
        }

        while (builder.Length > 0 && builder[^1] == '-')
        {
            builder.Length--;
        }

        return builder.ToString();
    }

    private static (ModuleDescriptor Module, OperationDescriptor Operation) FindLocalOperation(CatalogSnapshot catalog, string operation)
        => catalog.Modules
            .SelectMany(module => module.Operations.Select(item => (Module: module, Operation: item)))
            .FirstOrDefault(item => string.Equals(item.Operation.Name, operation, StringComparison.Ordinal));

    private static OperationSummary ToSummary(string name, string kind, string description, OperationExecutability exec)
        => new(name, kind, description, exec.Executable, exec.NonExecutableReason, exec.ServedEligibility, exec.ContractDigestMatch);

    private static OperationDescriptionDocument BuildLocalDescription(
        ModuleDescriptor module,
        OperationDescriptor descriptor,
        OperationExecutability exec)
    {
        var arguments = new List<string>();
        if (module.FixedTenant is null && descriptor.PlatformScope is null)
        {
            arguments.Add("tenant");
        }

        arguments.Add("aggregateId");
        if (descriptor.Kind == OperationKind.Command)
        {
            arguments.AddRange(["correlationId", "idempotencyKey", "extensions"]);
        }
        else
        {
            arguments.AddRange(["entityId", "pageSize", "offset", "cursor"]);
        }

        var envelope = new OperationEnvelopeDocument(module.FixedTenant, descriptor.AggregateIdRequired,
            descriptor.IdempotencyKeyRequired, Array.AsReadOnly(arguments.ToArray()), module.IdentifierKind,
            descriptor.PlatformScope);
        return new OperationDescriptionDocument(
            descriptor.Name,
            PublicKind(descriptor.Kind),
            descriptor.Description,
            descriptor.SchemaDocument,
            descriptor.Example is null ? null : JsonNode.Parse(descriptor.Example),
            envelope,
            descriptor.LintFindings,
            exec.Executable,
            exec.NonExecutableReason,
            exec.ServedEligibility,
            exec.ContractDigestMatch);
    }

    private static OperationDescriptionDocument BuildUnknownServedDescription(ReconciledOperation item)
    {
        bool isWrite = string.Equals(item.Kind, "write", StringComparison.Ordinal);
        string[] arguments = isWrite
            ? ["tenant", "aggregateId", "correlationId", "idempotencyKey", "extensions"]
            : ["tenant", "aggregateId", "entityId", "pageSize", "offset", "cursor"];
        var envelope = new OperationEnvelopeDocument(
            FixedTenant: null,
            AggregateIdRequired: !isWrite,
            IdempotencyKeyRequired: false,
            Arguments: Array.AsReadOnly(arguments),
            IdentifierKind: IdentifierKind.String,
            PlatformScope: null);
        JsonNode schema = JsonNode.Parse(item.Served.RequestSchema.GetRawText()) ?? new JsonObject();
        return new OperationDescriptionDocument(
            item.Name,
            item.Kind,
            item.Description,
            schema,
            Example: null,
            envelope,
            LintFindings: Array.AsReadOnly(Array.Empty<LintFinding>()),
            item.Executability.Executable,
            item.Executability.NonExecutableReason,
            item.Executability.ServedEligibility,
            item.Executability.ContractDigestMatch);
    }

    private static OperationError AccessError(CatalogAccess access)
        => new(access.ErrorCode ?? "internal_error", Message: access.Message ?? "Catalog access failed.");

    private static string PublicKind(OperationKind kind) => kind == OperationKind.Command ? "write" : "read";

    private static IReadOnlyList<string> Suggest(string requested, IEnumerable<string> names)
        => Array.AsReadOnly(names
            .Select(name => (Name: name, Distance: Distance(requested, name)))
            .OrderBy(item => item.Distance)
            .ThenBy(item => item.Name, StringComparer.Ordinal)
            .Take(3)
            .Select(item => item.Name)
            .ToArray());

    private static int Distance(string left, string right)
    {
        left = left.ToUpperInvariant();
        right = right.ToUpperInvariant();
        var previous = new int[right.Length + 1];
        var current = new int[right.Length + 1];
        for (int column = 0; column <= right.Length; column++)
        {
            previous[column] = column;
        }

        for (int row = 1; row <= left.Length; row++)
        {
            current[0] = row;
            for (int column = 1; column <= right.Length; column++)
            {
                int cost = left[row - 1] == right[column - 1] ? 0 : 1;
                current[column] = Math.Min(Math.Min(previous[column] + 1, current[column - 1] + 1), previous[column - 1] + cost);
            }

            (previous, current) = (current, previous);
        }

        return previous[right.Length];
    }

    private sealed record ReconciledOperation(
        string ModuleName,
        string Name,
        string Kind,
        string Description,
        OperationExecutability Executability,
        GatewayServedOperation Served,
        ModuleDescriptor? LocalModule,
        OperationDescriptor? LocalOperation);
}
