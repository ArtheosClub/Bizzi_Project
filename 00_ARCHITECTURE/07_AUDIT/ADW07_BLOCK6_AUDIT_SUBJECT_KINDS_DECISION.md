# ADW-07 Block 6 — AuditRecord subject kinds for AgentDefinition and RuntimeSession

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- **Purpose:** give the separate explicit architecture authority that D5 and Q2-ST require before an `AgentDefinition` or a `RuntimeSession` can be the audited subject of an AuditRecord.
- **Why this exists:** ADR-0005 forbids unaudited state-changing service work. The current WP27 plan needs an audited creation path for both an AgentDefinition (the session's R12 target) and a RuntimeSession. Neither identity is covered by the five accepted subject kinds, so the Q2-ST reopen trigger fires before either writer can be admitted (audit addendum 1, topic T6; rev3 review F-03/F-04).
- **What it changes:** the accepted subject-kind set, from five to seven, and the BR3/N3 representation by two typed reference paths. Authority only: no writer, action, migration or code.
- **Affected modules:** Audit (WP19 core); AgentDefinition (WP14 remainder); RuntimeSession (WP21 remainder).
- **Affected Work Packages:** WP19 (schema evolution, by a later amendment), WP14 remainder, WP21 remainder, WP27.
- **Affected code:** none now. Later: `audit_records` gains two nullable columns and a rewritten exactly-one CHECK; the write-time validation contract gains two kinds.

- **Status:** ACCEPTED
- **Decision date:** 2026-11-29
- **Decision class:** 2

Owner decision Р-28 (`BIZZI-OWNER-PACKET-N-R27-R28-2026-11-29`), 2026-11-29. External adopted source `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW07_BLOCK6_AUDIT_SUBJECT_KINDS_2026-11-29_rev2.md`, SHA-256 `36493a33cc1e0027815942b15ee773d0f72177da73dbc07702523ab41118ba2e`. Recording receipt SHA-256 `afe0411af700bf19517b9003414d004e865e05e912d5ef857e3be81d495f7958`.

The Owner approved Block 6 rev2 as written. Architecture reviews: Q-083
and Q-085. Q-088 independently verified the recording. Sources in §9
are pinned to the reviewed base.

## 1. Accepted decision content

### B6-1 — Scope: `AgentDefinition` and `RuntimeSession`

The smallest set that covers both future audited creation paths in the current WP27 plan. `Result` and `Decision` are excluded (anticipatory; their tables do not exist): reopen for the first scoped writer that needs a new audited subject, after that subject's persisted identity is fixed. A separately admitted synthetic fixture, if one exists, does not authorize an unaudited product seed of AgentDefinitions.

### B6-2 — New explicit kinds, no mapping exception

AgentDefinition is an ADR-0015 Option B standalone specialization with a distinct persisted target, so the Q2-ST "new explicit subject kind" branch applies. RuntimeSession is a new persisted identity. No mapping exception is made; D-11 is not reopened.

### B6-3 — Canonical audited-subject identity

- `AgentDefinition` → the `agent_definitions` table's own primary key.
- `RuntimeSession` → the `runtime_sessions` table's own primary key (A-16, migration `wp21_01`, merged in PR #66; no admitted writer).

Same grounding as Q2 §3 for the five current kinds.

### B6-4 — Representation evolution (BR3/N3, Q2-EX-O1, Q2-RI)

1. Two additional typed, nullable subject-reference paths, one per new kind. Exactly one of the seven paths is populated for every committed AuditRecord, enforced at the database boundary (Q2-EX-O1). No kind token.
2. **No subject FK on the new paths — concrete Q2-RI substitute.** An ordinary FK would select a delete behavior that Q2 §8 and D3 leave open. Instead, the A-11 write-time validation contract applies to each new path:
   - the referenced subject is the exact persisted instance in the mutation's own session and transaction, and the path value is its canonical identifier, with no caller-supplied substitute;
   - unsupported, transient, detached, missing or deleted subjects, and a trusted-Workspace mismatch (B6-5), are rejected before writing;
   - the rejection aborts the whole mutation together with its audit (ADR-0005).
   The durable typed-ID path supplies historical resolvability (D3). The audit `workspace_id` FK and the A-16 FKs on `runtime_sessions` are kept.
3. **History preserved at introduction:** the migration leaves every existing row's subject UUID and kind untouched and the two new paths null; every existing row satisfies the seven-path rule unchanged (Q2 §2 item 5).
4. **History preserved under future evolution:** a later change of either canonical persisted identity reopens Q2-ST and must preserve the committed identity or provide an explicitly versioned historical resolution.
5. Column names, constraint text, indexes and migration mechanics remain implementation choices of the WP19 amendment (Q2 §9 items 1–4). Expected names, for review only: `subject_agent_definition_id`, `subject_runtime_session_id`.

### B6-5 — Workspace rule

The audit `workspace_id` is derived from the actual persisted subject's `workspace_id` and must equal the trusted scope of the mutation; mismatch is rejected (B6-4.2). Basis: ADR-0004 and the A-11 contract under ADR-0005. D2 keeps a Workspace subject distinct from Workspace context; it does not itself establish this equality. Subject identity stays distinct from actor attribution and context (D4).

### B6-6 — Historical identity and deletion, within this decision

- D3: the committed subject reference identifies the historical subject after the subject is gone; it need not stay dereferenceable.
- Block 6 grants no purge, cascade, rewrite or deletion path. R12 C6 holds sessions carrying R12; C8 and D10 Inv. 7 protect a referenced AgentDefinition. RuntimeSessions outside the R12 hold remain under the separate, still-operative D10 rules.

## 2. What Block 6 authorizes

Exactly: `AgentDefinition` and `RuntimeSession` become accepted AuditRecord subject kinds with the identities of B6-3, the representation evolution and validation substitute of B6-4, and the rules of B6-5–B6-6. Audit validation alone admits no writer.

## 3. What Block 6 does not authorize

- any service, repository, API or other writer for either subject, or its admission;
- any audit action name — scoped by the WP amendment that admits a writer;
- the migration or any code (WP19 amendment, §7);
- Event enablement for `runtime_session.*` (Block 5 change path);
- RuntimeSession lifecycle, phases or "concluded" (ADW-05);
- agent actor attribution (ADW-02/ADW-05, R10);
- `Result` or `Decision` kinds;
- any mapping exception;
- any edit to D1–D5, D1-CLAR-01, Q2-RI, Q2-ST, Q2-EX, Q2, ADR-0014 or ADR-0015.

## 4. Relationship to accepted decisions

- **D1 / D1-CLAR-01:** two explicit, determinate values, carried structurally.
- **D5:** this is the separate explicit authority D5 §4 requires, with its compatibility evaluation and named evolution (B6-4).
- **Q2-ST:** "new explicit subject kind" branch for both.
- **Q2-RI:** absent subject FK admitted only with the explicit mechanism in B6-4.2.
- **Q2-EX / Q2:** BR3/N3 with database-enforced exactly-one kept; path count grows.
- Publication: a Block 6 decision record and one ADW-07 Decision Index row, in a separate docs step. Accepted texts unedited.

## 5. Options considered at review

- **Approve** the reviewed bytes as one decision: B6-1 + B6-2 + B6-3–B6-6 + §6.
- **Defer or revise.** Choosing a different scope (RuntimeSession only, adding Result/Decision) or a mapping exception is not an approval of these bytes; it sends the draft back for revision.

## 6. Invariants

1. Exactly one of seven subject paths is populated for every committed AuditRecord.
2. No committed record changes kind or reference when the paths are added or later evolve.
3. For an AgentDefinition or RuntimeSession subject, the audit `workspace_id` equals the subject's workspace and the trusted scope.
4. A path value is always the canonical identifier of the exact persisted subject validated in the same transaction.
5. No writer exists for either subject until its own WP amendment admits it.

## 7. Implementation route (each with its own gate)

1. `runtime_sessions` exists — satisfied by PR #66.
2. WP19 amendment (next free A-number): migration (two paths, CHECK rewrite); validation contract extended; tests at minimum: prior-row invariance across the migration; zero paths and multiple paths rejected, including old-plus-new combinations; each new path accepted alone; cross-Workspace rejection; atomic rollback of mutation plus audit on rejection; R-15 Compose pins; Record L as applicable.
3. Writer amendments: WP14 remainder (AgentDefinition creation) and WP21 remainder (RuntimeSession creation), each with its own scope, action vocabulary, authorization, attribution and Event decision.

## 8. Owner disposition

The Owner selected approval of the exact Block 6 rev2 bytes in packet N,
Р-28. The WP19 implementation amendment and each writer admission follow
the separate gates in §7.

## 9. Sources (`origin/main` `081f8b0c255176b94add4eef9d9c6f27a5926163`)

- `00_ARCHITECTURE/07_AUDIT/ADW07_D1_SUBJECT_TYPE_DISAMBIGUATION_DECISION.md` · `54cacdf345e7dc4753cf18f27b9cb66754ed654239d7af841024218500e487d2`
- `00_ARCHITECTURE/07_AUDIT/ADW07_D1_DISCRIMINATOR_REALIZATION_CLARIFICATION.md` · `5b07f9aebc13d6968e84e4a5e44c569dce812001e528b006783ff92fb35a23db`
- `00_ARCHITECTURE/07_AUDIT/ADW07_D2_WORKSPACE_SUBJECT_SEMANTICS_DECISION.md` · `888069ca70cba5e8f23d452e4b7a0702aa449e55be575e1e20fb710ec3c8e07f`
- `00_ARCHITECTURE/07_AUDIT/ADW07_D3_SUBJECT_DELETION_DECISION.md` · `082efe4e7ec5074e5398a8c50610db4c4e03e1fb76da3a57fa7658552ee9ec00`
- `00_ARCHITECTURE/07_AUDIT/ADW07_D4_SUBJECT_REFERENCE_SEMANTICS_DECISION.md` · `1121c860cbe5f3e7e9e882d215a5ae117018434593290944afc7d4a498eb317f`
- `00_ARCHITECTURE/07_AUDIT/ADW07_D5_SUBJECT_TYPE_EXTENSIBILITY_DECISION.md` · `72e48b809b15b6f414eb5dc0867c2ab526073cfad3cba5cf724037539469ffeb`
- `00_ARCHITECTURE/07_AUDIT/ADW07_Q2_RI_REFERENTIAL_INTEGRITY_WEIGHT_DECISION.md` · `90de8f6bfff9e1bf2866551a46edc6db52b03f107b247d956c2c8dbd555ca94a`
- `00_ARCHITECTURE/07_AUDIT/ADW07_Q2_ST_SUBJECT_TYPE_RANGING_RULE_DECISION.md` · `f6b3a6e5aed9ea989b38c019aa0f3d2a91e75e3a9da53c685ceb58f92e2c04fd`
- `00_ARCHITECTURE/07_AUDIT/ADW07_Q2_EX_SUBJECT_KIND_EXCLUSIVITY_DECISION.md` · `cba83eef3975d173e2bd3492f9ebb562c1fb1c6da5ecd7573816b672da27a68d`
- `00_ARCHITECTURE/07_AUDIT/ADW07_Q2_PERSISTED_REPRESENTATION_DECISION.md` · `5710642a6a5d0326ec8f7c75b78199c2bf1d89cc4d6b806fbcc059f01b79d64f`
- `00_ARCHITECTURE/07_AUDIT/ADW07_DECISION_INDEX.md` · `5e53eb563619d44f5c24ec08137151bb69e5943ba87e975405a3e8e45cb7e5f8`
- `00_ARCHITECTURE/01_DOMAIN/D09_A1_RUNTIME_SESSION_EXECUTES_UNDER_AGENT_DEFINITION.md` · `f6571fdec3ac431ee5ba1cd50599721cc9106d74569d91a7113a11ea66649e33`
- `00_ARCHITECTURE/01_DOMAIN/D10_DELETION_AND_SUPERSESSION.md` · `48b6f72565fb88b944aa0ce3f93839b7169efcf73010f8687d7f86710d097b77`
- `docs/adr/0005-audit-first-mutations.md` · `67bb04b2ea105a75ef245ca405ffb6991140a318abb928706b596a6e8f57969b`
- `docs/adr/0015-standalone-persistence-default-for-d02-specializations.md` · `f8b8008f9946ed5c98887ccbf9e139d69af24618337a0fe3336505c37fc068fa`
- `backend/app/models/audit_record.py` · `e31c56b6fd63d99ed96bdc7c6324577768aec57d5d143fc21da99a6e7a9d41c9`
- `backend/app/services/audit_service.py` · `b6071ede934df42423bd0e48a4b4eb23cd264e3bfaa455633b10c072606957d6`
- `backend/app/models/runtime_session.py` · `e9bde7221c3364face4f5864c18d838c03424b3044313c3291efd484cace8aa3`
- `backend/alembic/versions/wp21_01_runtime_session_foundation.py` · `b3f580308f9be62cade089cbe5aa2cbbe93efaa543423f867935470ee750aa04`
- `50_IMPLEMENTATION/IMPLEMENTATION_BACKLOG.md` · `6ab701c908159ee5b2d69ecc4e83b7893e0ea404cef25f73739c5d70c229924c`
- `50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md` · `d9bffb9b6782f53c6bfb83c81845225bb09112db2c95671e4a87a3fd63c2f7ea`
- `50_IMPLEMENTATION/GATE_A/WP04_ACCEPTANCE_AND_DEMO_CRITERIA.md` · `d7be9c7d29a1aea0929d930f082a3b201909fa92af7039948a6283a5876c3582`
