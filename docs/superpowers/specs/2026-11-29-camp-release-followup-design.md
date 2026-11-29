# Camp Buffer Release Follow-up v3 Design

## Purpose

Extend the immutable Camp Buffer authorization chain from the existing base authorization and `authorization-successor-v2.json` to one finite `authorization-successor-v3.json`. The helper authorizes only the two already approved recovery targets after a separately reviewed owner release freezes; it does not schedule, publish, call a provider, alter approvals, or change any budget or request cap.

## Fixed boundaries

- Existing `prepare_successor` / `apply_successor`, v2 receipt bytes, V12 entrypoint, namespace, claim root, approvals, markers, request counters, archives, and history remain unchanged.
- Production is disabled while every `REVIEWED_FOLLOWUP_*` value is `None`. Any partial configuration fails closed.
- The current v2 receipt must have raw SHA-256 `e18f0597782233441b1f753239101cc2a0d1a13ea24f73a0d1eab4b41ff9d041`.
- The owner instruction is exactly `codex-thread:01a19beb-c298-7b23-926f-bbae16a35acd/user-message:01a22734-1c02-7ba0-8a07-8f0de5efbb1e`, SHA-256 `3139e4bc68d67ffd9c57ca42ca66e2c6374fc0a8c6ccf0d219598892367be8c7` over the supplied 303-byte UTF-8 text including its final newline.
- The reviewed follow-up release binds immutable absolute paths, all previous/current hashes, selected entrypoint, `camp-buffer:v1` namespace, the existing claim root, and a new immutable freeze receipt. Callers cannot supply any of these values. The old v2 release is verified as historical evidence without requiring its entrypoint to remain selected; the live client entrypoint must instead equal the reviewed follow-up entrypoint exactly. Disabled legacy validation continues to require the old v2 entrypoint.
- Caps remain 12/15m, 30/24h, 900/30d, weekly 60, and per-post 18. Article and SNS approvals remain separate.

## Components

`scripts/editorial/buffer_release_followup.py` owns follow-up configuration, preparation, immutable application, and readiness validation. It reuses the existing release schema and byte/hash helpers but writes only `buffer-preflight-reconciliation/authorization-successor-v3.json`.

`scripts/editorial/buffer_preflight_reconciliation.py` retains all base/v2 behavior. Its readiness authorization adds one local import: disabled follow-up returns the validated v2 authorization unchanged; enabled or partially configured follow-up requires and validates v3 before returning.

## v3 receipt

The receipt binds the raw v2 SHA, raw base authorization SHA, canonical old-release SHA, exact owner grant, new freeze receipt SHA, new release, and exactly two marker records. Each marker record binds revision, marker SHA, archive SHA, approval request ID, and operation ID.

Preparation re-reads both jobs and requires `social_approved`, exact proposal/image-bearing revision, current owner approval, dedup marker request count 1, matching immutable archive, no resume claim (including dangling symlinks), and no owner operation/claim effect. Application recomputes preparation as a CAS and performs a single `O_EXCL` write.

Readiness validates the base authorization, exact raw v2 receipt and old release, exact v3 receipt, and current new freeze/release hashes on every call. It reconstructs both immutable marker bindings from the saved base/v2 evidence, while checking current mutable job, marker, approval, and owner-operation state only for the requested target. Normal progress by the first target therefore cannot block the still-unclaimed second target. A v2-only state is rejected whenever follow-up configuration is enabled. Existing `claim()` remains the only one-shot claim path.

## Failure behavior

All mismatches raise a bounded reconciliation validation error before claim or transport. No mismatch resets a hold, approval, counter, marker, archive, job, or old receipt. Disabled follow-up is byte-for-byte behaviorally equivalent to the existing v2 path.
