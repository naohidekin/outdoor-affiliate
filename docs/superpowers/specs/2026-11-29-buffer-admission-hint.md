# Buffer admission hint design

Camp may publish a short-lived local admission hint only for an already approved Buffer schedule or a known due verification. The hint is advisory: it grants no approval, provider authority, budget, claim, retry, or publication right.

The wire contract source is `/Users/NaohideKin/dev/x-post-fair-admission-20261129/docs/fair-admission-contract-v1.md`; earlier draft response fields are deprecated. Production is disabled while `buffer_admission_client.ENTRYPOINT` is `None`. Arming requires the fixed Camp waiter entrypoint, the reviewed ControlSource, and a source-pinned map of the entrypoint plus every transitive bootstrap dependency, including the waiter runtime/read helper, both authorities, release manifest and projection modules. Every leaf is a non-symlink regular file with a reviewed raw SHA; the entrypoint is additionally mode 0600. The separate `main-ready.json` is live-selection evidence validated by Root, not a source leaf or authority supplied by Main. The Root owner still needs to provide the final complete freeze `paths/currentSha256` set before arming. A fixed local Node process receives one bounded JSON request. It is separate from the six-method Buffer transport and cannot make provider calls.

Root may separately impose a non-renewable `yieldUntil`. Camp never sends or derives Root's first-seen or yield deadline, and refreshing this 390-second ticket must not extend Root-owned admission priority. It is not a field in the current four-key response; any future wire change requires another reviewed adapter change.

Main accepts Root timestamps only when the Root observation is between the request observation and Main's post-process receive time, no more than 60 seconds after the request. An active deadline must still be in the future when Main receives it. This is intentionally stricter than format validation; any unresolved Root clock/freeze detail remains an arming-time contract question already raised with the Root owner.

Runtime registers only after the existing article/SNS approval, target, audit, marker and local-cap checks. An `active` response is advisory and does not mean ready. `wait`, `refused`, malformed output, and transport failure all fall through to the existing Root priority/quota decision; they never create provider-unknown state or retry authority. Existing Root readiness, immutable reconciliation authority, one-use claim, Buffer request reservation and readback remain authoritative. Successful or terminal processing clears best-effort; a clear failure cannot change the Buffer result and expires after 390 seconds. Held or stopped work without an existing execution path relies on this TTL rather than adding a daemon.

Root revalidates approval and state independently. `approval_unverified` and `state_unavailable` are diagnostic refusal codes only; Main still relies on its own prior approval checks and all existing execution gates. Whether future Root releases require any additional Main-side handling remains an arming-time review point, not a reason to weaken current guards.

A valid Root `wait` response and an `active/collecting` ticket are explicit local fairness holds, not permission to proceed. Only `active/ok` may continue to the still-mandatory existing gates. A refused, malformed, or unavailable local hint falls through to all existing publication gates. Once this armed Runtime has attempted Buffer work, a later eligible case also requires a Root production-status snapshot whose `updatedAt` is strictly after that attempt completed; this prevents a second case from consuming a one-use claim against the same stale headroom snapshot. The boundary is in-memory for one Runtime process, creates no API call, and is disabled with the adapter.

This Main hook registers normal initial work, the lawful elapsed pre-post deferral described below, and the separately authorized exact-two recovery. It does not broaden unknown, effect-bearing, or other recovery states. Due tickets additionally bind the current job, approval request and Buffer post ID. Immediate cleanup for unrelated held/stopped work is outside the existing execution path and remains TTL-based.

The optional initial read consolidation follows Root's
`docs/initial-snapshot-contract-v1.md`. It is disabled unless the Buffer config
explicitly selects it, the fixed owner entrypoint and every reviewed transitive
source leaf match their byte pins, and the current case receives an
`active/ok` admission result. Missing capability is a pre-marker wait, never a
fallback to a legacy marker or a request to the old owner CLI. Existing markers
remain on their recorded legacy path. A new-mode marker records
`initialReadMode: initial_snapshot_v1` before ordinal one; only a contiguous
same-mode deferred prefix may continue. Its initial channel, pending and history
views come from one call. Post-create and post-schedule pending readback remains
fresh and cannot consume the initial snapshot. Root's later `main-ready.json`
validates the four deployed Main files but is not used as a circular bootstrap
source proof by Main.

An elapsed positive-ordinal deferral with no post, pending effect, or schedule operation is already-started initial work. Under the final Root contract it may refresh the same advisory `initial_schedule / 8` ticket after strict read-only history validation, but it never gains finite-resume authority. It uses the ordinary local-budget admission check and must still pass the same current initial Root headroom gate; when admission is armed it also retains the same-Runtime fresh-status boundary. `active/collecting`, advisory refusal/failure, or a wait at either gate creates no Buffer reservation, ordinal, claim, or provider call. Unknown effects and the finite exact-two recovery remain unchanged.
