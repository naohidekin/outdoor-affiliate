"""Finite reconciliation of two known owner-priority preflight holds."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from buffer_owner_oauth_client import ENTRYPOINT, OWNER_HOME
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
V1_ENTRYPOINT = OWNER_ROOT / ".local/camp-oauth-transport-v1/execute-camp-buffer.mjs"
SUCCESSOR_KIND = "known_owner_priority_preflight_reconciliation_successor_v2"
SUCCESSOR_SCOPE = "exact_two_revision_owner_transport_release_v2"
SUCCESSOR_OWNER_INSTRUCTION = (
    "codex-thread:01a19beb-c298-7b23-926f-bbae16a35acd/"
    "user-message:01a22659-8eae-7d91-b520-a8787ada9857")
# SHA-256 of the exact current owner user-message text after Unicode-preserving
# str.strip(), encoded as UTF-8.
SUCCESSOR_OWNER_INSTRUCTION_SHA256 = "1071496eb2dc1afe0554354758f041c329bb8b88f74ab8906e9081018d74529d"
SUCCESSOR_NAME = "authorization-successor-v2.json"
OWNER_FREEZE_KIND = "camp_owner_oauth_release_freeze_v2"
OWNER_ENTRYPOINT = Path(ENTRYPOINT)

# Reviewed immutable owner release; all values are fixed in code, not caller input.
REVIEWED_DEPENDENCY_PATHS = {
    'installation/source-installed.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v12-cutover-20261129/source-installed.json'),
    'v1/execute-camp-buffer.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/execute-camp-buffer.mjs'),
    'v1/runtime.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/runtime.mjs'),
    'v1/transport.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/transport.mjs'),
    'v2/authority.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/authority.py'),
    'v2/contract.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/contract.json'),
    'v2/deadline.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/deadline.mjs'),
    'v2/error-catalog.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/error-catalog.json'),
    'v2/execute-camp-buffer.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/execute-camp-buffer.mjs'),
    'v2/execution-policy-v1.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/execution-policy-v1.json'),
    'v2/fixture-request.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/fixture-request.json'),
    'v2/fixture-response.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/fixture-response.json'),
    'v2/package.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/package.json'),
    'v2/protocol.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/protocol.mjs'),
    'v2/request.schema.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/request.schema.json'),
    'v2/response.schema.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/response.schema.json'),
    'v2/runtime.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/runtime.mjs'),
    'v2/test/authority-fixtures.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/test/authority-fixtures.py'),
    'v2/test/protocol.test.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/test/protocol.test.mjs'),
    'v2/test/runtime.test.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/test/runtime.test.mjs'),
    'v2/test/transport.test.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/test/transport.test.mjs'),
    'v2/transport.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/transport.mjs'),
    'worker/release-manifest.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-budget-v12-20261129/release-manifest.json'),
    'worker/src/camp-buffer-priority.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-budget-v12-20261129/src/camp-buffer-priority.mjs'),
}
REVIEWED_DEPENDENCY_RELEASE = {'claimRoot': '/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/camp-oauth-transport-v1',
 'currentSha256': {'installation/source-installed.json': '894887fb2e1b7a79114ca2629ae859ea7360967ed70644824ba2bb020c44d5f9',
                   'v2/authority.py': '8671c41753c395d56ef757ef79a2b63787d89b09074779d1d6e8707479f92840',
                   'v2/contract.json': '42250f1fea9b700a5efdfa834405a513f23799e789d4fdb5e6ae0858d300ff2f',
                   'v2/deadline.mjs': '9487266ddc7c98ddfc62c0d9860fb3c8b48406787a78de41d5cc36ae26feb457',
                   'v2/error-catalog.json': '173f54d16b824a6aaead05ac4a70e6b0adca09ec391de446781f62b4c3475078',
                   'v2/execute-camp-buffer.mjs': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
                   'v2/execution-policy-v1.json': 'befd42675aa5adbc6bb9836225cd8f8f8e1a5dc58e27c017f9730c63eeeb0f9c',
                   'v2/fixture-request.json': '38bf4f7317d77412153e7fbbb3b77ca4aec2796c7f398f44d08d569f972ae126',
                   'v2/fixture-response.json': '54d987bc9ab465bf4cf5ee90d8e642eba05c131767179629ac6cb7f24ae32aba',
                   'v2/package.json': '340e25faf3a558f2b9228f0ffd5c9ede8e6560a08f1d9cba29e69e4c6acf4a09',
                   'v2/protocol.mjs': 'ad24ffa44a4c7bb45189dd5b6430283112ecadc02deeea358c34a3a6b24f8674',
                   'v2/request.schema.json': '960415267d56769c0727702841763e3ff55958ba7de196ca7ff9ecf549762b66',
                   'v2/response.schema.json': '6ef17f56dbb8e324870306ae784746710189e9c5adde15f44fce1f73eecbdc87',
                   'v2/runtime.mjs': 'efaba214e00ff2a769017e885928a0abaa358e0551c71989c6c4c125f4bfb7f4',
                   'v2/test/authority-fixtures.py': 'e5d1ebac2d64ec677e5326ac6d26e09e6f360bc6f1bd0baa29b52a26d8819ccf',
                   'v2/test/protocol.test.mjs': 'a3ad4a7fa91698ece8888024d127440be2f88947a68bc10b5d057334003f131b',
                   'v2/test/runtime.test.mjs': 'abb0441dbf417c9b3de53bb16e52a8e4457fd63211a8711b2fa22546ebc85a9b',
                   'v2/test/transport.test.mjs': 'e760167f86b8166d7c2dd3dd3a4bc17bfc5465156a351af267dc3b6ab8362619',
                   'v2/transport.mjs': 'cda60e3b8d4016b27f334ae000cf42042b2db38459b49762aa765a0dc27c9cb2',
                   'worker/release-manifest.json': '2d0fd3fd116b0374c4d8bf867f4fd63ea9e3fd67d087410aa3b167cd3ed8e2dc',
                   'worker/src/camp-buffer-priority.mjs': 'edd6c89655b87cca555ed18195521a72c385407b6d90d231b598a4b6ea702491'},
 'entrypoint': 'v2/execute-camp-buffer.mjs',
 'operationNamespace': 'camp-buffer:v1',
 'previousSha256': {'v1/execute-camp-buffer.mjs': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
                    'v1/runtime.mjs': '594e06b8ce3580b9a3c29b69f23e7d8becfe793fc92bcaf16300abade1ea305f',
                    'v1/transport.mjs': 'cda60e3b8d4016b27f334ae000cf42042b2db38459b49762aa765a0dc27c9cb2'},
 'reviewId': 'buffer-budget-v12-20261129',
 'schemaVersion': 1}
REVIEWED_OWNER_FREEZE_RECEIPT_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v12-cutover-20261129/camp-owner-oauth-release-freeze-v2.json')
REVIEWED_OWNER_FREEZE_RECEIPT_SHA256 = 'e39f88c234e497340e20193845142aea6ed0a66bb161d4b4915fe5658dc9b78e'
REVIEWED_PRIORITY_STATUS_CONTRACT = {'ownerReleaseSha256': '165710646cb70f741d74aab48a3baf11a6a06cca8220003d9a3989b60a6a9b0e',
 'predicateId': 'camp-buffer-priority-v1',
 'predicateSha256': 'edd6c89655b87cca555ed18195521a72c385407b6d90d231b598a4b6ea702491',
 'schemaVersion': 1}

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


def _release_configuration(*, require_selected_entrypoint=True):
    configured = (REVIEWED_DEPENDENCY_PATHS, REVIEWED_DEPENDENCY_RELEASE,
                  REVIEWED_OWNER_FREEZE_RECEIPT_PATH, REVIEWED_OWNER_FREEZE_RECEIPT_SHA256)
    if all(value is None for value in configured):
        return None
    _require(isinstance(REVIEWED_DEPENDENCY_PATHS, dict)
             and isinstance(REVIEWED_DEPENDENCY_RELEASE, dict)
             and isinstance(REVIEWED_OWNER_FREEZE_RECEIPT_PATH, Path)
             and REVIEWED_OWNER_FREEZE_RECEIPT_PATH.is_absolute()
             and isinstance(REVIEWED_OWNER_FREEZE_RECEIPT_SHA256, str)
             and re.fullmatch(r"[a-f0-9]{64}", REVIEWED_OWNER_FREEZE_RECEIPT_SHA256),
             "owner_release_review")
    paths, release = REVIEWED_DEPENDENCY_PATHS, REVIEWED_DEPENDENCY_RELEASE
    _require(len(paths) >= 4 and all(isinstance(name, str)
             and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", name)
             and isinstance(path, Path) and path.is_absolute()
             for name, path in paths.items()), "owner_release_review")
    try:
        root = OWNER_ROOT.resolve(strict=False)
        resolved = {name: path.resolve(strict=False) for name, path in paths.items()}
        _require(len(set(resolved.values())) == len(paths)
                 and all(path.is_relative_to(root) for path in resolved.values()),
                 "owner_release_paths")
    except (OSError, RuntimeError, ValueError):
        raise ValueError("buffer_preflight_reconciliation_owner_release_paths") from None
    fields = {"schemaVersion", "reviewId", "entrypoint", "operationNamespace", "claimRoot",
              "previousSha256", "currentSha256"}
    previous, current = release.get("previousSha256"), release.get("currentSha256")
    _require(set(release) == fields and release.get("schemaVersion") == 1
             and isinstance(release.get("reviewId"), str)
             and re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", release["reviewId"])
             and isinstance(release.get("entrypoint"), str)
             and release.get("operationNamespace") == "camp-buffer:v1"
             and release.get("claimRoot") == str(CLAIM_ROOT)
             and isinstance(previous, dict) and isinstance(current, dict)
             and previous and current and set(previous) | set(current) == set(paths)
             and set(previous) & set(current) == set()
             and release["entrypoint"] in current
             and all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)
                     for value in [*previous.values(), *current.values()]),
             "owner_release_review")
    if require_selected_entrypoint:
        _require(OWNER_ENTRYPOINT.resolve(strict=False) == resolved[release["entrypoint"]],
                 "owner_entrypoint_not_selected")
    try:
        receipt_path = REVIEWED_OWNER_FREEZE_RECEIPT_PATH.resolve(strict=False)
        _require(receipt_path.is_relative_to(root), "owner_freeze_receipt_path")
    except (OSError, RuntimeError, ValueError):
        raise ValueError("buffer_preflight_reconciliation_owner_freeze_receipt_path") from None
    raw, receipt = _read(REVIEWED_OWNER_FREEZE_RECEIPT_PATH)
    _require(hashlib.sha256(raw).hexdigest() == REVIEWED_OWNER_FREEZE_RECEIPT_SHA256,
             "owner_freeze_receipt_changed")
    expected_receipt = {"schemaVersion": 1, "kind": OWNER_FREEZE_KIND,
                        "ownerInstruction": {
                            "reference": SUCCESSOR_OWNER_INSTRUCTION,
                            "sha256": SUCCESSOR_OWNER_INSTRUCTION_SHA256},
                        "paths": {name: str(path) for name, path in paths.items()},
                        "release": release}
    _require(receipt == expected_receipt, "owner_freeze_receipt_invalid")
    return paths, json.loads(canonical(release))


def _release_hashes(paths, release):
    expected = {**release["previousSha256"], **release["currentSha256"]}
    actual = {name: hashlib.sha256(_bytes(paths[name])).hexdigest() for name in expected}
    _require(actual == expected, "owner_dependency_changed")
    return actual


def _operation(job_id, revision, request_id):
    case = fingerprint([job_id, revision, request_id])
    return f"camp-buffer:v1:{case}:1:dedup:preflight"


def _priority_rows(operations, now_ms):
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
    if operations:
        for path in CLAIM_ROOT.glob("*.claim.json"):
            _, value = _read(path)
            _require(value.get("operationId") not in operations, "owner_claim_exists")
    return rows


def _owner_state(operations, now_ms):
    rows = _priority_rows(operations, now_ms)
    _require(rows, "owner_priority_missing")
    return {"activePrioritySha256": fingerprint([list(row) for row in rows]),
            "activePriorityCount": len(rows), "operations": operations,
            "codeSha256": _code_hashes()}


def _priority_status_readiness(status, now):
    expected = REVIEWED_PRIORITY_STATUS_CONTRACT
    if expected is None:
        return None
    wait = {"ready": False, "reason": "buffer_owner_priority_status_wait"}
    expected_fields = {"schemaVersion", "predicateId", "predicateSha256",
                       "ownerReleaseSha256"}
    if (not isinstance(expected, dict) or set(expected) != expected_fields
            or type(expected.get("schemaVersion")) is not int
            or expected.get("schemaVersion") != 1
            or not isinstance(expected.get("predicateId"), str)
            or re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", expected["predicateId"]) is None
            or any(not isinstance(expected.get(key), str)
                   or re.fullmatch(r"[a-f0-9]{64}", expected[key]) is None
                   for key in ("predicateSha256", "ownerReleaseSha256"))):
        return wait
    value = status.get("campBufferPriority")
    fields = expected_fields | {"observedAt", "state", "expiresAt"}
    if (not isinstance(value, dict) or set(value) != fields
            or type(value.get("schemaVersion")) is not int
            or any(value.get(key) != expected[key] for key in expected_fields)
            or value.get("observedAt") != status.get("updatedAt")
            or value.get("state") not in ("clear", "blocked", "unavailable")):
        return wait
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return wait
    try:
        observed = datetime.fromisoformat(value["observedAt"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(value["expiresAt"].replace("Z", "+00:00"))
        current = now.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError):
        return wait
    if (observed.utcoffset() != timedelta(0) or expires.utcoffset() != timedelta(0)
            or not timedelta(0) < expires - observed <= timedelta(seconds=90)
            or not observed <= current < expires):
        return wait
    if value["state"] == "blocked":
        return {"ready": False, "reason": "buffer_owner_priority_work"}
    if value["state"] != "clear":
        return wait
    return {"ready": True}


def _status_readiness(now, graphql_calls=8):
    _require(type(graphql_calls) is int and 1 <= graphql_calls <= 8, "readiness_calls")
    try:
        _, status = _read(STATUS_PATH)
    except (OSError, TypeError, ValueError):
        if REVIEWED_PRIORITY_STATUS_CONTRACT is not None:
            return {"ready": False, "reason": "buffer_owner_priority_status_wait"}
        raise
    if REVIEWED_PRIORITY_STATUS_CONTRACT is not None:
        if not isinstance(status, dict) or not isinstance(status.get("bufferGovernor"), dict):
            return {"ready": False, "reason": "buffer_owner_priority_status_wait"}
        governor = status["bufferGovernor"]
        auth = governor.get("auth")
    else:
        governor = status.get("bufferGovernor")
        auth = (status.get("bufferGovernor") or {}).get("auth")
    try:
        observed = datetime.fromisoformat(status["updatedAt"].replace("Z", "+00:00"))
        age = now.astimezone(timezone.utc) - observed
    except (AttributeError, KeyError, TypeError, ValueError):
        return {"ready": False, "reason": "buffer_owner_status_invalid"}
    if not (timedelta(0) <= age <= timedelta(seconds=180)):
        return {"ready": False, "reason": "buffer_owner_status_stale"}
    priority = _priority_status_readiness(status, now)
    if priority is not None and priority.get("ready") is not True:
        return priority
    refresh = auth.get("refreshRequired") if isinstance(auth, dict) else None
    if REVIEWED_PRIORITY_STATUS_CONTRACT is not None:
        if type(refresh) is not bool:
            return {"ready": False, "reason": "buffer_owner_status_unready"}
        try:
            expires = datetime.fromisoformat(auth["expiresAt"].replace("Z", "+00:00"))
            current = now.astimezone(timezone.utc)
        except (AttributeError, KeyError, TypeError, ValueError):
            return {"ready": False, "reason": "buffer_owner_status_unready"}
        if expires.utcoffset() != timedelta(0):
            return {"ready": False, "reason": "buffer_owner_status_unready"}
        refresh_cost = 1 if refresh or current >= expires - timedelta(seconds=60) else 0
    else:
        refresh_cost = 0 if refresh is False else 1
    minimum = graphql_calls + refresh_cost
    if not (status.get("connected") is True and status.get("schedulingEnabled") is True
            and isinstance(governor, dict) and governor.get("state") == "active"
            and governor.get("canSpend") is True and isinstance(auth, dict)
            and auth.get("state") == "ready" and type(governor.get("available")) is int):
        return {"ready": False, "reason": "buffer_owner_status_unready"}
    if governor["available"] < minimum:
        return {"ready": False, "reason": "buffer_owner_headroom_wait",
                "available": governor["available"], "required": minimum}
    return {"ready": True}


def initial_readiness(now):
    """Read-only owner gate before a new publication marker or reservation exists."""
    if REVIEWED_PRIORITY_STATUS_CONTRACT is not None:
        return _status_readiness(now, 8)
    rows = _priority_rows([], int(now.timestamp() * 1000))
    if rows:
        return {"ready": False, "reason": "buffer_owner_priority_work"}
    return _status_readiness(now)


def scheduled_readiness(now, graphql_calls):
    """Armed-only gate for a due scheduled readback; legacy v1 remains unchanged."""
    if REVIEWED_PRIORITY_STATUS_CONTRACT is None:
        return None
    if graphql_calls not in (1, 2):
        return {"ready": False, "reason": "buffer_owner_priority_status_wait"}
    return _status_readiness(now, graphql_calls)


def status_observed_after(value):
    """Require a Root snapshot produced after this Runtime's last Buffer attempt."""
    wait = {"ready": False, "reason": "buffer_owner_status_refresh_wait"}
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        return wait
    try:
        _, status = _read(STATUS_PATH)
        observed = datetime.fromisoformat(status["updatedAt"].replace("Z", "+00:00"))
    except (OSError, AttributeError, KeyError, TypeError, ValueError):
        return wait
    if observed.utcoffset() != timedelta(0) or observed <= value.astimezone(timezone.utc):
        return wait
    return {"ready": True}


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


def _successor_grant(value):
    grant = _grant(value)
    _require(grant["instructionReference"] == SUCCESSOR_OWNER_INSTRUCTION
             and grant["instructionSha256"] == SUCCESSOR_OWNER_INSTRUCTION_SHA256,
             "successor_owner_grant")
    return grant


def _authorization(runtime):
    path = runtime.root / "buffer-preflight-reconciliation/authorization.json"
    raw, manifest = _read(path)
    _require(manifest.get("schemaVersion") == 1 and manifest.get("kind") == KIND
             and manifest.get("scope") == SCOPE
             and set(manifest.get("markers") or {}) == set(TARGETS)
             and manifest.get("holds") == sorted(HOLDS), "authorization")
    return raw, manifest


def _exact_marker(runtime, job_id, bound, *, require_no_claim):
    job = runtime.ledger.get_job(job_id)
    social, approval = job.get("social") or {}, (job.get("social") or {}).get("approval") or {}
    owner_id = ((runtime.config.get("slack") or {}).get("user_id")
                if isinstance(getattr(runtime, "config", None), dict) else None)
    _require(job.get("stage") == "social_approved"
             and social.get("revision") == TARGETS[job_id] == bound.get("revision")
             and fingerprint(social.get("proposal")) == bound["revision"]
             and approval.get("action") == "approved"
             and approval.get("revision") == bound["revision"]
             and isinstance(owner_id, str) and owner_id
             and approval.get("user_id") == owner_id
             and isinstance(approval.get("request_id"), str), "successor_job_state")
    marker_path = runtime.root / "buffer-publications" / (bound["revision"] + ".json")
    raw, marker = _read(marker_path)
    archive_path = (runtime.root / "buffer-preflight-reconciliation" /
                    (job_id + "-original-marker.json"))
    archived = _bytes(archive_path)
    receipts = marker.get("ownerTransportReceipts")
    _require(raw == archived and hashlib.sha256(raw).hexdigest() == bound.get("sha256")
             and len(raw) == bound.get("bytes")
             and marker.get("phase") == "dedup" and marker.get("bufferRequests") == 1
             and marker.get("jobId") == job_id
             and marker.get("approvalRequestId") == approval.get("request_id")
             and marker.get("revision") == marker.get("proposalFingerprint") == bound["revision"]
             and marker.get("pending") is None and marker.get("postId") is None
             and isinstance(receipts, list) and len(receipts) == 1
             and receipts[0].get("ordinal") == 1 and receipts[0].get("method") == "preflight"
             and receipts[0].get("outcome") == "unknown" and receipts[0].get("receipt") is None,
             "successor_marker_archive")
    claim = (runtime.root / "buffer-preflight-reconciliation" /
             (job_id + "-resume-claim.json"))
    if require_no_claim:
        _require(not claim.exists() and not claim.is_symlink(), "successor_resume_claim_exists")
    return {"revision": bound["revision"], "markerSha256": bound["sha256"],
            "archiveSha256": hashlib.sha256(archived).hexdigest(),
            "approvalRequestId": approval["request_id"]}


def _no_owner_effects(operations):
    _require(GOVERNOR_DB.is_file() and not GOVERNOR_DB.is_symlink(), "owner_state")
    uri = "file:" + str(GOVERNOR_DB) + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        for operation in operations:
            _require(db.execute("SELECT 1 FROM buffer_requests WHERE operation_id=?",
                                (operation,)).fetchone() is None, "owner_operation_exists")
    for path in CLAIM_ROOT.glob("*.claim.json"):
        _, value = _read(path)
        _require(value.get("operationId") not in operations, "owner_claim_exists")


def prepare_successor(runtime, owner_grant):
    grant = _successor_grant(owner_grant)
    configured = _release_configuration()
    _require(configured is not None, "owner_release_review_missing")
    paths, release = configured
    old_raw, old = _authorization(runtime)
    _require((old.get("ownerEvidence") or {}).get("codeSha256") == _code_hashes(),
             "old_owner_code_changed")
    old_code = old["ownerEvidence"]["codeSha256"]
    for path in (*CODE_PATHS, V1_ENTRYPOINT):
        matches = [name for name, value in paths.items() if value.resolve(strict=False)
                   == path.resolve(strict=False)]
        _require(len(matches) == 1 and matches[0] in release["previousSha256"],
                 "old_owner_release_unbound")
        if path in CODE_PATHS:
            _require(release["previousSha256"][matches[0]] == old_code[path.name],
                     "old_owner_release_unbound")
    _release_hashes(paths, release)
    operations = old["ownerEvidence"].get("operations")
    _require(isinstance(operations, list) and len(operations) == len(TARGETS)
             and len(set(operations)) == len(operations), "authorization")
    markers = {job_id: _exact_marker(runtime, job_id, old["markers"][job_id],
                                     require_no_claim=True)
               for job_id in TARGETS}
    expected_operations = [_operation(job_id, TARGETS[job_id], markers[job_id]["approvalRequestId"])
                           for job_id in TARGETS]
    _require(operations == expected_operations, "authorization")
    _no_owner_effects(operations)
    return {"schemaVersion": 2, "kind": SUCCESSOR_KIND, "scope": SUCCESSOR_SCOPE,
            "previousAuthorizationSha256": hashlib.sha256(old_raw).hexdigest(),
            "ownerGrantSha256": fingerprint(grant),
            "ownerInstructionReference": SUCCESSOR_OWNER_INSTRUCTION,
            "ownerFreezeReceiptSha256": REVIEWED_OWNER_FREEZE_RECEIPT_SHA256,
            "markers": markers, "operations": operations, "release": release}


def apply_successor(runtime, manifest, owner_grant):
    _require(manifest == prepare_successor(runtime, owner_grant), "successor_state_drift")
    path = runtime.root / "buffer-preflight-reconciliation" / SUCCESSOR_NAME
    _write_once(path, canonical(manifest).encode())
    return manifest


def _readiness_authorization(runtime, job, old_raw, old):
    from buffer_release_followup import followup_enabled, readiness_authorization
    from buffer_release_transition import (
        readiness_authorization as transition_readiness_authorization,
        transition_enabled,
    )
    followup = followup_enabled()
    transition = transition_enabled()
    configured = _release_configuration(
        require_selected_entrypoint=not (followup or transition))
    if configured is None:
        _require((old.get("ownerEvidence") or {}).get("codeSha256") == _code_hashes(),
                 "owner_code_changed")
        return old
    paths, release = configured
    path = runtime.root / "buffer-preflight-reconciliation" / SUCCESSOR_NAME
    _require(path.is_file(), "owner_successor_missing")
    successor_raw, successor = _read(path)
    fields = {"schemaVersion", "kind", "scope", "previousAuthorizationSha256",
              "ownerGrantSha256", "ownerInstructionReference", "ownerFreezeReceiptSha256",
              "markers", "operations", "release"}
    _require(set(successor) == fields and successor.get("schemaVersion") == 2
             and successor.get("kind") == SUCCESSOR_KIND
             and successor.get("scope") == SUCCESSOR_SCOPE
             and successor.get("previousAuthorizationSha256") == hashlib.sha256(old_raw).hexdigest()
             and isinstance(successor.get("ownerGrantSha256"), str)
             and re.fullmatch(r"[a-f0-9]{64}", successor["ownerGrantSha256"])
             and successor.get("ownerInstructionReference") == SUCCESSOR_OWNER_INSTRUCTION
             and successor.get("ownerFreezeReceiptSha256") == REVIEWED_OWNER_FREEZE_RECEIPT_SHA256
             and successor.get("release") == release
             and successor.get("operations") == (old.get("ownerEvidence") or {}).get("operations")
             and set(successor.get("markers") or {}) == set(TARGETS),
             "successor_authorization")
    _release_hashes(paths, release)
    bound = old["markers"][job["id"]]
    _require(successor["markers"][job["id"]]
             == _exact_marker(runtime, job["id"], bound, require_no_claim=False),
             "successor_authorization")
    if transition:
        return transition_readiness_authorization(
            runtime, job, old_raw, old, successor_raw, successor)
    if followup:
        return readiness_authorization(
            runtime, job, old_raw, old, successor_raw, successor)
    return successor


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
    old_raw, manifest = _authorization(runtime)
    authorization = _readiness_authorization(runtime, job, old_raw, manifest)
    bound = manifest["markers"][job["id"]]
    raw = (runtime.root / "buffer-publications" / (bound["revision"] + ".json")).read_bytes()
    archived = (runtime.root / "buffer-preflight-reconciliation" /
                (job["id"] + "-original-marker.json")).read_bytes()
    _require(raw == archived and hashlib.sha256(raw).hexdigest() == bound["sha256"],
             "marker_changed")
    operations = manifest["ownerEvidence"]["operations"]
    from buffer_release_followup import followup_enabled
    if followup_enabled():
        pass
    elif REVIEWED_PRIORITY_STATUS_CONTRACT is None:
        try:
            _owner_state(operations, int(now.timestamp() * 1000))
        except ValueError as error:
            if str(error) == "buffer_preflight_reconciliation_owner_priority_missing":
                pass
            else:
                raise
        else:
            return {"ready": False, "reason": "buffer_owner_priority_work"}
    else:
        _no_owner_effects(operations)
    status = _status_readiness(now, 8)
    if status.get("ready") is not True:
        return status
    return {"ready": True, "manifestSha256": fingerprint(authorization)}


def admission_eligibility(runtime, job):
    """Validate immutable exact-two authority without testing shared headroom."""
    _require(TARGETS.get(job.get("id")) == (job.get("social") or {}).get("revision"),
             "target")
    old_raw, manifest = _authorization(runtime)
    authorization = _readiness_authorization(runtime, job, old_raw, manifest)
    bound = manifest["markers"][job["id"]]
    raw = (runtime.root / "buffer-publications" / (bound["revision"] + ".json")).read_bytes()
    archived = (runtime.root / "buffer-preflight-reconciliation" /
                (job["id"] + "-original-marker.json")).read_bytes()
    _require(raw == archived and hashlib.sha256(raw).hexdigest() == bound["sha256"],
             "marker_changed")
    operations = (manifest.get("ownerEvidence") or {}).get("operations")
    _require(isinstance(operations, list) and len(operations) == len(TARGETS),
             "authorization")
    operation = operations[list(TARGETS).index(job["id"])]
    _require(operation == _operation(job["id"], TARGETS[job["id"]],
                                     ((job.get("social") or {}).get("approval") or {})
                                     .get("request_id")), "authorization")
    _no_owner_effects([operation])
    return {"eligible": True, "manifestSha256": fingerprint(authorization)}


def claim(runtime, job, ready):
    _require(ready.get("ready") is True, "not_ready")
    from buffer_release_followup import claim_authorization, followup_enabled
    from buffer_release_transition import (
        claim_authorization as transition_claim_authorization,
        transition_enabled,
    )
    if transition_enabled():
        _require(ready.get("manifestSha256")
                 == fingerprint(transition_claim_authorization(runtime, job)),
                 "claim_authorization")
    elif followup_enabled():
        _require(ready.get("manifestSha256")
                 == fingerprint(claim_authorization(runtime, job)),
                 "claim_authorization")
    path = runtime.root / "buffer-preflight-reconciliation" / (job["id"] + "-resume-claim.json")
    value = {"schemaVersion": 1, "kind": KIND, "jobId": job["id"],
             "revision": TARGETS[job["id"]], "manifestSha256": ready["manifestSha256"]}
    _write_once(path, canonical(value).encode())
    return value
