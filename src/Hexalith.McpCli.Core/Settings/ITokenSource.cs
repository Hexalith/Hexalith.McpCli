using System.Text;
using System.Text.Json.Serialization;
using Hexalith.McpCli.Core.Execution;

namespace Hexalith.McpCli.Core.Settings;

/// <summary>Defines the closed set of supported token source identifiers.</summary>
public static class TokenSourceKinds
{
    /// <summary>Acquires a bearer token from the captured EVENTSTORE_TOKEN environment variable.</summary>
    public const string BearerEnv = "bearer-env";

    /// <summary>Acquires a bearer token from redirected standard input.</summary>
    public const string BearerStdin = "bearer-stdin";

    /// <summary>Uses a loopback-only plaintext bearer token from the bound connection source.</summary>
    public const string LoopbackToken = "loopback-token";

    /// <summary>Uses interactive OIDC PKCE with OS credential storage (reserved for Slice 2).</summary>
    public const string Oidc = "oidc";

    /// <summary>Maximum allowed bearer token length in characters.</summary>
    public const int MaximumTokenLength = 16_384;

    /// <summary>Safe error message describing the visible-ASCII bearer token contract.</summary>
    public const string InvalidBearerTokenMessage =
        "Bearer tokens must contain 1 to 16384 visible ASCII characters without whitespace or control characters.";

    /// <summary>Determines whether the specified token source identifier is supported.</summary>
    /// <param name="value">The token source string to validate.</param>
    /// <returns><see langword="true" /> when supported; otherwise <see langword="false" />.</returns>
    public static bool IsValid(string? value)
        => value is BearerEnv or BearerStdin or LoopbackToken or Oidc;

    /// <summary>Determines whether a bearer token contains only bounded visible ASCII characters.</summary>
    /// <param name="value">The bearer token candidate to validate.</param>
    /// <returns><see langword="true" /> when valid; otherwise <see langword="false" />.</returns>
    public static bool IsValidBearerToken(string? value)
        => value is { Length: > 0 and <= MaximumTokenLength }
            && value.All(character => character is >= '!' and <= '~');
}

/// <summary>Represents the outcome of acquiring a bearer access token.</summary>
/// <param name="AccessToken">The acquired bearer token on success, never serialized.</param>
/// <param name="Error">The safe structured error on failure.</param>
public sealed record TokenAcquisitionResult(
    [property: JsonIgnore] string? AccessToken,
    OperationError? Error = null)
{
    /// <summary>Formats the result without exposing any bearer token.</summary>
    /// <returns>A redacted diagnostic representation.</returns>
    public override string ToString()
        => $"{nameof(TokenAcquisitionResult)} {{ AccessToken = {ProfileStore.MaskToken(AccessToken)}, Error = {Error?.Code} }}";
}

/// <summary>Signals a structured token-acquisition failure without exposing credential material.</summary>
/// <param name="error">The safe public error describing why token acquisition failed.</param>
public sealed class TokenAcquisitionException(OperationError error)
    : InvalidOperationException((error ?? throw new ArgumentNullException(nameof(error))).Message ?? error.Code)
{
    /// <summary>Gets the safe public error for the failed token acquisition.</summary>
    public OperationError Error { get; } = error;
}

/// <summary>Acquires bearer access tokens for the process's atomically bound gateway connection.</summary>
public interface ITokenSource
{
    /// <summary>Gets the declared token source kind.</summary>
    string Kind { get; }

    /// <summary>Acquires a bearer token for the bound gateway, issuer, and audience.</summary>
    /// <param name="cancellationToken">Cancels asynchronous token acquisition.</param>
    /// <returns>The token or a safe structured error.</returns>
    ValueTask<TokenAcquisitionResult> AcquireTokenAsync(CancellationToken cancellationToken = default);
}

/// <summary>Supplies a loopback-only token captured during atomic settings resolution.</summary>
/// <param name="token">The resolved loopback bearer token.</param>
public sealed class LoopbackTokenSource(string? token) : ITokenSource
{
    /// <inheritdoc />
    public string Kind => TokenSourceKinds.LoopbackToken;

    /// <inheritdoc />
    public ValueTask<TokenAcquisitionResult> AcquireTokenAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (string.IsNullOrWhiteSpace(token))
        {
            return ValueTask.FromResult(new TokenAcquisitionResult(null,
                new OperationError("unauthorized", Message: "No loopback bearer token is available for the bound connection.")));
        }

        return TokenSourceKinds.IsValidBearerToken(token)
            ? ValueTask.FromResult(new TokenAcquisitionResult(token))
            : ValueTask.FromResult(new TokenAcquisitionResult(null,
                new OperationError("unauthorized", Message: TokenSourceKinds.InvalidBearerTokenMessage)));
    }
}

/// <summary>Supplies a bearer token from the captured EVENTSTORE_TOKEN environment variable.</summary>
/// <param name="token">The captured environment bearer token, or null when unset.</param>
public sealed class BearerEnvTokenSource(string? token) : ITokenSource
{
    /// <inheritdoc />
    public string Kind => TokenSourceKinds.BearerEnv;

    /// <inheritdoc />
    public ValueTask<TokenAcquisitionResult> AcquireTokenAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (string.IsNullOrWhiteSpace(token))
        {
            return ValueTask.FromResult(new TokenAcquisitionResult(null,
                new OperationError("unauthorized", Message: "Token source bearer-env requires a non-empty EVENTSTORE_TOKEN environment variable.")));
        }

        return TokenSourceKinds.IsValidBearerToken(token)
            ? ValueTask.FromResult(new TokenAcquisitionResult(token))
            : ValueTask.FromResult(new TokenAcquisitionResult(null,
                new OperationError("unauthorized", Message: TokenSourceKinds.InvalidBearerTokenMessage)));
    }
}

/// <summary>Acquires a bearer token once per invocation from redirected standard input.</summary>
/// <param name="readLineAsync">Reads a single token line from stdin without echoing or persisting it.</param>
public sealed class BearerStdinTokenSource(Func<CancellationToken, Task<string>>? readLineAsync = null) : ITokenSource
{
    private const string InvalidStdinTokenMessage =
        "Token source bearer-stdin requires one nonempty line of visible ASCII characters on stdin.";

    private readonly Func<CancellationToken, Task<string>> _readLineAsync = readLineAsync ?? ReadDefaultStdinAsync;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private string? _acquired;

    /// <inheritdoc />
    public string Kind => TokenSourceKinds.BearerStdin;

    /// <inheritdoc />
    public async ValueTask<TokenAcquisitionResult> AcquireTokenAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (_acquired is not null)
        {
            return new TokenAcquisitionResult(_acquired);
        }

        await _gate.WaitAsync(cancellationToken).ConfigureAwait(false);
        try
        {
            if (_acquired is not null)
            {
                return new TokenAcquisitionResult(_acquired);
            }

            string token = await _readLineAsync(cancellationToken).ConfigureAwait(false);
            if (!TokenSourceKinds.IsValidBearerToken(token))
            {
                return new TokenAcquisitionResult(null,
                    new OperationError("unauthorized", Message: InvalidStdinTokenMessage));
            }

            _acquired = token;
            return new TokenAcquisitionResult(_acquired);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (DecoderFallbackException)
        {
            return new TokenAcquisitionResult(null,
                new OperationError("unauthorized", Message: "Stdin token input must use UTF-8."));
        }
        catch (InvalidDataException exception)
        {
            return new TokenAcquisitionResult(null, new OperationError("unauthorized", Message: exception.Message));
        }
        catch (IOException)
        {
            return new TokenAcquisitionResult(null,
                new OperationError("unauthorized", Message: "Unable to read a bearer token from standard input."));
        }
        finally
        {
            _gate.Release();
        }
    }

    private static async Task<string> ReadDefaultStdinAsync(CancellationToken cancellationToken)
    {
        if (!Console.IsInputRedirected)
        {
            throw new InvalidDataException("Token source bearer-stdin requires redirected standard input.");
        }

        using var reader = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false, true),
            detectEncodingFromByteOrderMarks: false, leaveOpen: true);
        return await ReadBoundedStdinAsync(reader, cancellationToken).ConfigureAwait(false);
    }

    /// <summary>Reads one bounded visible-ASCII line from redirected standard input, rejecting bare CR, trailing lines, and over-length input.</summary>
    internal static async Task<string> ReadBoundedStdinAsync(TextReader reader, CancellationToken cancellationToken)
    {
        var value = new StringBuilder();
        var character = new char[1];
        try
        {
            while (await reader.ReadAsync(character.AsMemory(), cancellationToken).ConfigureAwait(false) != 0)
            {
                if (character[0] == '\r')
                {
                    if (await reader.ReadAsync(character.AsMemory(), cancellationToken).ConfigureAwait(false) == 0
                        || character[0] != '\n')
                    {
                        throw new InvalidDataException(InvalidStdinTokenMessage);
                    }
                }

                if (character[0] == '\n')
                {
                    if (await reader.ReadAsync(character.AsMemory(), cancellationToken).ConfigureAwait(false) != 0)
                    {
                        throw new InvalidDataException(InvalidStdinTokenMessage);
                    }

                    break;
                }

                if (character[0] is < '!' or > '~')
                {
                    throw new InvalidDataException(InvalidStdinTokenMessage);
                }

                if (value.Length >= TokenSourceKinds.MaximumTokenLength)
                {
                    throw new InvalidDataException($"Token input exceeds {TokenSourceKinds.MaximumTokenLength} characters.");
                }

                value.Append(character[0]);
            }
        }
        catch (DecoderFallbackException)
        {
            throw new InvalidDataException("Stdin token input must use UTF-8.");
        }

        return value.Length > 0 ? value.ToString() : throw new InvalidDataException(InvalidStdinTokenMessage);
    }
}

/// <summary>Fails cleanly when interactive OIDC login is requested before Slice 2 implementation.</summary>
public sealed class OidcNotImplementedTokenSource : ITokenSource
{
    /// <summary>The safe error message returned when OIDC login is requested before Slice 2.</summary>
    public const string NotImplementedMessage =
        "Token source 'oidc' requires interactive OIDC PKCE login and OS credential storage, which is not yet available in this build. Use bearer-env, bearer-stdin, or loopback-token for local development.";

    /// <inheritdoc />
    public string Kind => TokenSourceKinds.Oidc;

    /// <inheritdoc />
    public ValueTask<TokenAcquisitionResult> AcquireTokenAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();
        return ValueTask.FromResult(new TokenAcquisitionResult(null,
            new OperationError("configuration_invalid", Message: NotImplementedMessage)));
    }
}

/// <summary>Creates the <see cref="ITokenSource" /> bound to a resolved connection.</summary>
public static class TokenSourceFactory
{
    /// <summary>Creates the token source matching the resolved connection settings, or null when offline.</summary>
    /// <param name="settings">The resolved process settings.</param>
    /// <param name="readStdinLineAsync">Optional injectable stdin reader for <c>bearer-stdin</c>.</param>
    /// <returns>The token source for a connected session, or <see langword="null" /> when offline.</returns>
    public static ITokenSource? Create(ResolvedSettings settings, Func<CancellationToken, Task<string>>? readStdinLineAsync = null)
    {
        ArgumentNullException.ThrowIfNull(settings);
        if (settings.Gateway is null || settings.TokenSource is null)
        {
            return null;
        }

        return settings.TokenSource switch
        {
            TokenSourceKinds.LoopbackToken => new LoopbackTokenSource(settings.Token),
            TokenSourceKinds.BearerEnv => new BearerEnvTokenSource(settings.Token),
            TokenSourceKinds.BearerStdin => new BearerStdinTokenSource(readStdinLineAsync),
            TokenSourceKinds.Oidc => new OidcNotImplementedTokenSource(),
            _ => throw new InvalidDataException("Unsupported token source."),
        };
    }
}
