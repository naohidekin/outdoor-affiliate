"""Finite reconciliation of two known owner-priority preflight holds."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from buffer_owner_oauth_client import OWNER_HOME
from ledger import canonical, fingerprint


TARGETS = {
    "revision-81d57bccd5f033c369187f4d":
        "bda0ca92aaf3926506e46741934fc66f23a8a5e22c65593a94635861f552daf4",
    "revision-f9ff27c8f570270bdd012b12":
        "d7e25ece1ccbbe4092ce1ebd99f97044cb1407b530abe837237dcfb94569bd9c",
}
HOLDS = {"0906a095a3f96bde7004381a668e3daf", "7bb6b8b12ec63634aef9a2274af270cc"}
KIND = "known_owner_priority_preflight_reconciliation_v1"
SCOPE = "exact_two_revision_social_preflight_v1"
OWNER_ROOT = Path(OWNER_HOME) / "x-auto-poster"
GOVERNOR_DB = OWNER_ROOT / "approval-bridge-test-v1/.local/buffer-governor.sqlite"
CLAIM_ROOT = OWNER_ROOT / ".private/camp-oauth-transport-v1"
STATUS_PATH = OWNER_ROOT / "approval-bridge-test-v1/.local/production-status.json"
CODE_PATHS = (OWNER_ROOT / ".local/camp-oauth-transport-v1/runtime.mjs",
              OWNER_ROOT / ".local/camp-oauth-transport-v1/transport.mjs")


def _require(value, reason):
    if not value:
        raise ValueError("buffer_preflight_reconciliation_" + reason)


def _bytes(path):
    _require(path.is_file() and not path.is_symlink()
             and path.stat().st_mode & 0o777 == 0o600, "evidence")
    return path.read_bytes()


def _read(path):
    raw = _bytes(path)
    return raw, json.loads(raw)


def _code_hashes():
    return {path.name: hashlib.sha256(_bytes(path)).hexdigest() for path in CODE_PATHS}


def _operation(job_id, revision, request_id):
    case = fingerprint([job_id, revision, request_id])
    return f"camp-buffer:v1:{case}:1:dedup:preflight"


def _owner_state(operations, now_ms):
    _require(GOVERNOR_DB.is_file() and not GOVERNOR_DB.is_symlink(), "owner_state")
    uri = "file:" + str(GOVERNOR_DB) + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        for operation in operations:
            _require(db.execute("SELECT 1 FROM buffer_requests WHERE operation_id=?",
                                (operation,)).fetchone() is None, "owner_operation_exists")
        rows = db.execute("SELECT state,publish_at,due_at,lease_until FROM buffer_work_outbox "
                          "WHERE (state IN ('preparing','dispatching') AND lease_until>?) "
                          "OR (state='queued' AND due_at<=? AND publish_at>?) ORDER BY due_at",
                          (now_ms, now_ms, now_ms)).fetchall()
    for path in CLAIM_ROOT.glob("*.claim.json"):
        _, value = _read(path)
        _require(value.get("operationId") not in operations, "owner_claim_exists")
    _require(rows, "owner_priority_missing")
    return {"activePrioritySha256": fingerprint([list(row) for row in rows]),
            "activePriorityCount": len(rows), "operations": operations,
            "codeSha256": _code_hashes()}


def _grant(value):
    fields = {"schemaVersion", "kind", "scope", "instructionReference", "instructionSha256"}
    _require(isinstance(value, dict) and set(value) == fields
             and value.get("schemaVersion") == 1 and value.get("kind") == KIND
             and value.get("scope") == SCOPE
             and isinstance(value.get("instructionReference"), str)
             and 0 < len(value["instructionReference"]) <= 240
             and isinstance(value.get("instructionSha256"), str)
             and re.fullmatch(r"[a-f0-9]{64}", value["instructionSha256"]), "owner_grant")
    return json.loads(canonical(value))


def prepare(runtime, owner_grant, now):
    grant = _grant(owner_grant)
    markers, operations = {}, []
    for job_id, revision in TARGETS.items():
        job = runtime.ledger.get_job(job_id)
        social, approval = job.get("social") or {}, (job.get("social") or {}).get("approval") or {}
        _require(job.get("stage") == "social_approved" and social.get("revision") == revision
                 and fingerprint(social.get("proposal")) == revision
                 and approval.get("action") == "approved", "job_state")
        path = runtime.root / "buffer-publications" / (revision + ".json")
        raw, marker = _read(path)
        receipts = marker.get("ownerTransportReceipts")
        _require(marker.get("phase") == "dedup" and marker.get("bufferRequests") == 1
                 and marker.get("jobId") == job_id
                 and marker.get("approvalRequestId") == approval.get("request_id")
                 and marker.get("revision") == marker.get("proposalFingerprint") == revision
                 and marker.get("pending") is None and marker.get("postId") is None
                 and isinstance(receipts, list) and len(receipts) == 1
                 and receipts[0].get("ordinal") == 1 and receipts[0].get("method") == "preflight"
                 and receipts[0].get("outcome") == "unknown" and receipts[0].get("receipt") is None,
                 "marker")
        operation = _operation(job_id, revision, approval.get("request_id"))
        operations.append(operation)
        markers[job_id] = {"revision": revision, "sha256": hashlib.sha256(raw).hexdigest(),
                           "bytes": len(raw), "operationId": operation}
    period = runtime.ledger.production_schedule.period_key(now)
    budget = runtime.ledger.inspect_buffer_requests(period)
    _require(set((budget.get("reservations") or {})) == HOLDS
             and all(budget["reservations"][hold] == 18 for hold in HOLDS), "budget_holds")
    owner = _owner_state(operations, int(now.timestamp() * 1000))
    return {"schemaVersion": 1, "kind": KIND, "scope": SCOPE, "period": period,
            "ownerGrantSha256": fingerprint(grant), "markers": markers,
            "ownerEvidence": owner, "holds": sorted(HOLDS)}


def _write_once(path, raw):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _require(not path.exists(), "already_applied")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)


def apply(runtime, manifest, owner_grant, now):
    _require(manifest == prepare(runtime, owner_grant, now), "state_drift")
    folder = runtime.root / "buffer-preflight-reconciliation"
    for job_id, bound in manifest["markers"].items():
        raw = (runtime.root / "buffer-publications" / (bound["revision"] + ".json")).read_bytes()
        _write_once(folder / (job_id + "-original-marker.json"), raw)
    for hold in manifest["holds"]:
        runtime.ledger.cancel_buffer_request_reservation(
            {"id": hold, "period": manifest["period"], "reserved": 18}, now=now)
    _write_once(folder / "authorization.json", canonical(manifest).encode())
    return manifest


def readiness(runtime, job, now):
    _require(TARGETS.get(job.get("id")) == (job.get("social") or {}).get("revision"), "target")
    _, manifest = _read(runtime.root / "buffer-preflight-reconciliation/authorization.json")
    _require(manifest.get("schemaVersion") == 1 and manifest.get("kind") == KIND
             and manifest.get("scope") == SCOPE and set(manifest.get("markers") or {}) == set(TARGETS)
             and manifest.get("holds") == sorted(HOLDS), "authorization")
    _require((manifest.get("ownerEvidence") or {}).get("codeSha256") == _code_hashes(),
             "owner_code_changed")
    bound = manifest["markers"][job["id"]]
    raw = (runtime.root / "buffer-publications" / (bound["revision"] + ".json")).read_bytes()
    archived = (runtime.root / "buffer-preflight-reconciliation" /
                (job["id"] + "-original-marker.json")).read_bytes()
    _require(raw == archived and hashlib.sha256(raw).hexdigest() == bound["sha256"],
             "marker_changed")
    try:
        _owner_state(manifest["ownerEvidence"]["operations"], int(now.timestamp() * 1000))
    except ValueError as error:
        if str(error) == "buffer_preflight_reconciliation_owner_priority_missing":
            pass
        else:
            raise
    else:
        return {"ready": False, "reason": "buffer_owner_priority_work"}
    _, status = _read(STATUS_PATH)
    governor, auth = status.get("bufferGovernor"), (status.get("bufferGovernor") or {}).get("auth")
    try:
        observed = datetime.fromisoformat(status["updatedAt"].replace("Z", "+00:00"))
        age = now.astimezone(timezone.utc) - observed
    except (AttributeError, KeyError, TypeError, ValueError):
        return {"ready": False, "reason": "buffer_owner_status_invalid"}
    if not (timedelta(0) <= age <= timedelta(seconds=180)):
        return {"ready": False, "reason": "buffer_owner_status_stale"}
    minimum = 8 if isinstance(auth, dict) and auth.get("refreshRequired") is False else 9
    if not (status.get("connected") is True and status.get("schedulingEnabled") is True
            and isinstance(governor, dict) and governor.get("state") == "active"
            and governor.get("canSpend") is True and isinstance(auth, dict)
            and auth.get("state") == "ready" and type(governor.get("available")) is int):
        return {"ready": False, "reason": "buffer_owner_status_unready"}
    if governor["available"] < minimum:
        return {"ready": False, "reason": "buffer_owner_headroom_wait",
                "available": governor["available"], "required": minimum}
    return {"ready": True, "manifestSha256": fingerprint(manifest)}


def claim(runtime, job, ready):
    _require(ready.get("ready") is True, "not_ready")
    path = runtime.root / "buffer-preflight-reconciliation" / (job["id"] + "-resume-claim.json")
    value = {"schemaVersion": 1, "kind": KIND, "jobId": job["id"],
             "revision": TARGETS[job["id"]], "manifestSha256": ready["manifestSha256"]}
    _write_once(path, canonical(value).encode())
    return value
