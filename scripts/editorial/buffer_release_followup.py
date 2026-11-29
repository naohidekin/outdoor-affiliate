"""Finite immutable authorization for one reviewed owner release after v2."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

import buffer_preflight_reconciliation as base
from ledger import canonical, fingerprint


FOLLOWUP_KIND = "known_owner_transport_release_followup_v3"
FOLLOWUP_SCOPE = "exact_two_revision_owner_transport_release_followup_v3"
FOLLOWUP_GRANT_KIND = "camp_buffer_release_followup_v3_owner_grant"
FOLLOWUP_GRANT_SCOPE = "exact_two_revision_release_and_main_source_rebinding"
FOLLOWUP_NAME = "authorization-successor-v3.json"
MAIN_SOURCE_RECEIPT_NAME = "main-source-receipt-v1.json"
MAIN_SOURCE_MANIFEST_KIND = "camp_main_buffer_runtime_source_manifest_v1"
MAIN_SOURCE_RECEIPT_KIND = "camp_main_buffer_runtime_source_receipt_v1"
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
REVIEWED_FOLLOWUP_DEPENDENCY_PATHS = base.REVIEWED_DEPENDENCY_PATHS
REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE = base.REVIEWED_DEPENDENCY_RELEASE
REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v12-current-followup-20261130-v1/camp-owner-oauth-release-freeze-v3.json')
REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256 = '40d89ef2a9ce8fe2ad86be28fdf2f583db53521fdc94fb44ac6111f1423e28a1'
REVIEWED_FOLLOWUP_ENTRYPOINT = base.OWNER_ENTRYPOINT
REVIEWED_MAIN_SOURCE_MANIFEST_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/Library/Application Support/CampGearLabCodex/editorial/buffer-preflight-reconciliation/main-source-manifest-v1.json')

MAIN_SOURCE_REQUIRED_PATHS = frozenset({
    "package-lock.json",
    "scripts/editorial/buffer_admission_client.py",
    "scripts/editorial/buffer_owner_oauth_client.py",
    "scripts/editorial/buffer_preflight_reconciliation.py",
    "scripts/editorial/buffer_publisher.py",
    "scripts/editorial/buffer_release_followup.py",
    "scripts/editorial/runtime.py",
})
MAX_MAIN_SOURCE_BYTES = 2 * 1024 * 1024
GIT = "/usr/bin/git"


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
        REVIEWED_MAIN_SOURCE_MANIFEST_PATH,
    ))


def _expected_owner_grant():
    return {"schemaVersion": 1, "kind": FOLLOWUP_GRANT_KIND,
            "scope": FOLLOWUP_GRANT_SCOPE,
            "instructionReference": FOLLOWUP_OWNER_INSTRUCTION,
            "instructionSha256": FOLLOWUP_OWNER_INSTRUCTION_SHA256}


def _owner_grant(value):
    fields = {"schemaVersion", "kind", "scope", "instructionReference",
              "instructionSha256"}
    _require(isinstance(value, dict) and set(value) == fields
             and type(value.get("schemaVersion")) is int
             and value.get("schemaVersion") == 1
             and all(isinstance(value.get(name), str) for name in fields - {"schemaVersion"}),
             "owner_grant")
    grant = json.loads(canonical(value))
    _require(grant == _expected_owner_grant(), "owner_grant")
    return grant


def _current_deploy_commit(repository_root):
    try:
        result = subprocess.run(
            [GIT, "-C", str(repository_root), "rev-parse", "--verify", "HEAD"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=False,
            env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/var/empty",
                 "LANG": "C", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        raise ValueError("buffer_release_followup_main_source_commit") from None
    value = result.stdout.decode("ascii", "strict").strip() if result.returncode == 0 else ""
    _require(re.fullmatch(r"[a-f0-9]{40}", value), "main_source_commit")
    return value


def _main_source_bindings(runtime):
    import buffer_admission_client as admission
    import buffer_owner_oauth_client as owner_client
    admission_configuration = {
        "ENTRYPOINT": admission.ENTRYPOINT,
        "REVIEWED_DEPENDENCY_ENTRYPOINT": admission.REVIEWED_DEPENDENCY_ENTRYPOINT,
        "REVIEWED_CONTROL_SOURCE_PATH": admission.REVIEWED_CONTROL_SOURCE_PATH,
        "REVIEWED_CONTROL_SOURCE_SHA256": admission.REVIEWED_CONTROL_SOURCE_SHA256,
        "REVIEWED_SOURCE_PATHS": admission.REVIEWED_SOURCE_PATHS,
        "REVIEWED_SOURCE_CURRENT_SHA256": admission.REVIEWED_SOURCE_CURRENT_SHA256,
        "REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT":
            owner_client.REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT,
        "REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS":
            owner_client.REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS,
        "REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256":
            owner_client.REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256,
    }
    settings = runtime.config.get("buffer")
    _require(isinstance(settings, dict)
             and settings.get("initialSnapshotEnabled", False) is False
             and all(value is None for value in admission_configuration.values())
             and len(base.TARGETS) == 2,
             "main_source_binding")
    return {"admissionConfiguration": admission_configuration,
            "initialSnapshotEnabled": False,
            "previousSuccessorSha256": EXPECTED_V2_AUTHORIZATION_SHA256,
            "targets": json.loads(canonical(base.TARGETS))}


def _source_bytes(path):
    try:
        info = path.stat()
        _require(path.is_file() and not path.is_symlink()
                 and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                 and not stat.S_IMODE(info.st_mode) & 0o022
                 and info.st_size <= MAX_MAIN_SOURCE_BYTES,
                 "main_source_path")
        raw = path.read_bytes()
    except OSError:
        raise ValueError("buffer_release_followup_main_source_path") from None
    _require(len(raw) <= MAX_MAIN_SOURCE_BYTES, "main_source_path")
    return raw


def _main_source_manifest(runtime):
    path = REVIEWED_MAIN_SOURCE_MANIFEST_PATH
    _require(isinstance(path, Path) and path.is_absolute(), "main_source_manifest")
    raw = base._bytes(path)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_release_followup_main_source_manifest") from None
    fields = {"schemaVersion", "kind", "repositoryRoot", "deployCommit",
              "sourcePaths", "sourceSha256", "configSha256", "bindings"}
    sources = value.get("sourcePaths")
    hashes = value.get("sourceSha256")
    try:
        repository = Path(value.get("repositoryRoot"))
    except TypeError:
        repository = Path()
    _require(set(value) == fields and type(value.get("schemaVersion")) is int
             and value.get("schemaVersion") == 1
             and value.get("kind") == MAIN_SOURCE_MANIFEST_KIND
             and repository.is_absolute() and repository.is_dir()
             and not repository.is_symlink()
             and isinstance(value.get("deployCommit"), str)
             and re.fullmatch(r"[a-f0-9]{40}", value["deployCommit"])
             and isinstance(sources, dict) and isinstance(hashes, dict)
             and set(sources) == set(hashes)
             and MAIN_SOURCE_REQUIRED_PATHS.issubset(sources)
             and isinstance(value.get("configSha256"), str)
             and re.fullmatch(r"[a-f0-9]{64}", value["configSha256"]),
             "main_source_manifest")
    resolved = {}
    for name, source in sources.items():
        _require(isinstance(name, str) and not name.startswith("/")
                 and ".." not in Path(name).parts
                 and isinstance(source, str) and Path(source).is_absolute()
                 and isinstance(hashes[name], str)
                 and re.fullmatch(r"[a-f0-9]{64}", hashes[name]),
                 "main_source_manifest")
        _require(not Path(source).is_symlink(), "main_source_path")
        expected = (repository / name).resolve(strict=False)
        actual = Path(source).resolve(strict=False)
        _require(actual == expected and actual.is_relative_to(repository.resolve(strict=False)),
                 "main_source_path")
        resolved[name] = actual
    _require(len(set(resolved.values())) == len(resolved), "main_source_path")
    actual_hashes = {name: hashlib.sha256(_source_bytes(source)).hexdigest()
                     for name, source in resolved.items()}
    _require(actual_hashes == hashes, "main_source_changed")
    _require(_current_deploy_commit(repository) == value["deployCommit"],
             "main_source_commit")
    bindings = _main_source_bindings(runtime)
    _require(value.get("configSha256") == fingerprint(runtime.config)
             and value.get("bindings") == bindings,
             "main_source_binding")
    return raw, value, bindings


def _main_source_receipt_path(runtime):
    return (runtime.root / "buffer-preflight-reconciliation" /
            MAIN_SOURCE_RECEIPT_NAME)


def _prepare_main_source_receipt_unlocked(runtime):
    raw, manifest, bindings = _main_source_manifest(runtime)
    return {"schemaVersion": 1, "kind": MAIN_SOURCE_RECEIPT_KIND,
            "sourceManifestPath": str(REVIEWED_MAIN_SOURCE_MANIFEST_PATH),
            "sourceManifestSha256": hashlib.sha256(raw).hexdigest(),
            "deployCommit": manifest["deployCommit"],
            "configSha256": manifest["configSha256"],
            "bindings": bindings}


@contextmanager
def _runtime_flock(runtime):
    path = runtime.root / "runtime.flock"
    _require(not path.is_symlink(), "runtime_lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    stream = os.fdopen(fd, "a+")
    try:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("buffer_release_followup_runtime_lock") from None
        yield
    finally:
        try:
            fcntl.flock(stream, fcntl.LOCK_UN)
        finally:
            stream.close()


def prepare_main_source_receipt(runtime):
    """Operator-only read verification under the Runtime lease."""
    with _runtime_flock(runtime):
        return _prepare_main_source_receipt_unlocked(runtime)


def apply_main_source_receipt(runtime, receipt):
    """Write one immutable Main source receipt under the Runtime lease."""
    with _runtime_flock(runtime):
        expected = _prepare_main_source_receipt_unlocked(runtime)
        _require(receipt == expected, "main_source_state_drift")
        base._write_once(_main_source_receipt_path(runtime), canonical(receipt).encode())
        return receipt


def _main_source_receipt(runtime):
    expected = _prepare_main_source_receipt_unlocked(runtime)
    raw = base._bytes(_main_source_receipt_path(runtime))
    try:
        receipt = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_release_followup_main_source_receipt") from None
    _require(raw == canonical(receipt).encode() and receipt == expected,
             "main_source_receipt")
    return raw, receipt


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
    main_source_raw, _ = _main_source_receipt(runtime)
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
            "mainSourceReceiptSha256": hashlib.sha256(main_source_raw).hexdigest(),
            "markers": markers, "operations": operations, "release": release}


def apply_release_successor_v3(runtime, manifest, owner_grant):
    _require(manifest == prepare_release_successor_v3(runtime, owner_grant),
             "state_drift")
    path = runtime.root / "buffer-preflight-reconciliation" / FOLLOWUP_NAME
    base._write_once(path, canonical(manifest).encode())
    return manifest


def readiness_authorization(runtime, job, old_raw, old, v2_raw, v2):
    main_source_raw, _ = _main_source_receipt(runtime)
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
              "ownerFreezeReceiptSha256", "mainSourceReceiptSha256",
              "markers", "operations", "release"}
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
             and successor.get("mainSourceReceiptSha256")
             == hashlib.sha256(main_source_raw).hexdigest()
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
