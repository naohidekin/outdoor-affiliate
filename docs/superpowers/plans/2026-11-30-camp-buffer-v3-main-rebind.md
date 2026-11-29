# Camp Buffer v3 Main Rebinding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bind the exact-two v3 follow-up to a dedicated grant, immutable deployed Main receipt, and owner-attempt-wide fresh-status barrier.

**Architecture:** Extend the existing follow-up helper rather than changing base/v2 writers. Generate a separate write-once Main receipt from a fixed reviewed manifest, bind its raw SHA into v3, and reuse the existing Root status reader before later claims or transport.

**Tech Stack:** Python 3 standard library, `unittest`, canonical JSON/SHA-256, local read-only Git, `fcntl`.

**Spec:** `docs/superpowers/specs/2026-11-30-camp-buffer-v3-main-rebind-design.md`

## Global Constraints

- Base is `5d56f88ca8914919bb6b606ce534d625b5b066e6`; existing v2 bytes remain immutable.
- Root code/configuration and all Buffer, weekly, approval, publication, and unknown-effect limits remain unchanged.
- New source-manifest configuration defaults to `None`; no native/API/provider/arm/push action.

## Review Focus

- Base grant must not authorize follow-up preparation.
- Receipt validation must detect source, package lock, config, admission, snapshot, target, Git HEAD, receipt, and manifest drift.
- Receipt SHA must be carried only by v3 state, not embedded into its own validating source.
- A stale Root status after any owner attempt must stop the next claim/reservation/API call even when admission is disabled.
- Existing exact-two one-use and mutable-target validation must remain intact.

---

### Task 1: Dedicated grant and Main source receipt

**Files:**
- Modify: `scripts/editorial/buffer_release_followup.py`
- Modify: `scripts/editorial/test_buffer_release_followup.py`

**Interfaces:**
- Produces: `prepare_main_source_receipt(runtime) -> dict`, `apply_main_source_receipt(runtime, receipt) -> dict`.
- Extends: `prepare_release_successor_v3`, `readiness_authorization`, and `claim_authorization` with `mainSourceReceiptSha256`.

- [ ] Add failing tests for base-grant refusal, valid dedicated grant, receipt write-once behavior, and every pinned-drift class.
- [ ] Implement exact grant parsing, fixed-manifest validation, runtime-flock operator functions, and v3 raw-receipt binding.
- [ ] Run focused follow-up tests until green.

### Task 2: Owner-attempt-wide Root freshness barrier

**Files:**
- Modify: `scripts/editorial/runtime.py`
- Modify: `scripts/editorial/test_buffer_social_core.py`

**Interfaces:**
- Reuses: `buffer_preflight_reconciliation.status_observed_after(datetime)`.
- Preserves: existing admission registration and all readiness/headroom gates.

- [ ] Add a failing admission-disabled exact-two test proving first owner attempt followed by stale status leaves the second claim/reservation/API at zero.
- [ ] Record completion only after a durable request-count increase and require fresh status whenever that timestamp exists.
- [ ] Run focused lifecycle tests, all Buffer tests, compile/diff checks, then commit without arming or deploying.
