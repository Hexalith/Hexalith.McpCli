using System.Collections.Concurrent;
using System.Text;
using Hexalith.McpCli.Cli.Tests;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Counts real head requests while forwarding their exact credential and body to the private Gateway.</summary>
internal sealed class LiveGatewayForwarder : IAsyncDisposable
{
    private RequestPairBarrier? _pairBarrier;
    private readonly HttpClient _http;
    private readonly ScriptedGateway _gateway;
    private readonly ConcurrentQueue<(GatewayRequest Request, int Status, string Body, string? MediaType)> _responses = new();

    /// <summary>Starts a test-owned loopback forwarder at the discovered Gateway endpoint.</summary>
    internal LiveGatewayForwarder(Uri endpoint)
    {
        _http = new HttpClient { BaseAddress = endpoint, Timeout = TimeSpan.FromSeconds(35) };
        _gateway = new ScriptedGateway(ForwardAsync);
    }

    /// <summary>Gets the head's loopback URL.</summary>
    internal string Url => _gateway.Url;

    /// <summary>Gets all requests, including any request a removed local guard would allow.</summary>
    internal IReadOnlyList<GatewayRequest> Requests => _gateway.Requests;

    /// <summary>Gets captured POST command/query submission requests.</summary>
    internal IReadOnlyList<GatewayRequest> PostRequests => _gateway.PostRequests;

    /// <summary>Gets completed real Gateway responses.</summary>
    internal IReadOnlyList<(GatewayRequest Request, int Status, string Body, string? MediaType)> Responses => [.. _responses];

    /// <summary>Gets completed real Gateway responses for POST command/query submissions.</summary>
    internal IReadOnlyList<(GatewayRequest Request, int Status, string Body)> PostResponses
        => [.. _responses.Where(entry => string.Equals(entry.Request.Method, "POST", StringComparison.OrdinalIgnoreCase))
            .Select(entry => (entry.Request, entry.Status, entry.Body))];

    /// <summary>Holds both next requests at a bounded barrier before either reaches the Gateway.</summary>
    internal Task CaptureConcurrentPairAsync(TimeSpan timeout)
    {
        var barrier = new RequestPairBarrier(timeout);
        if (Interlocked.CompareExchange(ref _pairBarrier, barrier, null) is not null)
            throw new InvalidOperationException("A concurrent request pair is already pending.");
        return barrier.Ready;
    }

    /// <inheritdoc />
    public async ValueTask DisposeAsync()
    {
        await _gateway.DisposeAsync();
        _http.Dispose();
    }

    private async Task<byte[]> ForwardAsync(GatewayRequest captured)
    {
        bool isPost = string.Equals(captured.Method, "POST", StringComparison.OrdinalIgnoreCase);
        if (isPost)
        {
            RequestPairBarrier? barrier = Volatile.Read(ref _pairBarrier);
            if (barrier is not null)
            {
                if (Interlocked.Increment(ref barrier.Arrivals) == 2)
                {
                    barrier.Captured.TrySetResult();
                    Interlocked.CompareExchange(ref _pairBarrier, null, barrier);
                }
                try { await barrier.Ready; }
                catch (TimeoutException error) { throw new IOException("The concurrent request pair did not arrive before its deadline.", error); }
            }
        }
        using var request = new HttpRequestMessage(new HttpMethod(captured.Method), captured.Path);
        if (isPost)
        {
            request.Content = new StringContent(captured.Body, Encoding.UTF8, "application/json");
        }
        foreach (string header in new[] { "Authorization", "X-Tenant-Id", "X-User-Id" })
            if (captured.Headers.TryGetValue(header, out string? value))
                request.Headers.TryAddWithoutValidation(header, value);
        using HttpResponseMessage response = await _http.SendAsync(request, TestContext.Current.CancellationToken);
        string body = await response.Content.ReadAsStringAsync(TestContext.Current.CancellationToken);
        _responses.Enqueue((captured, (int)response.StatusCode, body, response.Content.Headers.ContentType?.MediaType));
        return ScriptedGateway.Response((int)response.StatusCode, response.ReasonPhrase ?? "Gateway response",
            response.Content.Headers.ContentType?.ToString(), body);
    }
}
