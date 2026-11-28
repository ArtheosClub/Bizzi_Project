# ADR-0020: Admit same-repository WP pull requests to synthetic CI

- Purpose — Enable hosted backend and Compose checks on an exact WP candidate before merge.
- Why this exists — WP18's Compose schema mismatch was first detected after merging PR #61.
- What it changes — Replace ADR-0019's single PR-head literal with the approved WP branch pattern.
- Affected modules — Backend CI workflow, synthetic policy guard and Compose collector.
- Affected Work Packages — WP18 and later approved WPs using the same synthetic CI profiles.
- Affected code — Workflow job admission, two context validators and their regression tests.

- Status: Accepted
- Date: 2026-11-28
- Deciders: Project Owner (Р-14′, variant b, Owner record `BIZZI-QUEUE-G-ADR0020-PR-HEAD-ADMISSION-2026-11-28`, receipt SHA-256 `74e6409a5cddc10365267aecf274ceadab17a8842df3793e15590f3becd7347a`).
- Governance level: L3 / A7.

## Context

ADR-0019 admits hosted PR checks only on the original WP15 branch. As a
result, the WP18 PR did not run the hosted Compose collector before merge.
At the merged head, backend tests passed and Compose rejected the schema
because its expected revision and table set still described `adw02_02`.
PR #61 was reverted. The owner selected a bounded branch pattern for future
WP candidates under the existing synthetic CI contract.

## Decision

This decision supersedes only ADR-0019's PR-head clause.

A native `pull_request` event may use the existing synthetic CI profiles when
the base is `main`, both repositories are `ArtheosClub/Bizzi_Project`, and the
head branch matches `^feat/wp[0-9]{2}[a-z]?-[a-z0-9-]+$`. The former WP15 branch
is evaluated by the same rule as every other head. Other bases and forks remain
outside the admitted context.

The workflow checks the native PR metadata and branch name before either
synthetic job may start. The policy guard and Compose collector independently
enforce the same head rule with the existing checks for workflow identity,
hosted runner, event context and exact event-head checkout. Preserve the
`push: main` contract, existing destinations and synthetic-only execution limits.
Compose remains confined to migration and health evidence.

### Rollout and verification

PR-A carries this decision and the admission change from a branch outside the
pattern. Obtain independent review and exact-candidate Record L evidence under
its own binding. Class-1 merge authorization and a green native main-push run
precede PR-B. PR-B restores WP18 with its synchronized Compose and Record L
contract. Before PR-B merge both hosted PR jobs must pass at the reviewed event
head H, with matching checkout SHA and the WP18 Compose evidence. Record L has
a fresh binding on that candidate. A red main-push CI after a rollout merge
requires the corresponding revert and STOP under Р-14′.

The pattern defines eligibility for checks. Publication, merge and further
scope changes still follow their governing approval and evidence requirements.

## Consequences

Same-repository WP branches matching the pattern become eligible for both
hosted jobs on PRs to `main`. The prior WP15 head remains eligible under the
general rule. Workflow routing and both validators must stay in agreement.
The wider set of eligible branches can consume hosted runner capacity.
Record L, exact-head evidence, review and merge authorization remain
required at their applicable stages.

## Alternatives considered

- Admit a single named WP18 branch. This would bound the rollout to WP18
  and require a new decision for subsequent WPs.
- Change only the workflow. The two runtime context validators would still
  refuse the new branch.
- Reuse the original WP15 branch. This would bind WP18 evidence to a branch
  reserved by the earlier rollout decision, outside the approved WP18 plan.

## References

- [ADR-0019](0019-main-push-ci-reinstatement.md), prior event contracts and retained constraints.
- [Backend CI workflow](../../.github/workflows/backend-ci.yml).
- [WP18 A-15 backlog entry](../../50_IMPLEMENTATION/IMPLEMENTATION_BACKLOG.md#wp18-a15).
- [PR #61](https://github.com/ArtheosClub/Bizzi_Project/pull/61) and its [Compose failure](https://github.com/ArtheosClub/Bizzi_Project/actions/runs/46170305782/job/141057460942).

Owner answer: `workflow_BIZZI/queue/OWNER_ANSWER_2026-11-28_G.md`
(SHA-256 `9f8302d32e2a5326c13da81efb7740475f7ed5104eb2c79e7d146225cacc33a0`).
Q-036 recording receipt: `queue_owner_packet_g_adr0020_2026-11-28_RECORDING.json`
(SHA-256 `74e6409a5cddc10365267aecf274ceadab17a8842df3793e15590f3becd7347a`).
