# ADW-07 — Block 5 amendment G2: Task correlation for Decision Events (DRAFT rev2)

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- **Purpose:** an explicit, narrow amendment of Block 5 **E5a condition 3**, with the matching interpretation of **Inv. 10**, for exactly three types: `decision.approved`, `decision.rejected` and `decision.rework_requested`.
- **Why this exists:**
  - Map rev3 `e77ffa4a…59df4`, H8 (gap G2).
  - Р-118 = C: 4b waits for this artifact.
  - E5a condition 3 requires, for non-Task kinds, that "the subject's own Task reference equals `task_id`". A Decision has **no** Task reference: Р-108 keeps `basis_result_id` and `basis_review_id` as evidence-only identifiers, and the D09 closed list has no Decision→Task relation. Read literally, condition 3 cannot be met, so these three types could never be produced.
- **What it changes:** how "the subject belongs to the Event's Task" is established for kind Decision. Nothing on the Decision changes.
- **Affected modules:** ADW-07 Block 5 E5a, Inv. 10; the 3b writer (`decide_and_close`) in the 4b scope.
- **Affected Work Packages:** WP18, WP30, WP31; the 4b scope.
- **Affected code:** none by this artifact.

**Workshop:** ADW-07 — Events, Audit, and Provenance
**Decision status:** DRAFT rev2. Author Claude (RC). rev1 `151febb7…aa57` is preserved. Architecture Review Codex Q-329 (`60a2a921…e5630`, APPROVE_WITH_CHANGES): G2-1 and G2-2 are adopted, and so is the shared change-route correction. A Codex delta check follows.
**Affected accepted authority:** `00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_MINIMAL_MVP_EVENT_RECORD_DECISION.md` (APPROVED 2026-11-28), E5a condition 3 and §5 Inv. 10.
**Effect category (Accepted Decision Record Lifecycle, §3):** **Amends part of the decision.** The accepted Block 5 text is not edited and remains the historical record.
**Change route (DECISION_0003 §11):**
1. This draft is the Architecture Change Request.
2. Codex review is the Architecture Review.
3. The Owner's class-2 answer gives the Architecture Approval and then the recorded Architecture Decision, in that order, as two distinct dispositions on the exact reviewed bytes. Codex review grants neither.
4. Implementation follows only in the separately approved 4b scope.

**Publication after approval:** a separate explicit authority file under `00_ARCHITECTURE/07_AUDIT/`. Accepted Block 5 stays unedited, and `ADW07_DECISION_INDEX.md` gets a pointer only.

## 1. Amendment of E5a condition 3 (kind Decision only)

For the three `decision.*` types, the requirement "the subject must belong to the Event's Task" is met at write time, and only in the **original owning 3b transaction that freshly inserts the Decision**. That transaction validates all of the following together:

1. **Decision — fresh only.** The Decision is freshly inserted and flushed in this transaction; a reload of that same Decision within the same transaction also qualifies. Validation uses its actual persisted primary key and its exact persisted `basis_result_id` and `basis_review_id`. A Decision committed earlier and loaded by replay, lookup or a resolver **never** triggers emission.
2. **Basis Result.** The Result whose identity equals the persisted `basis_result_id`. Its canonical persisted `results.task_id` is the only source of the Event's `task_id`.
3. **Basis Review.** The Review whose identity equals the persisted `basis_review_id`. It is the passing Review of exactly that Result, and its `result_content_sha256` equals the Result's `content_sha256`. The existing 3b eligibility and scope checks pass.
4. **Locked Task.** The Task already locked by `decide_and_close` in this transaction. Its identity equals that `results.task_id`.
5. **Workspace.** The Task, Decision, Result and Review are all in the trusted Workspace of the transaction.
6. **Type.** The Decision `outcome` matches the type: `approve` ↔ `decision.approved`, `reject` ↔ `decision.rejected`, `rework` ↔ `decision.rework_requested`.

A caller UUID is never used as correlation.

Any mismatch rolls back the whole joint transaction, as E5a already requires: the Decision, the Task outcome, both audits and any Event. The Event's `task_id` is an attribute **of the Event only**, established from this validated lineage.

## 2. Interpretation of Inv. 10 (kind Decision only)

"An Event's subject belongs to the Event's Task" means, for kind Decision, the write-time validated lineage of §1. For kinds Task, RuntimeSession and Result, Inv. 10 is unchanged.

## 3. Explicitly not

This amendment does not create:
- a Task identifier copied onto the Decision;
- a new persisted relationship or FK;
- an opaque caller UUID trusted as correlation;
- R1 / Business Operation authority;
- any lifecycle consequence.

This is write-time validation of the Event's existing correlation attribute, so no Class A change is needed. Р-108 (evidence-only Decision), D09 (closed relation list) and D10 are unchanged. The Event supplies no ownership and no persisted Event↔Audit link. The Event remains non-authoritative (AP-12, AP-13). No read path may treat the Event's `task_id` as a Decision→Task relation.

## 4. Unchanged

- **E1:** the closed list, subject kind Decision.
- **E2-D:** same transaction.
- **E4:** the Step 7 trace for these types is Event → Decision → its `decision.recorded` AuditRecord (ADR-0031). This already holds and needs no amendment.
- E5a conditions 1–2, E7, E10, Inv. 1–9.
- **Order (E6):** when V10/V11 accompany approve or reject, the Decision Event precedes the terminal Task Event in the joint transaction. A rework writes `decision.rework_requested` and no terminal Task Event.
- Append-only Event history.

## 5. Alternatives considered

- **(b) Do not produce `decision.*`.** This omits the E1 Decision facts, weakens Step 7 and leaves rework invisible in the timeline.
- **(c) Add a Decision→Task reference.** This reopens Р-108 and the D09 closed list (Class A). Excluded.

## 6. Reopen conditions

Any of the following reopens this amendment:
- a Decision can exist without a basis Result;
- the Result → passing Review lineage of a Decision changes;
- a Result can lose or change its canonical Task reference;
- the constitutional relation set (D09) changes, including admitting a Decision→Task relation.

The parent E4 reopen conditions still apply, including Business Operation becoming persisted.
