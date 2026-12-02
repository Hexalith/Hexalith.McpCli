using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using ByteAether.Ulid;
using Hexalith.EventStore.Client.Gateway;
using Hexalith.EventStore.Contracts.Commands;
using Hexalith.EventStore.Contracts.Queries;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Schema;
using Hexalith.McpCli.Core.Settings;

namespace Hexalith.McpCli.Core.Execution;

/// <summary>Validates and submits one declared operation through the EventStore gateway.</summary>
public sealed class OperationExecutor(
    CatalogProvider provider,
    ExecutionAvailability availability,
    IEventStoreGatewayClient gateway,
    bool strict,
    IGatewayCatalogMetadataClient? metadataClient = null,
    ITokenSource? tokenSource = null) : IOperationExecutor
{
    private const string TenantPatternMessage = "The tenant does not match the Gateway tenant pattern.";
    private const string MissingJwtSubjectMessage = "The operation requires an authenticated JWT bearer token with a non-empty 'sub' claim.";
    private static readonly JsonDocumentOptions ParseOptions = new() { AllowDuplicateProperties = false };

    /// <inheritdoc />
    public async Task<OperationOutcome> ExecuteAsync(
        OperationCall call,
        EnvelopeContext context,
        CancellationToken cancellationToken = default,
        Func<CancellationToken, Task<OperationError?>>? beforeSubmit = null)
    {
        ArgumentNullException.ThrowIfNull(call);
        ArgumentNullException.ThrowIfNull(context);
        try
        {
            cancellationToken.ThrowIfCancellationRequested();
            return await ExecuteCoreAsync(call, context, cancellationToken, beforeSubmit).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (TokenAcquisitionException exception)
        {
            return new OperationOutcome(null, exception.Error);
        }
        catch (EventStoreGatewayException exception)
        {
            return new OperationOutcome(null, OperationError.FromGateway(exception));
        }
        catch (Exception)
        {
            return new OperationOutcome(null, new OperationError("internal_error", Message: "Operation execution failed."));
        }
    }

    private async Task<OperationOutcome> ExecuteCoreAsync(
        OperationCall call,
        EnvelopeContext context,
        CancellationToken cancellationToken,
        Func<CancellationToken, Task<OperationError?>>? beforeSubmit)
    {
        CatalogAccess access = provider.Get(strict);
        if (access.Catalog is null)
        {
            return new OperationOutcome(null, new OperationError(access.ErrorCode ?? "internal_error",
                Message: access.Message ?? "Catalog access failed."));
        }

        (ModuleDescriptor Module, OperationDescriptor Operation) selected = access.Catalog.Modules
            .SelectMany(module => module.Operations.Select(operation => (Module: module, Operation: operation)))
            .FirstOrDefault(item => string.Equals(item.Operation.Name, call.Operation, StringComparison.Ordinal));
        if (selected.Operation is null)
        {
            return new OperationOutcome(null, CatalogService.UnknownOperationError(access.Catalog, call.Operation));
        }

        (ModuleDescriptor module, OperationDescriptor operation) = selected;
        bool isCommand = call is SendCommandArguments;
        if ((isCommand && operation.Kind != OperationKind.Command)
            || (call is RunQueryArguments && operation.Kind != OperationKind.Query))
        {
            return Fail(call, "/operation", "The call kind does not match the declared operation kind.");
        }

        if (call is not (SendCommandArguments or RunQueryArguments))
        {
            return Fail(call, "/operation", "The operation call kind is unsupported.");
        }

        string? unavailable = availability.ReasonFor(operation.Kind);
        if (unavailable is not null)
        {
            return new OperationOutcome(null, new OperationError(unavailable,
                Message: unavailable == "read_only" ? "Command submission is disabled in read-only mode." : "Gateway URL is not configured."));
        }

        JsonElement raw;
        try
        {
            using JsonDocument document = JsonDocument.Parse(call.Payload, ParseOptions);
            raw = document.RootElement.Clone();
        }
        catch (Exception exception) when (exception is JsonException or ArgumentException)
        {
            return Fail(call, "/", "The payload must be valid JSON without duplicate properties.");
        }

        JsonNode? payload = JsonNode.Parse(raw.GetRawText());
        JsonNode? prefill = payload?.DeepClone();
        if (prefill is JsonObject prefillObject)
        {
            foreach (string member in operation.EnvelopeFilledProperties)
            {
                prefillObject.Remove(member);
            }
        }

        PayloadValidationResult prefillValidation = PayloadValidator.Validate(operation.Schema, ToElement(prefill), isCommand);
        if (!prefillValidation.IsValid)
        {
            return Fail(call, prefillValidation.Violations);
        }

        string? tenant = ResolveTenant(module, operation, call.Tenant, context, out PayloadViolation? tenantViolation);
        if (tenantViolation is not null)
        {
            return Fail(call, tenantViolation);
        }

        if (tenant == "system" && module.FixedTenant is null)
        {
            return Fail(call, "/tenant", "The public tenant 'system' is reserved.");
        }

        if (operation.PlatformScope is null && !RoutingResolver.IsTenantDomain(tenant))
        {
            return Fail(call, "/tenant", tenant is null
                ? "A tenant is required for this operation."
                : TenantPatternMessage);
        }

        if (operation.PropertyBindings.TryGetValue(PropertyRole.Tenant, out PropertyBinding? tenantBinding)
            && !RawMatches(raw, tenantBinding, tenant!))
        {
            return Fail(call, tenantBinding.Pointer, "The payload tenant disagrees with the resolved tenant.");
        }

        string? messageId = null;
        string? correlationId = null;
        string? idempotencyKey = null;
        Dictionary<string, string>? extensions = null;
        if (call is SendCommandArguments command)
        {
            messageId = Ulid.New().ToString();
            correlationId = command.CorrelationId ?? messageId;
            idempotencyKey = command.IdempotencyKey;
            if (!IsCanonicalUlid(correlationId))
            {
                return Fail(call, "/correlationId", "The correlation identifier must be a canonical uppercase ULID.");
            }

            if (idempotencyKey is not null && !IsCanonicalUlid(idempotencyKey))
            {
                return Fail(call, "/idempotencyKey", "The idempotency key must be a canonical uppercase ULID.");
            }

            if (operation.IdempotencyKeyRequired && idempotencyKey is null)
            {
                return Fail(call, "/idempotencyKey", "This operation requires a caller-supplied idempotency key.");
            }

            if (operation.PropertyBindings.TryGetValue(PropertyRole.IdempotencyKey, out PropertyBinding? keyBinding)
                && RawHasNonNull(raw, keyBinding)
                && idempotencyKey is null)
            {
                return Fail(call, "/idempotencyKey", "A payload idempotency key requires a caller-supplied key.");
            }

            // One extra entry proves the map exceeds the limit without copying the rest of it.
            extensions = command.Extensions is null
                ? null
                : new Dictionary<string, string>(command.Extensions.Take(ExtensionValidator.MaxEntries + 1), StringComparer.Ordinal);
            if (extensions is { Count: 0 })
            {
                extensions = null;
            }

            IReadOnlyList<PayloadViolation> extensionViolations = ExtensionValidator.Validate(extensions, context.AllowedExtensions);
            if (extensionViolations.Count > 0)
            {
                return Fail(call, extensionViolations);
            }
        }
        else if (call is RunQueryArguments query)
        {
            PayloadViolation? pagingViolation = ValidateQueryArguments(query);
            if (pagingViolation is not null)
            {
                return Fail(call, pagingViolation);
            }
        }

        bool requiresActor = operation.PropertyBindings.TryGetValue(PropertyRole.Actor, out PropertyBinding? actorBinding);
        JsonElement rebuilt = default;
        string? aggregateId = null;
        if (payload is JsonObject prefillPayload)
        {
            Fill(prefillPayload, operation, PropertyRole.Tenant, tenant);
            Fill(prefillPayload, operation, PropertyRole.Correlation, correlationId);
            Fill(prefillPayload, operation, PropertyRole.IdempotencyKey, idempotencyKey);
        }

        if (!requiresActor)
        {
            OperationOutcome? nonActorValidationFailure = FinalizePayloadAndAggregateId(
                call, module, operation, payload, isCommand, out rebuilt, out aggregateId);
            if (nonActorValidationFailure is not null)
            {
                return nonActorValidationFailure;
            }
        }
        else
        {
            if (raw.ValueKind == JsonValueKind.Object
                && raw.TryGetProperty(actorBinding!.SerializedName, out JsonElement rawActor)
                && rawActor.ValueKind != JsonValueKind.String)
            {
                return Fail(call, actorBinding.Pointer, "The payload actor must be a string.");
            }

            // Probe aggregateId before output preflight or metadata GET using a non-empty placeholder actor on a clone
            // so computed-envelope commands with [JsonRequired] Actor can resolve their aggregate identifier locally.
            JsonNode? preflightProbe = payload?.DeepClone();
            if (preflightProbe is JsonObject probeObject)
            {
                Fill(probeObject, operation, PropertyRole.Actor, "a");
            }

            OperationOutcome? preflightAggregateFailure = ValidateAggregateId(
                call, module, operation, ToElement(preflightProbe), out aggregateId);
            if (preflightAggregateFailure is not null)
            {
                return preflightAggregateFailure;
            }
        }

        cancellationToken.ThrowIfCancellationRequested();
        if (beforeSubmit is not null)
        {
            OperationError? preflightError = await beforeSubmit(cancellationToken).ConfigureAwait(false);
            cancellationToken.ThrowIfCancellationRequested();
            if (preflightError is not null)
            {
                return new OperationOutcome(null, preflightError);
            }
        }

        OperationError? metadataPreflightError = await EvaluateConnectedPreflightAsync(
            access.Catalog, operation, cancellationToken).ConfigureAwait(false);
        cancellationToken.ThrowIfCancellationRequested();
        if (metadataPreflightError is not null)
        {
            return new OperationOutcome(null, metadataPreflightError);
        }

        string? boundAccessToken = null;
        if (requiresActor)
        {
            (string? actor, string? accessToken, OperationError? actorError) = await ResolveActorFromTokenAsync(cancellationToken).ConfigureAwait(false);
            cancellationToken.ThrowIfCancellationRequested();
            if (actorError is not null)
            {
                return new OperationOutcome(null, actorError);
            }

            if (!RawMatches(raw, actorBinding!, actor!))
            {
                return Fail(call, actorBinding!.Pointer, "The payload actor disagrees with the authenticated token subject.");
            }

            if (payload is JsonObject actorPayload)
            {
                Fill(actorPayload, operation, PropertyRole.Actor, actor);
            }

            OperationOutcome? actorValidationFailure = FinalizePayloadAndAggregateId(
                call, module, operation, payload, isCommand, out rebuilt, out aggregateId);
            if (actorValidationFailure is not null)
            {
                return actorValidationFailure;
            }

            boundAccessToken = accessToken;
        }

        if (call is SendCommandArguments)
        {
            var request = new SubmitCommandRequest(messageId!, tenant!, operation.Routing.Domain, aggregateId!,
                operation.Routing.WireType, rebuilt, correlationId,
                extensions, idempotencyKey);
            using IDisposable? boundTokenScope = boundAccessToken is not null ? BoundBearerTokenScope.Bind(boundAccessToken) : null;
            (SubmitCommandResponse response, int? status) = await GatewayResponseStatusHandler
                .CaptureAsync(() => gateway.SubmitCommandAsync(request, cancellationToken)).ConfigureAwait(false);
            if (response.MessageId is { } acknowledgedId && !IsCanonicalUlid(acknowledgedId))
            {
                return InvalidGatewayResponse(status,
                    "The Gateway returned an invalid command message ID. The command may have succeeded.", correlationId);
            }

            return new OperationOutcome(new CommandResult(operation.Name, response.MessageId ?? messageId!,
                correlationId!, tenant!, aggregateId!, "accepted", idempotencyKey, response.ResultPayload), null);
        }

        var run = (RunQueryArguments)call;
        // Preserve the descriptor's wire selector; receiver admission remains the Gateway's responsibility.
        var queryRequest = new SubmitQueryRequest(tenant!, operation.Routing.Domain, aggregateId!, operation.Routing.WireType,
            operation.Routing.ProjectionType, rebuilt.ValueKind == JsonValueKind.Null ? null : rebuilt,
            run.EntityId, operation.Routing.ProjectionActorType)
        {
            Paging = run.PageSize is not null || run.Offset is not null || run.Cursor is not null
                ? new QueryPagingOptions(run.PageSize, run.Offset, run.Cursor) : null,
        };
        (EventStoreQueryResult result, int? queryStatus) = await GatewayResponseStatusHandler
            .CaptureAsync(() => gateway.SubmitQueryAsync(queryRequest, cancellationToken: cancellationToken))
            .ConfigureAwait(false);
        QueryPagingMetadata? paging = result.Metadata?.Paging;
        if (paging is not null
            && (paging.PageSize <= 0 || paging.Offset < 0 || paging.TotalCount < 0 || paging.NextCursor is ""))
        {
            return InvalidGatewayResponse(queryStatus, "The Gateway returned invalid query paging metadata.");
        }

        return new OperationOutcome(new QueryResult(operation.Name, tenant!, result.Payload,
            paging is null ? null : new QueryPagingDocument(paging.PageSize, paging.Offset, paging.NextCursor,
                paging.TotalCount, paging.HasMore)), null);
    }

    private async Task<OperationError?> EvaluateConnectedPreflightAsync(
        CatalogSnapshot catalog,
        OperationDescriptor operation,
        CancellationToken cancellationToken)
    {
        if (metadataClient is null)
        {
            return new OperationError("gateway_unavailable",
                Message: "No gateway catalog metadata client is configured for connected execution.");
        }

        GatewayCatalogMetadataResult metadata = await metadataClient.FetchAsync(cancellationToken).ConfigureAwait(false);
        if (metadata.Error is not null || metadata.Document is null)
        {
            return metadata.Error ?? new OperationError("invalid_metadata",
                Message: "Gateway routing catalog metadata was empty.");
        }

        (GatewayServedOperation? served, bool ambiguous) = RouteKeyMatcher.MatchServed(
            catalog, operation, metadata.Document.Operations);
        if (ambiguous)
        {
            return new OperationError(NonExecutableReasons.DigestMismatch,
                Message: $"Operation '{operation.Name}' shares an ambiguous local route key and cannot be verified against the connected gateway.");
        }

        if (served is null)
        {
            return new OperationError(NonExecutableReasons.NotServed,
                Message: $"Operation '{operation.Name}' is not served by the connected gateway.");
        }

        OperationExecutability executability = availability.EvaluateConnected(
            operation.Kind,
            hasLocalContract: true,
            operation.ContractDigest,
            served);
        if (executability.Executable)
        {
            return null;
        }

        return executability.NonExecutableReason switch
        {
            NonExecutableReasons.EligibilityDenied => new OperationError(NonExecutableReasons.EligibilityDenied,
                Message: $"Operation '{operation.Name}' is not agent-eligible (gateway eligibility: '{executability.ServedEligibility}')."),
            NonExecutableReasons.DigestMismatch => new OperationError(NonExecutableReasons.DigestMismatch,
                Message: $"Operation '{operation.Name}' contract digest does not match the connected gateway."),
            NonExecutableReasons.ReadOnly => new OperationError(NonExecutableReasons.ReadOnly,
                Message: "Command submission is disabled in read-only mode."),
            _ => new OperationError("internal_error",
                Message: $"Operation '{operation.Name}' is not executable on the connected gateway."),
        };
    }

    private async Task<(string? Actor, string? AccessToken, OperationError? Error)> ResolveActorFromTokenAsync(CancellationToken cancellationToken)
    {
        if (tokenSource is null)
        {
            return (null, null, new OperationError("unauthorized", Message: MissingJwtSubjectMessage));
        }

        TokenAcquisitionResult tokenResult = await tokenSource.AcquireTokenAsync(cancellationToken).ConfigureAwait(false);
        if (tokenResult.Error is not null)
        {
            return (null, null, tokenResult.Error);
        }

        if (!JwtSubjectExtractor.TryExtractSubject(tokenResult.AccessToken, out string? subject))
        {
            return (null, null, new OperationError("unauthorized", Message: MissingJwtSubjectMessage));
        }

        return (subject, tokenResult.AccessToken, null);
    }

    private static OperationOutcome? FinalizePayloadAndAggregateId(
        OperationCall call,
        ModuleDescriptor module,
        OperationDescriptor operation,
        JsonNode? payload,
        bool isCommand,
        out JsonElement rebuilt,
        out string? aggregateId)
    {
        rebuilt = ToElement(payload);
        aggregateId = null;
        PayloadValidationResult finalValidation = PayloadValidator.Validate(operation.Schema, rebuilt, isCommand);
        if (!finalValidation.IsValid)
        {
            return Fail(call, finalValidation.Violations);
        }

        return ValidateAggregateId(call, module, operation, rebuilt, out aggregateId);
    }

    private static OperationOutcome? ValidateAggregateId(
        OperationCall call,
        ModuleDescriptor module,
        OperationDescriptor operation,
        JsonElement element,
        out string? aggregateId)
    {
        aggregateId = null;
        string? accessorId = operation.AggregateIdAccessor?.Invoke(element);
        if (call.AggregateId is not null && accessorId is not null
            && !string.Equals(call.AggregateId, accessorId, StringComparison.Ordinal))
        {
            return Fail(call, "/aggregateId", "The explicit aggregate identifier disagrees with the payload.");
        }

        aggregateId = call.AggregateId ?? accessorId ?? operation.AggregateIdConstant;
        if (!IsAggregateIdForModule(aggregateId, module.IdentifierKind))
        {
            string path = call.AggregateId is null && accessorId is not null
                && operation.PropertyBindings.TryGetValue(PropertyRole.AggregateId, out PropertyBinding? binding)
                    ? binding.Pointer : "/aggregateId";
            return Fail(call, path, "The aggregate identifier does not match the module and Gateway rules.");
        }

        return null;
    }

    private static void Fill(JsonObject payload, OperationDescriptor operation, PropertyRole role, string? value)
    {
        if (!operation.PropertyBindings.TryGetValue(role, out PropertyBinding? binding))
        {
            return;
        }

        if (value is null)
        {
            payload.Remove(binding.SerializedName);
        }
        else
        {
            payload[binding.SerializedName] = value;
        }
    }

    private static bool RawMatches(JsonElement raw, PropertyBinding binding, string expected)
        => raw.ValueKind != JsonValueKind.Object
            || !raw.TryGetProperty(binding.SerializedName, out JsonElement supplied)
            || supplied.ValueKind == JsonValueKind.String && string.Equals(supplied.GetString(), expected, StringComparison.Ordinal);

    private static bool RawHasNonNull(JsonElement raw, PropertyBinding binding)
        => raw.ValueKind == JsonValueKind.Object
            && raw.TryGetProperty(binding.SerializedName, out JsonElement supplied)
            && supplied.ValueKind != JsonValueKind.Null;

    private static string? ResolveTenant(ModuleDescriptor module, OperationDescriptor operation, string? perCall,
        EnvelopeContext context, out PayloadViolation? violation)
    {
        violation = null;
        if (operation.PlatformScope is not null)
        {
            if (perCall is not null && !string.Equals(perCall, operation.PlatformScope, StringComparison.Ordinal))
            {
                violation = new PayloadViolation("/tenant", "The per-call tenant disagrees with the operation's platform scope.");
            }

            return operation.PlatformScope;
        }

        if (module.FixedTenant is not null)
        {
            if (perCall is not null && !string.Equals(perCall, module.FixedTenant, StringComparison.Ordinal))
            {
                violation = new PayloadViolation("/tenant", "The per-call tenant disagrees with the module's fixed tenant.");
            }

            return module.FixedTenant;
        }

        if (!Ascii.IsValid(context.Tenant.AsSpan()) || !Ascii.IsValid(perCall.AsSpan()))
        {
            violation = new PayloadViolation("/tenant", TenantPatternMessage);
            return null;
        }

        string? session = context.Tenant?.ToLowerInvariant();
        perCall = perCall?.ToLowerInvariant();
        if (session is not null && perCall is not null
            && !context.AllowTenantOverride && !string.Equals(perCall, session, StringComparison.Ordinal))
        {
            violation = new PayloadViolation("/tenant", "Per-call tenant override is disabled.");
            return null;
        }

        return perCall is not null && (session is null || context.AllowTenantOverride) ? perCall : session;
    }

    private static OperationOutcome InvalidGatewayResponse(int? status, string detail, string? correlationId = null)
    {
        if (status is int httpStatus)
        {
            throw new EventStoreGatewayException(httpStatus, "Invalid Gateway response", detail: detail,
                correlationId: correlationId);
        }

        return new OperationOutcome(null, new OperationError("internal_error", Message: detail));
    }

    private static PayloadViolation? ValidateQueryArguments(RunQueryArguments query)
    {
        if (query.PageSize is < 1 or > 200)
        {
            return new PayloadViolation("/pageSize", "Page size must be between 1 and 200.");
        }

        if (query.Offset is < 0)
        {
            return new PayloadViolation("/offset", "Offset cannot be negative.");
        }

        if (query.Cursor is { Length: > 4096 })
        {
            return new PayloadViolation("/cursor", "Cursor must be at most 4096 characters.");
        }

        if (!string.IsNullOrWhiteSpace(query.Cursor) && query.Offset is not null)
        {
            return new PayloadViolation("/cursor", "Cursor cannot be combined with offset.");
        }

        if (query.EntityId is not null && !RoutingResolver.IsAggregateId(query.EntityId))
        {
            return new PayloadViolation("/entityId", "Entity identifier does not match the Gateway pattern.");
        }

        return null;
    }

    private static JsonElement ToElement(JsonNode? node)
    {
        using JsonDocument document = JsonDocument.Parse(node?.ToJsonString() ?? "null");
        return document.RootElement.Clone();
    }

    /// <summary>Checks the aggregate identifier against the Gateway grammar and declared module identifier kind.</summary>
    internal static bool IsAggregateIdForModule(string? value, IdentifierKind identifierKind)
        => value is not null && RoutingResolver.IsAggregateId(value)
            && (identifierKind != IdentifierKind.Ulid || IsCanonicalUlid(value));

    internal static bool IsCanonicalUlid(string value)
        => Ulid.TryParse(value, provider: null, out Ulid parsed)
            && string.Equals(value, parsed.ToString(), StringComparison.Ordinal);

    private static OperationOutcome Fail(OperationCall call, string path, string message)
        => Fail(call, [new PayloadViolation(path, message)]);

    private static OperationOutcome Fail(OperationCall call, PayloadViolation violation)
        => Fail(call, [violation]);

    private static OperationOutcome Fail(OperationCall call, IReadOnlyList<PayloadViolation> violations)
        => new(null, new OperationError("validation_failed", Operation: call.Operation, Violations: violations));
}
