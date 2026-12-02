using Catalog.String.Contracts;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;

[assembly: HexalithModule("string-fixture", "String identifier fixture.", IdentifierKind.String,
    FixedTenant = "fixed-tenant", WireTypeConvention = WireTypeConvention.FullTypeName)]
[assembly: RouteCatalogDeclarationSource(typeof(StringCatalogDeclarations))]

namespace Catalog.String.Contracts;

/// <summary>Locates the String-identifier Contracts assembly.</summary>
public sealed class Module;
