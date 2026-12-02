namespace Hexalith.McpCli.Core.Execution;

/// <summary>
/// Pins the bearer token acquired during JWT <c>sub</c> actor derivation so the immediately following gateway
/// submission sends the exact same credential even when <see cref="Settings.ITokenSource" /> rotates tokens.
/// </summary>
internal static class BoundBearerTokenScope
{
    private static readonly AsyncLocal<string?> CurrentToken = new();

    /// <summary>Gets the bearer token bound to the active execution invocation, when any.</summary>
    internal static string? Current => CurrentToken.Value;

    /// <summary>Binds <paramref name="token" /> for the lifetime of the returned scope.</summary>
    internal static IDisposable Bind(string token)
    {
        string? previous = CurrentToken.Value;
        CurrentToken.Value = token;
        return new Scope(previous);
    }

    private sealed class Scope(string? previous) : IDisposable
    {
        private bool _disposed;

        public void Dispose()
        {
            if (!_disposed)
            {
                _disposed = true;
                CurrentToken.Value = previous;
            }
        }
    }
}
