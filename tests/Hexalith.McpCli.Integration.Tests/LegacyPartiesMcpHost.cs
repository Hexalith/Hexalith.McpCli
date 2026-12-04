using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;

using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;

namespace Hexalith.McpCli.Integration.Tests;

/// <summary>Launches the sealed owner MCP binary, never a stand-in for the legacy tool.</summary>
internal sealed class LegacyPartiesMcpHost(Process child, Task stdout, Task stderr, Uri endpoint, string sourceCommit, string executableSha256) : IAsyncDisposable
{
    /// <summary>The source revision selected by native preparation.</summary>
    internal string SourceCommit => sourceCommit;

    /// <summary>The hash of the DLL launched by this run.</summary>
    internal string ExecutableSha256 => executableSha256;

    /// <summary>Starts the real HTTP MCP process with the shared live Gateway as its only downstream.</summary>
    internal static async Task<LegacyPartiesMcpHost> StartAsync(string gateway, CancellationToken cancellationToken)
    {
        if (Environment.GetEnvironmentVariable("MCPCLI_ISOLATED_TOPOLOGY") != "1")
            throw new InvalidOperationException("The real legacy host is restricted to the private qualification topology.");
        string receipt = Environment.GetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES")
            ?? throw new InvalidDataException("The legacy Parties host requires a prepared source fixture receipt.");
        byte[] receiptBytes = await File.ReadAllBytesAsync(receipt, cancellationToken);
        if (Hash(receiptBytes) != Environment.GetEnvironmentVariable("MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256"))
            throw new InvalidDataException("The source fixture receipt changed before launching the legacy Parties host.");
        using JsonDocument document = JsonDocument.Parse(receiptBytes, new JsonDocumentOptions { AllowDuplicateProperties = false });
        JsonElement proof = document.RootElement;
        Assert.Equal("prepared", proof.GetProperty("result").GetString());
        JsonElement entry = proof.GetProperty("modules").GetProperty("Hexalith.Parties");
        string root = entry.GetProperty("path").GetString()!;
        Assert.True(Path.IsPathFullyQualified(root));
        const string output = "src/Hexalith.Parties.Mcp/bin/Release/net11.0/Hexalith.Parties.Mcp";
        string assembly = Path.Combine(root, output + ".dll");
        JsonElement files = entry.GetProperty("files");
        foreach (string suffix in new[] { ".dll", ".deps.json", ".runtimeconfig.json" })
        {
            string path = Path.Combine(root, output + suffix);
            Assert.Null(new FileInfo(path).LinkTarget);
            Assert.Equal(files.GetProperty(output + suffix).GetString(), Hash(await File.ReadAllBytesAsync(path, cancellationToken)));
        }

        var start = new ProcessStartInfo("dotnet")
        {
            RedirectStandardOutput = true, RedirectStandardError = true, WorkingDirectory = Path.GetDirectoryName(assembly)!,
        };
        start.ArgumentList.Add(assembly);
        start.Environment["ASPNETCORE_URLS"] = "http://127.0.0.1:0";
        start.Environment["ASPNETCORE_ENVIRONMENT"] = "Production";
        start.Environment["DOTNET_ENVIRONMENT"] = "Production";
        start.Environment["Logging__LogLevel__Microsoft.Hosting.Lifetime"] = "Information";
        start.Environment["Parties__Mcp__EventStoreGatewayBaseUrl"] = gateway;
        start.Environment.Remove("OTEL_EXPORTER_OTLP_ENDPOINT");
        Process child = Process.Start(start) ?? throw new InvalidOperationException("Unable to start the sealed Parties MCP host.");
        Task stderr = child.StandardError.BaseStream.CopyToAsync(Stream.Null, cancellationToken);
        using var ready = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        ready.CancelAfter(TimeSpan.FromSeconds(35));
        try
        {
            const string listening = "Now listening on: ";
            while (await child.StandardOutput.ReadLineAsync(ready.Token) is { } line)
            {
                int index = line.IndexOf(listening, StringComparison.Ordinal);
                if (index < 0) continue;
                var endpoint = new Uri(line[(index + listening.Length)..].Trim());
                Assert.True(endpoint.IsLoopback && endpoint.Scheme == "http" && endpoint.Port > 0);
                return new LegacyPartiesMcpHost(child, child.StandardOutput.BaseStream.CopyToAsync(Stream.Null, cancellationToken),
                    stderr, endpoint, entry.GetProperty("commit").GetString()!, files.GetProperty(output + ".dll").GetString()!);
            }
            throw new InvalidOperationException("The real legacy Parties MCP host exited without a private listening endpoint.");
        }
        catch
        {
            await StopAsync(child);
            await stderr;
            child.Dispose();
            throw;
        }
    }

    /// <summary>Invokes a real legacy tool with its tenant and forwarded signed identity.</summary>
    internal async Task<JsonElement> CallAsync(string tool, IReadOnlyDictionary<string, object?> arguments,
        string tenant, string user, string token, CancellationToken cancellationToken)
    {
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        deadline.CancelAfter(TimeSpan.FromSeconds(45));
        var options = new HttpClientTransportOptions
        {
            Endpoint = endpoint,
            TransportMode = HttpTransportMode.StreamableHttp,
            EnableStandaloneGetStream = false,
            AdditionalHeaders = new Dictionary<string, string>
            {
                ["Authorization"] = "Bearer " + token,
                ["X-Tenant-Id"] = tenant,
                ["X-User-Id"] = user,
            },
        };
        using var http = new HttpClient(new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false });
        await using McpClient client = await McpClient.CreateAsync(new HttpClientTransport(options, http), cancellationToken: deadline.Token);
        CallToolResult result = await client.CallToolAsync(tool, arguments, cancellationToken: deadline.Token);
        if (result.StructuredContent is { } structured) return structured;
        TextContentBlock content = Assert.IsType<TextContentBlock>(Assert.Single(result.Content));
        using JsonDocument parsed = JsonDocument.Parse(content.Text);
        return parsed.RootElement.Clone();
    }

    /// <inheritdoc/>
    public async ValueTask DisposeAsync()
    {
        try
        {
            await StopAsync(child);
            await Task.WhenAll(stdout, stderr);
        }
        finally { child.Dispose(); }
    }

    private static async Task StopAsync(Process process)
    {
        if (!process.HasExited) process.Kill(entireProcessTree: true);
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        await process.WaitForExitAsync(deadline.Token);
    }

    private static string Hash(byte[] bytes) => Convert.ToHexStringLower(SHA256.HashData(bytes));
}
