# ADR-0023 — Bounded synthetic catalog and E1 pin

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Supply a reconstructable E1 pin for the first P1 start.
- Why this exists — B4-3 requires an immutable pin at the first committed attempt.
- What it changes — An explicit synthetic-only exception to Р-27 D2 / D-15 and the named global catalog portions of ADR-0004.
- Affected modules — Synthetic catalog persistence, the B4-1 resolver and the start record.
- Affected Work Packages — WP14 A-21, with existing WP24 and WP21 dependencies.
- Affected code — Catalog/configuration models, one guarded repository and its test fixtures.

- Status: Accepted
- Date: 2026-12-02
- Deciders: Project Owner, Р-57.
- Governance level: L3 / class 2.

## Context

D-15 defers catalog and configuration realization for a real provider. ADW-05
B4-2/B4-3 and ADW-06 P1 make a reconstructable no-call E1 pin necessary for
the bounded synthetic start.

## Decision

One synthetic no-call Provider and one fixed-release Model are populated
by synthetic tests. WorkspaceProviderConfiguration is the only enablement
gate and its credentials reference must be null. AgentConfiguration belongs
to the Workspace's exact selected AgentDefinition and requires its Model.
No execution-relevant values are admitted. There are no catalog or
configuration application writers, audit subjects, seeds, admin surface,
adapter, or endpoint. A later adapter must reject the synthetic kind.

ADR-0004 and Р-27 F-11 (Review R-02) receive this bounded exception:
Provider and Model omit workspace_id, and the single resolver's
Workspace-gated join is the only repository signature allowed to reach
them. No independent global repository or shared-kernel by-ID escape
hatch is added. Every scoped input and enablement is matched to the
trusted Workspace. Missing, disabled, ambiguous and cross-Workspace
resolution refuse without persistence. A-19 and start share the
Workspace mutex under A-23; future selection/configuration writers must
follow the predicate-locking protocol.

Persist the AgentDefinition ID equal to R12, the stable Provider and Model
keys, the Model release and the empty config allowlist by value in the
immutable start transition. Reconstruction needs no current catalog.

## Consequences

The synthetic fixtures can demonstrate the pinned start and its audit without
invoking a provider. The catalog exception introduces two intentionally global
tables and a narrowly scoped test-only data path. D-15 and P remain open for
real providers. WP26, WP27 and product runtime remain outside the scope.

## Alternatives considered

- Defer the full real provider design, as selected, and admit only the synthetic realization.
- Realize the real catalog now, requiring broader data and provider decisions.
- Omit E1, which cannot satisfy B4-3 on the P1 path.

## References

- [ADR-0004](0004-workspace-scoped-multi-tenancy.md)
- [Agent Runtime, B4-1–B4-4](../../00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md)
- [ADW-06](../../00_ARCHITECTURE/06_KNOWLEDGE/KNOWLEDGE_AND_MEMORY.md)
- [WP plan and A-21](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)

Owner record `BIZZI-OWNER-PACKET-AF-R57-R65-2026-12-02`; receipt `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/queue_owner_packet_af_slice1_p1_start_2026-12-02_RECORDING.json`, SHA-256 `75c500753bbe1c72157e562e0e95c5321ca3f999e774c50ca835d31e64a89e03`. Exact approved scope rev6 SHA-256 `bea813825e97793d98e659cf500ef6ea52f1feac47f3e28c545e0948ef3a65ef`; Q-235 APPROVE.
