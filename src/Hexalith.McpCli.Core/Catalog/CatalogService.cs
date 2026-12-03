using System.Security.Cryptography;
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
    private const int MaximumConnectedSuggestionInput = 256;
    private const int MaximumConnectedSuggestionCandidate = 512;

    private const string AmbiguousOperationMessage = "The bundled operation has an ambiguous gateway route binding.";
    private const string UnknownModuleDescription = "Gateway routing domain for served operations without a matched local contract.";
    private const string UnknownOperationDescription = "Gateway-served operation without a matched local contract.";

    /// <inheritdoc />
    public async Task<CatalogLookupResult<ModulesDocument>> ListModulesAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        CatalogAccess access = provider.GetForDiscovery(strict, availability.HasGatewayUrl);
        cancellationToken.ThrowIfCancellationRequested();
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

        (Reconciliation? reconciliation, OperationError? error) =
            await FetchAndReconcileAsync(access.Catalog, cancellationToken).ConfigureAwait(false);
        if (error is not null)
        {
            return new(null, error);
        }

        IReadOnlyList<ModuleSummary> connectedModules = Array.AsReadOnly(reconciliation!.Operations
            .GroupBy(item => item.ModuleName, StringComparer.Ordinal)
            .OrderBy(group => group.Key, StringComparer.Ordinal)
            .Select(group => new ModuleSummary(
                group.Key,
                group.FirstOrDefault(item => item.LocalModule is not null)?.LocalModule?.Description
                    ?? UnknownModuleDescription,
                group.Count()))
            .ToArray());
        cancellationToken.ThrowIfCancellationRequested();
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

        cancellationToken.ThrowIfCancellationRequested();
        CatalogAccess access = provider.GetForDiscovery(strict, availability.HasGatewayUrl);
        cancellationToken.ThrowIfCancellationRequested();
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
                    Suggestions: Suggest(module, access.Catalog.Modules.Select(item => item.Name), cancellationToken)));
            }

            IReadOnlyList<OperationSummary> offlineOperations = Array.AsReadOnly(selected.Operations
                .Where(item => kind is null || string.Equals(PublicKind(item.Kind), kind, StringComparison.Ordinal))
                .Select(item => ToSummary(item.Name, PublicKind(item.Kind), item.Description, ExecutionAvailability.Offline))
                .ToArray());
            return new(new OperationsDocument(selected.Name, offlineOperations), null);
        }

        (Reconciliation? reconciliation, OperationError? error) =
            await FetchAndReconcileAsync(access.Catalog, cancellationToken).ConfigureAwait(false);
        if (error is not null)
        {
            return new(null, error);
        }

        ReconciledOperation[] moduleOperations = reconciliation!.Operations
            .Where(item => string.Equals(item.ModuleName, module, StringComparison.Ordinal))
            .OrderBy(item => item.Name, StringComparer.Ordinal)
            .ToArray();
        if (moduleOperations.Length == 0)
        {
            string[] servedModuleNames = reconciliation!.Operations
                .Select(item => item.ModuleName)
                .Distinct(StringComparer.Ordinal)
                .ToArray();
            return new(null, new OperationError("unknown_module", Module: module,
                Suggestions: Suggest(module, servedModuleNames, cancellationToken, connected: true)));
        }

        IReadOnlyList<OperationSummary> connectedOperations = Array.AsReadOnly(moduleOperations
            .Where(item => kind is null || string.Equals(item.Kind, kind, StringComparison.Ordinal))
            .Select(item => ToSummary(item.Name, item.Kind, item.Description, item.Executability))
            .ToArray());
        cancellationToken.ThrowIfCancellationRequested();
        return new(new OperationsDocument(module, connectedOperations), null);
    }

    /// <inheritdoc />
    public async Task<CatalogLookupResult<OperationDescriptionDocument>> DescribeAsync(
        string operation,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(operation);
        cancellationToken.ThrowIfCancellationRequested();
        CatalogAccess access = provider.GetForDiscovery(strict, availability.HasGatewayUrl);
        cancellationToken.ThrowIfCancellationRequested();
        if (access.Catalog is null)
        {
            return new(null, AccessError(access));
        }

        if (!availability.HasGatewayUrl)
        {
            (ModuleDescriptor Module, OperationDescriptor Operation) selected = FindLocalOperation(access.Catalog, operation);
            if (selected.Operation is null)
            {
                return new(null, UnknownOperationError(access.Catalog, operation, cancellationToken));
            }

            return new(BuildLocalDescription(selected.Module, selected.Operation, ExecutionAvailability.Offline), null);
        }

        (Reconciliation? reconciliation, OperationError? error) =
            await FetchAndReconcileAsync(access.Catalog, cancellationToken).ConfigureAwait(false);
        if (error is not null)
        {
            return new(null, error);
        }

        cancellationToken.ThrowIfCancellationRequested();
        if (reconciliation!.AmbiguousOperationNames.Contains(operation))
        {
            return new(null, new OperationError("catalog_invalid", Message: AmbiguousOperationMessage));
        }

        ReconciledOperation? matchedServed = reconciliation!.Operations
            .FirstOrDefault(item => string.Equals(item.Name, operation, StringComparison.Ordinal));
        if (matchedServed is not null)
        {
            OperationDescriptionDocument document = matchedServed.LocalModule is not null && matchedServed.LocalOperation is not null
                ? BuildLocalDescription(matchedServed.LocalModule, matchedServed.LocalOperation, matchedServed.Executability)
                : BuildUnknownServedDescription(matchedServed);
            cancellationToken.ThrowIfCancellationRequested();
            return new(document, null);
        }

        (ModuleDescriptor Module, OperationDescriptor Operation) localFallback = FindLocalOperation(access.Catalog, operation);
        if (localFallback.Operation is not null)
        {
            OperationDescriptionDocument document =
                BuildLocalDescription(localFallback.Module, localFallback.Operation, ExecutionAvailability.NotServed);
            cancellationToken.ThrowIfCancellationRequested();
            return new(document, null);
        }

        IEnumerable<string> candidateNames = reconciliation!.Operations.Select(item => item.Name)
            .Concat(access.Catalog.Modules.SelectMany(item => item.Operations).Select(item => item.Name))
            .Distinct(StringComparer.Ordinal);
        return new(null, new OperationError("unknown_operation", Operation: operation,
            Suggestions: Suggest(operation, candidateNames, cancellationToken, connected: true)));
    }

    /// <summary>Creates a canonical <c>unknown_operation</c> error with up to three nearest suggestions.</summary>
    internal static OperationError UnknownOperationError(CatalogSnapshot catalog, string operation,
        CancellationToken cancellationToken = default)
        => new("unknown_operation", Operation: operation,
            Suggestions: Suggest(operation, catalog.Modules.SelectMany(item => item.Operations).Select(item => item.Name), cancellationToken));

    private async Task<(Reconciliation? Catalog, OperationError? Error)> FetchAndReconcileAsync(
        CatalogSnapshot catalog,
        CancellationToken cancellationToken)
    {
        if (metadataClient is null)
        {
            return (null, new OperationError("gateway_unavailable",
                Message: "No gateway catalog metadata client is configured for connected discovery."));
        }

        GatewayCatalogMetadataResult metadata = await metadataClient.FetchAsync(cancellationToken).ConfigureAwait(false);
        cancellationToken.ThrowIfCancellationRequested();
        if (metadata.Error is not null || metadata.Document is null)
        {
            return (null, metadata.Error ?? new OperationError("invalid_metadata",
                Message: "Gateway routing catalog metadata was empty."));
        }

        var servedKeys = new HashSet<(string Kind, string Domain, string MessageType)>();
        foreach (GatewayServedOperation item in metadata.Document.Operations)
        {
            cancellationToken.ThrowIfCancellationRequested();
            servedKeys.Add((item.Kind, item.Domain, item.MessageType));
        }

        var primary = new Dictionary<(string Kind, string Domain, string MessageType),
            List<(ModuleDescriptor Module, OperationDescriptor Operation)>>();
        var fallback = new Dictionary<(string Kind, string Domain, string MessageType),
            List<(ModuleDescriptor Module, OperationDescriptor Operation)>>();
        var localModuleNames = new HashSet<string>(StringComparer.Ordinal);
        foreach (ModuleDescriptor module in catalog.Modules)
        {
            cancellationToken.ThrowIfCancellationRequested();
            localModuleNames.Add(module.Name);
            foreach (OperationDescriptor op in module.Operations)
            {
                cancellationToken.ThrowIfCancellationRequested();
                var key = RouteKeyMatcher.PrimaryKey(op.Kind, op.Routing.Domain, op.Routing.WireType);
                AddClaim(primary, key, (module, op));
                if (RouteKeyMatcher.ShortNameFallbackKey(op.Kind, op.Routing.Domain, op.Routing.WireType, op.ContractType)
                    is { } shortNameKey)
                {
                    AddClaim(fallback, shortNameKey, (module, op));
                }
            }
        }

        var ambiguousOperationNames = new HashSet<string>(StringComparer.Ordinal);
        var reconciled = new List<ReconciledOperation>(metadata.Document.Operations.Count);
        foreach (GatewayServedOperation served in metadata.Document.Operations
            .OrderBy(item => item.RouteId, StringComparer.Ordinal))
        {
            cancellationToken.ThrowIfCancellationRequested();
            OperationKind opKind = string.Equals(served.Kind, "command", StringComparison.Ordinal)
                ? OperationKind.Command
                : OperationKind.Query;
            var key = (served.Kind, served.Domain, served.MessageType);
            (ModuleDescriptor Module, OperationDescriptor Operation)? matched = null;
            if (primary.TryGetValue(key, out var exactClaims))
            {
                if (exactClaims is [var exact])
                {
                    matched = exact;
                }
                else
                {
                    foreach (var claim in exactClaims)
                    {
                        cancellationToken.ThrowIfCancellationRequested();
                        ambiguousOperationNames.Add(claim.Operation.Name);
                    }
                }
            }
            else if (fallback.TryGetValue(key, out var aliasClaims))
            {
                foreach (var claim in aliasClaims)
                {
                    cancellationToken.ThrowIfCancellationRequested();
                    OperationDescriptor op = claim.Operation;
                    if (servedKeys.Contains(RouteKeyMatcher.PrimaryKey(op.Kind, op.Routing.Domain, op.Routing.WireType)))
                    {
                        continue;
                    }

                    if (aliasClaims.Count == 1)
                    {
                        matched = claim;
                    }
                    else
                    {
                        ambiguousOperationNames.Add(op.Name);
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
                string moduleName = GatewayModuleName(served.Domain, localModuleNames);
                string canonicalName = DeriveUnknownOperationName(moduleName, served);
                reconciled.Add(new ReconciledOperation(
                    moduleName,
                    canonicalName,
                    PublicKind(opKind),
                    UnknownOperationDescription,
                    exec,
                    served,
                    null,
                    null));
            }
        }

        cancellationToken.ThrowIfCancellationRequested();
        return (new Reconciliation(Array.AsReadOnly(reconciled.ToArray()), ambiguousOperationNames), null);

        static void AddClaim(
            Dictionary<(string Kind, string Domain, string MessageType), List<(ModuleDescriptor, OperationDescriptor)>> index,
            (string Kind, string Domain, string MessageType) key,
            (ModuleDescriptor, OperationDescriptor) claim)
        {
            if (!index.TryGetValue(key, out var claims))
            {
                claims = [];
                index.Add(key, claims);
            }

            claims.Add(claim);
        }
    }

    private static string GatewayModuleName(string domain, HashSet<string> localModuleNames)
    {
        string name = "gateway-domain-" + SanitizeCanonicalPart(domain);
        if (CatalogBuilder.IsCanonicalPart(domain) && !localModuleNames.Contains(name))
        {
            return name;
        }

        // The wire identity distinguishes domains with the same sanitized spelling. The
        // suffix is longer than any valid wire domain, so a plain group cannot take this name.
        name += "-wire-" + StableId(domain);
        while (localModuleNames.Contains(name))
        {
            name += "-gateway";
        }

        return name;
    }

    private static string DeriveUnknownOperationName(string moduleName, GatewayServedOperation served)
    {
        string part = CanonicalPartFromMessageType(served.MessageType, served.RouteId);
        // Bind the name to the route from the start, not only after a collision. Another served
        // route may appear or disappear between listing an operation and describing it.
        string identity = string.Join('\n', served.RouteId, served.Kind, served.Domain, served.MessageType);
        return moduleName + "." + part + "-route-" + StableId(identity);
    }

    private static string StableId(string value)
        => Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(value)));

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
        JsonNode schema = JsonNode.Parse(item.Served.RequestSchema.GetRawText()) ?? new JsonObject();
        return new OperationDescriptionDocument(
            item.Name,
            item.Kind,
            item.Description,
            schema,
            Example: null,
            Envelope: null,
            LintFindings: Array.AsReadOnly(Array.Empty<LintFinding>()),
            item.Executability.Executable,
            item.Executability.NonExecutableReason,
            item.Executability.ServedEligibility,
            item.Executability.ContractDigestMatch);
    }

    private static OperationError AccessError(CatalogAccess access)
        => new(access.ErrorCode ?? "internal_error", Message: access.Message ?? "Catalog access failed.");

    private static string PublicKind(OperationKind kind) => kind == OperationKind.Command ? "write" : "read";

    private static IReadOnlyList<string> Suggest(string requested, IEnumerable<string> names,
        CancellationToken cancellationToken = default, bool connected = false)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (connected && requested.Length > MaximumConnectedSuggestionInput)
        {
            return [];
        }

        string normalized = requested.ToUpperInvariant();
        return Array.AsReadOnly(Score()
            .OrderBy(item => item.Distance)
            .ThenBy(item => item.Name, StringComparer.Ordinal)
            .Take(3)
            .Select(item => item.Name)
            .ToArray());

        IEnumerable<(string Name, int Distance)> Score()
        {
            // The wire catalog already caps the number of served entries. Bound the
            // dimensions of each distance calculation without discarding later nearby names.
            foreach (string name in names)
            {
                cancellationToken.ThrowIfCancellationRequested();
                if (!connected || name.Length <= MaximumConnectedSuggestionCandidate)
                {
                    yield return (name, Distance(normalized, name.ToUpperInvariant()));
                }
            }
        }
    }

    private static int Distance(string left, string right)
    {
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

    private sealed record Reconciliation(
        IReadOnlyList<ReconciledOperation> Operations,
        IReadOnlySet<string> AmbiguousOperationNames);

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
