using System.Net.Http.Headers;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Settings;

namespace Hexalith.McpCli.Hosting;

/// <summary>Acquires and attaches a bearer credential from <see cref="ITokenSource" /> only to gateway requests.</summary>
internal sealed class StaticBearerTokenHandler(ITokenSource tokenSource) : DelegatingHandler
{
    /// <inheritdoc />
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        TokenAcquisitionResult acquired = await tokenSource.AcquireTokenAsync(cancellationToken).ConfigureAwait(false);
        if (acquired.Error is not null || string.IsNullOrWhiteSpace(acquired.AccessToken))
        {
            throw new TokenAcquisitionException(acquired.Error
                ?? new OperationError("unauthorized", Message: "Token source did not provide a bearer token."));
        }

        if (!TokenSourceKinds.IsValidBearerToken(acquired.AccessToken))
        {
            throw new TokenAcquisitionException(
                new OperationError("unauthorized", Message: TokenSourceKinds.InvalidBearerTokenMessage));
        }

        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", acquired.AccessToken);
        return await base.SendAsync(request, cancellationToken).ConfigureAwait(false);
    }
}
