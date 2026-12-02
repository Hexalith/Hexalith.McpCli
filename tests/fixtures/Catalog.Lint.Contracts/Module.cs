using Catalog.Lint.Contracts;
using Hexalith.EventStore.Contracts.Routing;
using Hexalith.McpCli.Abstractions;

[assembly: HexalithModule("lint-fixture", "Description quality fixtures.", IdentifierKind.Ulid,
    WireTypeConvention = WireTypeConvention.KebabCase)]
[assembly: RouteCatalogDeclarationSource(typeof(LintCatalogDeclarations))]

namespace Catalog.Lint.Contracts;

/// <summary>Locates the lint fixture Contracts assembly.</summary>
public sealed class Module;
