using System.Buffers.Text;
using System.Reflection;
using System.Text;
using System.Text.Json;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Settings;
using NSubstitute;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Helpers for building in-memory connected routing-catalog metadata clients and test JWTs in Core unit tests.</summary>
internal static class TestCatalogMetadata
{
    internal const string RootDigest = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

    /// <summary>Creates a metadata client serving all verified public operations declared by <paramref name="assemblies" />.</summary>
    internal static IGatewayCatalogMetadataClient FromAssemblies(
        IEnumerable<Assembly> assemblies,
        Func<GatewayServedOperation, GatewayServedOperation?>? transform = null)
    {
        var served = new List<GatewayServedOperation>();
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

                    var item = new GatewayServedOperation(
                        contract.RouteId,
                        contract.ContractVersion,
                        contract.Eligibility,
                        contract.Digest,
                        contract.RequestSchema,
                        contract.ResultSchema,
                        contract.Kind,
                        contract.Domain,
                        contract.MessageType);
                    if (transform is not null)
                    {
                        item = transform(item);
                    }

                    if (item is not null)
                    {
                        served.Add(item);
                    }
                }
            }
        }

        return FromOperations(served);
    }

    /// <summary>Creates a metadata client serving the given operations.</summary>
    internal static IGatewayCatalogMetadataClient FromOperations(IReadOnlyList<GatewayServedOperation> operations)
    {
        IGatewayCatalogMetadataClient client = Substitute.For<IGatewayCatalogMetadataClient>();
        var document = new GatewayCatalogMetadataDocument(3, 1, RootDigest, operations);
        client.FetchAsync(Arg.Any<CancellationToken>())
            .Returns(Task.FromResult(new GatewayCatalogMetadataResult(document, null)));
        return client;
    }

    /// <summary>Creates a structurally valid compact JWS test token with the requested <c>sub</c> claim.</summary>
    internal static string CreateJwt(string subject, string alg = "RS256")
    {
        string header = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { alg, typ = "JWT" }));
        string payload = Base64Url.EncodeToString(JsonSerializer.SerializeToUtf8Bytes(new { sub = subject }));
        return $"{header}.{payload}.test-signature";
    }

    /// <summary>Creates a <see cref="LoopbackTokenSource" /> carrying a test JWT for <paramref name="subject" />.</summary>
    internal static ITokenSource JwtTokenSource(string subject) => new LoopbackTokenSource(CreateJwt(subject));
}
