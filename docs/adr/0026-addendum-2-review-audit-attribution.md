# ADR-0026 addendum 2 — Total attribution check for Review audit

- Status: Accepted
- Date: 2026-12-03
- Deciders: Project Owner, Р-101 (AO, Q-295 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

The accepted α branches preserve conclusion and Result attribution. ADR-0029 authorizes a distinct reviewed-result subject and a ν attribution pair.

## Decision

The legacy branch excludes all three service actions and requires a NULL Review subject. The two α action/subject pairs are preserved. The ν branch requires non-NULL action and service fields, the exact ν triple, NULL human actor and membership, and `result_review.recorded` with a populated Review subject. The ten-way exactly-one constraint applies independently.

## Consequences

The database rejects an ordinary legacy action on a Review subject and rejects incomplete or mixed service attribution. The model and migration express the same guarded branches. No existing row is re-attributed.

## Alternatives considered

- Rely on AuditService alone for legacy exclusion. This would leave an incompatible persisted action/subject pair admissible.

## References

- [ADR-0026](0026-runtime-conclusion-audit-service-attribution.md)
- [Result attribution addendum](0026-addendum-result-audit-attribution.md)
- [ADR-0029](0029-result-review-audit-subject.md)
