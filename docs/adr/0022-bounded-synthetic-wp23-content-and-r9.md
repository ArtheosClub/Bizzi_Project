# ADR-0022: Durable request content and R9 in the bounded synthetic WP23 intake

- Status: Accepted
- Date: 2026-12-01.
- Deciders: Project Owner (Р-47, under DECISION_0003 §11, following Q-175 and Q-182).
- Governance level: L3 cross-module, Owner-reserved class 2.
- Companion: approved A-20 rev2 (WP13 / WP15 / WP23), including P4-A20.

## Context

The WP02 context consumer needs durable source content and an exact Task-to-source path. The current WP23 route validates empty input, writes a content-free business_request and discards its returned ID. TaskService rejects non-null source creation. The current R9 FK addresses the existing EnterpriseObject identity. ADR-0017 and ADR-0021 admit a narrow synthetic caller and transaction. Their exact intake contract does not cover this change.

## Decision

Store the required statement and five optional typed fields on the same existing business_request row under the bounded A-20 contract. Preserve all six `request_*` values after creation across existing EO paths, including archive and unarchive. Keep other creates content-free and leave earlier rows intact. A future update path needs separate authority to change these fields. Use the Task owning service to bind the new Task at creation to that exact source under approved owner-only authority in the same trusted Workspace and transaction. Preserve canonical R9 cardinality and the existing FK. No broader create, link or content-edit path follows.

**P4-A20:** extend only the admitted synthetic WP23 contract to the closed request input, committed R9 fact and approved audit fields. Keep one endpoint caller transaction, authorized scope, caller-owned rollback, 201 task-id-only output, ordinary Q08 attribution, the safe presence-only EO content audit and the existing A-17 Task Event placement. No submitted text in errors, logs, audit or Event. Preserve A-14 and original expiry and reopening triggers. The admitted synthetic profile and controlled fixture provenance exclude real or restricted data. Request rejections use the specified authentication, authorization, schema, encoding, size and blank-value checks. Automated content detection is a separate scope. A-20 requires separate recorded Owner approval and implementation/publication/run gates.

## Consequences

The authoritative source survives the attempt and the existing R9 target remains usable. The base table gains six bounded nullable fields and one kind/shape guard. Clean migration and updated R-15 pins are required. Shared-table NULLs on other kinds and legacy requests are intentional. Historical requests never receive a fabricated payload or link. No consumer is admitted merely because its source exists. An endpoint caller still needs a separately admitted synthetic profile, and product use remains outside this authority.

These six columns are a bounded MVP exception. Any further type-specific column on `enterprise_objects` requires its own ADR. At the first concrete need for a standalone specialization, the Project Owner and Architecture with WP13/WP15/WP23 and ADW-08 reopen ADR-0015 for R9. Any move of the six values requires a separate reviewed Class A decision and migration preserving request identity, immutable content, audit history and durably resolvable R9 targets. Verify these properties before cutover. No target migration is authorized here.

Р-47 approves A-20, ADR-0022 and P4-A20 in one class-2 decision. Q-191 verified that recording. Р-48 separately admits implementation and a draft PR. Record L and merge retain their own approvals.

## Alternatives considered

- Strict JSONB on the same row: keeps identity but adds an extensible shape without a demonstrated consumer.
- Standalone specialization: would reopen ADR-0015 for R9 and require a separate Class A representation decision.
- Context-only/Task content or client-supplied source: fails durable origin or gives the caller unauthorized source selection.
- Leave the current synthetic contract unchanged: keeps both source gaps open.

## References

- `50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md` · A-14, A-17 and A-20.
- `50_IMPLEMENTATION/GATE_A/WP02_FIRST_BUSINESS_SCENARIO.md` §§4/6/9.
- `00_ARCHITECTURE/00_GOVERNANCE/DECISION_0003_IMPLEMENTATION_BASELINE.md` §§7/10/11.
- `00_ARCHITECTURE/01_DOMAIN/D09_RELATIONSHIP_MODEL.md` · R9 and Workspace consistency.
- `docs/adr/0003-controller-service-repository-layering.md`, `0004-workspace-scoped-multi-tenancy.md`, `0005-audit-first-mutations.md`, `0006-authorization-model-mvp.md`, `0012-wp22-api-contract-request-id-envelope-pagination-invariants.md`, `0015-standalone-persistence-default-for-d02-specializations.md`, `0016-synthetic-execution-boundary.md`, `0017-wp23-synthetic-endpoint-transaction-exception.md`, `0021-bounded-synthetic-task-created-emission.md`.

Pinned A-20 rev2 `2026-11-26_audit/DRAFT_WP23_AMENDMENT_A20_INTAKE_CONTENT_AND_R9_2026-12-01_rev2.md` · SHA-256 `46ae46e9183993d468a6dbd93f1b670bc8dd0a40dcc5ee08a109beef0af75e61`.
- `2026-11-26_audit/DRAFT_ADR_0022_BOUNDED_SYNTHETIC_WP23_CONTENT_AND_R9_2026-12-01.md` · SHA-256 `7f5cfb577376918fc4aeb004c2b940017b8fc5f92cc11fcf0a3d5065da14d9a5`
- `queue/OWNER_DIRECTION_2026-12-01_GUIDING_PRINCIPLE.md` · SHA-256 `d6c13e205b040862b11a1957a8d2456d518e8a1debf851daf7d39750bc656caa`
- `queue/reports/Q-175/REVIEW_WP23_A20_INTAKE_CONTENT_AND_R9_CLAUDE.md` · SHA-256 `e254a4f561d7328d625b547fc9c8225a7074bce7df63d5dd558691c626246f76`


## Approval provenance

- Approved ADR-0022 rev2 draft SHA-256 `4a19735e21722fd86ed86aa87729960eaad4095c9188fe27febc64dc738d59e6`.
- Owner record `BIZZI-OWNER-PACKET-Z-R47-R48-R49-2026-12-01`, receipt SHA-256 `5b835e0a5cb86cf7586b1b835c3e312cac81c8110c077143cfcc3e4fd220d771`.
- Q-191 RECORDING VERIFIED, report SHA-256 `cfd31503a381284c08bd0adfe6e6bae564cd40075ad45b5fb8abbf48ca06274e`.
