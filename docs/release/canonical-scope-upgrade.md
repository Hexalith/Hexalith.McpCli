# Canonical scope upgrade (2.0.0)

The public CLI now normalizes valid tenant identifiers to lowercase and reserves `system` from variable tenant input. Operations that run in a platform namespace declare their `platform:<scope>` value in Contracts metadata. Discovery reports `platformScope` for those operations and omits the per-call tenant argument.

Review callers that supplied `system` or a tenant for an operation with a declared platform scope. Published legacy modules with an explicit fixed `system` tenant remain readable during the coordinated package transition.

## Historical 2.0.0 and 2.0.1 releases

`Hexalith.McpCli.Abstractions` 2.0.0 was published alone for the coordinated dependency upgrade, contrary to AD-17's one-time bootstrap/shared-version rule. On 2026-11-06 the owner accepted that publication as a historical process deviation. The first paired release published both package IDs at the shared semantic-release version 2.0.1.

The historical 2.0.1 workflow verified exact-source CI, immutable staged package bytes, cross-platform smoke and public NuGet publication. The user-authorized automated acceptance recorded a bypass of manual client sessions for that release. The central procedure supersedes the paired workflow and forbids that bypass for future candidates. [Central release procedure](../../README.md#central-package-release)

Independent Abstractions publication is permanently closed by the public tool's NuGet presence. Under the retired legacy workflow (no longer runnable in `.github/workflows/release.yml`, which has no `bootstrap` phase), historical recovery was verification-only for the three exact tag/SHA bindings in [the bootstrap history](bootstrap-history.md), required an already-public package, and obtained no publication key or release-write permissions. The separate 1.1.0 historical decision and the unchanged retrospective verdict are recorded there. Platform-scope reconciliation does not authorize publication.
