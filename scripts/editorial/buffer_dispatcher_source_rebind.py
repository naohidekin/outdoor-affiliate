"""Append-only V5 source rebind for the exact two legacy Buffer recoveries."""
import hashlib
import json
from pathlib import Path
import re

import buffer_preflight_reconciliation as base
import buffer_release_followup as followup
import buffer_release_transition as transition
from ledger import canonical, fingerprint


REBIND_KIND = "known_owner_transport_dispatcher_source_rebind_v5"
REBIND_SCOPE = "exact_two_revision_dispatcher_source_forward_only_v5"
REBIND_GRANT_KIND = "camp_buffer_dispatcher_source_rebind_v5_owner_grant"
REBIND_GRANT_SCOPE = "exact_two_revision_source_forward_only"
REBIND_NAME = "authorization-successor-v5.json"
SOURCE_MANIFEST_KIND = "camp_main_buffer_runtime_source_manifest_v3"
SOURCE_RECEIPT_KIND = "camp_main_buffer_runtime_source_receipt_v3"
SOURCE_MANIFEST_NAME = "main-source-manifest-v3.json"
SOURCE_RECEIPT_NAME = "main-source-receipt-v3.json"

SOURCE_DELTA = {
    "added": ["scripts/editorial/buffer_dispatcher_source_rebind.py"],
    "changed": [
        "scripts/editorial/buffer_release_transition.py",
        "scripts/editorial/dispatcher.py",
        "scripts/editorial/runtime.py",
    ],
    "removed": [],
}
EXPECTED_SOURCE_COUNT = 145

# A later source-only arming commit must fill every value together.  Keeping
# these absent preserves the already deployed V4 selector byte-for-byte.
REVIEWED_SOURCE_MANIFEST_PATH = Path("/Users/yuueikaiakabaneshounikakurinikku/Library/Application Support/CampGearLabCodex/editorial/buffer-preflight-reconciliation/main-source-manifest-v3.json")
REVIEWED_PARENT_AUTHORIZATION_SHA256 = "4f3ec68679c30d8a18137a02dfb50722b4897f96e9b33fe6e276f1864bdc2cc2"
REVIEWED_PARENT_MANIFEST_SHA256 = "f3554e959818ae466fa601339b005257bf879eec05161ab90baf7f62c7121131"
REVIEWED_PARENT_RECEIPT_SHA256 = "9fd8bf30c7f419a8f75193f082696db3f51f3a75cbb62c4c76aa5a8df7152ca9"


def _require(value, reason):
    if not value:
        raise ValueError("buffer_dispatcher_source_rebind_" + reason)


def source_rebind_enabled():
    return any(value is not None for value in (
        REVIEWED_SOURCE_MANIFEST_PATH,
        REVIEWED_PARENT_AUTHORIZATION_SHA256,
        REVIEWED_PARENT_MANIFEST_SHA256,
        REVIEWED_PARENT_RECEIPT_SHA256,
    ))


def expected_owner_grant():
    return {
        "schemaVersion": 1,
        "kind": REBIND_GRANT_KIND,
        "scope": REBIND_GRANT_SCOPE,
        "instructionReference": transition.ROOT_OWNER_INSTRUCTION,
        "instructionSha256": transition.ROOT_OWNER_INSTRUCTION_SHA256,
        "coordinationGrant": {
            "reference": transition.COORDINATION_INSTRUCTION,
            "answerSha256": transition.COORDINATION_ANSWER_SHA256,
        },
        "coordinationProofSha256": transition.EXPECTED_COORDINATION_PROOF_SHA256,
        "authorityLimit": "source_forward_only_not_post_approval",
    }


def _owner_grant(value):
    expected = expected_owner_grant()
    _require(isinstance(value, dict) and value == expected
             and set(value) == set(expected)
             and type(value.get("schemaVersion")) is int,
             "owner_grant")
    return json.loads(canonical(value))


def _review_configuration(runtime):
    values = (
        REVIEWED_SOURCE_MANIFEST_PATH,
        REVIEWED_PARENT_AUTHORIZATION_SHA256,
        REVIEWED_PARENT_MANIFEST_SHA256,
        REVIEWED_PARENT_RECEIPT_SHA256,
    )
    _require(all(value is not None for value in values), "review_incomplete")
    expected_path = (runtime.root / "buffer-preflight-reconciliation" /
                     SOURCE_MANIFEST_NAME)
    _require(isinstance(REVIEWED_SOURCE_MANIFEST_PATH, Path)
             and REVIEWED_SOURCE_MANIFEST_PATH == expected_path
             and all(isinstance(value, str)
                     and re.fullmatch(r"[a-f0-9]{64}", value)
                     for value in (REVIEWED_PARENT_AUTHORIZATION_SHA256,
                                   REVIEWED_PARENT_MANIFEST_SHA256,
                                   REVIEWED_PARENT_RECEIPT_SHA256)),
             "review_invalid")


def _json_at(path, expected_sha, reason):
    raw = base._bytes(path)
    _require(hashlib.sha256(raw).hexdigest() == expected_sha, reason)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_dispatcher_source_rebind_" + reason) from None
    _require(raw == canonical(value).encode(), reason)
    return raw, value


def _parent_chain(runtime, old_raw, old, v2_raw, v2):
    _review_configuration(runtime)
    history = transition._historical_chain(runtime, old_raw, old, v2_raw, v2)
    configured = transition._release_configuration()
    _require(configured is not None, "root_release")
    paths, release = configured
    transition._coordination_proof(runtime)

    manifest_raw, manifest = _json_at(
        transition.REVIEWED_MAIN_SOURCE_MANIFEST_PATH,
        REVIEWED_PARENT_MANIFEST_SHA256, "parent_manifest_changed")
    receipt_path = transition._main_source_receipt_path(runtime)
    receipt_raw, receipt = _json_at(
        receipt_path, REVIEWED_PARENT_RECEIPT_SHA256, "parent_receipt_changed")
    manifest_fields = {
        "schemaVersion", "kind", "repositoryRoot", "deployCommit",
        "sourcePaths", "sourceSha256", "configSha256",
        "previousConfigSha256", "configDelta", "bindings",
    }
    _require(isinstance(manifest, dict) and set(manifest) == manifest_fields
             and type(manifest.get("schemaVersion")) is int
             and manifest.get("schemaVersion") == 2
             and manifest.get("kind") == transition.MAIN_SOURCE_MANIFEST_KIND
             and isinstance(manifest.get("sourcePaths"), dict)
             and isinstance(manifest.get("sourceSha256"), dict)
             and set(manifest["sourcePaths"]) == set(manifest["sourceSha256"])
             and isinstance(manifest.get("configSha256"), str),
             "parent_manifest_invalid")
    expected_receipt = {
        "schemaVersion": 2,
        "kind": transition.MAIN_SOURCE_RECEIPT_KIND,
        "sourceManifestPath": str(transition.REVIEWED_MAIN_SOURCE_MANIFEST_PATH),
        "sourceManifestSha256": hashlib.sha256(manifest_raw).hexdigest(),
        "deployCommit": manifest["deployCommit"],
        "configSha256": manifest["configSha256"],
        "previousConfigSha256": manifest["previousConfigSha256"],
        "bindings": manifest["bindings"],
    }
    _require(receipt == expected_receipt, "parent_receipt_invalid")

    authorization_path = (runtime.root / "buffer-preflight-reconciliation" /
                          transition.TRANSITION_NAME)
    authorization_raw, authorization = _json_at(
        authorization_path, REVIEWED_PARENT_AUTHORIZATION_SHA256,
        "parent_authorization_changed")
    auth_fields = {
        "schemaVersion", "kind", "scope", "baseAuthorizationSha256",
        "previousSuccessorSha256", "previousFollowupSha256",
        "previousMainManifestSha256", "previousMainReceiptSha256",
        "previousRootFreezeSha256", "ownerGrantSha256",
        "ownerInstructionReference", "coordinationGrant",
        "coordinationRawMessageSha256", "coordinationProofSha256",
        "rootHandoffSha256", "rootFreezeSha256",
        "mainSourceReceiptSha256", "markers", "operations", "release",
    }
    _require(isinstance(authorization, dict) and set(authorization) == auth_fields
             and type(authorization.get("schemaVersion")) is int
             and authorization.get("schemaVersion") == 4
             and authorization.get("kind") == transition.TRANSITION_KIND
             and authorization.get("scope") == transition.TRANSITION_SCOPE
             and authorization.get("baseAuthorizationSha256")
             == hashlib.sha256(old_raw).hexdigest()
             and authorization.get("previousSuccessorSha256")
             == hashlib.sha256(v2_raw).hexdigest()
             and authorization.get("previousFollowupSha256")
             == hashlib.sha256(history["v3Raw"]).hexdigest()
             and authorization.get("mainSourceReceiptSha256")
             == hashlib.sha256(receipt_raw).hexdigest()
             and authorization.get("ownerGrantSha256")
             == fingerprint(transition.expected_owner_grant())
             and authorization.get("markers") == history["markers"]
             and authorization.get("operations") == history["operations"]
             and authorization.get("release") == release
             and authorization.get("rootFreezeSha256")
             == transition.EXPECTED_ROOT_FREEZE_SHA256
             and authorization.get("rootHandoffSha256")
             == transition.EXPECTED_ROOT_HANDOFF_SHA256,
             "parent_authorization_invalid")
    _require(fingerprint(runtime.config) == manifest["configSha256"],
             "config_changed")
    return {
        "history": history, "paths": paths, "release": release,
        "manifestRaw": manifest_raw, "manifest": manifest,
        "receiptRaw": receipt_raw, "receipt": receipt,
        "authorizationRaw": authorization_raw,
    }


def _source_bindings(runtime, parent):
    proof_raw, _ = transition._coordination_proof(runtime)
    return {
        "previousAuthorizationSha256": hashlib.sha256(
            parent["authorizationRaw"]).hexdigest(),
        "previousManifestSha256": hashlib.sha256(parent["manifestRaw"]).hexdigest(),
        "previousReceiptSha256": hashlib.sha256(parent["receiptRaw"]).hexdigest(),
        "rootReleaseSha256": hashlib.sha256(
            canonical(parent["release"]).encode()).hexdigest(),
        "rootFreezeSha256": transition.EXPECTED_ROOT_FREEZE_SHA256,
        "rootHandoffSha256": transition.EXPECTED_ROOT_HANDOFF_SHA256,
        "coordinationProofSha256": hashlib.sha256(proof_raw).hexdigest(),
        "ownerInstructionReference": transition.ROOT_OWNER_INSTRUCTION,
        "coordinationGrant": {
            "reference": transition.COORDINATION_INSTRUCTION,
            "answerSha256": transition.COORDINATION_ANSWER_SHA256,
        },
        "targets": json.loads(canonical(base.TARGETS)),
    }


def _source_manifest(runtime, parent):
    raw = base._bytes(REVIEWED_SOURCE_MANIFEST_PATH)
    _require(len(raw) <= transition.MAX_MAIN_SOURCE_BYTES,
             "source_manifest_oversized")
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_dispatcher_source_rebind_source_manifest_invalid") from None
    _require(raw == canonical(value).encode(), "source_manifest_invalid")
    fields = {
        "schemaVersion", "kind", "repositoryRoot", "deployCommit",
        "sourcePaths", "sourceSha256", "configSha256", "sourceDelta",
        "bindings",
    }
    _require(isinstance(value, dict) and set(value) == fields
             and type(value.get("schemaVersion")) is int
             and value.get("schemaVersion") == 3
             and value.get("kind") == SOURCE_MANIFEST_KIND
             and isinstance(value.get("deployCommit"), str)
             and re.fullmatch(r"[a-f0-9]{40}", value["deployCommit"])
             and value.get("configSha256") == parent["manifest"]["configSha256"]
             and value.get("sourceDelta") == SOURCE_DELTA
             and value.get("bindings") == _source_bindings(runtime, parent),
             "source_manifest_invalid")
    try:
        repository = Path(value["repositoryRoot"])
    except (KeyError, TypeError):
        repository = Path()
    parent_paths = parent["manifest"]["sourcePaths"]
    parent_hashes = parent["manifest"]["sourceSha256"]
    sources, hashes = value.get("sourcePaths"), value.get("sourceSha256")
    added, changed = set(SOURCE_DELTA["added"]), set(SOURCE_DELTA["changed"])
    _require(repository.is_absolute() and repository.is_dir()
             and not repository.is_symlink()
             and value["repositoryRoot"] == parent["manifest"]["repositoryRoot"]
             and isinstance(sources, dict) and isinstance(hashes, dict)
             and set(sources) == set(hashes)
             and len(sources) == EXPECTED_SOURCE_COUNT
             and set(sources) == set(parent_paths) | added
             and changed.issubset(parent_paths)
             and set(parent_paths) - changed
             == {name for name in parent_paths if hashes.get(name) == parent_hashes[name]}
             and all(hashes.get(name) != parent_hashes[name] for name in changed),
             "source_delta_invalid")
    actual_hashes = {}
    root = repository.resolve(strict=False)
    for name, source in sources.items():
        _require(isinstance(name, str) and not name.startswith("/")
                 and ".." not in Path(name).parts and isinstance(source, str)
                 and isinstance(hashes[name], str)
                 and re.fullmatch(r"[a-f0-9]{64}", hashes[name]),
                 "source_manifest_invalid")
        expected = (repository / name).resolve(strict=False)
        path = Path(source)
        _require(path.is_absolute() and not path.is_symlink()
                 and path.resolve(strict=False) == expected
                 and expected.is_relative_to(root), "source_path_invalid")
        actual_hashes[name] = hashlib.sha256(
            transition._safe_bytes(expected, "source_path_invalid")).hexdigest()
    _require(actual_hashes == hashes, "source_changed")
    _require(transition._current_deploy_commit(repository) == value["deployCommit"],
             "source_commit")
    transition._require_tracked_clean(repository)
    _require(set(transition._tracked_main_sources(repository)) == set(sources),
             "source_paths")
    return raw, value


def _source_receipt_path(runtime):
    return runtime.root / "buffer-preflight-reconciliation" / SOURCE_RECEIPT_NAME


def _prepare_source_receipt_unlocked(runtime):
    old_raw, old = base._authorization(runtime)
    v2_raw, v2 = followup._read_v2(runtime)
    parent = _parent_chain(runtime, old_raw, old, v2_raw, v2)
    raw, manifest = _source_manifest(runtime, parent)
    return {
        "schemaVersion": 3,
        "kind": SOURCE_RECEIPT_KIND,
        "sourceManifestPath": str(REVIEWED_SOURCE_MANIFEST_PATH),
        "sourceManifestSha256": hashlib.sha256(raw).hexdigest(),
        "deployCommit": manifest["deployCommit"],
        "configSha256": manifest["configSha256"],
        "bindings": manifest["bindings"],
    }


def prepare_source_receipt_v3(runtime):
    with transition._runtime_flock(runtime):
        return _prepare_source_receipt_unlocked(runtime)


def apply_source_receipt_v3(runtime, receipt):
    with transition._runtime_flock(runtime):
        expected = _prepare_source_receipt_unlocked(runtime)
        _require(receipt == expected, "source_receipt_state_drift")
        base._write_once(_source_receipt_path(runtime), canonical(receipt).encode())
        return receipt


def _source_receipt(runtime, parent):
    expected = _prepare_source_receipt_unlocked(runtime)
    raw, receipt = _json_at(_source_receipt_path(runtime),
                            hashlib.sha256(canonical(expected).encode()).hexdigest(),
                            "source_receipt_changed")
    _require(receipt == expected, "source_receipt_invalid")
    return raw, receipt


def _authorization_value(runtime, owner_grant, old_raw, old, v2_raw, v2,
                         *, require_no_claim):
    grant = _owner_grant(owner_grant)
    parent = _parent_chain(runtime, old_raw, old, v2_raw, v2)
    source_raw, _ = _source_receipt(runtime, parent)
    if require_no_claim:
        markers, operations = transition._legacy_exact_markers(
            runtime, old, require_no_claim=True)
    else:
        markers = parent["history"]["markers"]
        operations = parent["history"]["operations"]
    return {
        "schemaVersion": 5,
        "kind": REBIND_KIND,
        "scope": REBIND_SCOPE,
        "baseAuthorizationSha256": hashlib.sha256(old_raw).hexdigest(),
        "previousSuccessorSha256": hashlib.sha256(v2_raw).hexdigest(),
        "previousFollowupSha256": hashlib.sha256(
            parent["history"]["v3Raw"]).hexdigest(),
        "previousTransitionSha256": hashlib.sha256(
            parent["authorizationRaw"]).hexdigest(),
        "previousMainManifestSha256": hashlib.sha256(
            parent["manifestRaw"]).hexdigest(),
        "previousMainReceiptSha256": hashlib.sha256(
            parent["receiptRaw"]).hexdigest(),
        "mainSourceReceiptSha256": hashlib.sha256(source_raw).hexdigest(),
        "ownerGrantSha256": fingerprint(grant),
        "ownerInstructionReference": transition.ROOT_OWNER_INSTRUCTION,
        "coordinationGrant": {
            "reference": transition.COORDINATION_INSTRUCTION,
            "answerSha256": transition.COORDINATION_ANSWER_SHA256,
        },
        "coordinationProofSha256": transition.EXPECTED_COORDINATION_PROOF_SHA256,
        "rootHandoffSha256": transition.EXPECTED_ROOT_HANDOFF_SHA256,
        "rootFreezeSha256": transition.EXPECTED_ROOT_FREEZE_SHA256,
        "markers": markers,
        "operations": operations,
        "release": parent["release"],
    }


def _prepare_release_successor_v5_unlocked(runtime, owner_grant):
    old_raw, old = base._authorization(runtime)
    v2_raw, v2 = followup._read_v2(runtime)
    return _authorization_value(runtime, owner_grant, old_raw, old, v2_raw, v2,
                                require_no_claim=True)


def prepare_release_successor_v5(runtime, owner_grant):
    with transition._runtime_flock(runtime):
        return _prepare_release_successor_v5_unlocked(runtime, owner_grant)


def apply_release_successor_v5(runtime, manifest, owner_grant):
    with transition._runtime_flock(runtime):
        expected = _prepare_release_successor_v5_unlocked(runtime, owner_grant)
        _require(manifest == expected, "state_drift")
        path = runtime.root / "buffer-preflight-reconciliation" / REBIND_NAME
        base._write_once(path, canonical(manifest).encode())
        return manifest


def readiness_authorization(runtime, job, old_raw, old, v2_raw, v2):
    _require(job.get("id") in base.TARGETS, "target")
    expected = _authorization_value(
        runtime, expected_owner_grant(), old_raw, old, v2_raw, v2,
        require_no_claim=False)
    parent = _parent_chain(runtime, old_raw, old, v2_raw, v2)
    operations = parent["history"]["operations"]
    index = list(base.TARGETS).index(job["id"])
    current = followup._exact_target_marker(
        runtime, old, job["id"], operations[index], require_no_claim=False)
    _require(current == parent["history"]["markers"][job["id"]],
             "authorization")
    _, marker = base._read(runtime.root / "buffer-publications" /
                           (base.TARGETS[job["id"]] + ".json"))
    _require("initialReadMode" not in marker, "legacy_marker_mode")
    path = runtime.root / "buffer-preflight-reconciliation" / REBIND_NAME
    _, actual = base._read(path)
    _require(actual == expected, "authorization")
    return actual


def claim_authorization(runtime, job):
    old_raw, old = base._authorization(runtime)
    v2_raw, v2 = followup._read_v2(runtime)
    return readiness_authorization(runtime, job, old_raw, old, v2_raw, v2)
