# ADR-0036 — D2-1 Provider and Model catalog exception

**Status** Accepted

**Date** 2026-12-06

**Deciders** Project Owner, Р-193 and Р-201

**Governance level** L3, Class 2

## Context

ADR-0004 scopes runtime data to a Workspace. ADR-0023 admits a shared synthetic catalog with Workspace-scoped enablement. D2-1 needs one secret-free identity for a provider and for each model release while preserving the existing resolver and isolated audit rules.

## Decision

Provider and Model may be global catalog records. A model release is unique within its provider and model key. WorkspaceProviderConfiguration remains Workspace-scoped and its provider ID and kind reference the same catalog row through a compound foreign key. Synthetic references must be NULL. For the admitted real kind, the stored value is NULL or a syntactically valid opaque secret-reference name.

The sole runtime resolver remains Workspace-gated and byte-identical. It resolves the admitted synthetic kinds with NULL references. ADR-0004 retains its existing scope everywhere else. Ledger admission follows the separately approved Р-200 and Р-201 rules. This exception grants no ledger caller or by-ID catalog access.

## Consequences

The database can enforce stable catalog identity and preserve current synthetic routing. A syntactically valid reference still needs writer allowlisting and D4-only resolution under separate authority. Catalog writers, real-kind resolution, application wiring, audit/Event paths and provider calls remain deferred.

## Alternatives considered

Workspace copies of Provider and Model would duplicate catalog identity and release facts. Expanding the current resolver would couple schema preparation to later runtime and secret-handling decisions.

## References

- [Workspace scoping](0004-workspace-scoped-multi-tenancy.md)
- [Synthetic catalog and E1](0023-synthetic-no-call-catalog-and-e1.md)
- [Synthetic CI admission](0020-same-repository-wp-pr-ci-admission.md)
- Owner decisions Р-193 and Р-201, D2-1 exact scope rev5 §2.E
