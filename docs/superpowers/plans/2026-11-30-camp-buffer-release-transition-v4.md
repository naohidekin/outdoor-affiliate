# Camp Buffer Release Transition V4 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a disabled-by-default, forward-only finite V4 authorization for the exact two legacy Buffer revisions.

**Architecture:** A new helper validates the immutable historical chain, Root V13 freeze, and Main source receipt v2. Two narrow selectors in the existing reconciliation module route readiness and claim to V4 only when it is explicitly armed.

**Tech Stack:** Python 3, `unittest`, immutable canonical JSON receipts, SQLite read-only fixture state.

**Spec:** `docs/superpowers/specs/2026-11-30-camp-buffer-release-transition-v4-design.md`

## Global Constraints

- No native, provider, Root write, arm, push, approval, cap, counter, marker-mode, or claim-path change.
- Preserve V2, V3, old Main artifacts and archives byte-for-byte.
- New authorization and Main receipt are write-once and guarded by the Runtime lease where specified.

## Review Focus

- Historical raw/link drift must fail before V4 creation.
- New Root/Main/config drift must fail before readiness or claim.
- Sibling progress must not block the untouched target.
- Global snapshot opt-in must not retrofit either legacy marker.
- Partial arming must fail closed while a fully disabled V4 preserves V3.

---

### Task 1: Pin V4 behavior with failing tests

**Files:**
- Create: `scripts/editorial/test_buffer_release_transition.py`

- [x] Add fixtures for fixed history, Root37, Main receipt v2 and exact-two state.
- [x] Add RED tests for preparation/application, tamper rejection, sibling progress, one-use claims, lock/write-once behavior and legacy marker preservation.
- [x] Run the new test module and verify failure because V4 is absent.

### Task 2: Implement finite V4 and selectors

**Files:**
- Create: `scripts/editorial/buffer_release_transition.py`
- Modify: `scripts/editorial/buffer_preflight_reconciliation.py`

- [x] Implement disabled reviewed constants, historical/new release validators and Main manifest/receipt v2.
- [x] Implement prepare/apply/readiness/claim validation without provider calls.
- [x] Route base readiness and claim to V4 only when armed.
- [x] Run the new tests to GREEN.

### Task 3: Verify and freeze

- [x] Run the targeted transition/reconciliation/follow-up tests.
- [x] Run all `test_buffer*.py` tests.
- [x] Inspect diff, verify clean fixed commit, and commit without push or arm.
