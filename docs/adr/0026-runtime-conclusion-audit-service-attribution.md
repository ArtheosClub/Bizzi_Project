# ADR-0026 — Typed service attribution for RuntimeSession conclusion

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Attribute a RuntimeSession conclusion to the admitted service Actor.
- Why this exists — The ordinary audit operation verifies a human owner and bootstrap uses its own operation.
- What it changes — Adds three nullable service-attribution fields and an exclusive, total database CHECK.
- Affected modules — ADW-07 and AuditService.
- Affected Work Packages — WP19 and WP21.
- Affected code — Audit model, migration and the bounded conclusion writer.

Status: Accepted
Date: 2026-12-02
Deciders: Project Owner, Р-72, Р-75 and Р-83
Governance level: L3 / class 2

## Context

ADR-0005 requires audit and the mutation to commit together. Historical human, bootstrap and pre-attribution rows retain their values.

## Decision

`service_principal`, `service_origin` and `authority_basis` are all NULL on the legacy branch, which excludes `runtime_session.concluded`. The service branch requires the exact α triple from ADR-0025, the conclusion action, a non-null RuntimeSession subject and null human attribution. Explicit non-null predicates make the CHECK total. The exactly-one subject constraint remains.

The mutation service records the action with `AuditService.record` in the same transaction. The writer validates the exact persisted RuntimeSession and trusted Workspace under the P-A18 obligations. Ordinary human and bootstrap writers keep separate rules. Audit contains identifiers and the disposition change. `runtime_session.completed` and `runtime_session.failed` remain disabled under the bounded ADR-0005 non-emission disposition. Start has its own human audit and non-emission disposition under A-24/A-26.

## Consequences

The accepted attribution is mechanically checkable and cannot be inferred retroactively. A downgrade that would discard service attribution or slice 2a evidence refuses before changing the schema.

## Alternatives considered

- Reuse the human actor fields or bootstrap attribution. Both misattribute the concluded act.
- Leave service attribution in prose or logs. Neither provides the required transactional record.

## References

- [ADR-0005](0005-audit-first-mutations.md)
- [ADR-0025](0025-bounded-runtime-alpha-and-exact-grants.md)
- [WP plan and approval records](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
