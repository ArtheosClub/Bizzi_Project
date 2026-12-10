# ADR-0041 — V2 intake service-owned transaction and durable request key

**Status** Accepted

**Date** 2026-12-10

**Deciders** Project Owner, Р-255–Р-257

**Governance level** L3, Class 2

## Context

`POST /business-requests` is a synthetic route under the P4/P4-A17 exception. The route opens its own database transaction, resolves the verified identity and persisted Owner authority, and then awaits the request body while that transaction is open. It stages the EnterpriseObject, the linked Task, their two audits and the `task.created` Domain Event before committing. The route has no request key, so repeating a successful request creates another pair, and a caller who loses the reply cannot learn the outcome. Р-187 requires that the future intake transaction be service-owned per ADR-0003, with EO, Task and the required audits atomic. The A-14/A-12 crosswalk records G03 for intake as MISSING and G06 as PARTIAL.

## Decision

The service confirms identity and authority before the body is read, closes that read transaction, and then owns one READ COMMITTED transaction. That transaction atomically saves the EO, the linked Task, the two required audits, the existing `task.created` Domain Event and a durable request-key fact. The P4/P4-A17 route-level ownership exception ends for the successor once the successor is separately admitted for use (Р-255).

Select S-B (Р-256). Require exactly one `Idempotency-Key` value of 1–128 characters in the visible ASCII range `!` through `~`, with no trimming or folding. The read-only identity and Owner authorization completes before key validation and body receive. Scope the durable fact by Workspace, initiator and exact case-sensitive key, and bind it to the original membership and the coherent same-Workspace Task → EO link. Record the versioned canonical body digest defined in rev2 §1 item 3, preserving validated strings, omission and booleans. The writer takes a bounded transaction-level scoped-key advisory lock, then the Workspace configuration lock, then the User and membership locks in the Decision order. It revalidates the persisted Owner and exact membership before lookup, response or mutation. It creates the fact only in the same commit as the pair, audits and Domain Event.

A first acknowledged create returns 201. Verified replay or a coherent resolver match returns 200 with the original `task_id`. Coherent material conflict returns 409 `intake_conflict`. For an uncertain commit or the exact named key uniqueness violation, leave the write transaction and read once in a fresh REPEATABLE READ, READ ONLY resolver with the same authority, membership and linkage requirements. An absent, unreadable or incoherent result after an ambiguous commit returns 503 `intake_unknown`. Lock timeout or in-flight ambiguity also returns UNKNOWN. 503 `intake_absent` requires a known pre-commit abort, confirmed rollback and no known competing unresolved attempt for the key. Neither outcome grants automatic replay or use of another key. Ordinary refusal remains 401 for missing/invalid bearer and opaque 404 for denied authority. Invalid key or payload remains sanitized 422, and uncategorized application error is sanitized 500 without an assertion of database absence. Preserve Request-ID and keep raw request data, key, digest and driver facts out of replies and logs.

Keep the request-key facts with no expiry, purge or key reuse in the admitted V2 scope. Any expiry, fact deletion, key reuse or change of authoritative history needs a separate Class 2 decision, including an explicit outcome for an expired request and proof that duplicate effects stay prevented (Р-257).

The proposed `wp23_02` follows `wp31_01` and adds only `business_request_idempotency`. The table has the exact scoped unique key and typed RESTRICT references in rev2 §1 item 7. It introduces no backfill or changes to existing tables, and no application update/delete path. Under bounded exclusive table locking, downgrade refuses occupied state before destructive DDL. Final DDL and exact pins require the implementation grant.

## Consequences

On the same authoritative store with retained facts, a same-key, identical-material replay by the authorized original membership cannot create a second pair. A caller who loses a reply can receive the original `task_id` only from a proved coherent match, and uncertainty can persist. Any client-requested replay of an unclear outcome re-enters the normal admission and locking checks with the same key and identical material. No database transaction is held while request bytes are received. Clients of the successor must provide a key on admission of that route. Audit and same-transaction Domain Event placement is unchanged (ADR-0005). Key facts accumulate without expiry.

This ADR records architecture only. Each of the following needs its own reviewed decision and exact grant: the implementation on the exact synthetic inventory with the migration, schema and R-15 pins; admission of the successor on any product venue; post-commit Task RuntimeEvent delivery (D-A1/D-A2); independent A-12/WP13 closure; and first use under Р-185. This ADR grants no code, migration, deployment or real data.

## Alternatives considered

S-A would keep a service-owned writer with no durable key. It could prove the G06 transaction behavior in the exact admitted venue and would leave G03 missing. Accepting duplicate EO/Task risk would require its own decision. A 24-hour key window like the run start would need a defined outcome for expired keys and proof that duplicate effects stay prevented. Keeping route-owned transactions would continue to hold a transaction while receiving the body and would not satisfy Р-187.

## References

- [Controller, service and repository layering](0003-controller-service-repository-layering.md)
- [Audit inside transactions](0005-audit-first-mutations.md)
- [V1 login venue and bootstrap recovery](0040-v1-login-venue-and-bootstrap-recovery.md)
- Owner decisions Р-187, Р-227, Р-228 and Р-255–Р-257, packet CM
- V2 intake scope rev2 §§0–3 and Codex reviews Q-550 and Q-554
