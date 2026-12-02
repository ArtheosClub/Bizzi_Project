# ADR-0023 addendum — Executable synthetic E1 and its start binding

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Extend the bounded catalog exception to an executable synthetic fixture.
- Why this exists — Slice 2a exercises conclusion after a fresh start in the synthetic tests.
- What it changes — Adds the fixture kind, four-field selector and immutable projection and dispatch binding at start.
- Affected modules — Workspace-gated resolver, P1 start and canonical projection.
- Affected Work Packages — WP14, WP21, WP24, WP25, WP26, WP27.
- Affected code — Synthetic catalog, start transition and runtime contract conversion.

Status: Accepted
Date: 2026-12-02
Deciders: Project Owner, Р-69, Р-80 and Р-81
Governance level: L3 / class 2

## Context

ADR-0023 originally records the no-call catalog. The exact owner scope expands that exception for one fresh executable identity in the test venue.

## Decision

`synthetic_deterministic` joins `synthetic_no_call` in the fixture-only catalog. Credentials remain NULL. The same Workspace-gated resolver selects and pins the four-field selector. The runner admits exactly the configured deterministic fixture selector. Historical pins and any no-call or mismatched selector remain non-executable. E1 is never rewritten or re-resolved.

P1 writes `bizzi-projection/1` by value and hashes its canonical form separately from E1. Start v2 also writes a nullable invocation binding only for an admitted executable selector, atomically with the start, package and their human audits. Only a confirmed fresh commit in that invocation can issue the private one-use dispatch capability. For a no-call start both audits and the P1 state commit, the binding stays NULL and no capability is issued.

## Consequences

The envelope is reconstructable from preserved facts without consulting the current catalog. The same RuntimeSession cannot dispatch again after interruption. Real-provider selection, credentials and product runtime remain outside this extension.

## Alternatives considered

- Relabel an existing no-call pin. This would invalidate the preserved start facts.
- Write a runtime claim through α. This would require new authority beyond its approved ceiling.

## References

- [ADR-0023](0023-synthetic-no-call-catalog-and-e1.md)
- [ADR-0025](0025-bounded-runtime-alpha-and-exact-grants.md)
- [WP plan and approval records](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
