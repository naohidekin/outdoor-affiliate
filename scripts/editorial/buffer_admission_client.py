"""Strict local-only advisory admission hint for approved Buffer work."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess


NODE = "/usr/local/bin/node"
NODE_ARGUMENTS = ("--disable-warning=ExperimentalWarning",
                  "--dns-result-order=ipv4first")
OWNER_HOME = "/Users/yuueikaiakabaneshounikakurinikku"
TIMEOUT_SECONDS = 10
TTL_SECONDS = 390
MAX_OUTPUT_BYTES = 4096
MAX_STDERR_BYTES = 4 * 1024
MAX_REVIEWED_SOURCE_BYTES = 1_000_000
EXPECTED_ENTRYPOINT = Path(
    "/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/"
    ".local/camp-fair-admission-v1/execute-camp-waiter.mjs")

# Armed only by a reviewed source change after the Root contract freezes.
ENTRYPOINT = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/execute-camp-waiter.mjs')
REVIEWED_DEPENDENCY_ENTRYPOINT = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/execute-camp-waiter.mjs')
REVIEWED_CONTROL_SOURCE_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/contracts/fair-admission-contract-v1.md')
REVIEWED_CONTROL_SOURCE_SHA256 = '240f92600605bb503b2a8566915e70dbf4c4b7ec10e269c49e91eaedfcf1d27a'
REVIEWED_SOURCE_PATHS = {
    'budgetProjection': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/buffer-budget-projection.mjs'),
    'control': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/contracts/fair-admission-contract-v1.md'),
    'entrypoint': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/execute-camp-waiter.mjs'),
    'fairAdmission': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-fair-admission.mjs'),
    'frozen_01': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/contracts/initial-snapshot-contract-v1.md'),
    'frozen_02': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/source-installed.json'),
    'frozen_03': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/execute-camp-buffer.mjs'),
    'frozen_04': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/runtime.mjs'),
    'frozen_05': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/transport.mjs'),
    'frozen_07': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/authority.py'),
    'frozen_08': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/camp-initial-read-proof.py'),
    'frozen_09': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/contract.json'),
    'frozen_10': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/deadline.mjs'),
    'frozen_11': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/error-catalog.json'),
    'frozen_12': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execute-camp-buffer.mjs'),
    'frozen_13': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execution-policy-v1.json'),
    'frozen_14': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/fixture-request.json'),
    'frozen_15': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/fixture-response.json'),
    'frozen_16': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/package.json'),
    'frozen_17': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/protocol.mjs'),
    'frozen_18': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/request.schema.json'),
    'frozen_19': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/response.schema.json'),
    'frozen_20': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/runtime.mjs'),
    'frozen_21': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/authority-fixtures.py'),
    'frozen_22': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/protocol.test.mjs'),
    'frozen_23': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/runtime.test.mjs'),
    'frozen_24': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/transport.test.mjs'),
    'frozen_25': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/transport.mjs'),
    'frozen_31': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/release-manifest.json'),
    'frozen_33': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/buffer-governor.mjs'),
    'initialReadProof': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/camp-initial-read-proof.py'),
    'ownerAuthority': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/authority.py'),
    'priority': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-buffer-priority.mjs'),
    'readHelper': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-waiter-binding.mjs'),
    'runtime': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-runtime.mjs'),
    'waiterAuthority': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-authority.py'),
    'waiterProductionSchedule': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-production-schedule.py'),
}
REVIEWED_SOURCE_CURRENT_SHA256 = {'budgetProjection': '025f72a3173755061dcadc13afcfd41c145284f9228637953fe1d22aac43fdc8',
 'control': '240f92600605bb503b2a8566915e70dbf4c4b7ec10e269c49e91eaedfcf1d27a',
 'entrypoint': '55264f38c347155cc7e02114a5c57906f9bbf428a8b9a0520ce9bb6aa1da3483',
 'fairAdmission': '8aeadaf122acd10bfd41cf54454d4ccf11c74fd9a7dad75a88124a0527b574c2',
 'frozen_01': 'cbecdacb6576218f744c0dd8a82e9b2ea4002d9adea1a80ec1b3bf853912e8fe',
 'frozen_02': '598591a6e38377af8126c157e12635afa68f35ccc9cac337215378db5867f66e',
 'frozen_03': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
 'frozen_04': '594e06b8ce3580b9a3c29b69f23e7d8becfe793fc92bcaf16300abade1ea305f',
 'frozen_05': 'cda60e3b8d4016b27f334ae000cf42042b2db38459b49762aa765a0dc27c9cb2',
 'frozen_07': 'cfb974b6a7bce31ca699c735520629957a162fbbf375cb8c31cd9ca4a30590c4',
 'frozen_08': '3b9e922157e3eed866cbc11aba3af1e8d73a7aa2a4633c78a71d1580836dc10c',
 'frozen_09': '22005d861e00966c5371160b3bb5a7850f60453214d90f8161c90a95759990cf',
 'frozen_10': '9487266ddc7c98ddfc62c0d9860fb3c8b48406787a78de41d5cc36ae26feb457',
 'frozen_11': '173f54d16b824a6aaead05ac4a70e6b0adca09ec391de446781f62b4c3475078',
 'frozen_12': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
 'frozen_13': 'befd42675aa5adbc6bb9836225cd8f8f8e1a5dc58e27c017f9730c63eeeb0f9c',
 'frozen_14': '38bf4f7317d77412153e7fbbb3b77ca4aec2796c7f398f44d08d569f972ae126',
 'frozen_15': '54d987bc9ab465bf4cf5ee90d8e642eba05c131767179629ac6cb7f24ae32aba',
 'frozen_16': '340e25faf3a558f2b9228f0ffd5c9ede8e6560a08f1d9cba29e69e4c6acf4a09',
 'frozen_17': 'fad25e597812360188c30d52b9c0530f0e8666cf19d7c50d8628f05dc895b335',
 'frozen_18': '438ef257851089a3fd90af8cfc714379640fe26cf8a8d3ba131ea312c2016b15',
 'frozen_19': '4ea36cc2b746f8a166b0b2e104262c4b88bd4a18615aa936e22eb54332e9113c',
 'frozen_20': '6900073fa30306e59134dcb48a952796f358a893dd5ad4512cf0c15325a24d20',
 'frozen_21': '9e37706b473c803c38971eceb7e3873a1ef6494c046bbafd36279e893a6a9fa9',
 'frozen_22': 'a3ad4a7fa91698ece8888024d127440be2f88947a68bc10b5d057334003f131b',
 'frozen_23': 'a64c1aaf4d79f1cb18b7fb35581dd83314342b9659861b9db39ea3f74bde3cdd',
 'frozen_24': 'f9f694e9e320e49e405f774eb7d4ced5fcc6ff0bea5db69078286f832ae68d23',
 'frozen_25': 'c285db271192d1004cbf70fbdea0bdbb58d453bbe0eac91a486d54664f1474c1',
 'frozen_31': '165710646cb70f741d74aab48a3baf11a6a06cca8220003d9a3989b60a6a9b0e',
 'frozen_33': '0b9d7b4add19dd94c3138f3daad67c8ae8592f9ccb19a457dd67b866a3e92552',
 'initialReadProof': '3b9e922157e3eed866cbc11aba3af1e8d73a7aa2a4633c78a71d1580836dc10c',
 'ownerAuthority': '8671c41753c395d56ef757ef79a2b63787d89b09074779d1d6e8707479f92840',
 'priority': 'edd6c89655b87cca555ed18195521a72c385407b6d90d231b598a4b6ea702491',
 'readHelper': '463530a0f5449dc5f1684f21131f90ae5311fcf3353c5da2a4bc65271326681b',
 'runtime': '72a5c06d9fa6f9696f0dfb1fbe1d54af1f397572f07f10866baa3d4d97ad4002',
 'waiterAuthority': '6aaafc0768c0017ad8be21c4dfc5047b8febb63b4e8a716288a4a840c3e04386',
 'waiterProductionSchedule': 'd441071b47932ad2672f1c7ad73b207e55b5fbc898db5eb5e2dc0b9c9f9ab5ba'}

_REQUEST_FIELDS = {"action", "case", "purpose", "graphqlCalls",
                   "observedAt", "expiresAt"}
_RESPONSE_FIELDS = {"status", "code", "observedAt", "expiresAt"}
_CASE_FIELDS = {"jobId", "revision", "approvalRequestId"}
_REQUIRED_SOURCE_NAMES = {
    "entrypoint", "runtime", "waiterAuthority", "ownerAuthority", "control",
    "readHelper", "fairAdmission", "budgetProjection", "priority",
}


def _valid_case(value):
    return (isinstance(value, dict) and set(value) == _CASE_FIELDS
            and isinstance(value.get("jobId"), str)
            and re.fullmatch(r"(?:article|revision)-[a-f0-9]{24}", value["jobId"])
            and isinstance(value.get("revision"), str)
            and re.fullmatch(r"[a-f0-9]{64}", value["revision"])
            and isinstance(value.get("approvalRequestId"), str)
            and re.fullmatch(r"camp-[a-f0-9]{24}", value["approvalRequestId"]))


def case_sha256(value):
    if not _valid_case(value):
        raise ValueError("buffer_admission_case_invalid")
    raw = json.dumps([value["jobId"], value["revision"], value["approvalRequestId"]],
                     ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _utc_milliseconds(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("buffer_admission_time_invalid")
    value = value.astimezone(timezone.utc)
    value = value.replace(microsecond=(value.microsecond // 1000) * 1000)
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _reviewed_bytes(path, *, entrypoint=False):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        mode = stat.S_IMODE(info.st_mode)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_size > MAX_REVIEWED_SOURCE_BYTES
                or (mode != 0o600 if entrypoint else mode & 0o022 != 0)):
            raise OSError("unsafe reviewed source")
        raw = stream.read(MAX_REVIEWED_SOURCE_BYTES + 1)
    if len(raw) > MAX_REVIEWED_SOURCE_BYTES:
        raise OSError("oversized reviewed source")
    return raw


def _entrypoint():
    configured = (ENTRYPOINT, REVIEWED_DEPENDENCY_ENTRYPOINT,
                  REVIEWED_CONTROL_SOURCE_PATH, REVIEWED_CONTROL_SOURCE_SHA256,
                  REVIEWED_SOURCE_PATHS, REVIEWED_SOURCE_CURRENT_SHA256)
    if all(value is None for value in configured):
        return None
    if (not isinstance(ENTRYPOINT, Path) or not ENTRYPOINT.is_absolute()
            or not isinstance(REVIEWED_DEPENDENCY_ENTRYPOINT, Path)
            or not REVIEWED_DEPENDENCY_ENTRYPOINT.is_absolute()
            or not isinstance(REVIEWED_CONTROL_SOURCE_PATH, Path)
            or not REVIEWED_CONTROL_SOURCE_PATH.is_absolute()
            or not isinstance(REVIEWED_CONTROL_SOURCE_SHA256, str)
            or re.fullmatch(r"[a-f0-9]{64}", REVIEWED_CONTROL_SOURCE_SHA256) is None
            or not isinstance(REVIEWED_SOURCE_PATHS, dict)
            or not isinstance(REVIEWED_SOURCE_CURRENT_SHA256, dict)
            or not _REQUIRED_SOURCE_NAMES.issubset(REVIEWED_SOURCE_PATHS)
            or set(REVIEWED_SOURCE_PATHS) != set(REVIEWED_SOURCE_CURRENT_SHA256)
            or any(not isinstance(name, str) or not name
                   or not isinstance(path, Path) or not path.is_absolute()
                   for name, path in REVIEWED_SOURCE_PATHS.items())
            or any(not isinstance(value, str)
                   or re.fullmatch(r"[a-f0-9]{64}", value) is None
                   for value in REVIEWED_SOURCE_CURRENT_SHA256.values())
            or ENTRYPOINT != EXPECTED_ENTRYPOINT
            or ENTRYPOINT != REVIEWED_DEPENDENCY_ENTRYPOINT):
        raise ValueError("buffer_admission_entrypoint_unreviewed")
    try:
        resolved = {name: path.resolve(strict=False)
                    for name, path in REVIEWED_SOURCE_PATHS.items()}
        root = Path(OWNER_HOME) / "x-auto-poster"
        valid_layout = (len(set(resolved.values())) == len(resolved)
                        and all(path.resolve(strict=True) == path
                                for path in REVIEWED_SOURCE_PATHS.values())
                        and all(path.is_relative_to(root.resolve(strict=False))
                                for path in resolved.values())
                        and sum(path == ENTRYPOINT
                                for path in REVIEWED_SOURCE_PATHS.values()) == 1
                        and sum(path == REVIEWED_CONTROL_SOURCE_PATH
                                for path in REVIEWED_SOURCE_PATHS.values()) == 1)
        actual = {}
        for name, path in REVIEWED_SOURCE_PATHS.items():
            is_entrypoint = path.resolve(strict=False) == ENTRYPOINT.resolve(strict=False)
            actual[name] = hashlib.sha256(
                _reviewed_bytes(path, entrypoint=is_entrypoint)).hexdigest()
        control_names = [name for name, path in REVIEWED_SOURCE_PATHS.items()
                         if path == REVIEWED_CONTROL_SOURCE_PATH]
        valid_control = (valid_layout and len(control_names) == 1
                         and actual == REVIEWED_SOURCE_CURRENT_SHA256
                         and REVIEWED_SOURCE_CURRENT_SHA256[control_names[0]]
                         == REVIEWED_CONTROL_SOURCE_SHA256)
    except OSError:
        valid_control = False
    if not valid_control:
        raise ValueError("buffer_admission_control_source_unreviewed")
    return ENTRYPOINT


class BufferAdmissionClient:
    """One fixed local process per hint operation; never retries or calls Buffer."""

    def __init__(self, *, clock=None):
        self.last_failure = None
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    @staticmethod
    def enabled():
        return _entrypoint() is not None

    def upsert(self, case, purpose, graphql_calls, now):
        return self._call("upsert", case, purpose, graphql_calls, now)

    def clear(self, case, purpose, graphql_calls, now):
        return self._call("clear", case, purpose, graphql_calls, now)

    def _wait(self, action, case, purpose, reason="buffer_admission_wait"):
        digest = None
        try:
            digest = case_sha256(case)
        except ValueError:
            pass
        self.last_failure = {"action": action, "caseSha256": digest,
                             "purpose": purpose, "reason": reason}
        return {"accepted": False, "reason": reason}

    def _call(self, action, case, purpose, graphql_calls, now):
        try:
            entrypoint = _entrypoint()
        except (OSError, RuntimeError, ValueError):
            return self._wait(action, case, purpose, "buffer_admission_configuration_wait")
        if entrypoint is None:
            return None
        if (action not in ("upsert", "clear") or not _valid_case(case)
                or purpose not in ("initial_schedule", "due_verification")
                or type(graphql_calls) is not int
                or (purpose == "initial_schedule" and graphql_calls != 8)
                or (purpose == "due_verification" and graphql_calls not in (1, 2))):
            return self._wait(action, case, purpose)
        try:
            observed = _utc_milliseconds(now)
            expires = _utc_milliseconds(now + timedelta(seconds=TTL_SECONDS))
        except (OverflowError, ValueError):
            return self._wait(action, case, purpose)
        request = {"action": action, "case": dict(case),
                   "purpose": purpose, "graphqlCalls": graphql_calls,
                   "observedAt": observed, "expiresAt": expires}
        if set(request) != _REQUEST_FIELDS:
            return self._wait(action, case, purpose)
        raw = json.dumps(request, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"))
        if len(raw.encode("utf-8")) > 4096:
            return self._wait(action, case, purpose)
        try:
            completed = subprocess.run(
                [NODE, *NODE_ARGUMENTS, str(entrypoint)], input=raw, text=True,
                capture_output=True,
                timeout=TIMEOUT_SECONDS, check=False, cwd="/", close_fds=True,
                env={"HOME": OWNER_HOME, "LANG": "C.UTF-8", "TZ": "UTC"})
        except (OSError, UnicodeError, subprocess.SubprocessError):
            return self._wait(action, case, purpose)
        if (completed.returncode not in (0, 1)
                or len(completed.stdout.encode("utf-8")) > MAX_OUTPUT_BYTES
                or len(completed.stderr.encode("utf-8")) > MAX_STDERR_BYTES):
            return self._wait(action, case, purpose)
        wire = completed.stdout
        body = wire[:-1] if wire.endswith("\n") else wire
        if not body or "\n" in body or "\r" in body or body.strip() != body:
            return self._wait(action, case, purpose)
        try:
            response = json.loads(body)
        except (TypeError, ValueError):
            return self._wait(action, case, purpose)
        if not isinstance(response, dict) or set(response) != _RESPONSE_FIELDS:
            return self._wait(action, case, purpose)
        status, code = response.get("status"), response.get("code")
        try:
            request_observed = datetime.fromisoformat(observed.replace("Z", "+00:00"))
            received_at = self.clock()
            if (not isinstance(received_at, datetime) or received_at.tzinfo is None
                    or received_at.utcoffset() is None):
                raise ValueError("naive response clock")
            received_at = received_at.astimezone(timezone.utc)
        except (AttributeError, OSError, OverflowError, RuntimeError, TypeError, ValueError):
            return self._wait(action, case, purpose)
        valid = False
        if (status == "active" and code in {"ok", "collecting"}
                and completed.returncode == 0):
            try:
                root_observed = datetime.fromisoformat(
                    response["observedAt"].replace("Z", "+00:00"))
                root_expires = datetime.fromisoformat(
                    response["expiresAt"].replace("Z", "+00:00"))
                requested_expires = datetime.fromisoformat(expires.replace("Z", "+00:00"))
                valid = (_utc_milliseconds(root_observed) == response["observedAt"]
                         and _utc_milliseconds(root_expires) == response["expiresAt"]
                         and request_observed <= root_observed <= received_at
                         and root_observed - request_observed <= timedelta(seconds=60)
                         and root_observed < root_expires <= requested_expires
                         and root_expires > received_at
                         and root_expires <= root_observed + timedelta(seconds=TTL_SECONDS))
            except (AttributeError, TypeError, ValueError):
                valid = False
        elif status == "cleared" and code == "ok" and completed.returncode == 0:
            try:
                root_observed = datetime.fromisoformat(
                    response["observedAt"].replace("Z", "+00:00"))
                valid = (_utc_milliseconds(root_observed) == response["observedAt"]
                         and request_observed <= root_observed <= received_at
                         and root_observed - request_observed <= timedelta(seconds=60)
                         and response["expiresAt"] is None)
            except (AttributeError, TypeError, ValueError):
                valid = False
        elif (status == "wait" and code in
              {"another_case", "root_turn", "beyond_horizon"}
              and completed.returncode == 0):
            try:
                root_observed = datetime.fromisoformat(
                    response["observedAt"].replace("Z", "+00:00"))
                valid = (_utc_milliseconds(root_observed) == response["observedAt"]
                         and request_observed <= root_observed <= received_at
                         and root_observed - request_observed <= timedelta(seconds=60)
                         and response["expiresAt"] is None)
            except (AttributeError, TypeError, ValueError):
                valid = False
        elif (status == "refused" and code in
              {"invalid_request", "approval_unverified", "state_unavailable",
               "binding_unverified"} and completed.returncode == 1):
            valid = response["observedAt"] is None and response["expiresAt"] is None
        if not valid:
            return self._wait(action, case, purpose)
        self.last_failure = None
        accepted = status == ("active" if action == "upsert" else "cleared")
        if not accepted:
            result = self._wait(action, case, purpose,
                                "buffer_admission_" + status + "_" + code)
            result["wait"] = status == "wait"
            return result
        result = {"accepted": True, "status": status,
                  "expiresAt": response["expiresAt"]}
        if code == "collecting":
            result.update(wait=True, reason="buffer_admission_collecting_wait")
        return result
