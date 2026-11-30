using System.Runtime.InteropServices;
using System.Text;

namespace Hexalith.McpCli.Cli;

/// <summary>Reads one credential without making it part of the command line.</summary>
internal static class ProfileTokenInput
{
    private const int MaximumLength = 16_384;
    private const string InvalidToken = "Token input must contain one nonempty line of visible ASCII characters.";

    /// <summary>Reads a token using the explicitly chosen input mode.</summary>
    internal static Task<string> ReadAsync(string mode, CancellationToken cancellationToken)
        => mode switch
        {
            "prompt" => ReadTerminalAsync(cancellationToken),
            "stdin" => ReadRedirectedAsync(cancellationToken),
            _ => throw new ArgumentOutOfRangeException(nameof(mode)),
        };

    private static async Task<string> ReadRedirectedAsync(CancellationToken cancellationToken)
    {
        if (!Console.IsInputRedirected)
        {
            throw new InvalidDataException("Stdin token input requires redirected standard input.");
        }

        using var reader = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false, true),
            detectEncodingFromByteOrderMarks: false);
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
                        throw new InvalidDataException(InvalidToken);
                    }
                }

                if (character[0] == '\n')
                {
                    if (await reader.ReadAsync(character.AsMemory(), cancellationToken).ConfigureAwait(false) != 0)
                    {
                        throw new InvalidDataException(InvalidToken);
                    }

                    break;
                }

                if (!IsVisibleAscii(character[0]))
                {
                    throw new InvalidDataException(InvalidToken);
                }

                Append(value, character[0]);
            }
        }
        catch (DecoderFallbackException)
        {
            throw new InvalidDataException("Stdin token input must use UTF-8.");
        }

        return value.Length > 0 ? value.ToString() : throw new InvalidDataException(InvalidToken);
    }

    private static Task<string> ReadTerminalAsync(CancellationToken cancellationToken)
        => ReadTerminalAsync(
            ReadTerminalControlCMode,
            static enabled => Console.TreatControlCAsInput = enabled,
            static () => Console.KeyAvailable ? Console.ReadKey(intercept: true) : null,
            static () => Console.Error,
            cancellationToken);

    /// <summary>Reads the hidden prompt and restores console mode when input ends.</summary>
    /// <param name="readControlCMode">Validates the terminal and reads its original control-C mode.</param>
    /// <param name="writeControlCMode">Sets or restores the control-C mode.</param>
    /// <param name="readKey">Polls for an available key without echoing it.</param>
    /// <param name="getErrorWriter">Gets the prompt's standard error writer.</param>
    /// <param name="cancellationToken">The caller's cancellation token.</param>
    internal static async Task<string> ReadTerminalAsync(
        Func<bool> readControlCMode,
        Action<bool> writeControlCMode,
        Func<ConsoleKeyInfo?> readKey,
        Func<TextWriter> getErrorWriter,
        CancellationToken cancellationToken)
    {
        try
        {
            bool previous = readControlCMode();
            writeControlCMode(true);
            try
            {
                await getErrorWriter().WriteAsync("Token: ").ConfigureAwait(false);
                return await ReadKeysAsync(readKey, cancellationToken).ConfigureAwait(false);
            }
            finally
            {
                try
                {
                    writeControlCMode(previous);
                }
                finally
                {
                    await getErrorWriter().WriteLineAsync().ConfigureAwait(false);
                }
            }
        }
        catch (Exception exception) when (exception is IOException or InvalidOperationException or UnauthorizedAccessException)
        {
            // A disconnected terminal can also fail while restoring the console mode.
            cancellationToken.ThrowIfCancellationRequested();
            throw new InvalidDataException("The token prompt could not use the terminal or standard error.");
        }
    }

    private static bool ReadTerminalControlCMode()
    {
        if (Console.IsInputRedirected)
        {
            throw new InvalidDataException("A token prompt requires an interactive terminal.");
        }

        if (!HasWritableStandardError())
        {
            throw new IOException("Standard error is not writable.");
        }

        return Console.TreatControlCAsInput;
    }

    private static bool HasWritableStandardError()
    {
        if (OperatingSystem.IsWindows())
        {
            return !ReferenceEquals(Console.Error, TextWriter.Null);
        }

        const int StandardError = 2;
        const int GetDescriptorFlags = 1; // F_GETFD
        const int CloseOnExec = 1; // FD_CLOEXEC
        int flags = GetFileDescriptorFlags(StandardError, GetDescriptorFlags);

        // If stderr was closed at launch, the runtime can reuse fd 2 for its own
        // close-on-exec handle. An inherited descriptor does not have this flag.
        if (flags < 0 || (flags & CloseOnExec) != 0)
        {
            return false;
        }

        const short Writable = 0x0004; // PAL_POLLOUT
        UnixPollEvent descriptor = new(StandardError, Writable);
        // Console suppresses broken-pipe errors and may wait for space in a full pipe.
        return Poll(ref descriptor, eventCount: 1, milliseconds: 0, out uint triggered) == 0
            && triggered == 1
            && descriptor.TriggeredEvents == Writable;
    }

    [DllImport("libc", EntryPoint = "fcntl")]
    private static extern int GetFileDescriptorFlags(int fileDescriptor, int command);

    [DllImport("System.Native", EntryPoint = "SystemNative_Poll")]
    private static extern int Poll(ref UnixPollEvent descriptor, uint eventCount, int milliseconds, out uint triggered);

    /// <summary>Reads hidden prompt input from a nonblocking key source.</summary>
    internal static async Task<string> ReadKeysAsync(Func<ConsoleKeyInfo?> readKey, CancellationToken cancellationToken)
    {
        var value = new StringBuilder();
        while (true)
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (readKey() is not ConsoleKeyInfo key)
            {
                await Task.Delay(25, cancellationToken).ConfigureAwait(false);
                continue;
            }

            switch (key.KeyChar)
            {
                case '\r' or '\n':
                    return Validate(value);
                case '\u0003' or '\u0004' or '\u001b':
                    throw new InvalidDataException("Token input was cancelled.");
                case '\b' or '\u007f':
                    if (value.Length > 0)
                    {
                        value.Length--;
                    }

                    break;
                // Modified navigation and function keys still carry no text.
                // Keep control chords such as Ctrl+@ subject to token validation.
                case '\0' when IsNonTextKey(key):
                    break;
                default:
                    Append(value, key.KeyChar);
                    break;
            }
        }
    }

    private static bool IsNonTextKey(ConsoleKeyInfo key)
        => (key.Key != 0 && key.Modifiers == 0)
            || key.Key is >= ConsoleKey.F1 and <= ConsoleKey.F24
                or >= ConsoleKey.PageUp and <= ConsoleKey.DownArrow
                or ConsoleKey.Insert or ConsoleKey.Delete or ConsoleKey.Tab;

    private static string Validate(StringBuilder value)
    {
        string token = value.ToString();
        return token.Length == 0 || token.Any(character => !IsVisibleAscii(character))
            ? throw new InvalidDataException(InvalidToken)
            : token;
    }

    private static bool IsVisibleAscii(char character) => character is >= '!' and <= '~';

    private static void Append(StringBuilder value, char character)
    {
        if (value.Length == MaximumLength)
        {
            throw new InvalidDataException("Token input exceeds 16384 characters.");
        }

        value.Append(character);
    }
}
