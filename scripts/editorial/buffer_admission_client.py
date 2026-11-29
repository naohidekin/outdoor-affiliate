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
ENTRYPOINT = None
REVIEWED_DEPENDENCY_ENTRYPOINT = None
REVIEWED_CONTROL_SOURCE_PATH = None
REVIEWED_CONTROL_SOURCE_SHA256 = None
REVIEWED_SOURCE_PATHS = None
REVIEWED_SOURCE_CURRENT_SHA256 = None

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
