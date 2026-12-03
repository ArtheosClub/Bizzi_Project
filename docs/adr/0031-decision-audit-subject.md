# ADR-0031 — Explicit Decision audit subject and human action pairs

- Status: Accepted
- Date: 2026-12-03
- Deciders: Project Owner, Р-112 and Р-113 (AQ, Q-307 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

A persisted Decision has its own identity. The separately governed Task
effect has a Task subject and an immutable outcome record.

## Decision

Under D5/Q2-ST the canonical Decision identity is `decisions.id`.
The typed nullable `subject_decision_id` has no FK or discriminator
token and participates in the eleven-way exactly-one check.
Two exact human database branches require actor and membership with no
service attribution: `decision.recorded` pairs with Decision, and
`task.outcome_recorded` pairs with Task. The legacy branch excludes both
actions and the Decision subject. Existing α and ν branches are preserved.

AuditService checks exact same-transaction subject identity, actor and
membership, and the Task record and its Decision basis. The audit payload
uses IDs and bounded metadata, with rationale stored only on Decision.
The originating 3b scope defers Domain Events and ADR-0005 post-commit
RuntimeEvent emission as approved in Р-113.

## Consequences

The Decision/Task audit pair is atomic with both effects. The downgrade
tests lock attributable evidence before checking it. Historical rows and
the existing attribution contract are preserved.

## Alternatives considered

- Audit the Decision as a Task mutation. This would erase the distinction
  between the two governed acts.
- Admit only a service-level gate. A mismatched persisted audit would still
  be representable.

## References

- [ADW-07 D5](../../00_ARCHITECTURE/07_AUDIT/ADW07_D5_SUBJECT_TYPE_EXTENSIBILITY_DECISION.md)
- [Q2-ST](../../00_ARCHITECTURE/07_AUDIT/ADW07_Q2_ST_SUBJECT_TYPE_RANGING_RULE_DECISION.md)
- [ADR-0005](0005-audit-first-mutations.md)
- [ADR-0030](0030-bounded-human-decision-and-task-outcome.md)
