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

            // Rotation refused for non-loopback-token profiles
            Should.Throw<InvalidDataException>(() => store.ValidateRotation("hosted-oidc"));
            Should.Throw<InvalidDataException>(() => store.ValidateRotation("hosted-env"));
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
