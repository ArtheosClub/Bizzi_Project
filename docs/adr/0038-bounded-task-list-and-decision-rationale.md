# ADR-0038 — Bounded Task list and decision rationale

- Status: Accepted
- Date: 2026-12-07
- Deciders: Project Owner, Р-213 and Р-214 (BX)
- Governance level: L3, Class 2

## Context

The synthetic Command Center needs to find Tasks and display the rationale of a Decision that passes the existing Task view lineage checks. ADR-0012 §7 reserves the concrete first-list contract for its first consumer. ADR-0035 governs the bounded Task journey and its detail view.

## Decision

Use `GET /tasks` only on the existing synthetic Task journey router. Keep the default app and Compose availability unchanged. Verify bearer before raw query parsing, resolve the persisted sole Owner membership and grant the exact `task.list` operation in one read-only REPEATABLE READ transaction. Use uniform 404 for denied ownership and the existing 422 envelope for invalid queries or continuations. Return only `id`, `phase` and `created_at` in `items`; include `next_page_token`, nullable. Accept one `page_size` from 1 to 50 (default 20) and one optional `page_token` of at most 512 characters.

Order by `created_at DESC, id ASC`. Fetch one extra row and issue continuation from the last emitted row. The v1 continuation is unsigned, unpadded base64url canonical JSON. It contains version, authenticated Workspace UUID, UTC timestamp with six fractional digits, and Task UUID. Validate against the fresh Workspace authorization and scope the database query independently. A cursor can position a query within that Workspace. Its encoding is opaque to API consumers and gives no integrity or authentication guarantee. Empty and exhausted pages return empty items and a null continuation.

Amend the ADR-0035 B-A4 projection by adding a required nullable `rationale` key only to lineage-verified Decision rows. Project stored UTF-8, NFC, already-trimmed text of 1–4000 characters without NUL. Otherwise return null. Do not repair persisted data or alter Decision writes, idempotency, audit or Events.

## Consequences

Every page has a separate snapshot. Stable data supports an exact walk across timestamp ties, while a mutable dataset does not have a frozen cross-request snapshot. An existing scoped Task without readable source can appear in the list and still yield 404 on detail. The current Workspace index is sufficient for the admitted synthetic volume. E2 uses readable intake-created cases and owns plain-text rendering under a separate scope.

## Alternatives considered

An offset would expose persistence positioning and drift under changes. A signed cursor would add key management without providing an authority the independently scoped read needs. A join to filter legacy Tasks would change the approved coverage and adds no source fields to this list.

## References

- [ADR-0012](0012-wp22-api-contract-request-id-envelope-pagination-invariants.md)
- [ADR-0035](0035-bounded-task-journey-api-and-read.md)
- Owner packet BX and E1b rev2 §§2–4
