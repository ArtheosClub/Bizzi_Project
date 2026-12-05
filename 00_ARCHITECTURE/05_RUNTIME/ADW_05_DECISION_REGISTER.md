# ADW-05 Decision Register — Agent Runtime

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- **Purpose:** the ADW-05 decision register (ARCH-SPEC §11 item 8): status, provenance and canonical source of each accepted ADW-05 decision, and the Stage 1 crosswalk to the ten required session outputs.
- **Why this exists:** each Stage 1 block was approved as an external adopted source; this register pins them so the repository has one authoritative index.
- **What it changes:** records accepted decisions. It authorizes no implementation.
- **Affected modules:** the bounded Gate D agent runtime path (MB-1).
- **Affected Work Packages:** WP14 remainder, WP16 remainder, WP17, WP20, WP21 remainder, WP24–WP29.
- **Affected code:** none.

Chapter: `00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md`. ADW-05 remains OPEN beyond Stage 1 (Stage 2 and the deferred questions, §4 item 9).

## 1. Decisions

| ID | Decision | Status | Date | Class | Owner record | Adopted external source (SHA-256) | Recording receipt (SHA-256) | Recording verified |
|---|---|---|---|---|---|---|---|---|
| Р-36 | Stage 1 commissioning charter (S1–S8, exclusions, outputs, path) | ACCEPTED | 2026-11-29 | 2 | `BIZZI-OWNER-PACKET-R-R36-2026-11-29` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_STAGE1_CHARTER_2026-11-29_rev3.md` · `43307a622357a26cc08d0d10edcb6b112202a337e153a68b00bbc2b424116a0c` | `b6c314ef183e390f33e642a5e3e9103c4caf244aa8866c0ca6a85fbbd290be0b` | Q-115 `38095659ef720e411dbe312e7dfc30b5fdbcbe08758fbfc63b0d11040406aae4` |
| Р-37 | Block 1 — agent identity (S1) and Runtime Session lifecycle (S2), B1-1…B1-9 | ACCEPTED | 2026-11-29 | 2 | `BIZZI-OWNER-PACKET-S-R37-2026-11-29` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_BLOCK1_AGENT_IDENTITY_AND_SESSION_LIFECYCLE_2026-11-29_rev3.md` · `b1848e5a62a0b6c67c550667bae67239eab3edaac7c276c7a92497f1968899cf` | `42ecb1ae6be65bf195ec098ccbe7417471de8e9fe3508430dbcdc61d667a3a9f` | Q-122 `b55657c33aa08a25242fd1facc7f348fd4c189cf1499edcd01e1354425c2160d` |
| Р-38 | Block 2 — creation, validation, selection (S5) and output boundary (S8), B2-1…B2-11; B2-9 confirmed; B2-11 option A | ACCEPTED | 2026-11-30 | 2 | `BIZZI-OWNER-PACKET-T-R38-2026-11-30` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_BLOCK2_CREATION_ASSIGNMENT_AND_OUTPUT_2026-11-30_rev2.md` · `6ca1bf8c561f0db5a807ce7e9454b1bce1017810b100fba47379e7b6346e98f4` | `0fba332f26289723beae4220c60e7ade1a420c6ee2c7b400d69805739635284a` | Q-129 `965d1bd78be414923939206fae1b1482f95c28cb37f9ce4e99d87abc4120d1aa` |
| Р-39 | Block 3 — effective Actor (S3) and capabilities vs permissions (S4), B3-1…B3-11; α for MVP only; β target direction; γ excluded | ACCEPTED | 2026-11-30 | 2 | `BIZZI-OWNER-PACKET-U-R39-2026-11-30` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_BLOCK3_EFFECTIVE_ACTOR_AND_PERMISSIONS_2026-11-30_rev2.md` · `b1e91836628c92d4ce1509ef796def836365ba1ce20568997ca0c70d11509e3f` | `d2d51ef639d4493915c95962454ee91f6ddc0b79d540a720590acd47483a7280` | Q-136 `0ebf696ef366a86963df0ca71144103b96e83574898b3587ff5c8cc6046349fd` |
| Р-40 | Block 4 — resolution and effective configuration (S6), tools, context, human intervention (S7), B4-1…B4-10; GC-001 A semantics ratified; E1 selected; MS-012 transport only | ACCEPTED | 2026-11-30 | 2 | `BIZZI-OWNER-PACKET-V-R40-2026-11-30` | `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_BLOCK4_RESOLUTION_CONFIGURATION_TOOLS_CONTEXT_2026-11-30_rev2.md` · `08fe498c04fbe09e9769a8b36978492066cfe12200f6cc998bcc4324f983a762` | `4c3a24652d708c9cb22ea60af3adf316642fab507aeb61d271eada00e2a99330` | Q-143 `6d7412a3d168204727a8ab9fef5bd183ff90e886b20c3d989f977e0e11b8a330` |

Receipts are in `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/`. Owner records are in `workflow_BIZZI/2026-10_adw02/mvp_decision_package_2026-10-04_revision_2/OWNER_SIGNATURE_SHEET.md`. These are external governance records, not repository implementation evidence.

## 2. Reviews

Each block was drafted by Claude and reviewed cross-system by Codex: charter Q-110 / Q-112 (delta, `5c7b15262ecee9b9b062ba2d9fc791ff50c5f2b0723da8b4bca22d3968d22938`); Block 1 Q-117 / Q-119; Block 2 Q-124 / Q-126; Block 3 Q-131 / Q-133; Block 4 Q-138 / Q-140. Owner directions preceding formal decisions: Block 3 (`queue/OWNER_DIRECTION_2026-11-30_B3.md`), Block 4 (`queue/OWNER_DIRECTION_2026-11-30_B4.md`).

## 3. Authority relations

- ADW-05 decisions sit under ADW-01 (D01–D10, D09 A1) and do not change them.
- They consume, without changing: ADW-07 Blocks 5 and 6, P-A18, Р-27 D1–D5, bounded ADW-02 Owner Records 4/4a.
- Р-40 B4-2 ratifies the identity semantics of GC-001 Alternative A at Tier 2 (Р-27 D1 asked for this); realization stays under D-15.
- Р-40 B4-6 confirms the Р-27 D3 MB-1 MS-012 transport-only candidate.
- Р-39 B3-6 and B3-10 name consequences for WP14 and WP17 wording, to be made by their own amendments.

## 4. ARCH-SPEC §11 crosswalk (Stage 1 as a whole)

| # | Required output | Where (adopted sources unless "chapter") |
|---|---|---|
| 1 | Problem and decision scope | Charter (Р-36) §§1–3; each block's Purpose header; chapter §1 |
| 2 | Agreed terminology | Block 1 B1-2–B1-4; Block 3 §2; Block 4 §2; chapter §2 |
| 3 | Options and trade-offs | Block 1 B1-1 alternative and rationale, B1-5 rationale; Block 2 B2-11 options A/B and rationale; Block 3 B3-4 α/β/γ, §7; Block 4 B4-3 E1/E2/E3 |
| 4 | Selected decision and rationale | Block 1 §§1–2 (B1-1 rationale, B1-5 rationale); Block 2 §§2–5 (B2-11 "Rationale for A"); Block 3 §§3–4 and §7; Block 4 §§3–6; decisions and options as recorded in §1 |
| 5 | Invariants and ownership rules | Block 1 §3; Block 2 §6; Block 3 §6; Block 4 §7; chapter §10 |
| 6 | Lifecycle, state, interface, security, audit and persistence implications | lifecycle/state: Block 1 §2; persistence: Block 1 §4 and Block 2 B2-11 (durable hand-off, Result outside the aggregate); interfaces: Block 2 B2-6–B2-10, Block 3 B3-11, Block 4 B4-6, B4-7; security: Block 3 B3-4–B3-7, Block 4 B4-1, B4-4; audit: Block 1 B1-6, Block 2 B2-10, Block 3 B3-6 |
| 7 | Migration and implementation consequences | Block 1 §4; Block 2 §1 (cumulative admission), B2-5; Block 3 §5, B3-6 (incl. sequencing note), B3-10 (WP14/WP17 wording); Block 4 §9 item 7; no migration decided |
| 8 | Synchronized chapter and register updates | this register and the chapter, published together |
| 9 | Unresolved questions with owner and closure condition | Block 1 §5; Block 2 §7; Block 3 §5 and §8; Block 4 §8 (authoritative); consolidated in chapter §12 |
| 10 | Explicit approval status | §1 |

## 5. Stage 1 status

Stage 1 closes (charter §5.3) when all of the following hold: (1) the four block decisions are approved and recorded (§1, verified); (2) the chapter and this register are published together and consistent; (3) the §4 crosswalk is usable; (4) every deferred question carries an owner and a closure condition (§4 item 9). **Until this publication is merged, Stage 1 is not yet closed.** Closure does not resolve OI-001 (Р-27 D5), complete or close any WP, authorize a provider or close Gate D.

**2026-12-05 — Stage 2 disposition (Р-166).** Owner record `BIZZI-OWNER-PACKETS-BG-BH-R164-R168-2026-12-05`, confirmation `BIZZI-OWNER-CONFIRMATION-Q383-OI001-2026-12-05`, and `workflow_BIZZI/2026-12-05_gate_d_acceptance/GATE_D_ACCEPTANCE_MAP_2026-12-05_rev3.md` (SHA-256 `902195ff6d761745f1d84a77dd24965bb521a86216cb68f44b5cd866141d3e36`). The adopted disposition is `workflow_BIZZI/2026-12-05_gate_d_acceptance/OI001_CLOSURE_DOSSIER_2026-12-05_rev2.md` §4 (SHA-256 `ccf608aca13bbafcc56349a0aad3bef5561faa44ae8e21e0df2f4737a762b81c`). Stage 2 remains open with the owners and reopen conditions in the adopted block tables and chapter §12. Prior work discharges only its exact approved scope.

## Canonical-text rule

The canonical normative text of each decision is its adopted external source pinned in §1. The chapter restates it for navigation. If the chapter or this register conflicts with an adopted source, the adopted source controls and the chapter or register must be corrected.
