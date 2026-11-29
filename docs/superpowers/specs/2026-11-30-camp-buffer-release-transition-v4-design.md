# Camp Buffer Release Transition V4 Design

## Goal

Authorize only the two existing reviewed Buffer revisions to cross from the
immutable V2/V3 history to the reviewed Root V13 release and a newly reviewed
Main deployment. Preparation and application are local, write-once, and make
no provider call.

## Immutable chain

V4 binds the pinned raw V3, V2, old Main manifest/receipt, old Root freeze and
old deploy commit. Those historical bytes and their internal links are checked
without re-running the old Main source validator. The new Root handoff and
37-file freeze are checked by exact reviewed bytes, fixed paths and current
file hashes. The new Main receipt v2 binds the current HEAD, exactly every
tracked non-test editorial source plus package manifests, active admission and
snapshot source constants, and the current config.

The dedicated V4 owner grant retains the existing execution instruction and
also binds the separately verified coordination decision by message reference,
complete raw-message SHA-256 and selected-answer SHA-256. Those coordination
fields are copied into V4 for the future Root selection receipt to bind;
neither Root freeze is treated as human transition authority.
The normalized `coordinationGrant` object contains exactly `reference` and
`answerSha256`. Its answer is 130 UTF-8 bytes with no final newline. The
additional raw wrapper binding covers 726 UTF-8 bytes including its final
newline.
The hashes are backed by a separate canonical, private, write-once
`coordination-instruction-proof-v1.json`: exact nine fields, mode 0600,
non-symlink regular single-link ownership, and an exact wrapper payload whose
decoded answer equals the separately hashed 130-byte answer. Its reviewed raw
SHA-256 is included in both the dedicated V4 grant and V4 authorization; the
private wrapper itself is not embedded in source.

The only accepted config delta from the old Main manifest is adding
`buffer.initialSnapshotEnabled: true`: removing that key from the current
config must reproduce the old config fingerprint. `buffer.dedupLookbackDays`
must be an integer equal to 30. All other config, caps and approval state stay
identical.

## Runtime selection

All V4 reviewed constants default to `None`, so V3 remains the exact fallback.
When fully armed, base readiness and claim use V4. Apply requires both targets
unused. Later readiness revalidates only the current target against immutable
V4 bindings, so valid progress by its sibling does not block it. The existing
resume-claim filename remains the only one-use claim.
Public V4 prepare and apply each acquire one nonblocking Runtime lease. Apply
holds that lease across fresh revalidation and the write-once authorization;
readiness and claim use only the unlocked validators because their normal
Runtime caller already owns the lease.

The exact two legacy markers retain their existing no-mode state and eight-call
workflow even while the global snapshot option is true. V4 never migrates an
old marker to `initial_snapshot_v1`, resets a claim, replays an unknown effect,
changes a counter, or grants approval/publication authority.

## Failure boundary

Any partial arm, raw-byte drift, source/config mismatch, owner effect, approval
or marker drift, extra target, existing claim, or release hash mismatch fails
closed before a write. V4 does not alter Root code/config, select Root V13, or
perform native/provider work.
