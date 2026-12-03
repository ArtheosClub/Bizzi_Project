# ADR-0026 addendum — Total attribution check for Result audit

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Enforce the action and subject pairing for the separate WP28 audit.
- Why this exists — ADR-0027 admits a second explicitly typed α audit action.
- What it changes — Extends both branches of the existing total audit CHECK.
- Affected modules — ADW-07 and AuditService.
- Affected Work Packages — WP19 and WP28.
- Affected code — Model and `wp28_01` migration checks.

- Status: Accepted
- Date: 2026-12-02
- Deciders: Project Owner, Р-88 and Р-89
- Governance level: L3 / class 2

## Context

The prior legacy branch accepted non-service rows and excluded the conclusion action. It must also exclude the new Result action.

## Decision

Legacy rows retain NULL service fields and exclude both service actions. The service branch requires the exact α triple, NULL human actor and membership, and exactly the matching action and subject pair: `runtime_session.concluded` on RuntimeSession or `result.recorded` on Result. Explicit non-NULL guards make comparisons total. The nine-way exact-one check still applies. Current conclusion attribution is preserved and the Result has its own recording invocation.

## Consequences

Historical audit rows satisfy the new checks unchanged. Old and new audits cannot be confused through an action mismatch, missing attribution or a second typed subject.

## Alternatives considered

- Accept the new action through the legacy branch. That would allow unattributed Result audits.
- Require only exact-one subject without the pairing. That would allow a correct actor to be attached to the wrong fact.

## References

- [ADR-0026](0026-runtime-conclusion-audit-service-attribution.md)
- [ADR-0027](0027-result-audit-subject.md)
