using Hexalith.McpCli.Cli;
using Shouldly;

namespace Hexalith.McpCli.Cli.Tests;

/// <summary>Exercises hidden prompt editing and validation without a real console.</summary>
public sealed class ProfileTokenInputTests
{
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

    /// <summary>Navigation keys with no character are ignored while the terminal's NUL chord is rejected.</summary>
    [Fact]
    public async Task NavigationKeyIsIgnoredButNullChordIsRejectedAsync()
    {
        var arrow = new ConsoleKeyInfo('\0', ConsoleKey.UpArrow, false, false, false);
        var nullChord = new ConsoleKeyInfo('\0', ConsoleKey.D2, false, false, true);
        (await ReadKeysAsync("synthetic\r", arrow)).ShouldBe("synthetic");

        InvalidDataException error = await Should.ThrowAsync<InvalidDataException>(() => ReadKeysAsync("synthetic\r", nullChord));
        error.Message.ShouldBe("Token input must contain one nonempty line of visible ASCII characters.");
    }

    private static Task<string> ReadKeysAsync(string keys, params ConsoleKeyInfo[] initialKeys)
    {
        var remaining = new Queue<ConsoleKeyInfo>(initialKeys.Concat(keys.Select(character =>
            new ConsoleKeyInfo(character, 0, false, false, false))));
        return ProfileTokenInput.ReadKeysAsync(() => remaining.Dequeue(), TestContext.Current.CancellationToken);
    }
}
