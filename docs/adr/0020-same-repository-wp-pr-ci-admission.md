# ADR-0020: Admit same-repository WP pull requests to synthetic CI

Purpose — Enable exact-head hosted backend and Compose checks before a WP merge.
Date — 2026-11-28.
Status — Accepted by Project Owner (Р-14′, variant b, governance L3/A7), pending repository publication.
Related decision — [ADR-0019](0019-main-push-ci-reinstatement.md). This decision supersedes only its PR-head condition.

## Decision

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

## Rollout and verification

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

## Decision record

Owner answer: `workflow_BIZZI/queue/OWNER_ANSWER_2026-11-28_G.md`
(SHA-256 `9f8302d32e2a5326c13da81efb7740475f7ed5104eb2c79e7d146225cacc33a0`).
Q-036 recording receipt: `queue_owner_packet_g_adr0020_2026-11-28_RECORDING.json`
(SHA-256 `74e6409a5cddc10365267aecf274ceadab17a8842df3793e15590f3becd7347a`).
