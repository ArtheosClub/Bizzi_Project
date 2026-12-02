# ADR-0024 — ContextPackage audit subject

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Preserve the authoritative history of a ContextPackage creation.
- Why this exists — P1 makes package creation a separate governed mutation in the shared transaction.
- What it changes — Extend the typed audit subject representation with one explicit kind.
- Affected modules — AuditRecord and AuditService, ContextPackage creation.
- Affected Work Packages — WP19 audit path and WP20 A-22 writer.
- Affected code — Audit model, exact subject validation, named actions and one migration.

- Status: Accepted
- Date: 2026-12-02
- Deciders: Project Owner, Р-59.
- Governance level: L3 / class 2.

## Context

ADW-06 C3-9 requires an audited package aggregate. Its canonical persisted
identity is context_packages.id. The existing seven paths cannot carry
that identity under D5 and Q2-ST.

## Decision

Add the nullable UUID subject_context_package_id path. Extend the exactly-one
Q2-EX-O1 check to eight, preserve the Workspace foreign key and leave every
earlier record and subject identity intact. There is no subject FK, mapping
exception or kind token. The Q2-RI substitute requires the exact persisted
subject in the same transaction, matching the trusted Workspace. Reject
unsupported, transient, detached, missing, deleted or wrong-scope subjects.

Apply the six P-A18-equivalent obligations expressly to this first writer,
without generalizing P-A18. Pair both audit maps and admit
context_package.created only to the S2 writer. Attribute to the human and
record identifiers and presence markers. Commit the audit with the domain
mutation under ADR-0005 and roll both back together on refusal. A-24 separately
admits runtime_session.started on its existing RuntimeSession subject and
its own six P-A18 obligations. Neither mutation emits a RuntimeEvent.

## Consequences

No existing audit reference is reinterpreted. The package shape has no
historical subject lifetime dependency on a database FK; writer validation
is required for correct attribution. The migration refuses unsafe downgrade.
No deletion or retention decision follows.

## Alternatives considered

- Mapping the standalone package to EnterpriseObject would misstate its identity.
- A subject foreign key would choose deletion behavior outside the current decision.

## References

- [ADR-0005](0005-audit-first-mutations.md)
- [ADW-07 D5](../../00_ARCHITECTURE/07_AUDIT/ADW07_D5_SUBJECT_TYPE_EXTENSIBILITY_DECISION.md)
- [ADW-07 Block 6](../../00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK6_AUDIT_SUBJECT_KINDS_DECISION.md)
- [ADW-06](../../00_ARCHITECTURE/06_KNOWLEDGE/KNOWLEDGE_AND_MEMORY.md)

Owner record `BIZZI-OWNER-PACKET-AF-R57-R65-2026-12-02`; receipt `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/queue_owner_packet_af_slice1_p1_start_2026-12-02_RECORDING.json`, SHA-256 `75c500753bbe1c72157e562e0e95c5321ca3f999e774c50ca835d31e64a89e03`. Exact approved scope rev6 SHA-256 `bea813825e97793d98e659cf500ef6ea52f1feac47f3e28c545e0948ef3a65ef`; Q-235 APPROVE.
