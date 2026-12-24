using System.Buffers.Text;
using System.Collections.Concurrent;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Hosting;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>
/// Serves exact scripted HTTP/1.1 response bytes on a loopback socket and captures every request, so a test controls
/// reason phrases, content types, malformed bodies and invalid header lines that an HTTP listener cannot emit.
/// </summary>
internal sealed class ScriptedGateway : IAsyncDisposable
{
    private readonly TcpListener _listener = new(IPAddress.Loopback, 0);
    private readonly CancellationTokenSource _stop = new();
    private readonly ConcurrentQueue<GatewayRequest> _requests = new();
    private readonly Func<GatewayRequest, Task<byte[]>> _respond;
    private readonly List<Task> _connections = [];
    private readonly Task _accepting;

    /// <summary>Starts a gateway that answers every request with the bytes chosen by <paramref name="respond" />.</summary>
    /// <param name="respond">Builds the complete raw response for one captured request.</param>
    internal ScriptedGateway(Func<GatewayRequest, byte[]> respond)
        : this(request => Task.FromResult(respond(request)))
    {
    }

    /// <summary>Starts a capturing gateway with an asynchronous response provider.</summary>
    /// <param name="respond">Builds the raw response after asynchronous forwarding or inspection.</param>
    internal ScriptedGateway(Func<GatewayRequest, Task<byte[]>> respond)
    {
        _respond = respond;
        _listener.Start();
        Url = $"http://127.0.0.1:{((IPEndPoint)_listener.LocalEndpoint).Port}/";
        _accepting = AcceptAsync();
    }

    /// <summary>Gets the loopback gateway base URL.</summary>
    internal string Url { get; }

    /// <summary>Gets the requests captured so far, in arrival order.</summary>
    internal IReadOnlyList<GatewayRequest> Requests => [.. _requests];

    /// <summary>Gets the captured POST command/query submission requests, in arrival order.</summary>
    internal IReadOnlyList<GatewayRequest> PostRequests => [.. _requests.Where(r => r.Method == "POST")];

    /// <summary>Gets the captured GET routing-catalog metadata requests, in arrival order.</summary>
    internal IReadOnlyList<GatewayRequest> MetadataRequests
        => [.. _requests.Where(r => r.Method == "GET" && r.Path == "/api/v1/routing/catalog")];

    private static readonly Lazy<string> LazyDefaultCatalogJson = new(() => BuildCatalogJson(LoadDefaultCatalogAssemblies()));

    /// <summary>Gets a valid v3 routing catalog document covering all fixture and enrolled test assemblies.</summary>
    internal static string DefaultCatalogJson => LazyDefaultCatalogJson.Value;

    /// <summary>Wraps a command/query responder to serve <c>GET /api/v1/routing/catalog</c> with a valid v3 document.</summary>
    internal static Func<GatewayRequest, byte[]> WithCatalog(Func<GatewayRequest, byte[]> respond, string? catalogJson = null)
        => request => request.Method == "GET" && request.Path == "/api/v1/routing/catalog"
            ? Response(200, "OK", "application/json", catalogJson ?? DefaultCatalogJson)
            : respond(request);

    /// <summary>Wraps an async command/query responder to serve <c>GET /api/v1/routing/catalog</c> with a valid v3 document.</summary>
    internal static Func<GatewayRequest, Task<byte[]>> WithCatalogAsync(
        Func<GatewayRequest, Task<byte[]>> respond,
        string? catalogJson = null)
        => request => request.Method == "GET" && request.Path == "/api/v1/routing/catalog"
            ? Task.FromResult(Response(200, "OK", "application/json", catalogJson ?? DefaultCatalogJson))
            : respond(request);

    /// <summary>Builds a valid v3 <c>GET /api/v1/routing/catalog</c> JSON document from assemblies carrying <see cref="RouteCatalogDeclarationSourceAttribute" />.</summary>
    internal static string BuildCatalogJson(
        IEnumerable<Assembly> assemblies,
        Func<RouteOperationContract, RouteOperationContract?>? transform = null)
    {
        var seenRouteIds = new HashSet<string>(StringComparer.Ordinal);
        var operations = new List<object>();
        foreach (Assembly assembly in assemblies)
        {
            foreach (RouteCatalogDeclarationSourceAttribute attribute in assembly
                .GetCustomAttributes(typeof(RouteCatalogDeclarationSourceAttribute), inherit: false)
                .OfType<RouteCatalogDeclarationSourceAttribute>())
            {
                if (attribute.SourceType?.GetProperty("Operations", BindingFlags.Public | BindingFlags.Static)?.GetValue(null)
                    is not IEnumerable<RouteOperationContract> contracts)
                {
                    continue;
                }

                foreach (RouteOperationContract contract in contracts)
                {
                    if (!string.Equals(contract.Ingress, "public", StringComparison.Ordinal)
                        || contract.Kind is not ("command" or "query")
                        || string.IsNullOrEmpty(contract.Domain)
                        || string.IsNullOrEmpty(contract.MessageType))
                    {
                        continue;
                    }

                    RouteOperationContract? current = transform is null ? contract : transform(contract);
                    if (current is null || !seenRouteIds.Add(current.RouteId))
                    {
                        continue;
                    }

                    operations.Add(new
                    {
                        routeId = current.RouteId,
                        contractVersion = current.ContractVersion,
                        eligibility = current.Eligibility,
                        digest = current.Digest,
                        requestSchema = current.RequestSchema,
                        resultSchema = current.ResultSchema,
                        kind = current.Kind,
                        domain = current.Domain,
                        messageType = current.MessageType,
                    });
                }
            }
        }

        return JsonSerializer.Serialize(new
        {
            schemaVersion = 3,
            generation = 1,
            rootDigest = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
            operations,
        });
    }

    /// <summary>Creates a structurally valid compact JWS test token with the requested <c>sub</c> claim.</summary>
    internal static string CreateTestJwt(string subject, string alg = "RS256")
    {
        string header = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { alg, typ = "JWT" }));
        string payload = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { sub = subject }));
        return $"{header}.{payload}.cli-test-sig";
    }

    private static IReadOnlyList<Assembly> LoadDefaultCatalogAssemblies()
    {
        var assemblies = new List<Assembly>();
        string[] names =
        [
            "Hexalith.McpCli.Sample.Contracts",
            "Catalog.Routing.Contracts",
            "Catalog.String.Contracts",
            "Catalog.Lint.Contracts",
        ];
        foreach (string name in names)
        {
            try
            {
                assemblies.Add(Assembly.Load(new AssemblyName(name)));
            }
            catch (FileNotFoundException)
            {
            }
        }

        // Bind published Contracts to the host Abstractions before inspecting their attributes.
        assemblies.AddRange(ManifestLoader.Load());
        return assemblies;
    }

    /// <summary>Builds a complete HTTP/1.1 response that closes its connection.</summary>
    /// <param name="status">The status code on the status line.</param>
    /// <param name="reason">The reason phrase on the status line.</param>
    /// <param name="contentType">The content type, or <see langword="null" /> for none.</param>
    /// <param name="body">The UTF-8 response body.</param>
    /// <param name="rawHeaderLines">Additional raw header lines written verbatim before the content headers.</param>
    /// <returns>The response bytes.</returns>
    internal static byte[] Response(int status, string reason, string? contentType, string body, params string[] rawHeaderLines)
    {
        byte[] content = Encoding.UTF8.GetBytes(body);
        var head = new StringBuilder($"HTTP/1.1 {status} {reason}\r\n");
        foreach (string line in rawHeaderLines)
        {
            head.Append(line).Append("\r\n");
        }

        if (contentType is not null)
        {
            head.Append("Content-Type: ").Append(contentType).Append("\r\n");
        }

        head.Append("Content-Length: ").Append(content.Length).Append("\r\nConnection: close\r\n\r\n");
        return [.. Encoding.ASCII.GetBytes(head.ToString()), .. content];
    }

    /// <summary>Builds a 202 command acceptance that echoes the submitted identifiers.</summary>
    /// <param name="request">The captured command request.</param>
    /// <returns>The response bytes.</returns>
    internal static byte[] AcceptCommand(GatewayRequest request)
    {
        using var document = System.Text.Json.JsonDocument.Parse(request.Body);
        string body = System.Text.Json.JsonSerializer.Serialize(new
        {
            correlationId = document.RootElement.GetProperty("correlationId").GetString(),
            messageId = document.RootElement.GetProperty("messageId").GetString(),
        });
        return Response(202, "Accepted", "application/json", body);
    }

    /// <inheritdoc />
    public async ValueTask DisposeAsync()
    {
        await _stop.CancelAsync();
        _listener.Stop();
        try
        {
            await _accepting;
        }
        catch (Exception exception) when (exception is OperationCanceledException or SocketException or ObjectDisposedException)
        {
        }

        try
        {
            await Task.WhenAll(_connections);
        }
        finally
        {
            _stop.Dispose();
        }
    }

    private async Task AcceptAsync()
    {
        while (!_stop.IsCancellationRequested)
        {
            TcpClient client = await _listener.AcceptTcpClientAsync(_stop.Token);
            _connections.Add(Task.Run(() => ServeAsync(client)));
        }
    }

    private async Task ServeAsync(TcpClient client)
    {
        using (client)
        {
            try
            {
                NetworkStream stream = client.GetStream();
                GatewayRequest? request = await ReadRequestAsync(stream, _stop.Token);
                if (request is null)
                {
                    return;
                }

                _requests.Enqueue(request);
                await stream.WriteAsync(await _respond(request), _stop.Token);
                await stream.FlushAsync(_stop.Token);
                client.Client.Shutdown(SocketShutdown.Send);
            }
            catch (Exception exception) when (exception is IOException or SocketException or OperationCanceledException
                or ObjectDisposedException)
            {
            }
        }
    }

    private static async Task<GatewayRequest?> ReadRequestAsync(NetworkStream stream, CancellationToken cancellationToken)
    {
        var buffer = new List<byte>();
        byte[] chunk = new byte[4096];
        int headerEnd;
        while ((headerEnd = IndexOf(buffer, "\r\n\r\n"u8)) < 0)
        {
            int read = await stream.ReadAsync(chunk, cancellationToken);
            if (read == 0)
            {
                return null;
            }

            buffer.AddRange(chunk.AsSpan(0, read));
        }

        string[] lines = Encoding.ASCII.GetString([.. buffer.GetRange(0, headerEnd)]).Split("\r\n");
        string[] requestLine = lines[0].Split(' ');
        var headers = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (string line in lines.Skip(1))
        {
            int colon = line.IndexOf(':', StringComparison.Ordinal);
            headers[line[..colon].Trim()] = line[(colon + 1)..].Trim();
        }

        List<byte> remainder = buffer.GetRange(headerEnd + 4, buffer.Count - headerEnd - 4);
        byte[] body;
        if (headers.TryGetValue("Content-Length", out string? length))
        {
            body = await ReadExactAsync(stream, remainder, int.Parse(length, System.Globalization.CultureInfo.InvariantCulture),
                cancellationToken);
        }
        else if (headers.TryGetValue("Transfer-Encoding", out string? encoding) && encoding.Contains("chunked", StringComparison.OrdinalIgnoreCase))
        {
            body = await ReadChunkedAsync(stream, remainder, cancellationToken);
        }
        else
        {
            body = [];
        }

        return new GatewayRequest(requestLine[0], requestLine[1], headers, Encoding.UTF8.GetString(body));
    }

    private static async Task<byte[]> ReadExactAsync(NetworkStream stream, List<byte> buffer, int count,
        CancellationToken cancellationToken)
    {
        byte[] chunk = new byte[4096];
        while (buffer.Count < count)
        {
            int read = await stream.ReadAsync(chunk, cancellationToken);
            if (read == 0)
            {
                throw new IOException("The request body ended early.");
            }

            buffer.AddRange(chunk.AsSpan(0, read));
        }

        return [.. buffer.GetRange(0, count)];
    }

    private static async Task<byte[]> ReadChunkedAsync(NetworkStream stream, List<byte> buffer, CancellationToken cancellationToken)
    {
        var body = new List<byte>();
        while (true)
        {
            int lineEnd;
            while ((lineEnd = IndexOf(buffer, "\r\n"u8)) < 0)
            {
                await FillAsync(stream, buffer, cancellationToken);
            }

            string sizeText = Encoding.ASCII.GetString([.. buffer.GetRange(0, lineEnd)]).Split(';')[0].Trim();
            int size = int.Parse(sizeText, System.Globalization.NumberStyles.HexNumber, System.Globalization.CultureInfo.InvariantCulture);
            buffer.RemoveRange(0, lineEnd + 2);
            while (buffer.Count < size + 2)
            {
                await FillAsync(stream, buffer, cancellationToken);
            }

            if (size == 0)
            {
                return [.. body];
            }

            body.AddRange(buffer.GetRange(0, size));
            buffer.RemoveRange(0, size + 2);
        }
    }

    private static async Task FillAsync(NetworkStream stream, List<byte> buffer, CancellationToken cancellationToken)
    {
        byte[] chunk = new byte[4096];
        int read = await stream.ReadAsync(chunk, cancellationToken);
        if (read == 0)
        {
            throw new IOException("The chunked request body ended early.");
        }

        buffer.AddRange(chunk.AsSpan(0, read));
    }

    private static int IndexOf(List<byte> buffer, ReadOnlySpan<byte> pattern)
    {
        for (int index = 0; index + pattern.Length <= buffer.Count; index++)
        {
            bool match = true;
            for (int offset = 0; offset < pattern.Length && match; offset++)
            {
                match = buffer[index + offset] == pattern[offset];
            }

            if (match)
            {
                return index;
            }
        }

        return -1;
    }
}
