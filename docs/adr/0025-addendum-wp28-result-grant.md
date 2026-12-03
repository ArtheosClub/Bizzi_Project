# ADR-0025 addendum — Exact WP28 Result grant and S4d replay

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Admit α to record the immutable Result from one completed session.
- Why this exists — B3-6 requires an independently approved operation for the WP28 writer.
- What it changes — Adds `result.record`, sequences WP17 work and extends S4d read-only scope.
- Affected modules — ADW-03, AuthorizationService, WP27 continuation.
- Affected Work Packages — WP17, WP27 and WP28.
- Affected code — Synthetic recorder and scoped S4d query.

- Status: Accepted
- Date: 2026-12-02
- Deciders: Project Owner, Р-89, Р-90, Р-92
- Governance level: L3 / class 2

## Context

The completed session and immutable hand-off are durable before the WP28 transaction opens. The prior α conclusion operation remains narrower than Result recording.

## Decision

`result.record` is a separate deny-by-default grant. A private one-use process-local continuation from a confirmed fresh `completed` conclusion carries the exact session and expected Workspace. The writer derives α from locked persisted facts, uses a distinct recording invocation ID and verifies the hand-off and provenance. Existing grants do not confer this operation. The Result and its audit use a separate transaction. The conclusion commits before recording can proceed. A no-row read after an ambiguous commit preserves `unknown`; no writer is retried.

S4d permits the verified current owner to see the scoped Result ID on a full matching start replay. The join fixes Workspace, session and Task. S4d performs no write and returns no Result contents. ADR-0006 human authorization remains owner-bound. Full WP17 must re-check the operation and S4d under A-32.

## Consequences

No new role, endpoint, provider or reconciliation authority is introduced. W3 recovery is deferred under D-26. No committed Result changes Task or Decision state.

## Alternatives considered

- Inherit conclusion authority. This would bypass exact-operation admission.
- Grant write authority by source session ID. B3-4 requires trusted continuation and persisted scope.

## References

- [ADR-0025](0025-bounded-runtime-alpha-and-exact-grants.md)
- [ADR-0006](0006-authorization-model-mvp.md)
- [ADW-05](../../00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md)
