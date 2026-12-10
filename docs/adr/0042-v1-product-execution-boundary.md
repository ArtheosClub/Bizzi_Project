# ADR-0042 — V1 product execution boundary on the Owner's Mac

**Status** Accepted

**Date** 2026-12-10

**Deciders** Project Owner, Р-251, Р-252, Р-258–Р-260

**Governance level** L3, Class 2

## Context

ADR-0018 established explicit synthetic Engine and Session boundaries, and ADR-0019 and ADR-0020 refined the hosted CI admission. ADR-0040 requires a separate reviewed successor for the V1 product venue. This ADR records that design boundary for V1 only and preserves the synthetic policies and their existing callers.

For preparation of an exact V1 admission, Р-251 selects the Owner's Mac and Andrew as operator. Р-252 specifies a separate Supabase Auth project to be created in Central EU (Frankfurt). Identity data stays in the project region. Admission is limited to one Owner account, with no other users, invitations or self-registration. ADR-0040 defines the proposed operations: health and authenticated Task list over HTTP, and a separately admitted operator-only one-shot Owner bootstrap and authoritative read-only recovery.

## Decision

Select DB-A for V1 design (Р-258): a dedicated local PostgreSQL instance and persistent volume on the Owner's Mac, a product-only database and narrowly scoped roles. Pin the exact instance, storage identity and loopback address and port before use. The planned Supabase project supplies Auth only. Exact database configuration, roles and deployment require a separate decision before use.

Design a separate, closed-by-default V1 product policy (Р-259). The existing `resolve_policy`, `require_policy`, `require_business_policy`, `require_engine` and `require_session` remain synthetic-only. In particular, setting a synthetic profile to `product_v1` creates no authority. The recorded grant independently pins the public manifest's exact raw-byte SHA-256 and the approved launcher artifact. Manifest data and an environment path hint supply neither pin nor admission. The exact launcher derives authority per operation. Only the exact Task-list, one-shot bootstrap and read-only recovery adapters can obtain their operation-specific connection or session. Before any served-entry grant, enumerate and constrain each entry, injector, engine, transaction owner and identity, authorization, read, write and audit operation down to SQL. The one-shot ceremony and its grant consumption remain separate.

The manifest is bounded, versioned, strict and secret-free JSON. It describes the exact destination and non-secret identity and deployment facts. For each approved database credential, pin one private file and principal under Owner custody. Verify the private parent and absence of symlink traversal, then verify the regular file, UID and exact 0600 mode on the opened descriptor. Read the bounded value only after admission and supply it only to the connector. Keep values out of logs, errors, arguments, environment and evidence. Exact credential issuance, rotation and runtime custody implementation need separate scope.

After an ambiguous bootstrap commit, an exact authoritative match of the ceremony, identity, complete binding and three Record 4a/4b audits gives COMMITTED. Empty, partial, mismatched, unreadable or uncertain evidence gives UNKNOWN and STOP. Under Р-260 a controlled complete stop/start of the exact DB-A instance is a candidate for proving NOT_COMMITTED, subject to all conditions of C2-3b scope rev2 §5:

1. Record the one-shot authorization, writer and descendants, ceremony, exact target and empty baseline durably before launch. Prove retirement and no possible reconnect, respawn or late commit by that writer or any other writer or prepared transaction.
2. Prove complete retirement of the exact old postmaster and its backends and readiness of the authoritative primary on the same continuously held volume and WAL history. Verify the pinned identity without restore, promotion, standby read, clone or data replacement. Cluster identifiers and timestamps corroborate the trusted chronology.
3. Prove ordinary logged tables, `synchronous_commit=on` on the actual writer transaction, `fsync=on`, durable local storage and `max_prepared_transactions=0` with no prepared state. Preserve these conditions through restart. Crashes, durability uncertainty and unverified shutdown or readiness give UNKNOWN and STOP.
4. Only after that barrier, in a fresh REPEATABLE READ, READ ONLY snapshot with no reconnect or history switch, prove the authoritative graph and all three audit types empty, with no erased or replaced effects. Any missing proof gives UNKNOWN and STOP. No classification permits another bootstrap.

Implementation, verification and admission of NOT_COMMITTED remain open. No restart is authorized here.

## Consequences

The first possible code slice is validation-only:
- the policy data model and its manifest parser;
- hosted fixture tests;
- exact guard and inventory edits.

That slice opens no database, reads no credentials, binds no listener and adds no product activation path in CI. It needs a separate exact implementation grant. Product G03, deployed route/administrative/caller/SQL/network exclusion proof, served entry points, database provisioning and privileges, Supabase provisioning and the trust bundle, NOT_COMMITTED implementation and proof, the V1 closure ledger and first-use admission remain open under their own governing decisions. ADR-0040 and the earlier-of trigger in Р-185 remain in force. DB-B would require a separately reviewed TLS, custody and durability design and an independently approved and verified absence proof. This ADR records the V1 design decisions. No authority to implement, deploy, provision, read credentials, bind a listener, restart, sign in, bootstrap, call a provider or perform first use follows from it.

## Alternatives considered

DB-B would put product data on remote Supabase PostgreSQL. It would remove the local instance, but it would add network and credential surfaces, and the restart-based proof would not apply. Widening the generic synthetic guards with a product profile would give every synthetic caller a product-capable path. An environment-only manifest path would let ambient configuration replace the pinned destination.

## References

- [Compose synthetic execution boundary](0018-compose-synthetic-execution-boundary.md)
- [V1 login venue and bootstrap recovery](0040-v1-login-venue-and-bootstrap-recovery.md)
- Owner decisions Р-251, Р-252 and Р-258–Р-260, packets CL and CN and recording verifications Q-552 and Q-562
- C2-3b V1 product boundary scope rev2 §§1–7 and Codex reviews Q-553 and Q-555
