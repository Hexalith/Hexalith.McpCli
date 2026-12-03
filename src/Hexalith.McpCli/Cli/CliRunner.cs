using System.CommandLine;
using System.CommandLine.Completions;
using System.CommandLine.Help;
using System.CommandLine.Parsing;
using System.Reflection;
using System.Text;
using System.Text.Json;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Settings;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Hosting;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace Hexalith.McpCli.Cli;

/// <summary>Defines the generic CLI verbs as thin translations into Core calls.</summary>
internal sealed class CliRunner
{
    private readonly GlobalOptionsBinding _globals = new();
    private readonly ProfileStore _profileStore;
    private readonly Func<IReadOnlyList<Assembly>>? _manifest;
    private readonly Func<string, string?>? _readEnvironment;
    private const string StoppedUnexpectedly = "MCP server stopped unexpectedly.";

    private readonly Func<IHost, CancellationToken, Task<int>>? _runMcp;
    private readonly Func<IHost, CancellationToken, Task>? _startMcp;
    private readonly Action<IServiceCollection>? _configureMcpServices;

    /// <summary>Initializes a CLI runner with optional profile and manifest seams.</summary>
    /// <param name="profileStore">The private mcpcli profile store.</param>
    /// <param name="manifest">The lazy Contracts assembly manifest.</param>
    internal CliRunner(
        ProfileStore? profileStore = null,
        Func<IReadOnlyList<Assembly>>? manifest = null)
        : this(profileStore, manifest, null, null)
    {
    }

    /// <summary>Initializes a CLI runner with injectable profiles, manifests, and environment values.</summary>
    /// <param name="profileStore">The private mcpcli profile store.</param>
    /// <param name="manifest">The lazy Contracts assembly manifest.</param>
    /// <param name="readEnvironment">The environment reader.</param>
    internal CliRunner(
        ProfileStore? profileStore,
        Func<IReadOnlyList<Assembly>>? manifest,
        Func<string, string?>? readEnvironment)
        : this(profileStore, manifest, readEnvironment, null)
    {
    }

    /// <summary>Initializes a CLI runner with injectable profiles, manifests, environment values, and MCP execution.</summary>
    /// <param name="profileStore">The private mcpcli profile store.</param>
    /// <param name="manifest">The lazy Contracts assembly manifest.</param>
    /// <param name="readEnvironment">The environment reader.</param>
    /// <param name="runMcp">The MCP host runner, or the production host runner by default.</param>
    /// <param name="startMcp">An optional MCP startup seam for tests.</param>
    /// <param name="configureMcpServices">An optional override of MCP services for process integration tests.</param>
    internal CliRunner(
        ProfileStore? profileStore,
        Func<IReadOnlyList<Assembly>>? manifest,
        Func<string, string?>? readEnvironment,
        Func<IHost, CancellationToken, Task<int>>? runMcp,
        Func<IHost, CancellationToken, Task>? startMcp = null,
        Action<IServiceCollection>? configureMcpServices = null)
    {
        _profileStore = profileStore ?? new ProfileStore();
        _manifest = manifest;
        _readEnvironment = readEnvironment;
        _runMcp = runMcp;
        _startMcp = startMcp;
        _configureMcpServices = configureMcpServices;
    }

    /// <summary>Parses arguments with response-file expansion disabled so <c>@</c> values reach their options verbatim.</summary>
    /// <param name="args">The command-line arguments.</param>
    /// <returns>The parse result ready for invocation.</returns>
    private ParseResult Parse(IReadOnlyList<string> args)
        => CreateRoot().Parse(args, new ParserConfiguration { ResponseFileTokenReplacer = null });

    /// <summary>Invokes one checked parse, including failures suppressed by help or version.</summary>
    internal async Task<int> InvokeAsync(IReadOnlyList<string> args, CancellationToken cancellationToken = default)
    {
        ParseResult parsed = Parse(args);
        HelpOption helpOption = parsed.RootCommandResult.Command.Options.OfType<HelpOption>().Single();
        var helpAliases = helpOption.Aliases.Append(helpOption.Name).ToHashSet(StringComparer.Ordinal);
        string? invalidToken = FindInvalidOption(args, parsed, helpAliases, out string invalidArgument);
        OperationError? failure = invalidToken is not null
            ? Invalid(args.TakeWhile(argument => argument != "--").Any(argument => helpAliases.Contains(argument) || argument == "--version")
                ? "arguments" : invalidArgument, "The command contains an unknown or malformed option. Run with --help for usage.")
            : null;

        if (failure is null)
        {
            bool afterSeparator = false;
            bool hasHelp = false;
            bool hasVersion = false;
            foreach (string argument in args)
            {
                if (argument == "--")
                {
                    afterSeparator = true;
                    continue;
                }

                if (!afterSeparator && argument == "--version")
                {
                    hasVersion = true;
                }
                else if (!afterSeparator && helpAliases.Contains(argument))
                {
                    hasHelp = true;
                }
            }

            if (hasVersion && (args.Count != 1 || parsed.Errors.Count > 0))
            {
                failure = Invalid("arguments", "Version must be requested alone.");
            }
            else if (hasHelp)
            {
                // Bare help consists solely of the selected command path and help aliases.
                string[] commandPath = CommandPath(parsed.CommandResult.Command);
                failure = args.Take(commandPath.Length).SequenceEqual(commandPath)
                    && args.Skip(commandPath.Length).All(helpAliases.Contains)
                    ? null : Invalid("arguments", "Help must be requested without arguments or options.");
            }
            else if (parsed.Errors.Count > 0)
            {
                failure = ParseFailure(parsed, args);
            }
        }

        if (failure is not null)
        {
            return parsed.CommandResult.Command.Name == "mcp"
                ? await WriteMcpErrorAsync(failure, cancellationToken).ConfigureAwait(false)
                : await CliOutput.WriteErrorAsync(failure, cancellationToken).ConfigureAwait(false);
        }

        return await parsed.InvokeAsync(cancellationToken: cancellationToken).ConfigureAwait(false);
    }

    private static string OptionName(string token)
    {
        int equal = token.IndexOf('=');
        int colon = token.IndexOf(':');
        int split = equal < 0 ? colon : colon < 0 ? equal : Math.Min(equal, colon);
        return split < 0 ? token : token[..split];
    }

    private static string? FindInvalidOption(IReadOnlyList<string> args, ParseResult parsed,
        HashSet<string> helpAliases, out string invalidArgument)
    {
        invalidArgument = "arguments";
        var names = parsed.RootCommandResult.Command.Options.Concat(parsed.CommandResult.Command.Options)
            .SelectMany(option => option.Aliases.Append(option.Name))
            .ToHashSet(StringComparer.Ordinal);
        bool afterSeparator = false;
        bool leadingDirectiveRun = true;
        for (int index = 0; index < args.Count; index++)
        {
            string token = args[index];
            if (leadingDirectiveRun)
            {
                if (token == parsed.RootCommandResult.Command.Name)
                {
                    continue;
                }

                if (token.Length > 2 && token[0] == '[' && token[1] is not (']' or ':') && token[^1] == ']')
                {
                    return token;
                }

                leadingDirectiveRun = false;
            }

            if (token == "--")
            {
                afterSeparator = true;
                continue;
            }

            if (afterSeparator || token == "-")
            {
                continue;
            }

            if (!token.StartsWith("-", StringComparison.Ordinal) && !token.StartsWith("/", StringComparison.Ordinal))
            {
                continue;
            }

            string name = OptionName(token);
            if (helpAliases.Contains(name) || name == "--version")
            {
                if (token != name)
                {
                    return token;
                }

                continue;
            }

            if (!token.StartsWith("-", StringComparison.Ordinal))
            {
                continue;
            }

            if (!names.Contains(name))
            {
                return token;
            }

            if (name is "--read-only" or "--strict" or "--allow-tenant-override" or "--clear" or "--lint"
                && token != name && !bool.TryParse(token[(name.Length + 1)..], out _))
            {
                invalidArgument = GlobalOptionsBinding.PublicArgumentName(name);
                return token;
            }

            if (name == "--transport" && token.Length > name.Length
                && token[(name.Length + 1)..].StartsWith("-", StringComparison.Ordinal))
            {
                return token;
            }

            if (token == name && index + 1 < args.Count && args[index + 1] != "--")
            {
                string next = args[index + 1];
                string nextName = OptionName(next);
                if ((helpAliases.Contains(nextName) || nextName == "--version") && next != nextName)
                {
                    return next;
                }

                if (!next.StartsWith("--", StringComparison.Ordinal)
                    && (name != "--transport" || !next.StartsWith("-", StringComparison.Ordinal)))
                {
                    // The parser decides whether this token is a value or a positional argument.
                    if (name is not ("--read-only" or "--strict" or "--allow-tenant-override" or "--clear" or "--lint")
                        || bool.TryParse(next, out _))
                    {
                        index++;
                    }
                }
            }
        }

        return null;
    }

    private static OperationError ParseFailure(ParseResult parsed, IReadOnlyList<string> args)
    {
        string? option = parsed.Errors.Select(error => error.SymbolResult)
            .OfType<OptionResult>().Select(result => result.Option.Name).FirstOrDefault();
        if (option is null)
        {
            bool afterSeparator = false;
            for (int index = 0; index < args.Count; index++)
            {
                string token = args[index];
                if (token == "--")
                {
                    afterSeparator = true;
                    continue;
                }

                if (afterSeparator)
                {
                    continue;
                }

                string name = OptionName(token);
                if (name is not ("--read-only" or "--strict" or "--allow-tenant-override" or "--clear" or "--lint"))
                {
                    continue;
                }

                string? value = token == name
                    ? index + 1 < args.Count && args[index + 1] != "--"
                        && !args[index + 1].StartsWith("-", StringComparison.Ordinal) ? args[index + 1] : null
                    : token[(name.Length + 1)..];
                if (value is not null && parsed.UnmatchedTokens.Contains(value) && !bool.TryParse(value, out _))
                {
                    option = name;
                    break;
                }
            }
        }

        string argument = option is null ? "arguments" : GlobalOptionsBinding.PublicArgumentName(option);
        return Invalid(argument, "The command arguments are missing or invalid. Run with --help for usage.");
    }

    private static string[] CommandPath(Command command)
    {
        var parts = new List<string>();
        for (Command? current = command; current?.Parents.OfType<Command>().FirstOrDefault() is Command parent; current = parent)
        {
            parts.Add(current.Name);
        }

        parts.Reverse();
        return parts.ToArray();
    }

    /// <summary>Builds the command tree used by the invocation parser.</summary>
    internal RootCommand CreateRoot()
    {
        RootCommand root = new("Hexalith MCP and CLI gateway tool");
        root.Directives.Remove(root.Directives.OfType<SuggestDirective>().Single());
        _globals.AddTo(root);
        root.Subcommands.Add(CreateModules());
        root.Subcommands.Add(CreateOperations());
        root.Subcommands.Add(CreateDescribe());
        root.Subcommands.Add(CreateSend());
        root.Subcommands.Add(CreateQuery());
        root.Subcommands.Add(CreateConfig());
        root.Subcommands.Add(CreateMcp());
        return root;
    }

    private Command CreateModules()
    {
        Command command = new("modules", "List declared or gateway-served modules");
        command.SetAction((parsed, cancellationToken) => RunAsync(parsed,
            async (services, settings, token) =>
            {
                PreflightConnectedDiscovery(settings);
                CatalogLookupResult<ModulesDocument> result = await services.GetRequiredService<ICatalog>()
                    .ListModulesAsync(token).ConfigureAwait(false);
                return await WriteResultAsync(result.Document, result.Error, settings, token,
                    tableHeader: "NAME\tOPERATIONS\tDESCRIPTION").ConfigureAwait(false);
            }, cancellationToken));
        return command;
    }

    private Command CreateOperations()
    {
        Argument<string?> module = new("module") { Description = "Canonical module name", Arity = ArgumentArity.ZeroOrOne };
        Option<string?> kind = new("--kind") { Description = "read or write" };
        Command command = new("operations", "List a module's operations");
        command.Arguments.Add(module);
        command.Options.Add(kind);
        command.SetAction((parsed, cancellationToken) => RunAsync(parsed,
            async (services, settings, token) =>
            {
                string? name = parsed.GetValue(module);
                if (string.IsNullOrWhiteSpace(name))
                {
                    return await CliOutput.WriteErrorAsync(Invalid("module", "module is required and must be non-empty"), token)
                        .ConfigureAwait(false);
                }

                string? filter = parsed.GetValue(kind);
                if (filter is not null && filter is not ("read" or "write"))
                {
                    return await CliOutput.WriteErrorAsync(Invalid("kind", "kind must be read or write"), token)
                        .ConfigureAwait(false);
                }

                PreflightConnectedDiscovery(settings);
                CatalogLookupResult<OperationsDocument> result = await services.GetRequiredService<ICatalog>()
                    .ListOperationsAsync(name, filter, token).ConfigureAwait(false);
                return await WriteResultAsync(result.Document, result.Error, settings, token,
                    tableHeader: "NAME\tKIND\tEXECUTABLE\tREASON\tDESCRIPTION").ConfigureAwait(false);
            }, cancellationToken));
        return command;
    }

    private Command CreateDescribe()
    {
        Argument<string?> operation = new("operation") { Description = "Canonical operation name", Arity = ArgumentArity.ZeroOrOne };
        Option<bool> lint = new("--lint") { Description = "Exit 1 when description lint findings exist" };
        Command command = new("describe", "Describe one operation");
        command.Arguments.Add(operation);
        command.Options.Add(lint);
        command.SetAction((parsed, cancellationToken) => RunAsync(parsed,
            async (services, settings, token) =>
            {
                string? name = parsed.GetValue(operation);
                if (string.IsNullOrWhiteSpace(name))
                {
                    return await CliOutput.WriteErrorAsync(Invalid("operation", "operation is required and must be non-empty"), token)
                        .ConfigureAwait(false);
                }

                PreflightConnectedDiscovery(settings);
                CatalogLookupResult<OperationDescriptionDocument> result = await services.GetRequiredService<ICatalog>()
                    .DescribeAsync(name, token).ConfigureAwait(false);
                int exit = await WriteResultAsync(result.Document, result.Error, settings, token).ConfigureAwait(false);
                return exit == 0 && parsed.GetValue(lint) && result.Document!.LintFindings.Count > 0 ? 1 : exit;
            }, cancellationToken));
        return command;
    }

    private Command CreateSend()
    {
        Argument<string?> operation = new("operation") { Description = "Canonical write operation", Arity = ArgumentArity.ZeroOrOne };
        Option<string?> payload = new("--payload") { Description = "JSON, @file, or - for stdin" };
        Option<string?> aggregateId = new("--aggregate-id") { Description = "Must equal the payload aggregate identifier; canonical uppercase ULID in ULID-kind modules" };
        Option<string?> correlationId = new("--correlation-id") { Description = "Caller-supplied canonical uppercase ULID correlation identifier" };
        Option<string?> idempotencyKey = new("--idempotency-key") { Description = "Caller-supplied canonical uppercase ULID idempotency key" };
        Option<string[]> extensions = new("--extension") { Description = "Allowlisted key=value; repeatable" };
        Command command = new("send", "Submit a declared command");
        command.Arguments.Add(operation);
        command.Options.Add(payload);
        command.Options.Add(aggregateId);
        command.Options.Add(correlationId);
        command.Options.Add(idempotencyKey);
        command.Options.Add(extensions);
        command.SetAction((parsed, cancellationToken) => RunAsync(parsed,
            async (services, settings, token) =>
            {
                string? name = parsed.GetValue(operation);
                if (string.IsNullOrWhiteSpace(name))
                {
                    return await CliOutput.WriteErrorAsync(Invalid("operation", "operation is required and must be non-empty"), token)
                        .ConfigureAwait(false);
                }

                if (settings.ReadOnly)
                {
                    // Core owns lookup, kind, and availability ordering; no payload input is needed for refusal.
                    OperationOutcome refusal = await services.GetRequiredService<IOperationExecutor>()
                        .ExecuteAsync(new SendCommandArguments(name, string.Empty),
                            services.GetRequiredService<EnvelopeContext>(), token).ConfigureAwait(false);
                    return await WriteResultAsync(refusal.Document, refusal.Error, settings, token).ConfigureAwait(false);
                }

                string? rawPayload = parsed.GetValue(payload);
                if (string.Equals(rawPayload, "-", StringComparison.Ordinal)
                    && string.Equals(settings.TokenSource, TokenSourceKinds.BearerStdin, StringComparison.Ordinal))
                {
                    return await CliOutput.WriteErrorAsync(
                        Invalid("payload", "Standard input payload ('--payload -') cannot be combined with tokenSource 'bearer-stdin'."),
                        token).ConfigureAwait(false);
                }

                (string? content, bool fileReadFailed) = await ReadPayloadAsync(rawPayload, settings.TokenSource == TokenSourceKinds.BearerStdin, token).ConfigureAwait(false);
                if (fileReadFailed)
                {
                    return await CliOutput.WriteErrorAsync(Invalid("payload", "Unable to read the payload file."), token)
                        .ConfigureAwait(false);
                }

                if (content is null)
                {
                    return await CliOutput.WriteErrorAsync(Invalid("payload", "payload JSON, @file, or stdin is required"), token)
                        .ConfigureAwait(false);
                }

                var map = new Dictionary<string, string>(StringComparer.Ordinal);
                foreach (string entry in parsed.GetValue(extensions) ?? [])
                {
                    int separator = entry.IndexOf('=');
                    if (separator < 1 || !map.TryAdd(entry[..separator], entry[(separator + 1)..]))
                    {
                        return await CliOutput.WriteErrorAsync(Invalid("extensions", "each extension must be a unique key=value"), token)
                            .ConfigureAwait(false);
                    }
                }

                var call = new SendCommandArguments(name, content, AggregateId: parsed.GetValue(aggregateId),
                    CorrelationId: parsed.GetValue(correlationId), IdempotencyKey: parsed.GetValue(idempotencyKey),
                    Extensions: map.Count == 0 ? null : map);
                OperationOutcome result = await services.GetRequiredService<IOperationExecutor>()
                    .ExecuteAsync(call, services.GetRequiredService<EnvelopeContext>(), token,
                        _ => Task.FromResult(PreflightError(settings.Output))).ConfigureAwait(false);
                try
                {
                    return await WriteResultAsync(result.Document, result.Error, settings, token).ConfigureAwait(false);
                }
                catch (Exception) when (settings.Output is not null && result.Document is Core.Execution.CommandResult accepted)
                {
                    return await CliOutput.WriteErrorAsync(new OperationError("internal_error",
                        Message: $"The Gateway accepted command {accepted.MessageId}, but the result could not be written.",
                        CorrelationId: accepted.CorrelationId), token).ConfigureAwait(false);
                }
            }, cancellationToken, deferNonAsciiTenantValidation: true));
        return command;
    }

    private Command CreateQuery()
    {
        Argument<string?> operation = new("operation") { Description = "Canonical read operation", Arity = ArgumentArity.ZeroOrOne };
        Option<string?> payload = new("--payload") { Description = "JSON, @file, or - for stdin" };
        Option<string?> aggregateId = new("--aggregate-id") { Description = "Explicit aggregate identifier; canonical uppercase ULID in ULID-kind modules" };
        Option<string?> entityId = new("--entity-id") { Description = "Gateway entity identifier (1-256 ASCII characters). Start and end with a letter or digit. Inside, dots, underscores and hyphens are also allowed." };
        Option<int?> pageSize = new("--page-size") { Description = "Requested number of items per page, 1 to 200." };
        Option<int?> offset = new("--offset") { Description = "Number of items to skip, 0 to 2147483647. Omit when using a nonblank cursor." };
        Option<string?> cursor = new("--cursor") { Description = "Continuation cursor, up to 4096 UTF-16 code units. A nonblank cursor excludes --offset, even 0." };
        Command command = new("query", "Run a declared query");
        command.Arguments.Add(operation);
        command.Options.Add(payload);
        command.Options.Add(aggregateId);
        command.Options.Add(entityId);
        command.Options.Add(pageSize);
        command.Options.Add(offset);
        command.Options.Add(cursor);
        command.SetAction((parsed, cancellationToken) => RunAsync(parsed,
            async (services, settings, token) =>
            {
                string? name = parsed.GetValue(operation);
                if (string.IsNullOrWhiteSpace(name))
                {
                    return await CliOutput.WriteErrorAsync(Invalid("operation", "operation is required and must be non-empty"), token)
                        .ConfigureAwait(false);
                }

                string? rawPayload = parsed.GetValue(payload);
                if (string.Equals(rawPayload, "-", StringComparison.Ordinal)
                    && string.Equals(settings.TokenSource, TokenSourceKinds.BearerStdin, StringComparison.Ordinal))
                {
                    return await CliOutput.WriteErrorAsync(
                        Invalid("payload", "Standard input payload ('--payload -') cannot be combined with tokenSource 'bearer-stdin'."),
                        token).ConfigureAwait(false);
                }

                (string? content, bool fileReadFailed) = await ReadPayloadAsync(rawPayload, settings.TokenSource == TokenSourceKinds.BearerStdin, token).ConfigureAwait(false);
                if (fileReadFailed)
                {
                    return await CliOutput.WriteErrorAsync(Invalid("payload", "Unable to read the payload file."), token)
                        .ConfigureAwait(false);
                }

                if (content is null)
                {
                    return await CliOutput.WriteErrorAsync(Invalid("payload", "payload JSON, @file, or stdin is required"), token)
                        .ConfigureAwait(false);
                }

                var call = new RunQueryArguments(name, content, AggregateId: parsed.GetValue(aggregateId),
                    EntityId: parsed.GetValue(entityId), PageSize: parsed.GetValue(pageSize),
                    Offset: parsed.GetValue(offset), Cursor: parsed.GetValue(cursor));
                OperationOutcome result = await services.GetRequiredService<IOperationExecutor>()
                    .ExecuteAsync(call, services.GetRequiredService<EnvelopeContext>(), token,
                        _ => Task.FromResult(PreflightError(settings.Output))).ConfigureAwait(false);
                return await WriteResultAsync(result.Document, result.Error, settings, token).ConfigureAwait(false);
            }, cancellationToken, deferNonAsciiTenantValidation: true));
        return command;
    }

    private Command CreateConfig()
    {
        Command config = new("config", "Inspect and manage mcpcli profile settings");
        Command current = new("current", "Show resolved settings and sources");
        current.SetAction((parsed, cancellationToken) => RunAsync(parsed,
            (services, settings, token) =>
            {
                _ = services;
                object document = new
                {
                    profile = settings.Profile,
                    gateway = settings.Gateway?.ToString(),
                    issuer = settings.Issuer?.ToString(),
                    audience = settings.Audience,
                    tokenSource = settings.TokenSource,
                    token = ProfileStore.MaskToken(settings.Token),
                    settings.Tenant,
                    settings.AllowTenantOverride,
                    allowedExtensions = settings.AllowedExtensions
                        .OrderBy(extension => extension, StringComparer.OrdinalIgnoreCase)
                        .ThenBy(extension => extension, StringComparer.Ordinal)
                        .ToArray(),
                    settings.Format,
                    settings.Output,
                    settings.ReadOnly,
                    settings.Strict,
                    settings.Sources,
                };
                return WriteResultAsync(document, null, settings, token, tableHeader: "FIELD\tVALUE");
            }, cancellationToken));
        config.Subcommands.Add(current);
        config.Subcommands.Add(CreateConfigProfile());
        config.Subcommands.Add(CreateConfigUse());
        config.Subcommands.Add(CreateConfigSet());
        return config;
    }

    private Command CreateConfigProfile()
    {
        Command profile = new("profile", "Manage named connection profiles");
        Command list = new("list", "List profile names and masked credentials");
        list.SetAction((parsed, token) =>
        {
            Func<string, string?> readEnv = CreateInvocationEnvironmentReader();
            SettingsInput input = _globals.Read(parsed);
            OperationError? flagError = RejectDisallowedOverrides(input, readEnv)
                ?? RejectConnectionFlags(input, "config profile list");
            if (flagError is not null)
            {
                return CliOutput.WriteErrorAsync(flagError, token);
            }

            return RunManagementAsync(parsed, (_, settings, cancellationToken) =>
            {
                ProfileSnapshot snapshot = _profileStore.Read();
                object document = new
                {
                    activeProfile = snapshot.ActiveProfile,
                    profiles = snapshot.Profiles.OrderBy(entry => entry.Key, StringComparer.Ordinal)
                        .Select(entry => new
                        {
                            name = entry.Key,
                            gateway = entry.Value.Gateway,
                            issuer = entry.Value.Issuer,
                            audience = entry.Value.Audience,
                            tokenSource = entry.Value.TokenSource,
                            token = ProfileStore.MaskToken(entry.Value.Token),
                            format = entry.Value.Format,
                            tenant = entry.Value.Tenant,
                            allowTenantOverride = entry.Value.AllowTenantOverride,
                            allowedExtensions = entry.Value.AllowedExtensions ?? [],
                        }).ToArray(),
                };
                return WriteResultAsync(document, null, settings, cancellationToken, tableHeader: "FIELD\tVALUE");
            }, token, readEnv);
        });

        Argument<string?> addName = new("name") { Description = "Case-sensitive profile name (1-64 ASCII letters, digits, underscores or hyphens). For a leading hyphen, put options first and the name after --.", Arity = ArgumentArity.ZeroOrOne };
        Option<string?> addTokenInput = CreateTokenInputOption();
        Command add = new("add", "Add or replace an atomic v2 connection profile. Pass --gateway, --issuer, --audience, and --token-source explicitly. Use --token-input for loopback-token credentials. Set operator fields with config set.");
        add.Arguments.Add(addName);
        add.Options.Add(addTokenInput);
        add.SetAction((parsed, token) =>
        {
            // Operator settings are edited only through config set; an explicit flag here is refused, never dropped.
            Func<string, string?> readEnv = CreateInvocationEnvironmentReader();
            string? mode = parsed.GetValue(addTokenInput);
            SettingsInput input = _globals.Read(parsed);
            OperationError? error = RejectDisallowedOverrides(input, readEnv)
                ?? (input.Tenant is string tenant && !Ascii.IsValid(tenant)
                    ? new OperationError("configuration_invalid", Message: ProfileStore.InvalidTenantMessage)
                    : RejectOperatorFlags(input, "add") ?? ValidateTokenInputMode(mode));
            return error is not null
                ? CliOutput.WriteErrorAsync(error, token)
                : RunManagementAsync(parsed,
                    (_, settings, cancellationToken) => AddProfileAsync(parsed, addName, mode, settings, cancellationToken), token, readEnv);
        });

        Argument<string?> rotateName = new("name") { Description = "Existing case-sensitive loopback-token profile name.", Arity = ArgumentArity.ZeroOrOne };
        Option<string?> rotateTokenInput = CreateTokenInputOption();
        Command rotate = new("rotate-token", "Replace a loopback-token profile credential while preserving the other stored settings.");
        rotate.Arguments.Add(rotateName);
        rotate.Options.Add(rotateTokenInput);
        rotate.SetAction((parsed, token) =>
        {
            Func<string, string?> readEnv = CreateInvocationEnvironmentReader();
            SettingsInput input = _globals.Read(parsed);
            OperationError? flagError = RejectDisallowedOverrides(input, readEnv)
                ?? RejectConnectionFlags(input, "config profile rotate-token", rejectToken: false)
                ?? RejectOperatorFlags(input, "rotate-token");
            if (flagError is not null)
            {
                return CliOutput.WriteErrorAsync(flagError, token);
            }

            string? name = parsed.GetValue(rotateName);
            if (name is null)
            {
                return CliOutput.WriteErrorAsync(Invalid("name", "profile name is required"), token);
            }

            string? mode = parsed.GetValue(rotateTokenInput);
            if (mode is null || input.Token is not null)
            {
                return CliOutput.WriteErrorAsync(Invalid("token", "provide --token-input for rotation without --token"), token);
            }

            OperationError? modeError = ValidateTokenInputMode(mode);
            return modeError is not null
                ? CliOutput.WriteErrorAsync(modeError, token)
                : RunManagementAsync(parsed, async (_, settings, cancellationToken) =>
                {
                    (string gatewayUrl, string issuerUrl, string audience) = _profileStore.ValidateRotation(name);
                    PreflightOutput(settings.Output);
                    string credential = await ProfileTokenInput.ReadAsync(mode, cancellationToken).ConfigureAwait(false);
                    cancellationToken.ThrowIfCancellationRequested();
                    ProfileSnapshot snapshot = _profileStore.RotateToken(name, gatewayUrl, issuerUrl, audience, credential, cancellationToken);
                    return await WriteResultAsync(new { name, activeProfile = snapshot.ActiveProfile }, null, settings,
                        cancellationToken, tableHeader: "FIELD\tVALUE").ConfigureAwait(false);
                }, token, readEnv);
        });

        Argument<string?> removeName = new("name") { Description = "Name of the profile to remove. Removing the active profile clears the selection.", Arity = ArgumentArity.ZeroOrOne };
        Command remove = new("remove", "Remove a connection profile");
        remove.Arguments.Add(removeName);
        remove.SetAction((parsed, token) =>
        {
            Func<string, string?> readEnv = CreateInvocationEnvironmentReader();
            SettingsInput input = _globals.Read(parsed);
            OperationError? flagError = RejectDisallowedOverrides(input, readEnv)
                ?? RejectConnectionFlags(input, "config profile remove");
            if (flagError is not null)
            {
                return CliOutput.WriteErrorAsync(flagError, token);
            }

            return RunManagementAsync(parsed, (_, settings, cancellationToken) =>
            {
                string? name = parsed.GetValue(removeName);
                if (name is null)
                {
                    return CliOutput.WriteErrorAsync(Invalid("name", "profile name is required"), cancellationToken);
                }

                _profileStore.ValidateRemove(name);
                PreflightOutput(settings.Output);
                ProfileSnapshot snapshot = _profileStore.Remove(name);
                return WriteResultAsync(new { name, activeProfile = snapshot.ActiveProfile }, null, settings, cancellationToken, tableHeader: "FIELD\tVALUE");
            }, token, readEnv);
        });

        profile.Subcommands.Add(list);
        profile.Subcommands.Add(add);
        profile.Subcommands.Add(rotate);
        profile.Subcommands.Add(remove);
        return profile;
    }

    private static Option<string?> CreateTokenInputOption()
        => new("--token-input") { Description = "Read the token from a non-echoing terminal prompt (prompt) or from redirected standard input (stdin). Use without --token." };

    private static OperationError? ValidateTokenInputMode(string? mode)
        => mode is null or "prompt" or "stdin" ? null : Invalid("tokenInput", "Token input must be prompt or stdin.");

    private async Task<int> AddProfileAsync(ParseResult parsed, Argument<string?> addName,
        string? mode, ResolvedSettings settings, CancellationToken cancellationToken)
    {
        string? name = parsed.GetValue(addName);
        SettingsInput input = _globals.Read(parsed);
        if (name is null)
        {
            return await CliOutput.WriteErrorAsync(Invalid("name", "profile name is required"), cancellationToken).ConfigureAwait(false);
        }

        if (input.Gateway is null)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("configuration_invalid", Message: "--gateway is required for profile add"), cancellationToken).ConfigureAwait(false);
        }

        if (input.Issuer is null)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("configuration_invalid", Message: "--issuer is required for profile add"), cancellationToken).ConfigureAwait(false);
        }

        if (input.Audience is null)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("configuration_invalid", Message: "--audience is required for profile add"), cancellationToken).ConfigureAwait(false);
        }

        if (input.TokenSource is null)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("configuration_invalid", Message: "--token-source is required for profile add"), cancellationToken).ConfigureAwait(false);
        }

        if (mode is not null && input.Token is not null)
        {
            return await CliOutput.WriteErrorAsync(Invalid("token", "provide --token or --token-input"),
                cancellationToken).ConfigureAwait(false);
        }

        // Add replaces the whole record with only the supplied atomic connection fields; the store rejects a
        // supplied-but-invalid name or value as configuration_invalid.
        var profile = new ConnectionProfile(input.Gateway, input.Issuer, input.Audience, input.TokenSource, input.Token, input.Format);
        _profileStore.ValidateAdd(name, profile, tokenInput: mode is not null);
        PreflightOutput(settings.Output);
        if (mode is not null)
        {
            profile = profile with { Token = await ProfileTokenInput.ReadAsync(mode, cancellationToken).ConfigureAwait(false) };
            cancellationToken.ThrowIfCancellationRequested();
        }

        ProfileSnapshot snapshot = _profileStore.AddWithCancellation(name, profile, cancellationToken);
        return await WriteResultAsync(new { name, activeProfile = snapshot.ActiveProfile }, null, settings,
            cancellationToken, tableHeader: "FIELD\tVALUE").ConfigureAwait(false);
    }

    private static OperationError? RejectConnectionFlags(SettingsInput input, string verb, bool rejectToken = true)
        => input.Gateway is not null
            ? Invalid("gateway", $"{verb} does not accept --gateway/--url; use config profile add to change the Gateway URL")
            : input.Issuer is not null
                ? Invalid("issuer", $"{verb} does not accept --issuer; use config profile add to change connection settings")
                : input.Audience is not null
                    ? Invalid("audience", $"{verb} does not accept --audience; use config profile add to change connection settings")
                    : input.TokenSource is not null
                        ? Invalid("tokenSource", $"{verb} does not accept --token-source; use config profile add to change connection settings")
                        : rejectToken && input.Token is not null
                            ? Invalid("token", $"{verb} does not accept --token; use config profile add or rotate-token to change credentials")
                            : null;

    private Func<string, string?> CreateInvocationEnvironmentReader()
    {
        Func<string, string?> source = _readEnvironment ?? Environment.GetEnvironmentVariable;
        var cache = new Dictionary<string, string?>(StringComparer.Ordinal);
        return name =>
        {
            if (!cache.TryGetValue(name, out string? value))
            {
                value = source(name);
                cache[name] = value;
            }

            return value;
        };
    }

    private static OperationError? RejectDisallowedOverrides(SettingsInput input, Func<string, string?> readEnv)
    {
        var overrideEnv = new Dictionary<string, string?>(StringComparer.Ordinal)
        {
            ["EVENTSTORE_ACTOR"] = readEnv("EVENTSTORE_ACTOR"),
            ["EVENTSTORE_SURFACE"] = readEnv("EVENTSTORE_SURFACE"),
        };
        return SettingsResolver.ValidateDisallowedOverrides(input, overrideEnv);
    }

    private static OperationError? RejectOperatorFlags(SettingsInput input, string verb)
        => input.Tenant is not null ? OperatorFlag(verb, "tenant", "--tenant")
            : input.AllowTenantOverride is not null ? OperatorFlag(verb, "allowTenantOverride", "--allow-tenant-override")
            : null;

    private static OperationError OperatorFlag(string verb, string field, string flag)
        => Invalid(field, $"config profile {verb} does not accept {flag} and wrote nothing; rerun it without {flag}, then run config set PROFILE {field} VALUE");

    private Command CreateConfigUse()
    {
        Argument<string?> name = new("name") { Description = "Existing case-sensitive profile name to activate. Omit with --clear.", Arity = ArgumentArity.ZeroOrOne };
        Option<bool> clear = new("--clear") { Description = "Clear the active profile" };
        Command use = new("use", "Select or clear the active profile");
        use.Arguments.Add(name);
        use.Options.Add(clear);
        use.SetAction((parsed, token) =>
        {
            Func<string, string?> readEnv = CreateInvocationEnvironmentReader();
            SettingsInput input = _globals.Read(parsed);
            OperationError? flagError = RejectDisallowedOverrides(input, readEnv)
                ?? RejectConnectionFlags(input, "config use");
            if (flagError is not null)
            {
                return CliOutput.WriteErrorAsync(flagError, token);
            }

            return RunManagementAsync(parsed, (_, settings, cancellationToken) =>
            {
                string? selected = parsed.GetValue(name);
                bool shouldClear = parsed.GetValue(clear);
                if (shouldClear == (selected is not null))
                {
                    return CliOutput.WriteErrorAsync(Invalid("name", "provide a profile name or --clear"), cancellationToken);
                }

                _profileStore.ValidateUse(shouldClear ? null : selected);
                PreflightOutput(settings.Output);
                ProfileSnapshot snapshot = _profileStore.Use(shouldClear ? null : selected);
                return WriteResultAsync(new { activeProfile = snapshot.ActiveProfile }, null, settings, cancellationToken, tableHeader: "FIELD\tVALUE");
            }, token, readEnv);
        });
        return use;
    }

    private Command CreateConfigSet()
    {
        Argument<string?> name = new("profile") { Description = "Existing case-sensitive profile name.", Arity = ArgumentArity.ZeroOrOne };
        Argument<string?> field = new("field") { Description = "One of tenant, allowTenantOverride or allowedExtensions.", Arity = ArgumentArity.ZeroOrOne };
        Argument<string?> value = new("value") { Description = "A tenant must be 1–64 ASCII letters, digits, or hyphens and start and end with a letter or digit. The profile keeps the supplied spelling; requests use its lowercase form. For allowTenantOverride use true, false, 1 or 0. For allowedExtensions use comma-separated keys without spaces, or an empty string to clear.", Arity = ArgumentArity.ZeroOrOne };
        Option<bool> clear = new("--clear")
        {
            Description = "Remove the stored tenant. Omit the value argument.",
            Arity = ArgumentArity.Zero,
        };
        Command set = new("set", "Set tenant, allowTenantOverride, or allowedExtensions");
        set.Arguments.Add(name);
        set.Arguments.Add(field);
        set.Arguments.Add(value);
        set.Options.Add(clear);
        set.SetAction((parsed, token) =>
        {
            Func<string, string?> readEnv = CreateInvocationEnvironmentReader();
            SettingsInput input = _globals.Read(parsed);
            OperationError? flagError = RejectDisallowedOverrides(input, readEnv)
                ?? RejectConnectionFlags(input, "config set");
            if (flagError is not null)
            {
                return CliOutput.WriteErrorAsync(flagError, token);
            }

            return RunManagementAsync(parsed, (_, settings, cancellationToken) =>
            {
                string? selected = parsed.GetValue(name);
                string? key = parsed.GetValue(field);
                string? content = parsed.GetValue(value);
                bool shouldClear = parsed.GetValue(clear);
                if (selected is null || key is null || shouldClear == (content is not null))
                {
                    return CliOutput.WriteErrorAsync(Invalid("set", "provide a profile, a field, and either a value or --clear"), cancellationToken);
                }

                // Supplied names, fields, and values are validated by the store and fail as configuration_invalid.
                _profileStore.ValidateSetField(selected, key, content);
                PreflightOutput(settings.Output);
                _profileStore.SetField(selected, key, content);
                return WriteResultAsync(new { profile = selected, field = key }, null, settings, cancellationToken, tableHeader: "FIELD\tVALUE");
            }, token, readEnv);
        });
        return set;
    }

    private Command CreateMcp()
    {
        Option<string?> transport = new("--transport") { Description = "stdio (default). HTTP transport is planned for the next release." };
        Command command = new("mcp", "Serve the generic MCP tools over stdio. Explicit --format table and --output are rejected.");
        command.Options.Add(transport);
        command.SetAction((parsed, cancellationToken) => RunMcpAsync(parsed, parsed.GetValue(transport), cancellationToken));
        return command;
    }

    private async Task<int> RunMcpAsync(ParseResult parsed, string? transport, CancellationToken cancellationToken)
    {
        if (transport is not null && transport != "stdio")
        {
            return await WriteMcpErrorAsync(new OperationError("unsupported_transport",
                Message: "Only stdio transport is available; HTTP transport is planned for the next release."), cancellationToken).ConfigureAwait(false);
        }

        IHost? host = null;
        try
        {
            SettingsInput input = _globals.Read(parsed);
            if (input.Format is not null && input.Format != "json")
            {
                return await WriteMcpErrorAsync(Invalid("format", "MCP stdio accepts only explicit json format."),
                    cancellationToken).ConfigureAwait(false);
            }

            if (input.Output is not null)
            {
                return await WriteMcpErrorAsync(Invalid("output", "MCP stdio cannot write protocol output to a file."),
                    cancellationToken).ConfigureAwait(false);
            }

            host = HostFactory.Create(input, _profileStore, out OperationError? error,
                mcp: true, _manifest, _readEnvironment, configureServices: _configureMcpServices);
            if (error is not null)
            {
                return await WriteMcpErrorAsync(error, cancellationToken).ConfigureAwait(false);
            }

            IHost invocationHost = host ?? throw new InvalidOperationException("Settings resolution produced no host or error.");
            ResolvedSettings settings = invocationHost.Services.GetRequiredService<ResolvedSettings>();
            if (string.Equals(settings.TokenSource, TokenSourceKinds.BearerStdin, StringComparison.Ordinal))
            {
                host?.Dispose();
                host = null;
                return await WriteMcpErrorAsync(new OperationError("configuration_invalid",
                    Message: "Token source 'bearer-stdin' cannot be used with MCP stdio because standard input is reserved for JSON-RPC messages."),
                    cancellationToken).ConfigureAwait(false);
            }

            CatalogAccess catalog = invocationHost.Services.GetRequiredService<CatalogProvider>()
                .GetForDiscovery(settings.Strict, connected: settings.Gateway is not null);
            if (catalog.Catalog is null)
            {
                host?.Dispose();
                host = null;
                return await WriteMcpErrorAsync(new OperationError(catalog.ErrorCode ?? "internal_error",
                    Message: catalog.Message), cancellationToken).ConfigureAwait(false);
            }

            try
            {
                if (_startMcp is not null)
                {
                    await _startMcp(invocationHost, cancellationToken).ConfigureAwait(false);
                }
                else if (_runMcp is null)
                {
                    await invocationHost.StartAsync(cancellationToken).ConfigureAwait(false);
                }
            }
            catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
            {
                invocationHost.Dispose();
                return 0;
            }
        }
        catch (Exception)
        {
            host?.Dispose();
            return await WriteMcpErrorAsync(new OperationError("internal_error", Message: "MCP server failed."),
                cancellationToken).ConfigureAwait(false);
        }

        try
        {
            IHost invocationHost = host ?? throw new InvalidOperationException("MCP startup produced no host or error.");
            return _runMcp is null
                ? await RunMcpHostAsync(invocationHost, cancellationToken).ConfigureAwait(false)
                : await _runMcp(invocationHost, cancellationToken).ConfigureAwait(false);
        }
        catch (Exception)
        {
            await Console.Error.WriteLineAsync(StoppedUnexpectedly).ConfigureAwait(false);
            return 2;
        }
        finally
        {
            host?.Dispose();
        }
    }

    private static async Task<int> WriteMcpErrorAsync(OperationError error, CancellationToken cancellationToken)
    {
        await Console.Error.WriteAsync((McpCliJson.SerializeText(new { error }) + "\n").AsMemory(),
            cancellationToken).ConfigureAwait(false);
        return 2;
    }

    /// <summary>Waits for shutdown and distinguishes normal completion from a faulted hosted service.</summary>
    /// <param name="host">The started MCP host.</param>
    /// <param name="cancellationToken">The cancellation token for shutdown.</param>
    /// <returns>Zero for a normal shutdown, or two for a serving failure.</returns>
    internal static async Task<int> RunMcpHostAsync(IHost host, CancellationToken cancellationToken)
    {
        try
        {
            await host.WaitForShutdownAsync(cancellationToken).ConfigureAwait(false);
        }
        catch (Exception) when (host.Services.GetServices<IHostedService>().OfType<BackgroundService>()
            .Any(service => service.ExecuteTask?.IsFaulted == true))
        {
            // Hosting 11 propagates the service fault through StopAsync. Normalize it
            // to the same bounded diagnostic and exit used by earlier hosting versions.
        }

        // Earlier hosts can complete shutdown despite a faulted ExecuteTask.
        if (host.Services.GetServices<IHostedService>().OfType<BackgroundService>()
            .Any(service => service.ExecuteTask?.IsFaulted == true))
        {
            await Console.Error.WriteLineAsync(StoppedUnexpectedly).ConfigureAwait(false);
            return 2;
        }

        return 0;
    }

    private Task<int> RunAsync(ParseResult parsed,
        Func<IServiceProvider, ResolvedSettings, CancellationToken, Task<int>> action,
        CancellationToken cancellationToken,
        bool deferNonAsciiTenantValidation = false)
        => RunAsync(parsed, action, presentationOnly: false, cancellationToken, deferNonAsciiTenantValidation);

    private Task<int> RunManagementAsync(ParseResult parsed,
        Func<IServiceProvider, ResolvedSettings, CancellationToken, Task<int>> action,
        CancellationToken cancellationToken,
        Func<string, string?>? readEnvironment = null)
        => RunAsync(parsed, action, presentationOnly: true, cancellationToken, readEnvironment: readEnvironment);

    private async Task<int> RunAsync(ParseResult parsed,
        Func<IServiceProvider, ResolvedSettings, CancellationToken, Task<int>> action,
        bool presentationOnly,
        CancellationToken cancellationToken,
        bool deferNonAsciiTenantValidation = false,
        Func<string, string?>? readEnvironment = null)
    {
        // Host configuration errors can name files; only profile validation inside the action is echoed.
        bool actionStarted = false;
        try
        {
            IHost? created = HostFactory.Create(_globals.Read(parsed), _profileStore, out OperationError? error,
                manifest: _manifest, readEnvironment: readEnvironment ?? _readEnvironment, presentationOnly: presentationOnly,
                deferNonAsciiTenantValidation: deferNonAsciiTenantValidation);
            if (error is not null)
            {
                return await CliOutput.WriteErrorAsync(error, cancellationToken).ConfigureAwait(false);
            }

            using IHost host = created ?? throw new InvalidOperationException("Settings resolution produced no host or error.");
            ResolvedSettings settings = host.Services.GetRequiredService<ResolvedSettings>();
            actionStarted = true;
            return await action(host.Services, settings, cancellationToken).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            return 130;
        }
        catch (OutputProfilePathException exception)
        {
            return await CliOutput.WriteErrorAsync(exception.Error, cancellationToken).ConfigureAwait(false);
        }
        catch (OutputPreflightException)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("internal_error",
                Message: CliOutput.PreflightFailureMessage), cancellationToken).ConfigureAwait(false);
        }
        catch (ProfileOutputConflictException exception)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("internal_error",
                Message: exception.Message), cancellationToken).ConfigureAwait(false);
        }
        catch (InvalidDataException exception) when (presentationOnly && actionStarted)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("configuration_invalid", Message: exception.Message),
                cancellationToken).ConfigureAwait(false);
        }
        catch (Exception)
        {
            return await CliOutput.WriteErrorAsync(new OperationError("internal_error", Message: "The CLI action failed."),
                cancellationToken).ConfigureAwait(false);
        }
    }

    private static async Task<(string? Content, bool FileReadFailed)> ReadPayloadAsync(
        string? input, bool separateFromStdin, CancellationToken cancellationToken)
    {
        if (input is null)
        {
            return (null, false);
        }

        if (input == "-")
        {
            return (await Console.In.ReadToEndAsync(cancellationToken).ConfigureAwait(false), false);
        }

        if (!input.StartsWith('@'))
        {
            return (input, false);
        }

        try
        {
            string path = input[1..];
            if (!separateFromStdin)
            {
                return (await File.ReadAllTextAsync(path, cancellationToken).ConfigureAwait(false), false);
            }

            // Inspect first so a FIFO or device is never opened for payload input. Open without
            // blocking on Unix if the entry changes, then verify the exact file before reading.
            OutputTarget target = OutputFileType.Inspect(path);
            if (target.Kind != OutputTargetKind.Regular || OutputFileType.IsStandardInput(target))
            {
                return (null, true);
            }

            using var handle = OutputFileType.OpenExisting(path, FileAccess.Read, FileShare.Read);
            target.RequireMatch(OutputFileType.Inspect(handle));
            using var reader = new StreamReader(new FileStream(handle, FileAccess.Read));
            return (await reader.ReadToEndAsync(cancellationToken).ConfigureAwait(false), false);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
        {
            return (null, true);
        }
    }

    private Task<int> WriteResultAsync(object? document, OperationError? error, ResolvedSettings settings,
        CancellationToken cancellationToken, string? tableHeader = null)
        => CliOutput.WriteAsync(document, error, settings, cancellationToken, tableHeader,
            profilePath: error is null && settings.Output is not null ? ResolveOutputProfilePath() : null);

    private void PreflightConnectedDiscovery(ResolvedSettings settings)
    {
        if (settings.Gateway is not null)
        {
            PreflightOutput(settings.Output);
        }
    }

    private OperationError? PreflightError(string? output)
    {
        try
        {
            PreflightOutput(output);
            return null;
        }
        catch (OutputProfilePathException exception)
        {
            return exception.Error;
        }
        catch (OutputPreflightException)
        {
            return new OperationError("internal_error", Message: CliOutput.PreflightFailureMessage);
        }
    }

    private void PreflightOutput(string? output)
    {
        if (output is not null)
        {
            CliOutput.Preflight(output, ResolveOutputProfilePath());
        }
    }

    private string ResolveOutputProfilePath()
    {
        try
        {
            return _profileStore.ProfilePath;
        }
        catch (InvalidDataException exception)
        {
            // ProfileStore path validation uses fixed messages, not the supplied home value.
            throw new OutputProfilePathException("Invalid mcpcli profile file: " + exception.Message);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
        {
            throw new OutputProfilePathException("Unable to resolve the mcpcli profile location.");
        }
    }

    private sealed class OutputProfilePathException(string message) : Exception(message)
    {
        internal OperationError Error => new("configuration_invalid", Message: Message);
    }

    private static OperationError Invalid(string argument, string message)
        => new("invalid_arguments", Message: message, Argument: argument);
}
