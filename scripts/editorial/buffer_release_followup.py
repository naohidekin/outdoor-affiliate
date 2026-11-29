"""Finite immutable authorization for one reviewed owner release after v2."""
import hashlib
import json
from pathlib import Path
import re
import stat

import buffer_preflight_reconciliation as base
from ledger import canonical, fingerprint


FOLLOWUP_KIND = "known_owner_transport_release_followup_v3"
FOLLOWUP_SCOPE = "exact_two_revision_owner_transport_release_followup_v3"
FOLLOWUP_NAME = "authorization-successor-v3.json"
FOLLOWUP_OWNER_FREEZE_KIND = "camp_owner_oauth_release_freeze_v3"
FOLLOWUP_OWNER_INSTRUCTION = (
    "codex-thread:01a19beb-c298-7b23-926f-bbae16a35acd/"
    "user-message:01a22734-1c02-7ba0-8a07-8f0de5efbb1e")
FOLLOWUP_OWNER_INSTRUCTION_SHA256 = (
    "3139e4bc68d67ffd9c57ca42ca66e2c6374fc0a8c6ccf0d219598892367be8c7")
FOLLOWUP_OWNER_INSTRUCTION_BYTES = 303
EXPECTED_V2_AUTHORIZATION_SHA256 = (
    "e18f0597782233441b1f753239101cc2a0d1a13ea24f73a0d1eab4b41ff9d041")

# Armed only by a reviewed code change after the replacement owner release freezes.
REVIEWED_FOLLOWUP_DEPENDENCY_PATHS = None
REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE = None
REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH = None
REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256 = None
REVIEWED_FOLLOWUP_ENTRYPOINT = None


def _require(value, reason):
    if not value:
        raise ValueError("buffer_release_followup_" + reason)


def followup_enabled():
    """Return true for fully or partially configured follow-up state."""
    return any(value is not None for value in (
        REVIEWED_FOLLOWUP_DEPENDENCY_PATHS,
        REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE,
        REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH,
        REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256,
        REVIEWED_FOLLOWUP_ENTRYPOINT,
    ))


def _expected_owner_grant():
    return {"schemaVersion": 1, "kind": base.KIND, "scope": base.SCOPE,
            "instructionReference": FOLLOWUP_OWNER_INSTRUCTION,
            "instructionSha256": FOLLOWUP_OWNER_INSTRUCTION_SHA256}


def _owner_grant(value):
    grant = base._grant(value)
    _require(grant == _expected_owner_grant(), "owner_grant")
    return grant


def _release_configuration():
    configured = (
        REVIEWED_FOLLOWUP_DEPENDENCY_PATHS,
        REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE,
        REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH,
        REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256,
        REVIEWED_FOLLOWUP_ENTRYPOINT,
    )
    if all(value is None for value in configured):
        return None
    _require(isinstance(REVIEWED_FOLLOWUP_DEPENDENCY_PATHS, dict)
             and isinstance(REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE, dict)
             and isinstance(REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH, Path)
             and REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH.is_absolute()
             and isinstance(REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256, str)
             and re.fullmatch(r"[a-f0-9]{64}",
                              REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256)
             and isinstance(REVIEWED_FOLLOWUP_ENTRYPOINT, Path)
             and REVIEWED_FOLLOWUP_ENTRYPOINT.is_absolute(),
             "owner_release_review")
    paths = REVIEWED_FOLLOWUP_DEPENDENCY_PATHS
    release = REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE
    _require(len(paths) >= 4 and all(
        isinstance(name, str)
        and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", name)
        and isinstance(path, Path) and path.is_absolute()
        for name, path in paths.items()), "owner_release_review")
    try:
        root = base.OWNER_ROOT.resolve(strict=False)
        resolved = {name: path.resolve(strict=False) for name, path in paths.items()}
        _require(len(set(resolved.values())) == len(paths)
                 and all(path.is_relative_to(root) for path in resolved.values()),
                 "owner_release_paths")
    except (OSError, RuntimeError, ValueError):
        raise ValueError("buffer_release_followup_owner_release_paths") from None
    fields = {"schemaVersion", "reviewId", "entrypoint", "operationNamespace",
              "claimRoot", "previousSha256", "currentSha256"}
    previous = release.get("previousSha256")
    current = release.get("currentSha256")
    _require(set(release) == fields
             and type(release.get("schemaVersion")) is int
             and release.get("schemaVersion") == 1
             and isinstance(release.get("reviewId"), str)
             and re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", release["reviewId"])
             and isinstance(release.get("entrypoint"), str)
             and release.get("operationNamespace") == "camp-buffer:v1"
             and release.get("claimRoot") == str(base.CLAIM_ROOT)
             and isinstance(previous, dict) and isinstance(current, dict)
             and previous and current
             and set(previous) | set(current) == set(paths)
             and not set(previous) & set(current)
             and release["entrypoint"] in current
             and all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)
                     for value in [*previous.values(), *current.values()]),
             "owner_release_review")
    _require(REVIEWED_FOLLOWUP_ENTRYPOINT.resolve(strict=False)
             == resolved[release["entrypoint"]]
             and base.OWNER_ENTRYPOINT.resolve(strict=False)
             == REVIEWED_FOLLOWUP_ENTRYPOINT.resolve(strict=False),
             "owner_entrypoint_not_selected")
    try:
        freeze = REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH.resolve(strict=False)
        _require(freeze.is_relative_to(root), "owner_freeze_receipt_path")
    except (OSError, RuntimeError, ValueError):
        raise ValueError("buffer_release_followup_owner_freeze_receipt_path") from None
    raw = base._bytes(REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH)
    _require(hashlib.sha256(raw).hexdigest()
             == REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256,
             "owner_freeze_receipt_changed")
    try:
        receipt = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_release_followup_owner_freeze_receipt_invalid") from None
    expected = {"schemaVersion": 1, "kind": FOLLOWUP_OWNER_FREEZE_KIND,
                "ownerInstruction": {
                    "reference": FOLLOWUP_OWNER_INSTRUCTION,
                    "sha256": FOLLOWUP_OWNER_INSTRUCTION_SHA256},
                "paths": {name: str(path) for name, path in paths.items()},
                "release": release}
    _require(receipt == expected, "owner_freeze_receipt_invalid")
    return paths, json.loads(canonical(release))


def _v2_authorization(old_raw, old, v2_raw, v2):
    _require(hashlib.sha256(v2_raw).hexdigest() == EXPECTED_V2_AUTHORIZATION_SHA256,
             "previous_successor_changed")
    configured = base._release_configuration(require_selected_entrypoint=False)
    _require(configured is not None, "previous_release_missing")
    paths, release = configured
    base._release_hashes(paths, release)
    fields = {"schemaVersion", "kind", "scope", "previousAuthorizationSha256",
              "ownerGrantSha256", "ownerInstructionReference",
              "ownerFreezeReceiptSha256", "markers", "operations", "release"}
    _require(set(v2) == fields and v2.get("schemaVersion") == 2
             and v2.get("kind") == base.SUCCESSOR_KIND
             and v2.get("scope") == base.SUCCESSOR_SCOPE
             and v2.get("previousAuthorizationSha256")
             == hashlib.sha256(old_raw).hexdigest()
             and isinstance(v2.get("ownerGrantSha256"), str)
             and re.fullmatch(r"[a-f0-9]{64}", v2["ownerGrantSha256"])
             and v2.get("ownerInstructionReference") == base.SUCCESSOR_OWNER_INSTRUCTION
             and v2.get("ownerFreezeReceiptSha256")
             == base.REVIEWED_OWNER_FREEZE_RECEIPT_SHA256
             and v2.get("release") == release
             and v2.get("operations") == (old.get("ownerEvidence") or {}).get("operations")
             and set(v2.get("markers") or {}) == set(base.TARGETS),
             "previous_successor_authorization")
    return release


def _operations(old):
    operations = (old.get("ownerEvidence") or {}).get("operations")
    _require(isinstance(operations, list) and len(operations) == len(base.TARGETS)
             and len(set(operations)) == len(operations), "authorization")
    return operations


def _require_owner_claim_root():
    try:
        valid = (base.CLAIM_ROOT.is_dir() and not base.CLAIM_ROOT.is_symlink()
                 and stat.S_IMODE(base.CLAIM_ROOT.stat().st_mode) == 0o700)
    except OSError:
        valid = False
    _require(valid, "owner_claim_root")


def _exact_target_marker(runtime, old, job_id, operation, *, require_no_claim):
    job = runtime.ledger.get_job(job_id)
    proposal = (job.get("social") or {}).get("proposal")
    _require(isinstance(proposal, dict)
             and isinstance(proposal.get("images"), list) and proposal["images"]
             and fingerprint(proposal) == base.TARGETS[job_id], "job_state")
    marker = base._exact_marker(runtime, job_id, old["markers"][job_id],
                                require_no_claim=require_no_claim)
    expected = base._operation(job_id, base.TARGETS[job_id],
                               marker["approvalRequestId"])
    _require(operation == expected, "authorization")
    _require_owner_claim_root()
    base._no_owner_effects([operation])
    return {**marker, "operationId": operation}


def _exact_markers(runtime, old, *, require_no_claim):
    operations = _operations(old)
    markers = {job_id: _exact_target_marker(
        runtime, old, job_id, operations[index], require_no_claim=require_no_claim)
        for index, job_id in enumerate(base.TARGETS)}
    return markers, operations


def _immutable_markers(old, v2):
    operations = _operations(old)
    _require(set(v2.get("markers") or {}) == set(base.TARGETS),
             "previous_successor_authorization")
    markers = {}
    fields = {"revision", "markerSha256", "archiveSha256", "approvalRequestId"}
    for index, job_id in enumerate(base.TARGETS):
        bound = old["markers"][job_id]
        marker = v2["markers"][job_id]
        _require(set(marker) == fields
                 and marker.get("revision") == bound.get("revision") == base.TARGETS[job_id]
                 and marker.get("markerSha256") == bound.get("sha256")
                 and marker.get("archiveSha256") == bound.get("sha256")
                 and isinstance(marker.get("approvalRequestId"), str)
                 and marker["approvalRequestId"], "previous_successor_authorization")
        operation = base._operation(job_id, base.TARGETS[job_id],
                                    marker["approvalRequestId"])
        _require(operations[index] == operation, "authorization")
        markers[job_id] = {**marker, "operationId": operation}
    return markers, operations


def _read_v2(runtime):
    path = runtime.root / "buffer-preflight-reconciliation" / base.SUCCESSOR_NAME
    raw = base._bytes(path)
    _require(hashlib.sha256(raw).hexdigest() == EXPECTED_V2_AUTHORIZATION_SHA256,
             "previous_successor_changed")
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_release_followup_previous_successor_authorization") from None
    return raw, value


def prepare_release_successor_v3(runtime, owner_grant):
    grant = _owner_grant(owner_grant)
    configured = _release_configuration()
    _require(configured is not None, "owner_release_review_missing")
    paths, release = configured
    old_raw, old = base._authorization(runtime)
    v2_raw, v2 = _read_v2(runtime)
    previous_release = _v2_authorization(old_raw, old, v2_raw, v2)
    base._release_hashes(paths, release)
    markers, operations = _exact_markers(runtime, old, require_no_claim=True)
    return {"schemaVersion": 3, "kind": FOLLOWUP_KIND, "scope": FOLLOWUP_SCOPE,
            "baseAuthorizationSha256": hashlib.sha256(old_raw).hexdigest(),
            "previousSuccessorSha256": hashlib.sha256(v2_raw).hexdigest(),
            "previousReleaseSha256":
                hashlib.sha256(canonical(previous_release).encode()).hexdigest(),
            "ownerGrantSha256": fingerprint(grant),
            "ownerInstructionReference": FOLLOWUP_OWNER_INSTRUCTION,
            "ownerFreezeReceiptSha256":
                REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256,
            "markers": markers, "operations": operations, "release": release}


def apply_release_successor_v3(runtime, manifest, owner_grant):
    _require(manifest == prepare_release_successor_v3(runtime, owner_grant),
             "state_drift")
    path = runtime.root / "buffer-preflight-reconciliation" / FOLLOWUP_NAME
    base._write_once(path, canonical(manifest).encode())
    return manifest


def readiness_authorization(runtime, job, old_raw, old, v2_raw, v2):
    configured = _release_configuration()
    _require(configured is not None, "owner_release_review_missing")
    paths, release = configured
    previous_release = _v2_authorization(old_raw, old, v2_raw, v2)
    base._release_hashes(paths, release)
    path = runtime.root / "buffer-preflight-reconciliation" / FOLLOWUP_NAME
    _require(path.is_file() and not path.is_symlink(), "followup_missing")
    _, successor = base._read(path)
    fields = {"schemaVersion", "kind", "scope", "baseAuthorizationSha256",
              "previousSuccessorSha256", "previousReleaseSha256",
              "ownerGrantSha256", "ownerInstructionReference",
              "ownerFreezeReceiptSha256", "markers", "operations", "release"}
    _require(job.get("id") in base.TARGETS, "target")
    markers, operations = _immutable_markers(old, v2)
    current = _exact_target_marker(
        runtime, old, job["id"], operations[list(base.TARGETS).index(job["id"])],
        require_no_claim=False)
    _require(current == markers[job["id"]], "followup_authorization")
    _require(set(successor) == fields and successor.get("schemaVersion") == 3
             and successor.get("kind") == FOLLOWUP_KIND
             and successor.get("scope") == FOLLOWUP_SCOPE
             and successor.get("baseAuthorizationSha256")
             == hashlib.sha256(old_raw).hexdigest()
             and successor.get("previousSuccessorSha256")
             == hashlib.sha256(v2_raw).hexdigest()
             and successor.get("previousReleaseSha256")
             == hashlib.sha256(canonical(previous_release).encode()).hexdigest()
             and successor.get("ownerGrantSha256")
             == fingerprint(_expected_owner_grant())
             and successor.get("ownerInstructionReference")
             == FOLLOWUP_OWNER_INSTRUCTION
             and successor.get("ownerFreezeReceiptSha256")
             == REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256
             and successor.get("markers") == markers
             and successor.get("operations") == operations
             and successor.get("release") == release,
             "followup_authorization")
    return successor


def claim_authorization(runtime, job):
    """Revalidate the complete v3 authority immediately before a local claim."""
    old_raw, old = base._authorization(runtime)
    v2_raw, v2 = _read_v2(runtime)
    return readiness_authorization(runtime, job, old_raw, old, v2_raw, v2)
