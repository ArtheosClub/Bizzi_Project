# ADR-0034: Bounded WP26 provider-neutral seam

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — expose one typed provider-neutral exchange in the bounded synthetic venue.
- Why this exists — the deterministic responder was coupled to the runtime service.
- What it changes — a detached input, closed reply, static binding and additive conclusion observation.
- Affected modules — bounded runtime runner and data-only adapter seam (MB-1).
- Affected Work Packages — WP26 synthetic contract and WP27 re-proof.
- Affected code — runtime execution service, two adapter modules and synthetic tests.

- Status: Accepted
- Date: 2026-12-04
- Deciders: Project Owner, Р-144. Exact implementation scope Р-146–Р-151.
- Governance level: L3 / class 2 architecture

## Context

PRE-CODING-BRIEF §5.3 requires a provider-neutral envelope. Its §5.4 keeps
the N exercise test-only and grants no WP26 interface authority. The
existing guarded runner, committed E1 pin and durable output hand-off
give the synthetic test adapter a bounded venue.

## Decision

**W1.** The runtime selects only `phase`, `type`, `problem_statement`,
`business_area`, `urgency`, `desired_outcome`, `known_constraints` and
`approval_required` from the committed projection, copies present string
or boolean values and passes the checked four-field selector separately.
The adapter receives no record identifiers, session, capability or
configuration. Its reply is a closed value with an optional four-field
observed identity and a bounded output, or a typed technical failure.

Unadmitted inputs refuse before invocation. Typed failures and malformed
replies conclude with `provider_error` and unobserved identity. Well-formed
absent or differing identities keep the established dispositions and
reasons. On a match, the runtime rejects supplied Task, package or
session references and validates the output. The runtime adds its own
references to the durable hand-off. Unexpected defects roll back the
conclusion transaction and leave the prior committed start intact.

**W2.** The runner records `bizzi-adapter/1` as `adapter_contract` on a
fresh conclusion alongside the synthetic marker and sanitized identity
class. The exact material-evidence comparison and all replay guards
remain in force. Replay keeps any existing observation intact, including
absence of the version key. E1, projections and historical records remain
unchanged.

**W3–W5.** The existing `is_executable` gate and fresh, one-use capability
authorize the direct call to one statically bound adapter after the locked
checks. The adapter reports its own deterministic fixture identity. It has
no ORM, repository, credential, tool or network dependency. The no-call
path preserves the ContextPackage, start, both audits and existing scoped
Events in the original transaction, with NULL dispatch linkage and no
capability or adapter call.

The existing transaction, audit, Event and separate WP28 continuation
contracts remain in effect. The ordinary entry point stays default-denied.
No migration, endpoint, provider selection, real-provider admission or
MS-012 realization is included. MS-007 remains deferred.

## Consequences

The bounded candidate can produce a structured test response through
the seam and re-prove the WP27 hand-off. The runtime remains responsible
for sanitizing all observations and deciding outcomes. An independent
fixture identity and the admitted selector are checked for consistency
in tests. A second adapter or real provider would require separate scope
and approval. WP09/WP25 dependencies and product-runtime WP26 remain
open, as do OI-001 and Gate D.

## Alternatives considered

- Keep the in-module responder. This leaves the provider-independent
  exchange implicit and gives WP26 no separate contract to verify.
- Add a registry. One admitted static binding satisfies this test scope
  without an additional selection mechanism.

## References

- [PRE-CODING-BRIEF §§5.3–5.4](../planning/PRE-CODING-BRIEF.md)
- [Agent Runtime, B4-1/B4-3/B4-4/B4-6/B4-8](../../00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md)
- [Executable synthetic E1](0023-addendum-executable-synthetic-e1.md)
- [Runtime grants](0025-bounded-runtime-alpha-and-exact-grants.md) and [Result grant](0025-addendum-wp28-result-grant.md)
- [Runtime audit attribution](0026-runtime-conclusion-audit-service-attribution.md)
- [A-54 scope and approval evidence](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
- W6/W7 in the approved external WP26 ACR rev2, SHA-256
  `d1af9bf4dac4c2845d659141e2ec9be6955001076d0928264cceabb0385c6430`.
  Р-144 receipt `queue_owner_packet_az_wp26_acr_2026-12-04_RECORDING.json`,
  SHA-256 `ddf857515fc74abae3d12bc23d3ae5bad1ba5916467ad9442ef68b4837dd2ea4`.
