# Camp Buffer Release Follow-up v3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a disabled-by-default, immutable v3 authorization successor for the exact two Camp Buffer recovery targets.

**Architecture:** A new focused helper validates the frozen owner release and extends the existing base→v2 authorization chain. The existing reconciliation module receives only a local readiness hook; claim, caps, approvals, counters, and v2 writers stay unchanged.

**Tech Stack:** Python 3 standard library, `unittest`, SQLite read-only checks, canonical JSON and SHA-256.

**Spec:** `docs/superpowers/specs/2026-11-29-camp-release-followup-design.md`

## Global Constraints

- Start from `ca4e20a`; preserve all unrelated work and existing v2 bytes.
- Do not change caps 12/15m, 30/24h, 900/30d, weekly 60, or per-post 18.
- Do not change approvals, jobs, markers, archives, counters, holds, claim format, V12 entrypoint, namespace, or claim root.
- No native, credential, provider, publish, SNS, deployment, or production push action.
- Keep all production `REVIEWED_FOLLOWUP_*` values `None`.

## Review Focus

- Partial follow-up configuration must fail closed rather than silently use v2.
- A dangling resume-claim symlink must block preparation.
- A third marker/target inserted into v3 must fail exact-set validation.
- Any old v2, new freeze, new dependency, marker, approval, counter, or owner-operation drift must fail before claim.
- After one existing claim, neither a second claim nor a newly prepared v3 receipt may be created.

---

### Task 1: Immutable follow-up receipt

**Files:**
- Create: `scripts/editorial/buffer_release_followup.py`
- Create: `scripts/editorial/test_buffer_release_followup.py`
- Create: `docs/superpowers/specs/2026-11-29-camp-release-followup-design.md`
- Create: `docs/superpowers/plans/2026-11-29-camp-release-followup.md`

**Interfaces:**
- Consumes: existing base/v2 authorization, release schema, exact marker helpers, owner DB/claim checks.
- Produces: `prepare_release_successor_v3(runtime, owner_grant) -> dict`, `apply_release_successor_v3(runtime, manifest, owner_grant) -> dict`, `followup_enabled() -> bool`, and `readiness_authorization(runtime, job, old_raw, old, v2_raw, v2) -> dict`.

- [ ] Write failing tests for exact v2 binding, immutable apply, two-target state validation, drift rejection, and one-shot claim continuity.
- [ ] Run `PYTHONPATH=scripts/editorial python3 -m unittest scripts.editorial.test_buffer_release_followup` and confirm failure because the helper does not exist.
- [ ] Implement the new helper with all reviewed production values unset.
- [ ] Run the focused test and confirm PASS.

### Task 2: Readiness-chain integration

**Files:**
- Modify: `scripts/editorial/buffer_preflight_reconciliation.py`
- Test: `scripts/editorial/test_buffer_release_followup.py`

**Interfaces:**
- Consumes: Task 1 `followup_enabled` and `readiness_authorization`.
- Produces: disabled legacy v2 behavior and enabled mandatory v3 readiness.

- [ ] Add failing tests proving v2-only rejection when enabled and unchanged behavior when disabled.
- [ ] Add the minimal local-import hook after existing v2 validation.
- [ ] Run focused tests, then all Buffer tests.
- [ ] Verify only the new docs/module/test and the minimal parent hook changed; commit the branch without arming or deploying.
