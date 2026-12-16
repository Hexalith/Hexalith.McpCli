# Folders Story 5.13 release qualification receipt

**2026-12-16 · Isolated Linux amd64 diagnostic · McpCli 6.1 blocked**

The Folders owner conditionally approved Contracts and Aspire 2.6.2 on December 15. Confirmation of the hosted Gateway cohort is open with the Folders and EventStore Gateway maintainers. The local run reused the December 14 image digests and rebuilt the disposable AppHost around the published composition helpers. [Folders handoff](https://github.com/Hexalith/Hexalith.Folders/blob/931da9dc81dcc30dfc5eb0e83ce29d01208d3b46/docs/operations/mcpcli-folders-upstream-handoff.md) · [Maintainer confirmation](https://github.com/Hexalith/Hexalith.EventStore/issues/455)

## Source and artifacts

| Resource | Published version and exact source revision | OCI digest reference |
| --- | --- | --- |
| EventStore Gateway | 6.0.0 · `c1faa0bf14cf189b24453d50611c8613e58be545` | `registry.hexalith.com/eventstore@sha256:3bf6d7beb532d2233a875e32e9a67bf4e7cd9c73d51c19fb986739f8841ebd54` |
| Tenants | 8.1.3 · `793d805d7220fc0e40f8d4bedcd371bd480e9927` | `registry.hexalith.com/tenants@sha256:f08cf4f8b9a192288ff696afdf13065faf32e81d47ce5f86f2575d4d5128892b` |
| Folders receiver | 2.6.2 · `17e4b2b3eba173933c0b536032a308233a825023` | `registry.hexalith.com/hexalith-folders-server@sha256:de0ecc3f7c769498065b7d6f6396a4bb520a0489dfe4d4b87713d4471ead2b49` |
| Folders workers | 2.6.2 · `17e4b2b3eba173933c0b536032a308233a825023` | `registry.hexalith.com/hexalith-folders-workers@sha256:8b7001720b7106d6b3069222ee45e183590e68d14adc05359ca96b969d7a03ac` |
| Folders UI | 2.6.2 · `17e4b2b3eba173933c0b536032a308233a825023` | `registry.hexalith.com/hexalith-folders-ui@sha256:0241aa90efed711135ba68893b4839d3528cc80939c6b76f097a49d77706b2ca` |

All five cached OCI version, revision and architecture labels matched the recorded inputs. The diagnostic catalog used these four image assemblies.

| Catalog input | SHA-256 |
| --- | --- |
| `Hexalith.Folders.Contracts.dll` | `cfe90777919642087e4d2b615cd4848c7ea7fcf71a778d844d685a9937d06bb8` |
| `Hexalith.Folders.Server.dll` | `215a012f88c30c3903356470b47838d2f980de3cefef96e596062d7647d5db95` |
| `Hexalith.Tenants.Contracts.dll` | `399f9223d63e6dc931571935dfe6738cc770e79139dcabdff756182202fb92da` |
| `Hexalith.Tenants.Server.dll` | `ea016e7e3e06d5946bfc14ee0e8692dd0eed36104c9a935a2d36e0af2d3431f5` |

| NuGet input | Version | Archive SHA-256 |
| --- | --- | --- |
| `Hexalith.Folders.Contracts`, December 15 conditional approval | 2.6.2 | `f3d8463c034a8a2f9626f496d67beae1134aec23ce132d84a016035ea1b25351` |
| `Hexalith.Folders.Aspire`, restored locally and conditionally approved December 15 | 2.6.2 | `6b3a8416e2b028872d6c31e2b15397c1759d9f4f16899a011d00f88169f681a3` |
| `Hexalith.EventStore.Aspire`, restored locally | 6.0.0 | `8c674ce8558afdacc4c9c229dd0645f3cd5ddb20db982cc8b68c303a5af7b928` |
| `Microsoft.Bcl.Cryptography`, diagnostic AppHost pin | 11.0.1 | `1b4b40cd3fdf7c36f8eaf2ef90d2170818126d91c5b70d1df8d9e926e1f36eff` |

The isolated AppHost ran under Aspire 17.0.0 and .NET SDK 11.0.100 with the checksum-verified Dapr 1.19.1 Development profile. The run used fresh loopback Redis and a private issuer, a separate signed workload identity, a deny-by-default Dapr ACL, signed catalog activation, and the fresh-store writer cutover. The cutover returned HTTP 200 `Activated`. The catalog export returned HTTP 200, schema 3 and generation 1 for UI, agent and service credentials, all with root digest `ab0b50bd9be327c2e2de0732f43801f5e422ebc2a932f12abfcd447d1e08ff7c`. The December 14 catalog root was `74ecd849596b04b409c90736fc3c23fb0838dbbef7ca7ea506daeba2c511030a`. Its both-head discovery and zero-submission observations apply to that run, using McpCli `5a7cfa79326df711178c4e37406b0d9d49f841ad` and Builds `b29ee6fa6279d52e9b873a539eea546121ec9fc1`. Today's probes used Gateway and Folders HTTP on the new catalog. [December 14 diagnostic](https://github.com/Hexalith/Hexalith.Folders/blob/931da9dc81dcc30dfc5eb0e83ce29d01208d3b46/docs/evidence/mcpcli-folders-handoff/connected-ad23-k12-2026-12-14.md)

## Setup and failure diagnosis

- **AppHost restore.** `dotnet restore --packages "$TMPDIR/nuget" --source https://api.nuget.org/v3/index.json -p:NuGetAudit=true -p:NuGetAuditMode=all` exited 1 with `NU1903` for `Microsoft.Bcl.Cryptography` 10.0.2. The same restore and `dotnet build --no-restore -c Release -warnaserror` passed after adding 11.0.1 solely to the disposable AppHost. [Advisory](https://github.com/advisories/GHSA-jhxf-6qff-p2jg)
- **Tenant and membership.** On a separate fresh store with Tenants administrator bootstrap disabled, the signed `CreateTenant` returned HTTP 500 and the target stream returned 404. The Tenants owner-source reads returned 503 and the Gateway trace shows the Tenants invocation timed out before it recorded `DomainServiceException`. This reproduces the failure when administrator authority has yet to be established. The exact December 14 bootstrap configuration is unavailable. The delegated bootstrap and bound source-read configuration let `CreateTenant` and `AddUserToTenant` return 202 and reach `Completed`. The public platform-scope stream read returned `TenantCreated` and `UserAddedToTenant`.
- **ACL callback.** A signed Gateway request missing required `extensions.taskId` reproduced callback HTTP 400 and Gateway HTTP 500. The Gateway trace attributes the 400 to the Folders `/process` call and records a `DomainServiceException`. The released receiver validates `taskId` before ACL authorization. The retained December 14 receipt does not identify which field failed in its original request. [Folders receiver source](https://github.com/Hexalith/Hexalith.Folders/blob/17e4b2b3eba173933c0b536032a308233a825023/src/Hexalith.Folders.Server/FoldersDomainServiceRequestHandler.cs)
- **ACL setup.** Requests with valid task metadata returned HTTP 404 `not_found_to_caller` before the worker projected tenant access. After the worker started, `InitializeOrganizationAclBaseline` and `GrantOrganizationAclPrincipal` returned 202 and reached `Completed`. A fresh authenticated read returned `OrganizationAclBaselineInitialized` and `OrganizationAclPrincipalGranted`. The final run enrolled Folders' bound metadata-read identity as well, which allowed the legacy route to complete authorization against current source state.

## Seeded target and human intake

The same fixture principal had verified tenant membership and a persisted folder-level archive grant. The seeded folder's two events were `FolderCreated` and `FolderAccessGranted`. The agent, service and UI probes used separately signed credentials for that principal.

| Check | Result |
| --- | --- |
| Direct Gateway `ArchiveFolder` as agent and service | HTTP 403 `insufficient_permission` each. Both command-status lookups returned 404. |
| Direct Gateway `MutateFiles` as agent and service | HTTP 403 `insufficient_permission` each against the seeded folder, before admission. Both command-status lookups returned 404. The fixture did not have a qualified locked workspace. |
| Legacy Folders archive as agent and service | HTTP 403 `resource_unavailable` each. Both lookups at the command-status endpoint with the supplied correlation ID returned 404. The persisted state comparison is the independent check for this route. |
| Durable observations after the denied requests | The authenticated folder stream read returned 200 and the complete two-event list matched. All 17 scoped target keys, eight admission keys and the empty content keyspace had equal before and after counts and byte digests. |
| Approved UI-surface archive through legacy HTTP | HTTP 202. A subsequent authenticated stream read returned exactly one additional event, `FolderArchived`, at sequence 3. Its actor and target matched the authorized subject and seeded folder. |
| Legacy and native file body persistence | Pending. A qualified provider and repository, prepared workspace, active lock and task, and receipt-backed body readback remain necessary for this image cohort. The published image requires a configured private-destination approval for a private Forgejo origin. The owner has yet to supply that fixture configuration. [Folders provider policy](https://github.com/Hexalith/Hexalith.Folders/blob/17e4b2b3eba173933c0b536032a308233a825023/docs/operations/provider-integration-and-testing.md) The seeded archive result and direct file refusals cover only the stated scopes. |
| Browser UI startup | The pinned UI container exited 139 with `CultureNotFoundException` for the `en` culture in globalization-invariant mode. The successful archived event came through the legacy HTTP route with a signed UI credential. |

| Durable Redis scope | SHA-256 before and after |
| --- | --- |
| Seeded folder | `11ac4a1bda8c08bc2ea41b8e3f34e761377c2651e98b240429c23a10a64ad5f8` |
| Idempotency admission | `e922358e48e2652f1dcdf9238220196d791aacbf236463c80f397ac43c6e4831` |
| SDK content, zero matching keys | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |

The exact Aspire app instances and their disposable Redis stores stopped successfully. This receipt retains outcomes, artifact hashes and approved public references.

## Release decision

Keep Folders 5.13 open for the full selected-Gateway qualification, including the remaining command admission and persisted file-intake gates in the handoff. Keep McpCli 6.1 blocked until both maintainers confirm the exact released cohort, hosted qualification passes, enrollment-level Folders 5.14 passes, the exact production and AppHost dependency closures are reviewed, and the release-bound inventory, vector and companion-plan hashes are approved. The December 15 Folders decision applies to the named 2.6.2 package pair. The existing inventory 1.1.0 SHA-256 is `54a6f61d4f0d83876d8113c7c9d8775dc73190ecdbd8a3beb34cda10946d6407`. Its release binding and the vector and plan hash approvals remain pending.
