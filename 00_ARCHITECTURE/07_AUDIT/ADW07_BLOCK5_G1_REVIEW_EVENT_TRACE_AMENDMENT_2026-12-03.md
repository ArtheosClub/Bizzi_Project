# ADW-07 — Block 5 amendment G1: Step 7 trace for Result review Events (DRAFT rev2)

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- **Purpose:** an explicit, narrow amendment of Block 5 **E4** (the WP04 Step 7 audit-trace rule), for exactly two types: `result.review_passed` and `result.review_failed`.
- **Why this exists:**
  - Map rev3 `e77ffa4a…59df4`, H7 (gap G1).
  - Р-118 = C: 4b waits for this artifact.
  - Under E4 as accepted, Step 7 reaches audit records through the Event's own subject. For these two types the subject kind is fixed to Result (E1), but the audit of the review fact is written on the **Review** subject. That subject kind exists under ADR-0029 and D5/Q2-ST; the Result kind exists under ADR-0027. The Result's own audit records hold only `result.recorded`. Read literally, E4 therefore does not reach the fact these Events record.
- **What it changes:** the Step 7 trace path for these two types only. Nothing is persisted differently.
- **Affected modules:** ADW-07 Block 5 E4; read-side Step 7 trace (test-side in the MVP).
- **Affected Work Packages:** WP18, WP04 Step 7; the 4b scope.
- **Affected code:** none by this artifact.

**Workshop:** ADW-07 — Events, Audit, and Provenance
**Decision status:** DRAFT rev2. Author Claude (RC). rev1 `006a4dab…ac0e` is preserved. Architecture Review Codex Q-329 (`60a2a921…e5630`, APPROVE_WITH_CHANGES): G1-1 and G1-2 are adopted, and so is the shared change-route correction. A Codex delta check follows.
**Affected accepted authority:** `00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_MINIMAL_MVP_EVENT_RECORD_DECISION.md` (APPROVED 2026-11-28), section E4, third bullet ("AuditRecords under the same correlation").
**Effect category (Accepted Decision Record Lifecycle, §3):** **Amends part of the decision.** The accepted Block 5 text is not edited and remains the historical record. On approval, this artifact is placed beside it as separate authority.
**Change route (DECISION_0003 §11):**
1. This draft is the Architecture Change Request.
2. Codex review is the Architecture Review.
3. The Owner's class-2 answer gives the Architecture Approval and then the recorded Architecture Decision, in that order, as two distinct dispositions on the exact reviewed bytes. Codex review grants neither.
4. Implementation follows only in the separately approved 4b scope.

**Publication after approval:** a separate explicit authority file under `00_ARCHITECTURE/07_AUDIT/`. Accepted Block 5 stays unedited, and `ADW07_DECISION_INDEX.md` gets a pointer only.

## 1. Amendment

For `result.review_passed` and `result.review_failed` only, the WP04 Step 7 trace from an Event to its audit records is:

**Event → its subject Result → that Result's unique persisted Review → that Review's `result_review.recorded` AuditRecord.**

1. **Result.** The Result whose identity is the Event's `subject_id`, read in the Event's Workspace. Its `task_id` equals the Event's `task_id`.
2. **Review.** The Review with `result_reviews.result_id` = that Result. It must be in the same Workspace and have the same `task_id`. Uniqueness is guaranteed by `uq_result_reviews_result_id`.
3. **Required matches:**
   - the Review's `outcome` matches the type (`passed` ↔ `result.review_passed`, `failed` ↔ `result.review_failed`);
   - the Review's `result_content_sha256` equals the Result's `content_sha256`.
4. **Audit — exact match.** The trace reaches the AuditRecord that meets all of the following:
   - its Workspace is the trusted Workspace of the read;
   - its action is literally `result_review.recorded`;
   - its typed `subject_result_review_id` equals the selected Review's identity;
   - its content carries the four admitted facts, each equal to the selected rows: `review_id`, `result_id`, `outcome` and `result_content_sha256`;
   - its existing admitted Review service attribution (ADR-0026 addendum 2, ADR-0028) is consistent with the Review.

   No new attribution field is introduced.
5. **Unresolved.** The trace for that Event is **unresolved** when any of the following holds:
   - the Review is missing;
   - the AuditRecord is missing;
   - more than one AuditRecord matches (ambiguity);
   - any row is in another Workspace or Task;
   - any listed value mismatches.

   The trace never takes an arbitrary first row, never falls back across Workspaces, and never substitutes the Result's own audit. Every hop keeps the existing read authorization. Step 7 evidence exposes only a bounded `unresolved` status, with no further detail.

The Result's own audit records (`result.recorded`) remain reachable through the existing E4 path.

## 2. Unchanged

- **E1:** the closed list, and the subject kind Result for both types.
- **E5a:** conditions 1–3. These Events' Task correlation is the Result's own `task_id`, so condition 3 applies literally.
- **E2-D:** the Event is written by the owning ν Review transaction, in the same transaction as the fresh Review insert and its audit.
- **E7 and Inv. 6:** the Event's meaning comes from `event_type` alone. The trace is a read-time display path, not part of the Event's meaning.
- **E10:** no persisted Event↔AuditRecord or Event↔Review link.
- Block 6, ADR-0027, ADR-0029, Inv. 1–10, D10 and all other E4 text.
- Append-only Event history.

## 3. Alternatives considered

- **(b) A Review subject kind.** This needs an E1 and E5a amendment that adds a fifth kind, plus a schema and scope rethink. Rejected as broader than the gap.
- **(c) A persisted Event→Review or Event→Audit reference.** This reopens E10. Rejected.

## 4. Reopen conditions

Any of the following reopens this amendment:
- a Result can have more than one Review;
- Review becomes deletable;
- the canonical identity or shape of the Review audit changes;
- E10 is reopened.

The parent E4 reopen conditions still apply.
