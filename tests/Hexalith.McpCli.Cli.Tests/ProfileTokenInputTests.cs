using System.Diagnostics;
using Hexalith.McpCli.Cli;
using Shouldly;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Exercises hidden input with injected keys and a Linux pseudoterminal.</summary>
public sealed class ProfileTokenInputTests
{
    /// <summary>The built CLI keeps credentials out of the terminal and preserves profiles on input failure.</summary>
    [Fact]
    public Task BuiltCliKeepsPrivateInputOffTheTerminalAsync()
        => RunLinuxProbeAsync();

    /// <summary>The built CLI accepts inherited FIFOs and cancels socket input without changing descriptor flags.</summary>
    [Fact]
    public Task BuiltCliHandlesInheritedFifosAndStreamSocketsAsync()
        => RunLinuxProbeAsync("--redirected-descriptors");

    /// <summary>A misspelled probe mode fails before running the default verification.</summary>
    [Fact]
    public async Task UnknownProbeArgumentFailsWithoutSuccessOutputAsync()
    {
        (int exit, string output, string error) = await InvokeLinuxProbeAsync("--unknown");
        exit.ShouldBe(1);
        output.ShouldBeEmpty();
        error.ShouldBe("Unrecognized arguments. Expected only --redirected-descriptors or no extra arguments.\n");
    }

    private static async Task RunLinuxProbeAsync(params string[] arguments)
    {
        (int exit, string output, string error) = await InvokeLinuxProbeAsync(arguments);
        exit.ShouldBe(0, error);
        output.ShouldBe("Private token terminal and stdin checks passed.\n");
        error.ShouldBeEmpty();
    }

    private static async Task<(int Exit, string Output, string Error)> InvokeLinuxProbeAsync(params string[] arguments)
    {
        Assert.SkipUnless(OperatingSystem.IsLinux(), "The terminal and descriptor regressions require Linux.");

        var start = new ProcessStartInfo("python3")
        {
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            ArgumentList = { "-I", Path.Combine(AppContext.BaseDirectory, "profile-token-terminal.py"), typeof(CliRunner).Assembly.Location },
        };
        foreach (string argument in arguments)
        {
            start.ArgumentList.Add(argument);
        }

        using Process process = Process.Start(start).ShouldNotBeNull();
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        deadline.CancelAfter(TimeSpan.FromSeconds(75));
        try
        {
            Task<string> output = process.StandardOutput.ReadToEndAsync(deadline.Token);
            Task<string> error = process.StandardError.ReadToEndAsync(deadline.Token);
            await process.WaitForExitAsync(deadline.Token);

            return (process.ExitCode, await output, await error);
        }
        finally
        {
            if (!process.HasExited)
            {
                process.Kill(entireProcessTree: true);
                using var cleanup = new CancellationTokenSource(TimeSpan.FromSeconds(5));
                await process.WaitForExitAsync(cleanup.Token);
            }
        }
    }

    /// <summary>Both terminal backspace encodings remove the previous character, and Enter submits the edited text.</summary>
    [Theory]
    [InlineData('\b', '\r')]
    [InlineData('\u007f', '\n')]
    public async Task BackspaceEditsBeforeEnterAsync(char backspace, char enter)
    {
        string token = await ReadKeysAsync($"{backspace}secretx{backspace}-token{enter}");

        token.ShouldBe("secret-token");
    }

    /// <summary>Terminal cancel keys end input before the credential is submitted.</summary>
    [Theory]
    [InlineData('\u0003')]
    [InlineData('\u0004')]
    [InlineData('\u001b')]
    public async Task CancelKeyRejectsInputAsync(char cancel)
    {
        InvalidDataException error = await Should.ThrowAsync<InvalidDataException>(() => ReadKeysAsync($"synthetic{cancel}"));

        error.Message.ShouldBe("Token input was cancelled.");
    }

    /// <summary>The prompt enforces the same visible ASCII contract as redirected input.</summary>
    [Theory]
    [InlineData("")]
    [InlineData("synthetic token")]
    [InlineData("synthetic\ttoken")]
    [InlineData("synthetic\u00e9")]
    [InlineData("synthetic\0token")]
    public async Task NonVisibleOrEmptyInputIsRefusedAsync(string input)
    {
        InvalidDataException error = await Should.ThrowAsync<InvalidDataException>(() => ReadKeysAsync(input + "\r"));

        error.Message.ShouldBe("Token input must contain one nonempty line of visible ASCII characters.");
    }

    /// <summary>The prompt accepts the full limit and refuses a character beyond it.</summary>
    [Fact]
    public async Task PromptEnforcesLengthLimitAsync()
    {
        string limit = new('t', 16_384);
        (await ReadKeysAsync(limit + "\r")).ShouldBe(limit);
        InvalidDataException error = await Should.ThrowAsync<InvalidDataException>(() => ReadKeysAsync(limit + "t\r"));

        error.Message.ShouldBe("Token input exceeds 16384 characters.");
    }

    /// <summary>Navigation and function keys with no character are ignored even with modifiers.</summary>
    [Theory]
    [InlineData(ConsoleKey.UpArrow, false, false, false)]
    [InlineData(ConsoleKey.LeftArrow, true, false, false)]
    [InlineData(ConsoleKey.Tab, true, false, false)]
    [InlineData(ConsoleKey.Home, false, false, true)]
    [InlineData(ConsoleKey.Insert, true, false, false)]
    [InlineData(ConsoleKey.Delete, false, false, true)]
    [InlineData(ConsoleKey.F12, true, true, true)]
    public async Task NavigationAndFunctionKeysAreIgnoredAsync(ConsoleKey key, bool shift, bool alt, bool control)
    {
        (await ReadKeysAsync("synthetic\r", new ConsoleKeyInfo('\0', key, shift, alt, control))).ShouldBe("synthetic");
    }

    /// <summary>Control chords that enter NUL cannot be stored as part of a token.</summary>
    [Theory]
    [InlineData(ConsoleKey.D2)]
    [InlineData(ConsoleKey.Spacebar)]
    public async Task NullChordIsRejectedAsync(ConsoleKey key)
    {
        var nullChord = new ConsoleKeyInfo('\0', key, false, false, true);
        InvalidDataException error = await Should.ThrowAsync<InvalidDataException>(() => ReadKeysAsync("synthetic\r", nullChord));
        error.Message.ShouldBe("Token input must contain one nonempty line of visible ASCII characters.");
    }

    /// <summary>An idle key poll waits for subsequent input.</summary>
    [Fact]
    public async Task InputCanArriveAfterAnIdlePollAsync()
    {
        var keys = new Queue<ConsoleKeyInfo?>([null, new('t', ConsoleKey.T, false, false, false),
            new('\r', ConsoleKey.Enter, false, false, false)]);

        (await ProfileTokenInput.ReadKeysAsync(keys.Dequeue, TestContext.Current.CancellationToken)).ShouldBe("t");
    }

    /// <summary>Caller cancellation completes a pending prompt without another key.</summary>
    [Fact]
    public async Task CancellationWhileWaitingForAKeyStopsPromptAsync()
    {
        using var cancellation = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        Task<string> read = ProfileTokenInput.ReadKeysAsync(() => null, cancellation.Token);
        read.IsCompleted.ShouldBeFalse();

        await cancellation.CancelAsync();

        await Should.ThrowAsync<OperationCanceledException>(async () => await read.WaitAsync(TimeSpan.FromSeconds(5)));
    }

    /// <summary>A failure while restoring console mode preserves caller cancellation and writes the prompt newline.</summary>
    [Fact]
    public async Task CancellationTakesPrecedenceOverConsoleRestorationFailureAsync()
    {
        using var cancellation = CancellationTokenSource.CreateLinkedTokenSource(TestContext.Current.CancellationToken);
        using var error = new StringWriter();
        var controlCModes = new List<bool>();

        OperationCanceledException exception = await Should.ThrowAsync<OperationCanceledException>(() =>
            ProfileTokenInput.ReadTerminalAsync(
                static () => false,
                treatControlCAsInput =>
                {
                    controlCModes.Add(treatControlCAsInput);
                    if (!treatControlCAsInput)
                    {
                        throw new IOException("The terminal disconnected during console restoration.");
                    }
                },
                () =>
                {
                    error.ToString().ShouldBe("Token: ");
                    cancellation.Cancel();
                    return null;
                },
                () => error,
                cancellation.Token));

        exception.CancellationToken.ShouldBe(cancellation.Token);
        controlCModes.ShouldBe([true, false]);
        error.ToString().ShouldBe("Token: " + error.NewLine);
    }

    private static Task<string> ReadKeysAsync(string keys, params ConsoleKeyInfo[] initialKeys)
    {
        var remaining = new Queue<ConsoleKeyInfo>(initialKeys.Concat(keys.Select(character =>
            new ConsoleKeyInfo(character, 0, false, false, false))));
        return ProfileTokenInput.ReadKeysAsync(() => remaining.Dequeue(), TestContext.Current.CancellationToken);
    }
}
