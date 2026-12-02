using System.Reflection;
using Hexalith.EventStore.Client.Registration;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Settings;
using Microsoft.Extensions.DependencyInjection;

namespace Hexalith.McpCli.Core;

/// <summary>Registers the shared Catalog, metadata client, executor, settings, and gateway clients.</summary>
public static class McpCliCoreServiceCollectionExtensions
{
    /// <summary>Adds Core services without building or scanning the Catalog during registration.</summary>
    /// <param name="services">The process service collection.</param>
    /// <param name="settings">The already resolved settings snapshot.</param>
    /// <param name="manifest">The generated Contracts assembly manifest loader.</param>
    /// <param name="configureGateway">The hosting adapter's authentication and logging handler configuration.</param>
    /// <returns>The service collection.</returns>
    public static IServiceCollection AddMcpCliCore(
        this IServiceCollection services,
        ResolvedSettings settings,
        Func<IReadOnlyList<Assembly>> manifest,
        Action<IHttpClientBuilder> configureGateway)
    {
        ArgumentNullException.ThrowIfNull(services);
        ArgumentNullException.ThrowIfNull(settings);
        ArgumentNullException.ThrowIfNull(manifest);
        ArgumentNullException.ThrowIfNull(configureGateway);

        services.AddSingleton(settings);
        ITokenSource? tokenSource = TokenSourceFactory.Create(settings);
        if (tokenSource is not null)
        {
            services.AddSingleton(tokenSource);
        }

        services.AddSingleton(new ExecutionAvailability(settings.ReadOnly, settings.Gateway is not null));
        services.AddSingleton(new EnvelopeContext(settings.Tenant,
            settings.AllowTenantOverride, settings.AllowedExtensions));
        services.AddSingleton(serviceProvider => new CatalogProvider(manifest,
            serviceProvider.GetRequiredService<Microsoft.Extensions.Logging.ILogger<CatalogProvider>>()));
        services.AddSingleton<ICatalog>(serviceProvider => new CatalogService(
            serviceProvider.GetRequiredService<CatalogProvider>(),
            serviceProvider.GetRequiredService<ExecutionAvailability>(),
            settings.Strict,
            serviceProvider.GetService<IGatewayCatalogMetadataClient>()));
        services.AddSingleton<IOperationExecutor>(serviceProvider => new OperationExecutor(
            serviceProvider.GetRequiredService<CatalogProvider>(),
            serviceProvider.GetRequiredService<ExecutionAvailability>(),
            serviceProvider.GetRequiredService<Hexalith.EventStore.Client.Gateway.IEventStoreGatewayClient>(),
            settings.Strict,
            serviceProvider.GetService<IGatewayCatalogMetadataClient>(),
            serviceProvider.GetService<ITokenSource>()));

        Uri? normalizedGateway = NormalizeBaseAddress(settings.Gateway);
        IHttpClientBuilder gatewayBuilder = services.AddEventStoreGatewayClient(options => options.BaseAddress = normalizedGateway);
        gatewayBuilder.AddHttpMessageHandler(() => new GatewayResponseStatusHandler());
        configureGateway(gatewayBuilder);

        IHttpClientBuilder metadataBuilder = services.AddHttpClient(
            GatewayCatalogMetadataClient.HttpClientName,
            client => client.BaseAddress = normalizedGateway);
        configureGateway(metadataBuilder);
        services.AddSingleton<IGatewayCatalogMetadataClient>(serviceProvider =>
            new GatewayCatalogMetadataClient(serviceProvider.GetRequiredService<IHttpClientFactory>()));
        return services;
    }

    private static Uri? NormalizeBaseAddress(Uri? gateway)
    {
        if (gateway is null)
        {
            return null;
        }

        string absolute = gateway.AbsoluteUri;
        return absolute.EndsWith('/') ? gateway : new Uri(absolute + "/", UriKind.Absolute);
    }
}
