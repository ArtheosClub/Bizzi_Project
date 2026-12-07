# ADR-0037 — D2-2 catalog writer authorities and audit placement

**Status** Accepted

**Date** 2026-12-07

**Deciders** Project Owner, Р-207–Р-209 and Р-212

**Governance level** L3, Class 2

## Context

ADR-0036 admits global Provider and Model records and preserves Workspace-scoped enablement. D2-2 needs an offline writer for the catalog, Workspace configuration, and AgentDefinition binding before runtime wiring can be considered separately.

## Decision

Grant the persisted single-membership Owner the seven named operations in the approved D2-2 rev2. Keep Provider and Model append-only. Scope configuration and binding to one Workspace. Enforce the two natural keys in PostgreSQL. Writers own their transaction and take the AgentDefinition, existing binding and target configuration locks in that order where applicable. A replay, conflict or refusal creates no audit entry. Enablement changes do not delete existing bindings. The current resolver refuses disabled configurations.

Select P-A. Record the platform creations under the acting Owner's derived Workspace through the dedicated AuditService entry point. Record Workspace and agent configuration writes under their subject Workspace. Persist each audit in the mutation transaction. The matching subject and action are constrained by `wp30_02`. No Domain Event is emitted for these administrative operations. The migration refuses duplicate legacy keys and refuses a downgrade that would lose new audit evidence.

The CLI wrapper has no executable entry point and is exercised only through admitted pytest calls. Only NULL credential references can be written. Р-212 preserves the legacy ambiguity test at `wp30_01` and verifies the new database refusal at `wp30_02`. Resolver, runtime, ledger and provider wiring retain their separate admissions.

## Consequences

The Owner can populate and configure the catalog in bounded offline proof. Natural-key conflicts have typed results, and each committed write is traceable. An audited catalog mutation prevents schema downgrade until separately resolved. A second role, credential reference, or runtime caller requires separate authority.

## Alternatives considered

P-B would introduce a platform audit table and its own read authority. Retaining a single audit table with an explicit attributed entry point keeps the platform exception narrow.

## References

- [Service-owned transactions](0003-controller-service-repository-layering.md)
- [Workspace scoping](0004-workspace-scoped-multi-tenancy.md)
- [Audit inside transactions](0005-audit-first-mutations.md)
- [D2-1 Provider and Model catalog exception](0036-d2-p1-provider-model-catalog-exception.md)
- Owner packets BV and BW, D2-2 rev2 §§2–4 and the Р-212 amendment
