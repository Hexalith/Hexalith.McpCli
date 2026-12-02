using System.Text;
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
    [InlineData("over-length")]
    [InlineData("invalid-utf8")]
    public async Task BearerStdinBoundedReaderRejectsMalformedInputAsync(string scenario)
    {
        ITokenSource source = new BearerStdinTokenSource(ct =>
        {
            byte[] bytes = scenario switch
            {
                "over-length" => Encoding.UTF8.GetBytes(new string('a', TokenSourceKinds.MaximumTokenLength + 1)),
                "invalid-utf8" => [0xff, 0x0a],
                _ => Encoding.UTF8.GetBytes(scenario),
            };
            using var reader = new StreamReader(new MemoryStream(bytes), new UTF8Encoding(false, true), detectEncodingFromByteOrderMarks: false);
            return BearerStdinTokenSource.ReadBoundedStdinAsync(reader, ct);
        });

        TokenAcquisitionResult result = await source.AcquireTokenAsync(TestContext.Current.CancellationToken);
        result.AccessToken.ShouldBeNull();
        result.Error.ShouldNotBeNull().Code.ShouldBe("unauthorized");

        // DecoderFallbackException thrown directly by a custom reader is also mapped cleanly.
        ITokenSource directFallback = new BearerStdinTokenSource(_ => throw new DecoderFallbackException());
        (await directFallback.AcquireTokenAsync(TestContext.Current.CancellationToken)).Error!.Code.ShouldBe("unauthorized");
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
            null, null, false, new HashSet<string>(), "json", null, false, false, "hosted",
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
            Should.Throw<InvalidDataException>(() => store.RotateToken("local", gateway, issuer, audience, "new-token", TestContext.Current.CancellationToken));

            (gateway, issuer, audience) = store.ValidateRotation("local");
            store.Add("local", new ConnectionProfile("http://127.0.0.1:18170/", "http://127.0.0.1:18080/realms/other",
                "aud-b", TokenSourceKinds.LoopbackToken, "initial-token"));
            Should.Throw<InvalidDataException>(() => store.RotateToken("local", gateway, issuer, audience, "new-token", TestContext.Current.CancellationToken));
        }
        finally
        {
            if (Directory.Exists(directory))
            {
                Directory.Delete(directory, recursive: true);
            }
        }
    }
}
