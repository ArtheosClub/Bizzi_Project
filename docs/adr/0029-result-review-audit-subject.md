# ADR-0029 — Explicit Result Review audit subject

- Status: Accepted
- Date: 2026-12-03
- Deciders: Project Owner, Р-98 and Р-101 (AO, Q-295 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

The Review is a separately persisted, immutable verification outcome. Its governed effect needs its own audited identity under D5 and Q2-ST.

## Decision

The canonical identity is `result_reviews.id`. Under the explicit new-kind branch, AuditRecord carries a nullable typed UUID `subject_result_review_id`. The ten-way exactly-one check determines the type. This field introduces no subject FK or kind token. AuditService validates the exact persisted Review in the same mutation session, checks scope and source Result, verifies invocation and re-asserts the ν grant.

The sole action is `result_review.recorded`. The four field-level diffs identify the Review, Result, outcome and Result digest. Reasons and raw content remain outside audit. The Review and its audit commit atomically. Block 5 Events remain disabled for 3a, and the scoped ADR-0005 post-commit RuntimeEvent non-emission disposition applies.

## Consequences

Historical subjects and α attribution pairs remain resolvable. Migration `wp28_02` rejects downgrades that would discard any 3a evidence. Review Events for this scope are never backfilled.

## Alternatives considered

- Audit the source Result instead. That identifies the input rather than the independent review outcome.
- Add an audit subject FK. This would create an additional lifecycle decision beyond the admitted shape.

## References

- [ADW-07 D5](../../00_ARCHITECTURE/07_AUDIT/ADW07_D5_SUBJECT_TYPE_EXTENSIBILITY_DECISION.md)
- [Q2-ST](../../00_ARCHITECTURE/07_AUDIT/ADW07_Q2_ST_SUBJECT_TYPE_RANGING_RULE_DECISION.md)
- [ADR-0005](0005-audit-first-mutations.md)
- [ADR-0028](0028-bounded-result-review-validator.md)
