# ADR-0040 — V1 login venue and bootstrap recovery

**Status** Accepted

**Date** 2026-12-09

**Deciders** Project Owner, Р-244–Р-250

**Governance level** L3, Class 2

## Context

Р-185 counts the Owner's first login to Bizzi with a real Supabase token as first real use, even on synthetic data. Close the applicable A-14 obligations and, independently, A-12/ADR-0005 under ADR-0018 before the earlier of that login or any first authoritative use, including a live Owner bootstrap binding. P4 expires on leaving its exact synthetic scope or at that earlier boundary. The A-14/A-12 crosswalk inventories nine operation groups. The existing one-shot bootstrap refuses a second committed bootstrap but cannot tell its operator the outcome of an ambiguous commit. An empty `GET /tasks` reply carries no binding or audit identifiers and cannot establish that outcome either. The named bootstrap and Task list Engine and Session paths are bound to admitted test destinations by the explicit ADR-0018 guards.

## Decision

Р-244 selects staged venues for design. The proposed V1 operation set is health, one live Owner bootstrap (O1) with a separately specified authoritative read-only recovery entry, and an authorized real-token `GET /tasks` (O6). Neither this direction nor this ADR enables those operations. Prove denial of Task detail, intake (O2), all run stages (O3a–d), decisions (O4), catalog writers (O5), provider dispatch (O7), standalone WP13/Task writers (O8), AgentDefinition creation (O9) and other administrative or provisioning writer paths on the exact deployed boundary unless separately admitted before use. Prepare V2, the synthetic journey venue, separately under the venue proposal rev2 §§1 and 4–5.

Replace the bootstrap RuntimeEvent obligation for V1 O1 with the three durable Record 4a/4b audits, written atomically with the User, Workspace and Owner membership. Absence of publication, recipient and delivery recovery is accepted explicitly. That atomicity must be proved before first use (Р-245, D-B1).

O1 executes once. Its outcome is established only by an authoritative read-only check with strict correlation of one ceremony, the verified identity, the complete binding graph and the three audits. `COMMITTED` requires a complete match. `NOT_COMMITTED` requires proved absence and proved impossibility of a later commit. Any other observation is `UNKNOWN` and stops, with no re-invocation or repair (Р-246). Absence is classified only from a fresh snapshot opened after that impossibility is proved. A monitoring label, a process-exit assertion or an empty `GET /tasks` is not such proof.

The V1 dispositions depend on proved exclusion on the exact venue. Under Р-247, exclude Result recording and recovery and decide D-26/W3 before enabling the affected V2 operation or at an earlier demonstrated W3 recovery need. Under Р-248, keep the one-Owner model of Р-179, exclude decisions on results and a second eligible role, and decide the approval policy under D-27 before enabling the affected V2 operation or before admitting a second eligible role, whichever is earlier. Under Р-249, exclude Review recording and recovery and decide D-28/W4 before enabling the affected V2 operation or at an earlier demonstrated W4 recovery need.

V1 has no provider inference or storage, and O7 stays disabled under Р-243 A. Decide geography of processing and storage, including EU, and retention separately before any future provider use with real, personal or business data under Р-180, Р-217 and Р-222 (Р-250).

Under a separate exact implementation grant, C2-3a is limited to an unserved V1 application factory with health and the existing Task list handler only, with docs, redoc, OpenAPI and slash redirects disabled, plus a test-only recovery callable. Both use only `local_test` and `ci_test`. C2-3a can classify a matching committed graph as `COMMITTED` and returns `UNKNOWN` for absence or ambiguity. Implementation and proof of `NOT_COMMITTED` remain open for C2-3b. Product G03 remains open.

## Consequences

Before the earlier Р-185 trigger, independently verify closure for the exact venue and callers. The closure ledger covers O1 and O6, each applicable A-14 and independent A-12/ADR-0005 row, the proved exclusions, and all prerequisite dispositions. A-12 historical scope and exposure UNKNOWN are preserved. V2 obligations stay open and gate the affected V2 operations. C2-3a synthetic evidence confers no real-use authority and does not close product G03.

The V1 product execution policy requires a separate reviewed Class 2 ADR-0018 successor and exact implementation grant. Destination, operator and identity inputs remain open under Р-251 and Р-252. C2-3b must prove no late commit and the authoritative snapshot order before it may classify absence as `NOT_COMMITTED`. Served entry points, deployment and credential custody require their applicable grants. The V1 closure ledger and its independent verification are prerequisites to the separate first-use grant. This ADR records the CJ architecture decisions and grants no code, migration, deployment, real login, live bootstrap, Supabase provisioning, key, network, provider call or real data.

## Alternatives considered

A single V2 venue would put the intake, run and decision closure requirements on the first-login critical path. D-B2 would retain a post-commit bootstrap RuntimeEvent publisher and its delivery and recovery obligations. Р-244 selects staged design and Р-245 selects the three audit records for V1 O1. A Task list response cannot distinguish an absent bootstrap from an unknown commit outcome.

## References

- [Audit inside transactions](0005-audit-first-mutations.md)
- [Compose synthetic execution boundary](0018-compose-synthetic-execution-boundary.md)
- [Bounded Task list and decision rationale](0038-bounded-task-list-and-decision-rationale.md)
- Owner decisions Р-185 and Р-244–Р-250, packet CJ and recording verification Q-539
- A-14 product venue proposal rev2 §§1, 3–6 and C2-3 V1 scope rev2 §2 item 3
