using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Settings;

namespace Hexalith.McpCli.Core.Catalog;

/// <summary>Defines the closed set of gateway surface eligibility values.</summary>
public static class ServedEligibilityKinds
{
    /// <summary>Operation is eligible for autonomous agent execution.</summary>
    public const string AgentEligible = "agent-eligible";

    /// <summary>Operation is restricted to UI surfaces.</summary>
    public const string UiOnly = "UI-only";

    /// <summary>Operation requires interactive user confirmation.</summary>
    public const string ConfirmationRequired = "confirmation-required";

    /// <summary>Operation requires step-up authentication.</summary>
    public const string StepUp = "step-up";

    /// <summary>Determines whether the specified eligibility value is in the closed gateway set.</summary>
    /// <param name="value">The eligibility string to validate.</param>
    /// <returns><see langword="true" /> when valid; otherwise <see langword="false" />.</returns>
    public static bool IsValid(string? value)
        => value is AgentEligible or UiOnly or ConfirmationRequired or StepUp;
}

/// <summary>Defines the closed set of non-executable discovery reasons.</summary>
public static class NonExecutableReasons
{
    /// <summary>Discovery ran offline without a connected gateway fetch.</summary>
    public const string Offline = "offline";

    /// <summary>Bundled operation is not served by the connected gateway.</summary>
    public const string NotServed = "not_served";

    /// <summary>Gateway-served contract digest does not match the verified local contract digest.</summary>
    public const string DigestMismatch = "digest_mismatch";

    /// <summary>Gateway-served surface eligibility does not admit agent execution.</summary>
    public const string EligibilityDenied = "eligibility_denied";

    /// <summary>Gateway serves an operation that is absent from loaded local Contracts.</summary>
    public const string UnknownOperation = "unknown_operation";

    /// <summary>Session read-only mode blocks write command execution.</summary>
    public const string ReadOnly = "read_only";
}

/// <summary>One validated public operation entry returned by <c>GET /api/v1/routing/catalog</c>.</summary>
/// <param name="RouteId">The stable route identifier.</param>
/// <param name="ContractVersion">The serialized contract version.</param>
/// <param name="Eligibility">The gateway-served surface eligibility.</param>
/// <param name="Digest">The gateway-served schema-three operation contract digest.</param>
/// <param name="RequestSchema">The gateway-served request JSON schema object.</param>
/// <param name="ResultSchema">The gateway-served result JSON schema object.</param>
/// <param name="Kind">The operation kind (<c>command</c> or <c>query</c>).</param>
/// <param name="Domain">The owning domain name.</param>
/// <param name="MessageType">The wire message type discriminator.</param>
public sealed record GatewayServedOperation(
    string RouteId,
    string ContractVersion,
    string Eligibility,
    string Digest,
    JsonElement RequestSchema,
    JsonElement ResultSchema,
    string Kind,
    string Domain,
    string MessageType);

/// <summary>Validated root document returned by <c>GET /api/v1/routing/catalog</c>.</summary>
/// <param name="SchemaVersion">The metadata schema version (always 3).</param>
/// <param name="Generation">The positive routing catalog generation.</param>
/// <param name="RootDigest">The canonical catalog root digest.</param>
/// <param name="Operations">The served public operations.</param>
public sealed record GatewayCatalogMetadataDocument(
    int SchemaVersion,
    long Generation,
    string RootDigest,
    IReadOnlyList<GatewayServedOperation> Operations);

/// <summary>The validated gateway metadata document or a safe fail-closed error.</summary>
/// <param name="Document">The validated metadata document on success.</param>
/// <param name="Error">The safe structured error on failure.</param>
public sealed record GatewayCatalogMetadataResult(
    GatewayCatalogMetadataDocument? Document,
    OperationError? Error);

/// <summary>Fetches and strictly validates public routing catalog metadata from the bound gateway.</summary>
public interface IGatewayCatalogMetadataClient
{
    /// <summary>Fetches <c>GET /api/v1/routing/catalog</c> without cross-invocation caching.</summary>
    /// <param name="cancellationToken">Cancels the HTTP request.</param>
    /// <returns>The validated metadata document or a safe fail-closed error.</returns>
    Task<GatewayCatalogMetadataResult> FetchAsync(CancellationToken cancellationToken = default);
}

/// <summary>Bounded <c>GET /api/v1/routing/catalog</c> HTTP client enforcing the closed 4-root/9-operation schema v3 contract.</summary>
public sealed class GatewayCatalogMetadataClient : IGatewayCatalogMetadataClient
{
    /// <summary>The named <see cref="HttpClient" /> registration used by DI.</summary>
    public const string HttpClientName = "Hexalith.McpCli.GatewayCatalogMetadata";

    /// <summary>The exact relative path of the gateway routing catalog metadata endpoint.</summary>
    public const string EndpointPath = "api/v1/routing/catalog";

    /// <summary>The inclusive byte cap for metadata responses (4 MiB).</summary>
    public const int MaximumByteLength = RouteCatalogCodec.MaximumByteLength;

    // These are the committed v3 producer bounds in EventStore's RouteCatalogValidator.
    private const long MaximumGeneration = 9_007_199_254_740_991;
    private const int MaximumOperationCount = 4096;
    private static readonly TimeSpan MaximumRequestDuration = TimeSpan.FromSeconds(30);
    private static readonly UTF8Encoding StrictUtf8 = new(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true);

    private static readonly string[] ExpectedRootFields = ["generation", "operations", "rootDigest", "schemaVersion"];

    private static readonly string[] ExpectedOperationFields =
    [
        "contractVersion",
        "digest",
        "domain",
        "eligibility",
        "kind",
        "messageType",
        "requestSchema",
        "resultSchema",
        "routeId",
    ];

    private static readonly JsonDocumentOptions ParseOptions = new()
    {
        AllowDuplicateProperties = false,
        MaxDepth = 32,
    };

    private readonly HttpClient? _httpClient;
    private readonly IHttpClientFactory? _httpClientFactory;

    /// <summary>Initializes a metadata client using a direct <see cref="HttpClient" /> instance.</summary>
    /// <param name="httpClient">The configured gateway HTTP client.</param>
    public GatewayCatalogMetadataClient(HttpClient httpClient)
        => _httpClient = httpClient ?? throw new ArgumentNullException(nameof(httpClient));

    /// <summary>Initializes a metadata client backed by <see cref="IHttpClientFactory" />.</summary>
    /// <param name="httpClientFactory">The HTTP client factory providing the named gateway metadata client.</param>
    public GatewayCatalogMetadataClient(IHttpClientFactory httpClientFactory)
        => _httpClientFactory = httpClientFactory ?? throw new ArgumentNullException(nameof(httpClientFactory));

    /// <inheritdoc />
    public async Task<GatewayCatalogMetadataResult> FetchAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using HttpClient? ephemeralClient = _httpClientFactory?.CreateClient(HttpClientName);
            HttpClient client = ephemeralClient ?? _httpClient!;

            // ResponseHeadersRead ends HttpClient's own timeout when headers arrive.
            // Use one linked deadline across the request, body reads, and validation.
            TimeSpan timeout = client.Timeout == Timeout.InfiniteTimeSpan || client.Timeout > MaximumRequestDuration
                ? MaximumRequestDuration
                : client.Timeout;
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            deadline.CancelAfter(timeout);
            CancellationToken requestToken = deadline.Token;

            using var request = new HttpRequestMessage(HttpMethod.Get, EndpointPath);
            request.Headers.CacheControl = new CacheControlHeaderValue { NoStore = true };
            request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));

            using HttpResponseMessage response = await client
                .SendAsync(request, HttpCompletionOption.ResponseHeadersRead, requestToken)
                .ConfigureAwait(false);
            requestToken.ThrowIfCancellationRequested();

            if (response.StatusCode is HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden)
            {
                return Error("unauthorized", "The gateway rejected authentication or authorization for routing catalog metadata.");
            }

            if (response.StatusCode != HttpStatusCode.OK)
            {
                return Error("gateway_unavailable", "The gateway routing catalog metadata endpoint is unavailable.");
            }

            if (response.Content.Headers.ContentLength is > MaximumByteLength)
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata exceeds the 4 MiB limit.");
            }

            Stream stream = await response.Content.ReadAsStreamAsync(requestToken).ConfigureAwait(false);
            await using var streamLifetime = stream.ConfigureAwait(false);
            byte[]? bytes = await ReadBoundedAsync(stream, requestToken).ConfigureAwait(false);
            requestToken.ThrowIfCancellationRequested();
            if (bytes is null)
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata exceeds the 4 MiB limit.");
            }

            if (bytes.Length == 0)
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata response was empty.");
            }

            GatewayCatalogMetadataResult parsed = ParseAndValidate(bytes, requestToken);
            requestToken.ThrowIfCancellationRequested();
            return parsed;
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (TokenAcquisitionException exception)
        {
            return new GatewayCatalogMetadataResult(null, exception.Error);
        }
        catch (Exception exception) when (exception is HttpRequestException or OperationCanceledException or IOException)
        {
            return Error("gateway_unavailable", "The gateway routing catalog metadata endpoint could not be reached.");
        }
    }

    /// <summary>Parses and validates raw UTF-8 metadata bytes against the closed v3 contract.</summary>
    /// <param name="bytes">The raw UTF-8 JSON bytes.</param>
    /// <returns>The validated metadata document or an <c>invalid_metadata</c> error.</returns>
    public static GatewayCatalogMetadataResult ParseAndValidate(ReadOnlyMemory<byte> bytes)
        => ParseAndValidate(bytes, CancellationToken.None);

    private static GatewayCatalogMetadataResult ParseAndValidate(ReadOnlyMemory<byte> bytes, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (bytes.Length is 0 or > MaximumByteLength)
        {
            return Error("invalid_metadata", "Gateway routing catalog metadata exceeds the bounded size contract.");
        }

        try
        {
            // JsonDocument defers decoding strings and property names, including those in owner schemas.
            _ = StrictUtf8.GetCharCount(bytes.Span);
            cancellationToken.ThrowIfCancellationRequested();
            using JsonDocument document = JsonDocument.Parse(bytes, ParseOptions);
            cancellationToken.ThrowIfCancellationRequested();
            JsonElement root = document.RootElement;
            if (!HasExactFields(root, ExpectedRootFields))
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata has an unexpected root field inventory.");
            }

            JsonElement schemaVersionElement = root.GetProperty("schemaVersion");
            if (!TryGetExactInt32(schemaVersionElement, out int schemaVersion) || schemaVersion != 3)
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata requires schemaVersion 3.");
            }

            JsonElement generationElement = root.GetProperty("generation");
            if (!TryGetExactInt64(generationElement, out long generation) || generation is <= 0 or > MaximumGeneration)
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata requires a generation within the supported positive integer range.");
            }

            if (!TryGetDigest(root.GetProperty("rootDigest"), out string rootDigest))
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata requires a valid SHA-256 rootDigest.");
            }

            JsonElement operationsElement = root.GetProperty("operations");
            if (operationsElement.ValueKind != JsonValueKind.Array)
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata requires an operations array.");
            }

            int operationCount = operationsElement.GetArrayLength();
            if (operationCount > MaximumOperationCount)
            {
                return Error("invalid_metadata", "Gateway routing catalog metadata exceeds the maximum operation count.");
            }

            var operations = new List<GatewayServedOperation>(operationCount);
            var seenRouteIds = new HashSet<string>(StringComparer.Ordinal);
            // Commands and queries share EventStore's public message identity namespace.
            var seenKeys = new HashSet<(string Domain, string MessageType)>();
            foreach (JsonElement item in operationsElement.EnumerateArray())
            {
                cancellationToken.ThrowIfCancellationRequested();
                if (!HasExactFields(item, ExpectedOperationFields))
                {
                    return Error("invalid_metadata", "Gateway routing catalog metadata operation has an unexpected field inventory.");
                }

                if (!TryGetNonEmptyString(item.GetProperty("routeId"), out string routeId)
                    || !TryGetNonEmptyString(item.GetProperty("contractVersion"), out string contractVersion)
                    || !TryGetNonEmptyString(item.GetProperty("eligibility"), out string eligibility)
                    || !ServedEligibilityKinds.IsValid(eligibility)
                    || !TryGetDigest(item.GetProperty("digest"), out string digest)
                    || !TryGetNonEmptyString(item.GetProperty("kind"), out string kind)
                    || kind is not ("command" or "query")
                    || !TryGetNonEmptyString(item.GetProperty("domain"), out string domain)
                    || !TryGetNonEmptyString(item.GetProperty("messageType"), out string messageType))
                {
                    return Error("invalid_metadata", "Gateway routing catalog metadata contains an invalid operation entry.");
                }

                JsonElement requestSchema = item.GetProperty("requestSchema");
                JsonElement resultSchema = item.GetProperty("resultSchema");
                if (requestSchema.ValueKind != JsonValueKind.Object || resultSchema.ValueKind != JsonValueKind.Object)
                {
                    return Error("invalid_metadata", "Gateway routing catalog metadata schemas must be JSON objects.");
                }

                if (!seenRouteIds.Add(routeId) || !seenKeys.Add((domain, messageType)))
                {
                    return Error("invalid_metadata", "Gateway routing catalog metadata contains duplicate operation identities.");
                }

                ValidateSchemaText(requestSchema, cancellationToken);
                ValidateSchemaText(resultSchema, cancellationToken);
                JsonElement clonedRequestSchema = requestSchema.Clone();
                JsonElement clonedResultSchema = resultSchema.Clone();
                string computedDigest;
                try
                {
                    // The owner codec validates the wire domain and discriminator, independently
                    // of the stricter kebab-case names used by McpCli's display catalog.
                    computedDigest = RouteCatalogCodec.ComputeOperationContractDigest(
                        new RouteOperationContract(
                            routeId,
                            contractVersion,
                            "public",
                            eligibility,
                            clonedRequestSchema,
                            clonedResultSchema,
                            digest,
                            kind,
                            domain,
                            messageType));
                }
                catch (RouteCatalogValidationException)
                {
                    return Error("invalid_metadata", "Gateway routing catalog metadata operation failed contract validation.");
                }

                cancellationToken.ThrowIfCancellationRequested();
                if (!string.Equals(computedDigest, digest, StringComparison.Ordinal))
                {
                    return Error("invalid_metadata", "Gateway routing catalog metadata operation digest does not match its served fields.");
                }

                operations.Add(new GatewayServedOperation(
                    routeId,
                    contractVersion,
                    eligibility,
                    digest,
                    clonedRequestSchema,
                    clonedResultSchema,
                    kind,
                    domain,
                    messageType));
            }

            cancellationToken.ThrowIfCancellationRequested();
            return new GatewayCatalogMetadataResult(
                new GatewayCatalogMetadataDocument(schemaVersion, generation, rootDigest, Array.AsReadOnly(operations.ToArray())),
                null);
        }
        catch (Exception exception) when (exception is JsonException or DecoderFallbackException or InvalidOperationException)
        {
            return Error("invalid_metadata", "Gateway routing catalog metadata is malformed JSON.");
        }
    }

    private static async Task<byte[]?> ReadBoundedAsync(Stream stream, CancellationToken cancellationToken)
    {
        using var buffer = new MemoryStream();
        byte[] block = new byte[8192];
        while (true)
        {
            int readSize = Math.Min(block.Length, MaximumByteLength - (int)buffer.Length + 1);
            int read = await stream.ReadAsync(block.AsMemory(0, readSize), cancellationToken).ConfigureAwait(false);
            if (read == 0)
            {
                break;
            }

            if (buffer.Length + read > MaximumByteLength)
            {
                return null;
            }

            buffer.Write(block.AsSpan(0, read));
        }

        return buffer.ToArray();
    }

    private static void ValidateSchemaText(JsonElement element, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        switch (element.ValueKind)
        {
            case JsonValueKind.Object:
                foreach (JsonProperty property in element.EnumerateObject())
                {
                    _ = property.Name;
                    ValidateSchemaText(property.Value, cancellationToken);
                }

                break;
            case JsonValueKind.Array:
                foreach (JsonElement item in element.EnumerateArray())
                {
                    ValidateSchemaText(item, cancellationToken);
                }

                break;
            case JsonValueKind.String:
                _ = element.GetString();
                break;
        }
    }

    private static bool HasExactFields(JsonElement value, IReadOnlyList<string> expectedSorted)
    {
        if (value.ValueKind != JsonValueKind.Object)
        {
            return false;
        }

        string[] actual = value.EnumerateObject().Select(property => property.Name).Order(StringComparer.Ordinal).ToArray();
        return actual.SequenceEqual(expectedSorted, StringComparer.Ordinal);
    }

    private static bool TryGetExactInt32(JsonElement element, out int value)
    {
        value = 0;
        if (element.ValueKind != JsonValueKind.Number || !element.TryGetInt32(out value))
        {
            return false;
        }

        string raw = element.GetRawText();
        return !raw.Contains('.', StringComparison.Ordinal)
            && !raw.Contains('e', StringComparison.OrdinalIgnoreCase);
    }

    private static bool TryGetExactInt64(JsonElement element, out long value)
    {
        value = 0;
        if (element.ValueKind != JsonValueKind.Number || !element.TryGetInt64(out value))
        {
            return false;
        }

        string raw = element.GetRawText();
        return !raw.Contains('.', StringComparison.Ordinal)
            && !raw.Contains('e', StringComparison.OrdinalIgnoreCase);
    }

    private static bool TryGetNonEmptyString(JsonElement element, out string value)
    {
        value = string.Empty;
        if (element.ValueKind != JsonValueKind.String)
        {
            return false;
        }

        string? raw = element.GetString();
        if (string.IsNullOrWhiteSpace(raw))
        {
            return false;
        }

        value = raw;
        return true;
    }

    private static bool TryGetDigest(JsonElement element, out string value)
    {
        value = string.Empty;
        if (element.ValueKind != JsonValueKind.String)
        {
            return false;
        }

        string? raw = element.GetString();
        if (raw is not { Length: 64 } || !raw.All(character => character is (>= '0' and <= '9') or (>= 'a' and <= 'f')))
        {
            return false;
        }

        value = raw;
        return true;
    }

    private static GatewayCatalogMetadataResult Error(string code, string message)
        => new(null, new OperationError(code, Message: message));
}
