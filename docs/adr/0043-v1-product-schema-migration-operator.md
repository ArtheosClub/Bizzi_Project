# ADR-0043 — V1 product schema migration operator

**Status** Accepted

**Date** 2026-12-11

**Deciders** Project Owner, Р-275–Р-278

**Governance level** L3, Class 2

## Context

ADR-0042 limits product connections to the exact Task-list, one-shot bootstrap and read-only recovery adapters and keeps `alembic/env.py` and the generic guards synthetic-only. A product database still needs its schema. The revision graph is linear: 22 revisions from base `e0aa881262f5` to the single head `wp23_02`. The R-15 projection `c4b166769b9b038f8612a9521c88673f44cc38508fff6e34e76d97b16b43db74` describes the expected shape of that schema over tables, revisions, columns, indexes and foreign keys. This ADR amends ADR-0042 with a fourth, operator-only operation for schema migration. It records the design only.

## Decision

**M1 (Р-275).** Add an operator-only `migrate` operation, separate from HTTP and from manifest v1. Manifest v1, its three roles and its three operations are unchanged. A future, separately granted run requires an independently pinned exact launcher artifact, an independent SHA-256 pin of the exact raw bytes of a strict secret-free migration manifest, the same independently pinned `DatabaseDestination` as manifest v1, one exact target revision and an operation-specific migration role. That role owns the target schema, is not a superuser and differs from `bizzi` and from all three runtime roles. Its credential follows ADR-0042 custody. Schema data access, the role's privileges, the credential file and any real run each need their own decision.

**M2 (Р-276).** The operator runs a source-pinned linear Alembic graph directly, with `ScriptDirectory`, `MigrationStep`, `MigrationContext` and `Operations.context`, on one connection and inside one externally owned transaction. It never executes the repository `alembic/env.py`, reads `alembic.ini` or uses application settings, models or synthetic guards. Before any revision module loads, including on an already-reached head, the exact 22 file names and SHA-256 values are verified and only verified bytes are loaded. Before DDL the operator checks the destination, session and effective role, primary status, system identifier and target schema on that connection, constrains transaction-local name resolution to the validated target schema with implicit system-catalogue precedence and no temporary schema, uses that schema as the version-table schema, and takes the non-waiting advisory lock `(424242, 3)`. Any mismatch, unavailable check or held lock refuses.

**M3 (Р-277).** A run starts only from a verified empty target schema or is a no-op on a verified `wp23_02` head. Intermediate, unknown or multiple heads and any unverified state are refused; resumption needs its own approved baseline. Within the same transaction the operator requires head `wp23_02` and the R-15 projection before COMMIT. A confirmed rollback before COMMIT results in refusal. If the COMMIT outcome or the outcome after cleanup cannot be established, the operator records UNKNOWN and stops without retry, reconnect or a claim of rollback or NOT_COMMITTED.

## Consequences

The first code slice is closed: a private synthetic core and a public `admit()` that always refuses, tested on an isolated schema of the synthetic `bizzi_test`, under its own exact grant. It adds no manifest parser, credential read, product engine factory, CLI or served entry. The R-15 projection corroborates schema shape together with the revision byte pins. It does not attest role privileges, ACL, functions or triggers, constraints outside the projection, data, WAL or storage continuity. Cluster, database and role provisioning, runtime-role grants, deployment pins, a real run on DB-A, NOT_COMMITTED, restart and first use remain open under their own decisions. No authority to implement, deploy, provision, read credentials or run a migration follows from this ADR.

## Alternatives considered

Extending manifest v1 to a second version with a migration role would change the reviewed parser, its consumers and pins, and would mix a provisioning-time operation into the served manifest. A product `env.py` would add another executable configuration entry beside the synthetic one. Checking only the revision head would not detect drift in the R-15 projection or a changed revision body with the same identifier.

## References

- [V1 product execution boundary on the Owner's Mac](0042-v1-product-execution-boundary.md)
- [Compose synthetic execution boundary](0018-compose-synthetic-execution-boundary.md)
- Owner decisions Р-275–Р-278
- C2-3e scope rev2 and Codex reviews Q-603 and Q-604
