using System.Text;
using System.Text.Json;
using Hexalith.McpCli.Core.Settings;
using Shouldly;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Covers ITokenSource local acquisition modes and Slice 2 OIDC refusal.</summary>
public sealed class TokenSourceTests
{
    /// <summary>Local bearer-env, bearer-stdin, and loopback-token sources acquire tokens cleanly without leaking secrets.</summary>
    [Fact]
    public async Task LocalTokenSourcesAcquireAndValidateTokensAsync()
    {
        ITokenSource loopback = new LoopbackTokenSource("local-tok-12345");
        (await loopback.AcquireTokenAsync(TestContext.Current.CancellationToken)).AccessToken.ShouldBe("local-tok-12345");
        (await new LoopbackTokenSource(null).AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");

        ITokenSource bearerEnv = new BearerEnvTokenSource("env-tok-12345");
        (await bearerEnv.AcquireTokenAsync(TestContext.Current.CancellationToken)).AccessToken.ShouldBe("env-tok-12345");
        (await new BearerEnvTokenSource(null).AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");

        int stdinReads = 0;
        ITokenSource bearerStdin = new BearerStdinTokenSource(_ =>
        {
            stdinReads++;
            return Task.FromResult("stdin-tok-12345");
        });
        (await bearerStdin.AcquireTokenAsync(TestContext.Current.CancellationToken)).AccessToken.ShouldBe("stdin-tok-12345");
        (await bearerStdin.AcquireTokenAsync(TestContext.Current.CancellationToken)).AccessToken.ShouldBe("stdin-tok-12345");
        stdinReads.ShouldBe(1);

        ITokenSource blankStdin = new BearerStdinTokenSource(_ => Task.FromResult("   "));
        (await blankStdin.AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");
    }

    /// <summary>LoopbackTokenSource and BearerEnvTokenSource reject non-visible-ASCII or over-length tokens.</summary>
    [Theory]
    [InlineData("tok\ren")]
    [InlineData("tok\nen")]
    [InlineData("tok en")]
    [InlineData("tok\u00e9n")]
    [InlineData("over-length")]
    public async Task LocalTokenSourcesRejectInvalidTokenCharactersAndLengthAsync(string raw)
    {
        string token = raw == "over-length" ? new string('t', TokenSourceKinds.MaximumTokenLength + 1) : raw;
        (await new LoopbackTokenSource(token).AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");
        (await new BearerEnvTokenSource(token).AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");
        (await new BearerStdinTokenSource(_ => Task.FromResult(token)).AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");
    }

    /// <summary>BearerStdinTokenSource enforces bounded character reading, single line, no bare CR, and strict UTF-8.</summary>
    [Theory]
    [InlineData("tok\r")]
    [InlineData("first\nsecond")]
    [InlineData("first\r\nsecond")]
    [InlineData("first\n\n")]
    [InlineData("tok en\n")]
    [InlineData("")]
    [InlineData("\n")]
    [InlineData("\r\n")]
    [InlineData("\ufeffvalid-token\n")]
    [InlineData("over-length")]
    [InlineData("invalid-utf8")]
    public async Task BearerStdinBoundedReaderRejectsMalformedInputAsync(string scenario)
    {
        ITokenSource source = new BearerStdinTokenSource(async ct =>
        {
            byte[] bytes = scenario switch
            {
                "over-length" => Encoding.UTF8.GetBytes(new string('a', TokenSourceKinds.MaximumTokenLength + 1)),
                "invalid-utf8" => [0xff, 0x0a],
                _ => Encoding.UTF8.GetBytes(scenario),
            };
            using var reader = new StreamReader(new MemoryStream(bytes), new UTF8Encoding(false, true), detectEncodingFromByteOrderMarks: false);
            return await BearerStdinTokenSource.ReadBoundedStdinAsync(reader, ct);
        });

        TokenAcquisitionResult result = await source.AcquireTokenAsync(TestContext.Current.CancellationToken);
        result.AccessToken.ShouldBeNull();
        result.Error.ShouldNotBeNull().Code.ShouldBe("unauthorized");
        result.Error.Message.ShouldBe(scenario switch
        {
            "invalid-utf8" => "Stdin token input must use UTF-8.",
            "over-length" => "Token input exceeds 16384 characters.",
            _ => "Token source bearer-stdin requires one nonempty line of visible ASCII characters on stdin.",
        });

        // DecoderFallbackException thrown directly by a custom reader is also mapped cleanly.
        ITokenSource directFallback = new BearerStdinTokenSource(_ => throw new DecoderFallbackException());
        (await directFallback.AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");
    }

    /// <summary>An injected reader failure cannot surface its exception data.</summary>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task BearerStdinReaderExceptionsDoNotExposeTheirPayloadAsync(bool invalidData)
    {
        const string secret = "untrusted-reader-bearer-secret";
        Exception failure = invalidData ? new InvalidDataException(secret) : new IOException(secret);
        TokenAcquisitionResult result = await new BearerStdinTokenSource(_ => Task.FromException<string>(failure))
            .AcquireTokenAsync(TestContext.Current.CancellationToken);

        result.AccessToken.ShouldBeNull();
        result.Error.ShouldNotBeNull().Code.ShouldBe("unauthorized");
        result.Error.Message.ShouldBe("Unable to read a bearer token from standard input.");
    }

    /// <summary>BearerStdinTokenSource accepts one bounded visible-ASCII line terminated by LF or CRLF.</summary>
    [Theory]
    [InlineData("valid-token")]
    [InlineData("valid-token\n")]
    [InlineData("valid-token\r\n")]
    public async Task BearerStdinBoundedReaderAcceptsValidSingleLineAsync(string input)
    {
        using var reader = new StreamReader(new MemoryStream(Encoding.UTF8.GetBytes(input)), new UTF8Encoding(false, true), detectEncodingFromByteOrderMarks: false);
        string token = await BearerStdinTokenSource.ReadBoundedStdinAsync(reader, TestContext.Current.CancellationToken);
        token.ShouldBe("valid-token");
    }

    /// <summary>The inclusive limit allows a maximum-length token, with or without a newline.</summary>
    [Theory]
    [InlineData("")]
    [InlineData("\n")]
    [InlineData("\r\n")]
    public async Task BearerStdinAcceptsInclusiveLimitAsync(string lineEnding)
    {
        string token = new('a', TokenSourceKinds.MaximumTokenLength);
        using var reader = new StringReader(token + lineEnding);
        var source = new BearerStdinTokenSource(ct => BearerStdinTokenSource.ReadBoundedStdinAsync(reader, ct));

        TokenAcquisitionResult result = await source.AcquireTokenAsync(TestContext.Current.CancellationToken);

        result.AccessToken.ShouldBe(token);
        result.Error.ShouldBeNull();
    }

    /// <summary>A read rejected mid-line cannot be retried against the remaining stdin bytes.</summary>
    [Fact]
    public async Task BearerStdinLatchesRejectionInsteadOfAcceptingUnreadTailAsync()
    {
        using var reader = new StringReader(" invalid-read-tail");
        var source = new BearerStdinTokenSource(ct => BearerStdinTokenSource.ReadBoundedStdinAsync(reader, ct));
        CancellationToken cancellationToken = TestContext.Current.CancellationToken;

        TokenAcquisitionResult first = await source.AcquireTokenAsync(cancellationToken);
        TokenAcquisitionResult next = await source.AcquireTokenAsync(cancellationToken);

        first.AccessToken.ShouldBeNull();
        first.Error.ShouldNotBeNull().Code.ShouldBe("unauthorized");
        next.ShouldBeSameAs(first);
        reader.ReadToEnd().ShouldBe("invalid-read-tail");
    }

    /// <summary>Failures from the reader and failures validating a supplied value are cached.</summary>
    [Theory]
    [InlineData("invalid-value")]
    [InlineData("invalid-encoding")]
    [InlineData("unreadable")]
    public async Task BearerStdinCachesTerminalFailuresAsync(string scenario)
    {
        int reads = 0;
        var source = new BearerStdinTokenSource(_ => Interlocked.Increment(ref reads) == 1
            ? scenario switch
            {
                "invalid-value" => Task.FromResult("invalid token"),
                "invalid-encoding" => Task.FromException<string>(new DecoderFallbackException()),
                _ => Task.FromException<string>(new IOException("untrusted-secret")),
            }
            : Task.FromResult("unread-tail-token"));
        CancellationToken cancellationToken = TestContext.Current.CancellationToken;

        TokenAcquisitionResult first = await source.AcquireTokenAsync(cancellationToken);
        TokenAcquisitionResult next = await source.AcquireTokenAsync(cancellationToken);

        first.AccessToken.ShouldBeNull();
        first.Error.ShouldNotBeNull().Code.ShouldBe("unauthorized");
        next.ShouldBeSameAs(first);
        reads.ShouldBe(1);
    }

    /// <summary>Concurrent callers share one stdin read, and a cancelled waiter does not abort it.</summary>
    [Fact]
    public async Task BearerStdinConcurrentCallsShareOneReadAsync()
    {
        int reads = 0;
        var allowRead = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        var source = new BearerStdinTokenSource(ct =>
        {
            _ = Interlocked.Increment(ref reads);
            return allowRead.Task.WaitAsync(ct);
        });
        CancellationToken cancellationToken = TestContext.Current.CancellationToken;
        using var cancelWaiter = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        Task<TokenAcquisitionResult> first = source.AcquireTokenAsync(cancellationToken).AsTask();
        Task<TokenAcquisitionResult> waiter = source.AcquireTokenAsync(cancelWaiter.Token).AsTask();
        Task<TokenAcquisitionResult>[] followers = [.. Enumerable.Range(0, 8)
            .Select(_ => source.AcquireTokenAsync(cancellationToken).AsTask())];

        await cancelWaiter.CancelAsync();
        allowRead.SetResult("single-shared-token");
        await Should.ThrowAsync<OperationCanceledException>(async () => await waiter);
        TokenAcquisitionResult firstResult = await first;

        foreach (TokenAcquisitionResult follower in await Task.WhenAll(followers))
        {
            follower.ShouldBeSameAs(firstResult);
        }

        (await source.AcquireTokenAsync(cancellationToken)).ShouldBeSameAs(firstResult);
        firstResult.AccessToken.ShouldBe("single-shared-token");
        firstResult.Error.ShouldBeNull();
        reads.ShouldBe(1);
    }

    /// <summary>A cancelled read propagates cancellation and never accepts a potentially consumed tail on retry.</summary>
    [Fact]
    public async Task BearerStdinCancellationDuringReadLatchesFailureAsync()
    {
        int reads = 0;
        var source = new BearerStdinTokenSource(async ct =>
        {
            if (Interlocked.Increment(ref reads) == 1)
            {
                await Task.Delay(Timeout.InfiniteTimeSpan, ct);
            }

            return "unread-tail-token";
        });
        CancellationToken cancellationToken = TestContext.Current.CancellationToken;
        using var cancelRead = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        Task<TokenAcquisitionResult> pending = source.AcquireTokenAsync(cancelRead.Token).AsTask();

        await cancelRead.CancelAsync();
        await Should.ThrowAsync<OperationCanceledException>(async () => await pending);
        TokenAcquisitionResult after = await source.AcquireTokenAsync(cancellationToken);

        after.AccessToken.ShouldBeNull();
        after.Error.ShouldNotBeNull().Code.ShouldBe("unauthorized");
        after.Error.Message.ShouldBe("Unable to read a bearer token from standard input.");
        reads.ShouldBe(1);
    }

    /// <summary>Cancellation before acquiring stdin does not consume any input or prevent a later read.</summary>
    [Fact]
    public async Task BearerStdinPreCancelledCallerDoesNotStartReadingAsync()
    {
        int reads = 0;
        var source = new BearerStdinTokenSource(_ =>
        {
            Interlocked.Increment(ref reads);
            return Task.FromResult("first-actual-read-token");
        });

        await Should.ThrowAsync<OperationCanceledException>(async () =>
            await source.AcquireTokenAsync(new CancellationToken(canceled: true)));
        reads.ShouldBe(0);
        (await source.AcquireTokenAsync(TestContext.Current.CancellationToken)).AccessToken.ShouldBe("first-actual-read-token");
        reads.ShouldBe(1);
    }

    /// <summary>Token acquisition success and refusals redact bearer material in display and serialization.</summary>
    [Fact]
    public async Task TokenAcquisitionDocumentsDoNotExposeCredentialMaterialAsync()
    {
        const string token = "synthetic-token-for-redaction";
        var success = new TokenAcquisitionResult(token);
        success.ToString().ShouldContain("AccessToken = synt***");
        success.ToString().ShouldNotContain(token);
        string serializedSuccess = JsonSerializer.Serialize(success);
        using JsonDocument document = JsonDocument.Parse(serializedSuccess);
        document.RootElement.TryGetProperty("AccessToken", out _).ShouldBeFalse();
        serializedSuccess.ShouldNotContain(token);
        serializedSuccess.ShouldNotContain("synt***");

        TokenAcquisitionResult failure = await new BearerStdinTokenSource(_ => throw new IOException(token))
            .AcquireTokenAsync(TestContext.Current.CancellationToken);
        var exception = new TokenAcquisitionException(failure.Error.ShouldNotBeNull());
        exception.Message.ShouldBe("Unable to read a bearer token from standard input.");
        foreach (string diagnostic in new[]
        {
            failure.ToString(), JsonSerializer.Serialize(failure), exception.ToString(), JsonSerializer.Serialize(exception),
        })
        {
            diagnostic.ShouldNotContain(token);
            diagnostic.ShouldNotContain("synt***");
        }
    }

    /// <summary>Requesting OIDC token acquisition before Slice 2 fails cleanly with configuration_invalid.</summary>
    [Fact]
    public async Task OidcTokenSourceFailsCleanlyBeforeSlice2Async()
    {
        var settings = new ResolvedSettings(
            new Uri("https://gateway.example/"),
            new Uri("https://auth.example/realms/hexalith"),
            "hexalith-eventstore",
            TokenSourceKinds.Oidc,
            null,
            null, false, new HashSet<string>(), "json", null, false, false, "hosted",
            new Dictionary<string, string>());

        ITokenSource source = TokenSourceFactory.Create(settings).ShouldNotBeNull();
        source.Kind.ShouldBe(TokenSourceKinds.Oidc);
        TokenAcquisitionResult result = await source.AcquireTokenAsync(TestContext.Current.CancellationToken);

        result.AccessToken.ShouldBeNull();
        result.Error.ShouldNotBeNull().Code.ShouldBe("configuration_invalid");
        result.Error.Message.ShouldBe(OidcNotImplementedTokenSource.NotImplementedMessage);
    }

    /// <summary>ProfileStore refuses hosted plaintext tokens, missing atomic fields, and non-loopback token rotation.</summary>
    [Fact]
    public void ProfileStoreEnforcesAtomicV2AndRefusesHostedPlaintextTokens()
    {
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-v2-store-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));

            // Hosted plaintext token refused
            Should.Throw<InvalidDataException>(() => store.Add("hosted",
                new ConnectionProfile("https://gateway.example/", "https://auth.example/realms/prod", "eventstore",
                    TokenSourceKinds.LoopbackToken, "hosted-secret")));

            // Plaintext token paired with bearer-env or oidc refused
            Should.Throw<InvalidDataException>(() => store.Add("hosted-env",
                new ConnectionProfile("https://gateway.example/", "https://auth.example/realms/prod", "eventstore",
                    TokenSourceKinds.BearerEnv, "hosted-secret")));
            Should.Throw<InvalidDataException>(() => store.Add("hosted-oidc",
                new ConnectionProfile("https://gateway.example/", "https://auth.example/realms/prod", "eventstore",
                    TokenSourceKinds.Oidc, "hosted-secret")));

            // Missing atomic fields refused
            Should.Throw<InvalidDataException>(() => store.Add("incomplete",
                new ConnectionProfile("http://127.0.0.1:18170/", null, "eventstore", TokenSourceKinds.BearerEnv)));

            // Valid hosted oidc and bearer-env profiles succeed without plaintext tokens
            store.Add("hosted-oidc", new ConnectionProfile("https://gateway.example/", "https://auth.example/realms/prod",
                "eventstore", TokenSourceKinds.Oidc));
            store.Add("hosted-env", new ConnectionProfile("https://gateway.example/", "https://auth.example/realms/prod",
                "eventstore", TokenSourceKinds.BearerEnv));

            // Remote cleartext HTTP issuer is refused
            Should.Throw<InvalidDataException>(() => store.Add("bad-issuer",
                new ConnectionProfile("https://gateway.example/", "http://auth.example/realms/prod",
                    "eventstore", TokenSourceKinds.BearerEnv)));

            // Invalid token characters / over-length tokens are refused
            foreach (string badToken in new[] { "tok\ren", "tok\nen", "tok en", "tok\u00e9n", new string('t', TokenSourceKinds.MaximumTokenLength + 1) })
            {
                Should.Throw<InvalidDataException>(() => store.Add("bad-tok",
                    new ConnectionProfile("http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/dev",
                        "eventstore", TokenSourceKinds.LoopbackToken, badToken)));
            }

            // Rotation refused for non-loopback-token profiles
            Should.Throw<InvalidDataException>(() => store.ValidateRotation("hosted-oidc"));
            Should.Throw<InvalidDataException>(() => store.ValidateRotation("hosted-env"));

            // Rotation TOCTOU: rejects changed issuer or audience across the lock boundary
            store.Add("local", new ConnectionProfile("http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/dev",
                "aud-a", TokenSourceKinds.LoopbackToken, "initial-token"));
            (string gateway, string issuer, string audience) = store.ValidateRotation("local");
            store.Add("local", new ConnectionProfile("http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/other",
                "aud-a", TokenSourceKinds.LoopbackToken, "initial-token"));
            Should.Throw<InvalidDataException>(() => store.RotateToken("local", gateway, issuer, audience, "new-token", TestContext.Current.CancellationToken))
                .Message.ShouldBe("The profile connection settings changed during token entry. Rerun token rotation.");

            (gateway, issuer, audience) = store.ValidateRotation("local");
            store.Add("local", new ConnectionProfile("http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/other",
                "aud-b", TokenSourceKinds.LoopbackToken, "initial-token"));
            Should.Throw<InvalidDataException>(() => store.RotateToken("local", gateway, issuer, audience, "new-token", TestContext.Current.CancellationToken))
                .Message.ShouldBe("The profile connection settings changed during token entry. Rerun token rotation.");
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }

    /// <summary>A concurrent change to only the token source refuses rotation and preserves the new profile.</summary>
    [Fact]
    public void RotationRefusesChangedTokenSourceEvenWhenRemainingConnectionFieldsMatch()
    {
        string directory = Path.Combine(Path.GetTempPath(), "mcpcli-v2-store-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new ProfileStore(Path.Combine(directory, "mcpcli.json"));
            const string name = "local";
            const string newToken = "new-synthetic-token";
            var initial = new ConnectionProfile("http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/dev",
                "eventstore", TokenSourceKinds.LoopbackToken, "initial-synthetic-token");
            store.Add(name, initial);
            (string gateway, string issuer, string audience) = store.ValidateRotation(name);
            ConnectionProfile replacement = initial with { TokenSource = TokenSourceKinds.BearerEnv, Token = null };
            store.Add(name, replacement);
            byte[] original = File.ReadAllBytes(store.ProfilePath);

            Should.Throw<InvalidDataException>(() =>
                store.RotateToken(name, gateway, issuer, audience, newToken, TestContext.Current.CancellationToken))
                .Message.ShouldBe("Token rotation applies only to loopback-token profiles.");
            File.ReadAllBytes(store.ProfilePath).ShouldBe(original);
            store.Read().Profiles[name].ShouldBe(replacement);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }
}
