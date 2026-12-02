# ADW-06 Decision Register — Knowledge and Memory (Stage 1: MVP execution context)

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- **Purpose:** the ADW-06 decision register (ARCH-SPEC §11 item 8): status, provenance and canonical source of each accepted ADW-06 decision, and the Stage 1 crosswalk to the ten required outputs.
- **Why this exists:** the Stage 1 charter and each block were approved as external adopted sources; this register pins them so the repository has one authoritative index.
- **What it changes:** records accepted decisions. It authorizes no implementation.
- **Affected modules:** context assembly for the bounded Gate D agent path (MB-1).
- **Affected Work Packages:** WP20, WP21 remainder, WP25, WP26, WP27, WP28 (scopes only; graph unchanged).
- **Affected code:** none.

Chapter: `00_ARCHITECTURE/06_KNOWLEDGE/KNOWLEDGE_AND_MEMORY.md`. ADW-06 was opened under DECISION_0003 §8 through §11 **for the bounded Stage 1 only** (Р-44); DECISION_0003 itself is not edited. Stage 2 (memory and knowledge) needs a recorded consumer need and its own ACR. ADW-06 remains OPEN beyond Stage 1.

## 1. Decisions

| ID | Decision | Status | Date | Class | Owner record | Adopted external source (SHA-256) | Recording receipt (SHA-256) | Recording verified |
|---|---|---|---|---|---|---|---|---|
| Р-44 | ACR: open ADW-06 as a Remaining Open Area for the bounded Stage 1 only and commission it (K1–K8, exclusions, outputs, path, constraints) | ACCEPTED | 2026-12-01 | 2 | `BIZZI-OWNER-PACKET-X-R43-R44-2026-12-01` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ACR_ADW06_STAGE1_CHARTER_2026-12-01_rev3.md` · `08c2967528f403912c6ce40c830ce28d91f55be1ee19bb67f22021610c869304` | `26519f99f5f845f75ddd98d5e3ac9da823356c0eb3ca33846e9241a5cabfd324` | Q-167 `b19b4b854b020f4fbc82ace05e0724a153238f7433d3f6e8b32737b79debeeec` |
| Р-49 | Block 1 — identity and classification (K1), relationships (K2), lifecycle and preservation (K3), C1-1…C1-8; O2 selected (provisional until Block 3) | ACCEPTED | 2026-12-01 | 2 | `BIZZI-OWNER-PACKET-Z-R47-R48-R49-2026-12-01` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW06_BLOCK1_CONTEXT_IDENTITY_RELATIONSHIPS_LIFECYCLE_2026-12-01_rev3.md` · `c464f540b73cbe0e8dd0f87c1cb6badb1decbc412b9c68e6ff7d919092e9b418` | `5b835e0a5cb86cf7586b1b835c3e312cac81c8110c077143cfcc3e4fd220d771` | Q-191 `cfd31503a381284c08bd0adfe6e6bae564cd40075ad45b5fb8abbf48ca06274e` |
| Р-50 | Block 2 — MVP content (K4) and isolation (K5), C2-1…C2-8 (rev3; its internal §8 label "rev2" is a known misprint) | ACCEPTED | 2026-12-01 | 2 | `BIZZI-OWNER-PACKET-AA-R50-2026-12-01` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW06_BLOCK2_CONTEXT_CONTENT_AND_ISOLATION_2026-12-01_rev3.md` · `77f7f03b1ffda47c73ba3709bfe43bb5b7338fc5fee22b64c82e8e958a190ee7` | `2d8be04e02bbdff47bb0b817d46fd646ba08d7b1c1514a2e0e59b5c75eb247fc` | Q-197 `ff35d167103810e864526a94713e9b2784e9d0b3751ddcb3394fe3fc13092967` |
| Р-53 | Block 3 — assembly, persistence and start (K6), envelope and reconstruction (K7), audit and Event seam (K8), C3-1…C3-10; P1 selected; K1 O2 confirmed final | ACCEPTED | 2026-12-01 | 2 | `BIZZI-OWNER-PACKET-AC-R53-2026-12-01` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW06_BLOCK3_ASSEMBLY_ENVELOPE_AUDIT_2026-12-01_rev5.md` · `77eb2471ca5801bb8142f324387d292905dc16bde7d2503335ff118264dc790f` | `d31cf3c70a2b2948d290abb2e6af301bc743caddc7f061c447ee4ed4858534a7` | Q-208 `bc8c2bffde44f6b46724055fac5213f69abd3185bc5a572e78b165047ea725f4` |

Receipts are in `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/`. Owner records are in `workflow_BIZZI/2026-10_adw02/mvp_decision_package_2026-10-04_revision_2/OWNER_SIGNATURE_SHEET.md`. These are external governance records, not repository implementation evidence. Only the revisions pinned above are approved; earlier revisions of each draft are not (for Block 3, rev1–rev4; its rev2 is a disclosed stale intermediate copy).

## 2. Reviews

Each document was drafted by Claude and reviewed cross-system by Codex: charter Q-158 / Q-160 / Q-164 (`2ea969db3d143a96e4bcdaf57ff6ffcb10870cbc8ca1b55d9a7a64247a3d9e22`, APPROVE); Block 1 Q-171 / Q-180 / Q-184 (`c4525bc22533993a33f43dbfe9391efa17fde92337093bd552112c9b74a27dfc`, APPROVE); Block 2 Q-173 / Q-186 / Q-188 (`a5a8a6e57af79f921a22664506e90f9f0461e30b175d4f6dafbeba280f1486ed`, APPROVE); Block 3 Q-201 / Q-203 / Q-205 (`226466bec9e41aa6e7e5ab26526a5e69b4a435d3d9b99435bff60d8d23ddf257`, APPROVE). Owner directions applied: working model and guiding principle of 2026-12-01 (`queue/OWNER_DIRECTION_2026-12-01_WORKING_MODEL.md`, `queue/OWNER_DIRECTION_2026-12-01_GUIDING_PRINCIPLE.md`).

## 3. Authority relations

- ADW-06 Stage 1 decisions sit under ADW-01 (D01–D10) and do not change them; no canonical D09 relationship, vocabulary row or frozen-model change was made. The charter Class A stop applies to any later need.
- DECISION_0002 §3 is kept: ContextPackage and D09 §5.8 Relationship Context are a naming coincidence.
- They consume, without changing: ADW-05 Stage 1 (Р-37…Р-40, in particular B1-6, B1-7, B3-6, B3-7, B4-1, B4-3, B4-5, B4-6, B4-7), ADW-07 Blocks 5 and 6, P-A18, ADR-0004, ADR-0005, ADR-0006 and bounded Q07.
- Р-50 relies on the A-20 source contract (Р-47, ADR-0022), delivered on `main` for the admitted synthetic writer; it supplies no reader, context writer or start writer.
- A-06 stays in force: WP20 remains blocked until a separately approved WP20 amendment. WP25, WP21, WP26 and WP27 keep their own scopes and gates (Р-53 §6).

## 4. ARCH-SPEC §11 crosswalk (Stage 1 as a whole)

| # | Required output | Where (adopted sources unless "chapter") |
|---|---|---|
| 1 | Problem and decision scope | Charter (Р-44) §§1–3; each block's Purpose header; chapter §1 |
| 2 | Agreed terminology | Block 1 C1-1 (ContextPackage, O2), C1-2 (binding vs observed use); Block 2 C2-2 (original, derived, materialized); Block 3 C3-1 (three steps), C3-7 (canonical envelope); chapter §2 |
| 3 | Options and trade-offs | Block 1 C1-1 O1–O4; Block 2 §5; Block 3 C3-2 P1–P3 and §7 |
| 4 | Selected decision and rationale | Block 1 §§2–4 (O2 and its authority assessment); Block 2 §§2–3; Block 3 §§2–4 (P1 and "why P1 does not make the package part of the session"); decisions as recorded in §1 |
| 5 | Invariants and ownership rules | Block 1 §5; Block 2 §4; Block 3 §5 and C3-3, C3-6; chapter invariants section |
| 6 | Lifecycle, state, interface, security, audit and persistence implications | lifecycle: Block 1 C1-5–C1-7; state: Block 1 C1-1 D07 assessment; interfaces: Block 2 C2-3, Block 3 C3-4, C3-7, C3-8; security: Block 2 C2-6–C2-8, Block 3 C3-3, C3-5; audit: Block 3 C3-9, C3-10; persistence: Block 1 C1-5, C1-7 and §6 (shape deferred to WP20/ADW-08) |
| 7 | Migration and implementation consequences | Block 1 §6 and §7 item 7 (WP20 amendment replacing A-06); Block 2 C2-3 (G-1/G-2, reader admission); Block 3 §6 (prerequisites before WP25 / start admission); no migration decided |
| 8 | Synchronized chapter and register updates | this register and the chapter, published together |
| 9 | Unresolved questions with owner and closure condition | Block 1 §6; Block 2 §6 (incl. target-compatibility table); Block 3 §6 and §8 (authoritative); consolidated in the chapter's deferred section |
| 10 | Explicit approval status | §1 |

## 5. Stage 1 status

Stage 1 closes (charter §5.3) when all of the following hold: (1) the charter and the three block decisions are approved and recorded (§1, verified); (2) the chapter and this register are published together and consistent; (3) the §4 crosswalk is usable; (4) every deferred question carries an owner and a closure condition (§4 item 9). **Until this publication is merged, Stage 1 is not yet closed.** Closure clears a semantic prerequisite only: it does not lift A-06, admit WP20, WP25, WP21, WP26 or WP27, authorize any writer, reader, schema, audit subject, Event or provider, select P, resolve OI-001 or close Gate D.

## Canonical-text rule

The canonical normative text of each decision is its adopted external source pinned in §1. The chapter restates it for navigation. If the chapter or this register conflicts with an adopted source, the adopted source controls and the chapter or register must be corrected.
