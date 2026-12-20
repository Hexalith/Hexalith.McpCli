using System.Reflection;
using System.Text.Json;
using System.Text.Json.Nodes;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Execution;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Core.Settings;
using Microsoft.Extensions.DependencyInjection;
using ModelContextProtocol.Server;
using ModelContextProtocol.Protocol;
using ModelContextProtocol;
using Json.Schema;

namespace Hexalith.McpCli.Mcp;

/// <summary>Registers a fixed set of generic MCP tools for one resolved session.</summary>
public static class McpCliMcpServiceCollectionExtensions
{
    private static readonly string[] ExactQueryArgumentNames = ["pageSize", "offset", "cursor", "aggregateId"];
    private static readonly JsonElement EmptyArguments = JsonSerializer.SerializeToElement(new JsonObject());

    /// <summary>Adds the stdio server and the permitted tool collection.</summary>
    public static IServiceCollection AddMcpCliMcpServer(this IServiceCollection services, ResolvedSettings settings)
    {
        ArgumentNullException.ThrowIfNull(services);
        ArgumentNullException.ThrowIfNull(settings);

        var collection = new McpServerPrimitiveCollection<McpServerTool>();
        collection.Add(Create((Func<IServiceProvider, CancellationToken, Task<ModelContextProtocol.Protocol.CallToolResult>>)McpToolHandlers.ListModules,
            "list_modules", "Purpose: List modules, descriptions, and operation counts. Use when: Starting catalog discovery. Next: Call list_operations with a module name.",
            typeof(ModulesDocument), readOnly: true));
        collection.Add(Create((Func<string, IServiceProvider, CancellationToken, string?, Task<ModelContextProtocol.Protocol.CallToolResult>>)McpToolHandlers.ListOperations,
            "list_operations", "Purpose: List a module's operations, optionally filtered by read or write kind. Use when: Choosing an operation in a known module. Next: Call describe_operation with an operation name.",
            typeof(OperationsDocument), readOnly: true));
        collection.Add(Create((Func<string, IServiceProvider, CancellationToken, Task<ModelContextProtocol.Protocol.CallToolResult>>)McpToolHandlers.DescribeOperation,
            "describe_operation", "Purpose: Show payload schema, optional example, envelope arguments, lint findings, and executability. Use when: Preparing a selected operation. Next: If executable, call run_query for a read or send_command for a write.",
            typeof(OperationDescriptionDocument), readOnly: true));
        if (!settings.ReadOnly)
        {
            collection.Add(Create((Func<string, string, IServiceProvider, CancellationToken, string?, string?, string?, string?,
                IReadOnlyDictionary<string, string>?, Task<ModelContextProtocol.Protocol.CallToolResult>>)McpToolHandlers.SendCommand,
                "send_command", "Purpose: Submit a write through EventStore. Use when: describe_operation shows an executable write and the payload and envelope are ready. Next: Inspect the accepted result or error before any further action. A gateway-timeout or gateway-unreachable error does not prove rejection, so do not resubmit automatically. Cancellation after dispatch can also leave the outcome uncertain.",
                typeof(CommandResult), readOnly: false));
        }

        McpServerTool queryTool = Create((Func<string, string, IServiceProvider, CancellationToken, string?, string?, string?, int?, int?,
            string?, Task<ModelContextProtocol.Protocol.CallToolResult>>)McpToolHandlers.RunQuery,
            "run_query", "Purpose: Read through EventStore and return a document with optional paging. Use when: describe_operation shows an executable read and the payload and envelope are ready. Next: Inspect the document and use the returned cursor for another page when present. Use the exact argument names aggregateId, pageSize, offset, and cursor.",
            typeof(QueryResult), readOnly: true);
        ConstrainQueryArgumentNames(queryTool);
        collection.Add(queryTool);

        var inputSchemas = collection.ToDictionary(tool => tool.ProtocolTool.Name,
            tool => JsonSchema.FromText(tool.ProtocolTool.InputSchema.GetRawText()), StringComparer.Ordinal);

        string version = typeof(McpCliMcpServiceCollectionExtensions).Assembly
            .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion ?? "0.0.0";
        _ = services.AddMcpServer(options =>
        {
            options.ServerInfo = new() { Name = "hexalith", Version = version };
            options.ToolCollection = collection;
            options.Filters.Message.IncomingFilters.Add(next => async (context, cancellationToken) =>
            {
                if (context.JsonRpcMessage is JsonRpcRequest { Method: "tools/call" } request)
                {
                    if (request.Params is not JsonObject)
                    {
                        throw new McpProtocolException("Tool call parameters must be an object.", McpErrorCode.InvalidParams);
                    }

                    // Preserve duplicate properties until validation, before JsonObject indexing or SDK dictionary binding.
                    JsonElement parameters = JsonSerializer.SerializeToElement(request.Params);
                    ValidateUniquePropertyNames(parameters, "Tool call parameter names must be unique ignoring case.");

                    if (!parameters.TryGetProperty("name", out JsonElement toolValue)
                        || toolValue.ValueKind != JsonValueKind.String
                        || toolValue.GetString() is not string toolName)
                    {
                        throw new McpProtocolException("Tool name must be a string.", McpErrorCode.InvalidParams);
                    }

                    JsonElement arguments;
                    if (!parameters.TryGetProperty("arguments", out JsonElement rawArguments))
                    {
                        arguments = EmptyArguments;
                    }
                    else if (rawArguments.ValueKind != JsonValueKind.Object)
                    {
                        throw new McpProtocolException("Tool arguments must be an object.", McpErrorCode.InvalidParams);
                    }
                    else
                    {
                        arguments = rawArguments;
                        ValidateToolArgumentNames(arguments, toolName);
                    }

                    string? required = toolName switch
                    {
                        "list_operations" => "module",
                        "describe_operation" or "send_command" or "run_query" => "operation",
                        _ => null,
                    };
                    if (required is not null && (!arguments.TryGetProperty(required, out JsonElement value)
                        || value.ValueKind != JsonValueKind.String
                        || string.IsNullOrWhiteSpace(value.GetString())))
                    {
                        throw new McpProtocolException($"{required} is required and must be non-empty.", McpErrorCode.InvalidParams);
                    }

                    if (inputSchemas.TryGetValue(toolName, out JsonSchema? schema) && !schema.Evaluate(arguments).IsValid)
                    {
                        throw new McpProtocolException("Tool arguments do not match the input schema.", McpErrorCode.InvalidParams);
                    }

                    if (toolName == "run_query")
                    {
                        foreach (string name in new[] { "pageSize", "offset" })
                        {
                            if (arguments.TryGetProperty(name, out JsonElement number) && number.ValueKind != JsonValueKind.Null
                                && (number.ValueKind != JsonValueKind.Number || !number.TryGetInt32(out _)))
                            {
                                throw new McpProtocolException($"{name} must be representable as an Int32 integer.", McpErrorCode.InvalidParams);
                            }
                        }
                    }
                }

                await next(context, cancellationToken).ConfigureAwait(false);
            });
            options.Filters.Request.ListToolsFilters.Add(next => async (request, cancellationToken) =>
            {
                ModelContextProtocol.Protocol.ListToolsResult result = await next(request, cancellationToken).ConfigureAwait(false);
                string[] permitted = settings.ReadOnly
                    ? ["list_modules", "list_operations", "describe_operation", "run_query"]
                    : ["list_modules", "list_operations", "describe_operation", "send_command", "run_query"];
                var toolsByName = result.Tools.ToDictionary(tool => tool.Name, StringComparer.Ordinal);
                if (toolsByName.Count != permitted.Length || permitted.Any(name => !toolsByName.ContainsKey(name)))
                {
                    throw new InvalidOperationException("MCP tool advertisement differs from the permitted collection.");
                }

                // Advertise the accepted kind values while retaining the existing structured
                // invalid_arguments response for an unsupported string sent by a client.
                var operations = toolsByName["list_operations"];
                JsonNode operationsSchema = JsonNode.Parse(operations.InputSchema.GetRawText())!;
                operationsSchema["properties"]!["kind"]!["enum"] = new JsonArray("read", "write", null);
                operations.InputSchema = JsonSerializer.SerializeToElement(operationsSchema);

                result.Tools = permitted.Select(name => toolsByName[name]).ToArray();
                return result;
            });
        }).WithStdioServerTransport();
        return services;
    }

    private static void ConstrainQueryArgumentNames(McpServerTool tool)
    {
        // The SDK leaves arguments open. Exclude ASCII case variants of the protected names while retaining other properties.
        string caseVariants = string.Join('|', ExactQueryArgumentNames.Select(name => string.Concat(name.Select(character =>
            $"[{char.ToLowerInvariant(character)}{char.ToUpperInvariant(character)}]"))));
        JsonObject schema = JsonNode.Parse(tool.ProtocolTool.InputSchema.GetRawText())!.AsObject();
        schema["propertyNames"] = new JsonObject
        {
            ["anyOf"] = new JsonArray(
                new JsonObject { ["enum"] = JsonSerializer.SerializeToNode(ExactQueryArgumentNames) },
                new JsonObject { ["not"] = new JsonObject { ["pattern"] = $@"^(?:{caseVariants})(?![\s\S])" } }),
        };
        tool.ProtocolTool.InputSchema = JsonSerializer.SerializeToElement(schema);
    }

    private static void ValidateUniquePropertyNames(JsonElement element, string message)
    {
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonProperty property in element.EnumerateObject())
        {
            if (!names.Add(property.Name))
            {
                throw new McpProtocolException(message, McpErrorCode.InvalidParams);
            }
        }
    }

    private static void ValidateToolArgumentNames(JsonElement arguments, string toolName)
    {
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        bool hasCollision = false;
        foreach (JsonProperty argument in arguments.EnumerateObject())
        {
            string key = argument.Name;
            if (key.All(char.IsAscii)
                && (string.Equals(key, "actor", StringComparison.OrdinalIgnoreCase)
                    || string.Equals(key, "surface", StringComparison.OrdinalIgnoreCase)))
            {
                throw new McpProtocolException(
                    $"Argument '{key}' is forbidden; actor and surface identity are derived from the authenticated caller and transport.",
                    McpErrorCode.InvalidParams);
            }

            hasCollision |= !names.Add(key);
        }

        if (toolName == "run_query")
        {
            ValidateQueryArgumentNames(arguments);
        }

        if (hasCollision)
        {
            throw new McpProtocolException("Tool argument names must be unique ignoring case.", McpErrorCode.InvalidParams);
        }
    }

    private static void ValidateQueryArgumentNames(JsonElement arguments)
    {
        // Preserve the argument-specific diagnostics before reporting collisions or schema errors.
        foreach (string name in ExactQueryArgumentNames)
        {
            if (arguments.EnumerateObject().Any(argument => !argument.NameEquals(name)
                && string.Equals(argument.Name, name, StringComparison.OrdinalIgnoreCase)
                && argument.Name.All(char.IsAscii)))
            {
                string kind = name == "aggregateId" ? "query" : "paging";
                throw new McpProtocolException($"Use the exact {kind} argument name '{name}'.", McpErrorCode.InvalidParams);
            }
        }
    }

    private static McpServerTool Create(Delegate method, string name, string description, Type successType, bool readOnly)
    {
        return McpServerTool.Create(method, new McpServerToolCreateOptions
        {
            Name = name,
            Description = description,
            ReadOnly = readOnly,
            Destructive = !readOnly,
            Idempotent = readOnly,
            UseStructuredContent = true,
            OutputSchema = McpOutputSchema.Create(successType),
            SerializerOptions = McpCliJson.Result,
        });
    }

}
