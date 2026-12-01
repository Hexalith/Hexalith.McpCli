## [5.0.1](https://github.com/Hexalith/Hexalith.McpCli/compare/v5.0.0...v5.0.1) (2026-11-29)


### Bug Fixes

* **mcpcli:** make scan launch paths explicit ([6c9826b](https://github.com/Hexalith/Hexalith.McpCli/commit/6c9826bfc75e906959e03f893db6df50e6b0069d))
* story 5.27 ([b82657a](https://github.com/Hexalith/Hexalith.McpCli/commit/b82657a2d4323428c529a09dd959e34fbb2f4539))


### Performance Improvements

* **conformance:** remove redundant product CI work ([904d9fa](https://github.com/Hexalith/Hexalith.McpCli/commit/904d9fa7aedc39dfb0848517c5be07184ad93b40))

hexalith-release: b82657a2d4323428c529a09dd959e34fbb2f4539
hexalith-release-run: 46285853838
hexalith-release-artifact: 15323568414 sha256:46617aef58e55d28781537fe458ac546169383d8e83378c7c2231b40f739e664
hexalith-release-packages: Hexalith.McpCli,Hexalith.McpCli.Abstractions
hexalith-release-containers: 

## MCP and CLI migration status

This release is a gateway-only increment: one `hexalith` CLI and a stdio MCP
server with five generic tools submit eligible decorated Commands and Queries.
Offline discovery establishes neither Gateway authorization nor live readiness.
Confidential UI operations, MCP resources/prompts, streams, proprietary plug-ins
and executor retries are outside this increment. No ecosystem completion or
legacy retirement is evidenced by this release status.

As assessed on 2026-11-22, **no PS01–PS14 surface has an evidenced retirement**.
The approved migration plan 1.3.0 indexes each inventory and its approval
authority at published McpCli revision `c6a40c10fd6db19cfce4cb0592f3b82bbb853729`.
The owner receipt binds approval of Admin 1.0.3 and technical tools 1.0.4.
The delivery record binds owner integration and the containing AI.Tools pin.
Story 5.10 delivered its approved inventories and the five ChatBot/Memories
labels. [Approved migration plan 1.3.0](https://github.com/Hexalith/Hexalith.AI.Tools/blob/2e591bddc6c951ee8a2018c2bac05755f2f5af00/hexalith-mcpcli-migration-instructions.md) ·
[Owner approval receipt](https://github.com/Hexalith/Hexalith.McpCli/blob/c6a40c10fd6db19cfce4cb0592f3b82bbb853729/_bmad-output/implementation-artifacts/evidence/story-5-11/approval.json) ·
[Delivery record](https://github.com/Hexalith/Hexalith.McpCli/blob/efc7f815937bbe116d410b59ecf15b4b4fb951cc/_bmad-output/implementation-artifacts/evidence/story-5-11/integration.json)

| ID | Remaining binary or surface | State and removal gate |
| --- | --- | --- |
| PS01 | `Hexalith.EventStore.Admin.Cli` / `eventstore-admin` | Retained compatibility. Admin G1–G6, confidential UI coverage and authorization/effect proof; G4 route/scope, token and URL safety fixes remain. No new Admin transport is required by adopted AD-23. |
| PS02 | `Hexalith.EventStore.Admin.Mcp` | Retained compatibility, same independent Admin gates as PS01. |
| PS03 | `Hexalith.FrontComposer.Cli` / `frontcomposer` | Retained K13 local compiler exemption (`inspect`, `migrate`); never counted retired. Preserve freshness, path/hash, partial-write and privacy obligations. |
| PS04 | `Hexalith.FrontComposer.Mcp` | Retained host. G4 couples removal to the Projects plug-in after FK01–FK04 and every host consumer are accounted for. |
| PS05 | `Hexalith.Parties.Mcp` / `parties-mcp` | Retirement blocked by G01–G06 and the separate destructive-classification/exposure conflict. Parties and McpCli owners must approve the exact successor and evidence for both heads, including direct and chained denials with zero unauthorized effects. An approved inventory and enrolled operations do not close either gate. |
| PS06 | `Hexalith.Memories.Cli` / `memories` | Retained compatibility. Memories inventory gates; forwarded per-user HTTP identity is necessary but insufficient. Tenant/user/administrative authorization, semantics, release and rollback proof remain. |
| PS07 | `Hexalith.Memories.Mcp` / `memories-mcp` | Retained compatibility, same independent Memories gates as PS06. |
| PS08 | `Hexalith.Projects.Cli` | Retained compatibility. Projects inventory, publication/cutover, authorization and behavior gates remain. Projects owners retain the successor decision on the Payload paging conflict with AD-20. |
| PS09 | `Hexalith.Projects.Mcp` | Retained plug-in. G4 couples removal to the FrontComposer host; Projects gates remain independent. |
| PS10 | `Hexalith.Folders.Cli` / `folders` | Retained compatibility. The Folders 1.1.0 inventory gates remain open. Folders owners retain the K12 restricted/mixed-operation successor and C13 hold. Public-agent eligibility remains operation-specific. |
| PS11 | `Hexalith.Folders.Mcp` / `folders-mcp` | Retained compatibility, same independent Folders gates as PS10. |
| PS12 | `Hexalith.ChatBot.Cli` | Retained compatibility. ChatBot 1.1.0 inventory and labels delivered. Governed workflow, identity, approval, authorization and behavior gates remain open. Confidential human decisions stay in the UI. |
| PS13 | `Hexalith.ChatBot.Mcp` | Retained compatibility, same independent ChatBot gates as PS12. |
| PS14 | Memories `tools/MigrateEmbeddingVectors` | Retained K14 owner-held local exemption: `--dry-run`, `--live`, `--rollback`, `--abort`. T01–T04 inventory does not establish independent custody/tenant/credential, consent, no-write, denial, rollback/abort or audit proof. Never counted retired. |

The owner selected **“Labels + slip”** for Parties; SM-3 remains pending, not
met, with deadline **2027-02-05** (three months after the first paired release,
2.0.1 on 2026-11-05). That deadline is future at this assessment. Reassess it at
completion; record the product owner's reason if no Legacy Server is deleted by
the deadline. The Epic 3 output-contract remediation closed on 8 November 2026.
Remaining candidate qualification and per-surface removal gates still apply.
