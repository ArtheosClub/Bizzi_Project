# ADR-0027 — Explicit Result audit subject

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Audit the first bounded WP28 Result writer.
- Why this exists — D5 and Q2-ST require explicit authority for the fixed Result identity.
- What it changes — Adds one typed Result path to the exact-one audit schema.
- Affected modules — ADW-07 and audit persistence.
- Affected Work Packages — WP19 and WP28.
- Affected code — Audit model, scoped audit write validation and migration.

- Status: Accepted
- Date: 2026-12-02
- Deciders: Project Owner, Р-88 and Р-89 (AL, Q-279 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

`results.id` is the canonical persisted WP28 Result identity. Neither the existing subject kinds nor the RuntimeSession transition audit identify that fact. This is the Q2-ST new explicit kind branch under D5.

## Decision

Add nullable UUID `subject_result_id`, with no subject FK or kind token. The database requires exactly one of nine paths. Existing rows retain their identity and values. The existing Workspace FK is unchanged. For Q2-RI, the exact persisted Result must belong to the same mutation Session, transaction and trusted Workspace. Reject unsupported, transient, detached, missing, deleted or wrong-Workspace subjects. Verify the source and the exact α recording grant from persisted facts.

`result.recorded` is admitted to the bounded WP28 writer through `AuditService.record` inside the same transaction. Audit content contains the Result ID, the source session ID and the content digest. Subject and recorder attribution remain distinct. ADR-0005 post-commit RuntimeEvent emission is deferred for this scoped writer. `result.produced` stays disabled under Block 5.

## Consequences

The Result and its audit commit together. Historical subject resolution preserves the typed UUID and chooses no subject deletion policy. A downgrade that would discard a Result or its audit evidence refuses.

## Alternatives considered

- Reuse the RuntimeSession audit subject. That would identify a different fact.
- Add a subject FK. That would choose deletion behavior outside the admitted scope.

## References

- [ADW-07 D5](../../00_ARCHITECTURE/07_AUDIT/ADW07_D5_SUBJECT_TYPE_EXTENSIBILITY_DECISION.md)
- [ADR-0024](0024-context-package-audit-subject.md)
- [ADR-0005](0005-audit-first-mutations.md)
- [WP plan and owner approval](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
