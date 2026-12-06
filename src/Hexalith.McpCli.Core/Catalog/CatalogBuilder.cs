using System.Reflection;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Schema;
using Hexalith.McpCli.Core.Serialization;

namespace Hexalith.McpCli.Core.Catalog;

/// <summary>Builds one deterministic catalog from explicitly supplied Contracts assemblies.</summary>
public static class CatalogBuilder
{
    /// <summary>Discovers marked modules and valid decorated operations.</summary>
    /// <param name="assemblies">The assembly manifest; no other assemblies are scanned.</param>
    /// <returns>An immutable catalog and its declaration diagnostics.</returns>
    public static CatalogSnapshot Build(IReadOnlyList<Assembly> assemblies)
    {
        CatalogAbstractionsResolver.Register();
        ArgumentNullException.ThrowIfNull(assemblies);
        if (assemblies.Any(assembly => assembly is null))
        {
            throw new ArgumentException("An assembly manifest cannot contain null entries.", nameof(assemblies));
        }

        var diagnostics = new List<CatalogDiagnostic>();
        var modules = new List<ModuleDescriptor>();
        Assembly[] ordered = assemblies.Distinct()
            .OrderBy(item => item.GetName().Name, StringComparer.Ordinal)
            .ThenBy(item => item.FullName, StringComparer.Ordinal)
            .ThenBy(item => item.ManifestModule.ModuleVersionId)
            .ToArray();
        var results = new AssemblyCatalogResult?[ordered.Length];
        if (ordered.Length <= 1)
        {
            for (int i = 0; i < ordered.Length; i++)
            {
                results[i] = InspectAssembly(ordered[i]);
            }
        }
        else
        {
            Parallel.For(0, ordered.Length, i => results[i] = InspectAssembly(ordered[i]));
        }

        var seenModules = new HashSet<string>(StringComparer.Ordinal);
        foreach (AssemblyCatalogResult? result in results)
        {
            if (result is null)
            {
                continue;
            }

            if (result.DuplicateCheckName is not null && !seenModules.Add(result.DuplicateCheckName))
            {
                diagnostics.Add(Diagnostic(result.AssemblyName, "duplicate_module",
                    $"Module name {result.DuplicateCheckName} is already declared."));
                continue;
            }

            diagnostics.AddRange(result.Diagnostics);
            if (result.Module is not null)
            {
                modules.Add(result.Module);
            }
        }

        return new CatalogSnapshot(modules.OrderBy(item => item.Name, StringComparer.Ordinal).ToArray(),
            diagnostics.OrderBy(item => item.TypeName, StringComparer.Ordinal)
                .ThenBy(item => item.Category, StringComparer.Ordinal)
                .ThenBy(item => item.Severity, StringComparer.Ordinal)
                .ThenBy(item => item.Message, StringComparer.Ordinal).ToArray());
    }

    private static AssemblyCatalogResult? InspectAssembly(Assembly assembly)
    {
        string assemblyName = assembly.GetName().Name ?? assembly.FullName ?? "<unknown>";
        HexalithModuleAttribute? marker = assembly.GetCustomAttribute<HexalithModuleAttribute>();
        if (marker is null)
        {
            return null;
        }

        var diagnostics = new List<CatalogDiagnostic>();
        string? markerProblem = DescribeMarkerProblem(marker);
        if (markerProblem is not null)
        {
            diagnostics.Add(Diagnostic(assemblyName, "invalid_module_declaration", markerProblem));
            return new AssemblyCatalogResult(assemblyName, null, null, diagnostics);
        }

        if (marker.FixedTenant is not null && !RoutingResolver.IsTenantDomain(marker.FixedTenant))
        {
            diagnostics.Add(Diagnostic(assemblyName, "invalid_routing_value",
                $"Module FixedTenant '{marker.FixedTenant}' must be a canonical tenant: 1 to 64 lowercase ASCII letters, digits, or hyphens, starting and ending with a letter or digit."));
            return new AssemblyCatalogResult(assemblyName, null, null, diagnostics);
        }

        JsonSerializerOptions options;
        try
        {
            options = McpCliJson.ForModule(assembly, marker);
        }
        catch (ContractDeclarationException exception)
        {
            diagnostics.Add(Diagnostic(assemblyName, exception.Category, exception.Message));
            return new AssemblyCatalogResult(assemblyName, null, null, diagnostics);
        }

        Type[] types;
        try
        {
            types = assembly.GetTypes();
        }
        catch (ReflectionTypeLoadException exception)
        {
            string cause = exception.LoaderExceptions.FirstOrDefault(item => item is not null)?.Message ?? exception.Message;
            diagnostics.Add(Diagnostic(assemblyName, "invalid_module_declaration",
                $"The types of Contracts assembly {assemblyName} could not be loaded: {cause}"));
            return new AssemblyCatalogResult(assemblyName, null, null, diagnostics);
        }

        var operations = new List<OperationDescriptor>();
        var seenOperations = new HashSet<string>(StringComparer.Ordinal);
        Dictionary<(string Kind, string Domain, string MessageType), string> verifiedDigests =
            ReadVerifiedOperationDigests(assembly, assemblyName, diagnostics);
        foreach (Type type in types.OrderBy(item => item.FullName, StringComparer.Ordinal))
        {
            HexalithCommandAttribute? command = type.GetCustomAttribute<HexalithCommandAttribute>(false);
            HexalithQueryAttribute? query = type.GetCustomAttribute<HexalithQueryAttribute>(false);
            if (command is null && query is null)
            {
                continue;
            }

            if (command is not null && query is not null)
            {
                diagnostics.Add(Diagnostic(type.FullName, "conflicting_operation_kinds",
                    $"Type {type.Name} carries both HexalithCommand and HexalithQuery; keep exactly one."));
                continue;
            }

            if (!type.IsClass || type.IsAbstract || type.ContainsGenericParameters)
            {
                string shape = !type.IsClass ? "is not a class" : type.IsAbstract ? "is abstract" : "is an open generic type";
                diagnostics.Add(Diagnostic(type.FullName, "invalid_operation_declaration",
                    $"Operation type {type.Name} {shape}; an operation must be a concrete, closed class."));
                continue;
            }

            (OperationDescriptor Operation, IReadOnlyList<CatalogDiagnostic> Warnings) result;
            try
            {
                result = BuildOperation(marker, options, type, command, query, verifiedDigests);
            }
            catch (ContractDeclarationException exception)
            {
                diagnostics.Add(Diagnostic(type.FullName, exception.Category, exception.Message));
                continue;
            }

            if (seenOperations.Add(result.Operation.Name))
            {
                operations.Add(result.Operation);
                diagnostics.AddRange(result.Warnings);
            }
            else
            {
                diagnostics.Add(Diagnostic(type.FullName, "duplicate_operation_name",
                    $"Operation name {result.Operation.Name} is already declared by an earlier type."));
            }
        }

        ClearAmbiguousFallbackDigests(operations, verifiedDigests);
        OperationDescriptor[] valid = operations.OrderBy(item => item.Name, StringComparer.Ordinal).ToArray();
        if (valid.Length == 0)
        {
            diagnostics.Add(Diagnostic(assemblyName, "empty_module", $"Module {marker.Name} exposes no valid operations.", "warning"));
        }

        var module = new ModuleDescriptor(marker.Name, marker.Description, marker.IdentifierKind, marker.FixedTenant,
            marker.WireTypeConvention, options, valid);
        return new AssemblyCatalogResult(assemblyName, marker.Name, module, diagnostics);
    }

    private sealed record AssemblyCatalogResult(
        string AssemblyName,
        string? DuplicateCheckName,
        ModuleDescriptor? Module,
        List<CatalogDiagnostic> Diagnostics);

    private static (OperationDescriptor Operation, IReadOnlyList<CatalogDiagnostic> Warnings) BuildOperation(
        HexalithModuleAttribute module, JsonSerializerOptions options, Type type, HexalithCommandAttribute? command,
        HexalithQueryAttribute? query, IReadOnlyDictionary<(string Kind, string Domain, string MessageType), string> verifiedDigests)
    {
        OperationKind kind = command is null ? OperationKind.Query : OperationKind.Command;
        string attribute = command is null ? "HexalithQuery" : "HexalithCommand";
        string? explicitName = command?.Name ?? query?.Name;
        string derivedNameFailure = $"Operation type name {type.Name} does not yield a lowercase ASCII kebab-case name; set {attribute}.Name.";
        string part;
        if (explicitName is not null)
        {
            part = explicitName;
        }
        else
        {
            try
            {
                part = KebabCase.FromTypeName(type.Name);
            }
            catch (ArgumentException exception)
            {
                throw new ContractDeclarationException("invalid_operation_name", derivedNameFailure, exception);
            }
        }

        if (!IsCanonicalPart(part))
        {
            throw new ContractDeclarationException("invalid_operation_name", explicitName is null
                ? derivedNameFailure
                : $"{attribute}.Name '{explicitName}' must be lowercase ASCII kebab-case.");
        }

        if (string.IsNullOrWhiteSpace(command?.Description ?? query?.Description))
        {
            throw new ContractDeclarationException("missing_description", $"{attribute}.Description is empty or whitespace.");
        }

        string? aggregateProperty = command?.AggregateIdProperty ?? query?.AggregateIdProperty;
        string? aggregateConstant = query?.AggregateId;
        if (query is not null && aggregateProperty is not null && aggregateConstant is not null)
        {
            throw new ContractDeclarationException("ambiguous_aggregate_id",
                $"HexalithQuery sets both AggregateIdProperty '{aggregateProperty}' and AggregateId '{aggregateConstant}'; keep one.");
        }

        if (aggregateConstant is not null && !OperationExecutor.IsAggregateIdForModule(aggregateConstant, module.IdentifierKind))
        {
            string rule = module.IdentifierKind == IdentifierKind.Ulid
                ? "a canonical uppercase ULID"
                : "1 to 256 ASCII letters, digits, '.', '_', or '-', starting and ending with a letter or digit";
            throw new ContractDeclarationException("invalid_routing_value", $"HexalithQuery.AggregateId '{aggregateConstant}' must be {rule}.");
        }

        string? platformScope = command?.PlatformScope ?? query?.PlatformScope;
        if (platformScope is not null && (!RoutingResolver.IsPlatformScope(platformScope) || module.FixedTenant is not null))
        {
            throw new ContractDeclarationException("invalid_routing_value", module.FixedTenant is not null
                ? $"{attribute}.PlatformScope cannot be combined with HexalithModule.FixedTenant."
                : $"{attribute}.PlatformScope '{platformScope}' must be platform: followed by a canonical lowercase scope name.");
        }

        RoutingResolution routing = RoutingResolver.Resolve(type, kind, module, part, command, query);
        var roleNames = new Dictionary<PropertyRole, string?>
        {
            [PropertyRole.AggregateId] = aggregateProperty,
            [PropertyRole.Tenant] = command?.TenantProperty ?? query?.TenantProperty,
            [PropertyRole.Correlation] = command?.CorrelationProperty,
            [PropertyRole.IdempotencyKey] = command?.IdempotencyKeyProperty,
            [PropertyRole.Actor] = command?.ActorProperty,
        };
        DerivedSchema schema = SchemaDeriver.Derive(type, options, module.IdentifierKind, kind == OperationKind.Command, roleNames);
        Func<JsonElement, string?>? accessor = AggregateIdAccessors.Create(type, options, schema.Bindings, kind);
        if (kind == OperationKind.Command && accessor is null)
        {
            throw new ContractDeclarationException("missing_routing_values",
                "The command has no aggregate identifier source; set HexalithCommand.AggregateIdProperty or implement ICommandContract.AggregateId.");
        }

        string? example = command?.Example ?? query?.Example;
        if (example is not null)
        {
            PayloadValidationResult validation = PayloadValidator.Validate(schema, example, kind == OperationKind.Command);
            if (!validation.IsValid)
            {
                // Report the most specific location, so the message names the failing member rather than only the root.
                PayloadViolation first = validation.Violations
                    .OrderByDescending(violation => violation.Path == "/" ? 0 : violation.Path.Count(character => character == '/'))
                    .ThenBy(violation => violation.Path, StringComparer.Ordinal)
                    .ThenBy(violation => violation.Message, StringComparer.Ordinal)
                    .First();
                throw new ContractDeclarationException("invalid_example",
                    $"{attribute}.Example violates the payload schema at {first.Path}: {first.Message}");
            }
        }

        bool idempotencyRequired = schema.Bindings.TryGetValue(PropertyRole.IdempotencyKey, out PropertyBinding? binding)
            && (binding.Metadata.IsRequired || !binding.Metadata.IsSetNullable);
        string description = command?.Description ?? query!.Description;
        IReadOnlyList<LintFinding> lintFindings = DescriptionLinter.Inspect(type, description, kind, options, schema);
        (string Kind, string Domain, string MessageType) primaryKey = RouteKeyMatcher.PrimaryKey(
            kind, routing.Routing.Domain, routing.Routing.WireType);
        if (!verifiedDigests.TryGetValue(primaryKey, out string? contractDigest))
        {
            (string Kind, string Domain, string MessageType)? fallbackKey = RouteKeyMatcher.ShortNameFallbackKey(
                kind, routing.Routing.Domain, routing.Routing.WireType, type);
            if (fallbackKey is not null)
            {
                verifiedDigests.TryGetValue(fallbackKey.Value, out contractDigest);
            }
        }
        var operation = new OperationDescriptor(module.Name + "." + part, kind, description,
            example, platformScope, schema, routing.Routing, accessor, aggregateConstant,
            kind == OperationKind.Query && accessor is null && aggregateConstant is null, idempotencyRequired, type, lintFindings,
            contractDigest);
        return (operation, routing.Warnings);
    }

    private static Dictionary<(string Kind, string Domain, string MessageType), string> ReadVerifiedOperationDigests(
        Assembly assembly,
        string assemblyName,
        List<CatalogDiagnostic> diagnostics)
    {
        var digests = new Dictionary<(string Kind, string Domain, string MessageType), string>();
        RouteCatalogDeclarationSourceAttribute[] sources = assembly
            .GetCustomAttributes(typeof(RouteCatalogDeclarationSourceAttribute), inherit: false)
            .OfType<RouteCatalogDeclarationSourceAttribute>().ToArray();
        if (sources.Length == 0)
        {
            return digests;
        }

        foreach (RouteCatalogDeclarationSourceAttribute source in sources)
        {
            if (source.SourceType is null)
            {
                diagnostics.Add(Diagnostic(assemblyName, "invalid_route_catalog_declaration",
                    "RouteCatalogDeclarationSource attribute does not specify a SourceType."));
                return new Dictionary<(string Kind, string Domain, string MessageType), string>();
            }

            RouteOperationContract[]? declared;
            try
            {
                PropertyInfo? property = source.SourceType.GetProperty("Operations", BindingFlags.Public | BindingFlags.Static);
                if (property is null)
                {
                    diagnostics.Add(Diagnostic(source.SourceType.FullName ?? assemblyName, "invalid_route_catalog_declaration",
                        $"RouteCatalogDeclarationSource {source.SourceType.Name} must expose a public static Operations property."));
                    return new Dictionary<(string Kind, string Domain, string MessageType), string>();
                }

                IEnumerable<RouteOperationContract>? raw = property.GetValue(null) as IEnumerable<RouteOperationContract>;
                declared = raw?.ToArray();
            }
            catch (Exception exception) when (exception is not (OperationCanceledException or OutOfMemoryException))
            {
                diagnostics.Add(Diagnostic(source.SourceType.FullName ?? assemblyName, "invalid_route_catalog_declaration",
                    "Failed to read RouteCatalogDeclarationSource.Operations."));
                return new Dictionary<(string Kind, string Domain, string MessageType), string>();
            }

            if (declared is null)
            {
                diagnostics.Add(Diagnostic(source.SourceType.FullName ?? assemblyName, "invalid_route_catalog_declaration",
                    $"RouteCatalogDeclarationSource {source.SourceType.Name}.Operations did not return RouteOperationContract entries."));
                return new Dictionary<(string Kind, string Domain, string MessageType), string>();
            }

            foreach (RouteOperationContract operation in declared)
            {
                if (operation is null)
                {
                    diagnostics.Add(Diagnostic(source.SourceType.FullName ?? assemblyName, "invalid_route_catalog_declaration",
                        "RouteCatalogDeclarationSource.Operations contains a null entry."));
                    return new Dictionary<(string Kind, string Domain, string MessageType), string>();
                }

                string computed;
                try
                {
                    computed = RouteCatalogCodec.ComputeOperationContractDigest(operation);
                }
                catch (Exception exception) when (exception is RouteCatalogValidationException or ObjectDisposedException or InvalidOperationException)
                {
                    diagnostics.Add(Diagnostic(source.SourceType.FullName ?? assemblyName, "invalid_route_catalog_declaration",
                        $"RouteOperationContract '{operation.RouteId}' failed routing catalog contract validation."));
                    return new Dictionary<(string Kind, string Domain, string MessageType), string>();
                }

                if (!string.Equals(operation.Digest, computed, StringComparison.Ordinal))
                {
                    diagnostics.Add(Diagnostic(source.SourceType.FullName ?? assemblyName, "invalid_route_catalog_declaration",
                        $"RouteOperationContract '{operation.RouteId}' digest does not match RouteCatalogCodec.ComputeOperationContractDigest."));
                    return new Dictionary<(string Kind, string Domain, string MessageType), string>();
                }

                if (!string.Equals(operation.Ingress, "public", StringComparison.Ordinal)
                    || operation.Kind is not ("command" or "query")
                    || string.IsNullOrEmpty(operation.Domain)
                    || string.IsNullOrEmpty(operation.MessageType))
                {
                    continue;
                }

                var key = (operation.Kind, operation.Domain, operation.MessageType);
                if (!digests.TryAdd(key, computed))
                {
                    diagnostics.Add(Diagnostic(source.SourceType.FullName ?? assemblyName, "invalid_route_catalog_declaration",
                        $"Duplicate public RouteOperationContract key ({operation.Kind}, {operation.Domain}, {operation.MessageType})."));
                    return new Dictionary<(string Kind, string Domain, string MessageType), string>();
                }
            }
        }

        return digests;
    }

    private static void ClearAmbiguousFallbackDigests(
        List<OperationDescriptor> operations,
        IReadOnlyDictionary<(string Kind, string Domain, string MessageType), string> verifiedDigests)
    {
        if (operations.Count < 2 || verifiedDigests.Count == 0)
        {
            return;
        }

        var primaryKeys = new HashSet<(string Kind, string Domain, string MessageType)>();
        var fallbackCounts = new Dictionary<(string Kind, string Domain, string MessageType), int>();
        foreach (OperationDescriptor op in operations)
        {
            primaryKeys.Add(RouteKeyMatcher.PrimaryKey(op.Kind, op.Routing.Domain, op.Routing.WireType));
            (string Kind, string Domain, string MessageType)? fallback = RouteKeyMatcher.ShortNameFallbackKey(
                op.Kind, op.Routing.Domain, op.Routing.WireType, op.ContractType);
            if (fallback is not null)
            {
                fallbackCounts[fallback.Value] = fallbackCounts.GetValueOrDefault(fallback.Value) + 1;
            }
        }

        for (int index = 0; index < operations.Count; index++)
        {
            OperationDescriptor op = operations[index];
            if (op.ContractDigest is null)
            {
                continue;
            }

            (string Kind, string Domain, string MessageType) primary = RouteKeyMatcher.PrimaryKey(
                op.Kind, op.Routing.Domain, op.Routing.WireType);
            if (verifiedDigests.ContainsKey(primary))
            {
                continue;
            }

            (string Kind, string Domain, string MessageType)? fallback = RouteKeyMatcher.ShortNameFallbackKey(
                op.Kind, op.Routing.Domain, op.Routing.WireType, op.ContractType);
            if (fallback is not null && (primaryKeys.Contains(fallback.Value) || fallbackCounts.GetValueOrDefault(fallback.Value) > 1))
            {
                operations[index] = op.WithoutContractDigest();
            }
        }
    }

    private static string? DescribeMarkerProblem(HexalithModuleAttribute marker)
    {
        if (!IsCanonicalPart(marker.Name))
        {
            return $"HexalithModule Name '{marker.Name}' must be lowercase ASCII kebab-case.";
        }

        if (string.IsNullOrWhiteSpace(marker.Description))
        {
            return "HexalithModule Description is empty or whitespace.";
        }

        if (marker.IdentifierKind is not (IdentifierKind.Ulid or IdentifierKind.String))
        {
            return $"HexalithModule IdentifierKind '{marker.IdentifierKind}' is not Ulid or String.";
        }

        return marker.WireTypeConvention is not (WireTypeConvention.Explicit or WireTypeConvention.FullTypeName or WireTypeConvention.KebabCase)
            ? $"HexalithModule WireTypeConvention '{marker.WireTypeConvention}' is not Explicit, FullTypeName, or KebabCase."
            : null;
    }

    private static CatalogDiagnostic Diagnostic(string? typeName, string category, string message, string severity = "error")
        => new(typeName ?? "<unknown>", category, severity, message);

    internal static bool IsCanonicalPart(string? value) => value is { Length: > 0 }
        && value[0] is >= 'a' and <= 'z' or >= '0' and <= '9'
        && value[^1] is >= 'a' and <= 'z' or >= '0' and <= '9'
        && !value.Contains("--", StringComparison.Ordinal)
        && value.All(character => character is >= 'a' and <= 'z' or >= '0' and <= '9' or '-');

}
