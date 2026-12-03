using System.Reflection;
using Hexalith.McpCli.Core;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Mcp;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Logging.Console;

namespace Hexalith.McpCli.Hosting;

/// <summary>Builds the shared process container for CLI and MCP verbs.</summary>
internal static class HostFactory
{
    /// <summary>Resolves one settings snapshot and builds the single host for a CLI invocation.</summary>
    /// <param name="input">The explicit command-line settings.</param>
    /// <param name="profileStore">The private mcpcli profile store.</param>
    /// <param name="error">The source-specific resolution error, when resolution fails.</param>
    /// <param name="mcp">Whether to register the MCP stdio server.</param>
    /// <param name="manifest">The lazy Contracts assembly manifest.</param>
    /// <param name="readEnvironment">The environment reader, or the process environment by default.</param>
    /// <param name="presentationOnly">
    /// Whether to resolve only presentation settings, ignoring profile selection and never reading the profile store.
    /// </param>
    /// <param name="configureServices">Optional service overrides applied before the host is built.</param>
    /// <param name="deferNonAsciiTenantValidation">Whether a CLI operation defers validation of a whitespace-only non-ASCII tenant to execution. MCP hosts always defer it.</param>
    /// <returns>The invocation host, or <see langword="null" /> when settings resolution fails.</returns>
    internal static IHost? Create(
        SettingsInput input,
        ProfileStore profileStore,
        out OperationError? error,
        bool mcp = false,
        Func<IReadOnlyList<Assembly>>? manifest = null,
        Func<string, string?>? readEnvironment = null,
        bool presentationOnly = false,
        Action<IServiceCollection>? configureServices = null,
        bool deferNonAsciiTenantValidation = false)
    {
        var bootstrap = new SettingsBootstrap(profileStore, readEnvironment);
        SettingsResolution resolved = presentationOnly
            ? bootstrap.ResolvePresentation(input)
            : bootstrap.Resolve(input, deferNonAsciiTenantValidation || mcp);
        error = resolved.Error;
        return resolved.Settings is null ? null : CreateHost(resolved.Settings, mcp, manifest, configureServices);
    }

    private static IHost CreateHost(ResolvedSettings settings, bool mcp,
        Func<IReadOnlyList<Assembly>>? manifest, Action<IServiceCollection>? configureServices)
    {
        // An empty builder keeps content-root appsettings files and unrelated environment variables out of every verb.
        HostApplicationBuilder builder = Host.CreateEmptyApplicationBuilder(new HostApplicationBuilderSettings());
        builder.Logging.ClearProviders();
        builder.Logging.AddConsole(options =>
        {
            options.LogToStandardErrorThreshold = LogLevel.Trace;
            options.FormatterName = ConsoleFormatterNames.Simple;
        });
        // Stderr is the diagnostic channel; ANSI colors break the parsed console-log contract.
        builder.Logging.AddSimpleConsole(options => options.ColorBehavior = LoggerColorBehavior.Disabled);
        _ = builder.Services.AddMcpCliCore(settings, manifest ?? ManifestLoader.Load, gateway =>
        {
            // The default client loggers write failure exceptions, which can quote downstream response content, to stderr.
            // Run both diagnostic handlers after token acquisition so a local refusal has no Gateway diagnostics.
            string category = "System.Net.Http.HttpClient." + gateway.Name;
            _ = gateway.RemoveAllLoggers()
                .AddLogger(services => new GatewayPipelineHttpLogger(services.GetRequiredService<ILoggerFactory>()
                    .CreateLogger(category + ".LogicalHandler")))
                .AddLogger(services => new GatewayHandlerHttpLogger(services.GetRequiredService<ILoggerFactory>()
                    .CreateLogger(category + ".ClientHandler")));
            if (settings.Gateway is not null && settings.TokenSource is not null)
            {
                bool useProxy = !SettingsResolver.IsLoopbackTokenAllowed(settings.Gateway);
                _ = gateway.ConfigurePrimaryHttpMessageHandler(() => new SocketsHttpHandler
                {
                    AllowAutoRedirect = false,
                    UseProxy = useProxy,
                });

                _ = gateway.AddHttpMessageHandler(services =>
                    new StaticBearerTokenHandler(services.GetRequiredService<ITokenSource>()));
            }
        });
        if (mcp)
        {
            _ = builder.Services.AddMcpCliMcpServer(settings);
        }

        configureServices?.Invoke(builder.Services);
        return builder.Build();
    }
}
