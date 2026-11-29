# Camp Buffer v3 Main Rebinding Design

## Purpose

Rebind the existing exact-two Buffer release follow-up to a dedicated owner grant and an immutable receipt for the deployed Main code/configuration. Keep Root V12/V2, the raw v2 authorization, all caps, approvals, markers, histories, and one-use claims unchanged. No general fair-admission authority is created.

## Dedicated authority

The v3 owner grant uses follow-up-only `kind` and `scope`; a base reconciliation grant is invalid even when it carries the same instruction reference. The existing raw v2 authorization SHA remains `e18f0597782233441b1f753239101cc2a0d1a13ea24f73a0d1eab4b41ff9d041` and is never rewritten.

## Non-circular Main source receipt

`REVIEWED_MAIN_SOURCE_MANIFEST_PATH` is disabled by default. When reviewed, it points to one immutable 0600 JSON manifest with exact fields:

```json
{
  "schemaVersion": 1,
  "kind": "camp_main_buffer_runtime_source_manifest_v1",
  "repositoryRoot": "/absolute/deployed/repository",
  "deployCommit": "40 lowercase hex",
  "sourcePaths": {"repository-relative path": "/matching absolute path"},
  "sourceSha256": {"same keys": "64 lowercase hex"},
  "configSha256": "canonical Runtime config SHA-256",
  "bindings": {
    "admissionConfiguration": {"all reviewed admission constants": null},
    "initialSnapshotEnabled": false,
    "previousSuccessorSha256": "e18f059...d041",
    "targets": {"the exact two job IDs": "their exact revisions"}
  }
}
```

The source map must include the Main runtime, Publisher, owner client, reconciliation, follow-up, admission client, and `package-lock.json`; reviewed extra transitive leaves are allowed only as unique repository-relative paths. Every current byte hash, the local read-only Git HEAD, canonical Runtime config, disabled admission constants, disabled snapshot mode, raw v2 pin, and exact two targets are revalidated. A missing `initialSnapshotEnabled` key has the existing effective value `false` and remains distinguishable from an explicit key through `configSha256`; explicit `null` or `true` is rejected.

`prepare_main_source_receipt(runtime)` and `apply_main_source_receipt(runtime, receipt)` are operator-only functions that acquire `runtime.flock`; apply recomputes prepare and writes `buffer-preflight-reconciliation/main-source-receipt-v1.json` once. The receipt has exact fields `schemaVersion`, `kind`, `sourceManifestPath`, `sourceManifestSha256`, `deployCommit`, `configSha256`, and `bindings`. Its raw SHA is not embedded in source. Instead, v3 stores `mainSourceReceiptSha256`; readiness and claim re-read the fixed receipt and revalidate the manifest, files, Git HEAD, config, and bindings before accepting that SHA.

## Fresh Root status barrier

Any owner OAuth attempt that durably increases the marker request count records its completion time, regardless of admission arming. Before a later Buffer operation in the same Runtime can reserve budget or create an exact-two claim, the existing Root status must have `updatedAt` strictly later than that completion time. A stale or missing status returns dependency wait with claim, reservation, and Buffer API counts unchanged. Unknown effects remain unreplayable.

## Fixed boundaries

- Root source, configuration, selected V12/V2 release, namespace, and claim root are unchanged.
- Caps remain 12/15m, 30/24h, 900/30d, weekly 60, and per-post 18.
- Existing exact-two approval, marker, archive, owner-effect, and one-use claim checks remain mandatory.
- All new reviewed paths default to `None`; no native, provider, deployment, arm, or push action is part of this change.
