"""Fixed owner OAuth transport plus one separately armed initial snapshot read."""
import copy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess


NODE = "/usr/local/bin/node"
NODE_ARGUMENTS = ("--dns-result-order=ipv4first", "--disable-warning=ExperimentalWarning")
ENTRYPOINT = '/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execute-camp-buffer.mjs'
OWNER_HOME = "/Users/yuueikaiakabaneshounikakurinikku"
ORGANIZATION_ID = "6adf7fbb37d17051a678fba0"
CHANNEL_ID = "6adfd45e2f1f5ed648e05a86"
SERVICE_ID = "1343879420470206464"
TIMEOUT_SECONDS = 120
MAX_OUTPUT_BYTES = 2 * 1024 * 1024
MAX_STDERR_BYTES = 64 * 1024
SAFE_INTEGER = 9007199254740991
_CONTEXT_FIELDS = {"jobId", "revision", "approvalRequestId", "phase", "ordinal"}
_POST_FIELDS = {"id", "channelId", "channelService", "dueAt", "sentAt", "externalLink",
                "isCustomScheduled", "shareMode", "status", "text", "assets", "metadata"}
_POST_STATUSES = {"draft", "scheduled", "sending", "sent"}
_EXIT_ONE_PRE_NETWORK_HOLDS = {"buffer_priority_work", "buffer_quota_unavailable"}
_OWNER_ERRORS = {
    "buffer_action_rejected": "refused",
    "buffer_already_attempted": "already_attempted",
    "buffer_api_http_401": "refused",
    "buffer_api_http_403": "refused",
    "buffer_authentication_unavailable": "not_sent",
    "buffer_owner_authority_unverified": "not_sent",
    "buffer_priority_work": "not_sent",
    "buffer_quota_unavailable": "not_sent",
    "buffer_rate_limited": "refused",
    "buffer_request_invalid": "not_sent",
    "buffer_response_invalid": "unknown",
    "buffer_runtime_unavailable": "not_sent",
    "buffer_transport_unknown": "unknown",
}

# Armed only after the fixed Root initial-snapshot release and all transitive
# source leaves receive an independent byte review. Partial configuration is
# unavailable and never falls back to sending the new method to the old CLI.
REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execute-camp-buffer.mjs')
REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS = {
    'authority': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/authority.py'),
    'claim': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/transport.mjs'),
    'contract': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/contracts/initial-snapshot-contract-v1.md'),
    'deadline': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/deadline.mjs'),
    'entrypoint': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execute-camp-buffer.mjs'),
    'errorCatalog': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/error-catalog.json'),
    'executionPolicy': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execution-policy-v1.json'),
    'frozen_00': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/contracts/fair-admission-contract-v1.md'),
    'frozen_02': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/source-installed.json'),
    'frozen_03': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/execute-camp-buffer.mjs'),
    'frozen_04': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/runtime.mjs'),
    'frozen_05': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/transport.mjs'),
    'frozen_06': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/authority.py'),
    'frozen_14': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/fixture-request.json'),
    'frozen_15': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/fixture-response.json'),
    'frozen_16': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/package.json'),
    'frozen_18': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/request.schema.json'),
    'frozen_19': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/response.schema.json'),
    'frozen_21': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/authority-fixtures.py'),
    'frozen_22': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/protocol.test.mjs'),
    'frozen_23': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/runtime.test.mjs'),
    'frozen_24': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/transport.test.mjs'),
    'frozen_26': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/camp-initial-read-proof.py'),
    'frozen_27': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/execute-camp-waiter.mjs'),
    'frozen_28': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-authority.py'),
    'frozen_29': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-production-schedule.py'),
    'frozen_30': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-runtime.mjs'),
    'frozen_31': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/release-manifest.json'),
    'frozen_32': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/buffer-budget-projection.mjs'),
    'frozen_34': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-buffer-priority.mjs'),
    'frozen_35': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-fair-admission.mjs'),
    'frozen_36': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-waiter-binding.mjs'),
    'governor': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/buffer-governor.mjs'),
    'initialReadProof': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/camp-initial-read-proof.py'),
    'ownerContract': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/contract.json'),
    'query': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/protocol.mjs'),
    'receipt': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/transport.mjs'),
    'runtime': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/runtime.mjs'),
    'sanitizer': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/protocol.mjs'),
    'transport': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/transport.mjs'),
}
REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256 = {'authority': 'cfb974b6a7bce31ca699c735520629957a162fbbf375cb8c31cd9ca4a30590c4',
 'claim': 'c285db271192d1004cbf70fbdea0bdbb58d453bbe0eac91a486d54664f1474c1',
 'contract': 'cbecdacb6576218f744c0dd8a82e9b2ea4002d9adea1a80ec1b3bf853912e8fe',
 'deadline': '9487266ddc7c98ddfc62c0d9860fb3c8b48406787a78de41d5cc36ae26feb457',
 'entrypoint': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
 'errorCatalog': '173f54d16b824a6aaead05ac4a70e6b0adca09ec391de446781f62b4c3475078',
 'executionPolicy': 'befd42675aa5adbc6bb9836225cd8f8f8e1a5dc58e27c017f9730c63eeeb0f9c',
 'frozen_00': '240f92600605bb503b2a8566915e70dbf4c4b7ec10e269c49e91eaedfcf1d27a',
 'frozen_02': '598591a6e38377af8126c157e12635afa68f35ccc9cac337215378db5867f66e',
 'frozen_03': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
 'frozen_04': '594e06b8ce3580b9a3c29b69f23e7d8becfe793fc92bcaf16300abade1ea305f',
 'frozen_05': 'cda60e3b8d4016b27f334ae000cf42042b2db38459b49762aa765a0dc27c9cb2',
 'frozen_06': '8671c41753c395d56ef757ef79a2b63787d89b09074779d1d6e8707479f92840',
 'frozen_14': '38bf4f7317d77412153e7fbbb3b77ca4aec2796c7f398f44d08d569f972ae126',
 'frozen_15': '54d987bc9ab465bf4cf5ee90d8e642eba05c131767179629ac6cb7f24ae32aba',
 'frozen_16': '340e25faf3a558f2b9228f0ffd5c9ede8e6560a08f1d9cba29e69e4c6acf4a09',
 'frozen_18': '438ef257851089a3fd90af8cfc714379640fe26cf8a8d3ba131ea312c2016b15',
 'frozen_19': '4ea36cc2b746f8a166b0b2e104262c4b88bd4a18615aa936e22eb54332e9113c',
 'frozen_21': '9e37706b473c803c38971eceb7e3873a1ef6494c046bbafd36279e893a6a9fa9',
 'frozen_22': 'a3ad4a7fa91698ece8888024d127440be2f88947a68bc10b5d057334003f131b',
 'frozen_23': 'a64c1aaf4d79f1cb18b7fb35581dd83314342b9659861b9db39ea3f74bde3cdd',
 'frozen_24': 'f9f694e9e320e49e405f774eb7d4ced5fcc6ff0bea5db69078286f832ae68d23',
 'frozen_26': '3b9e922157e3eed866cbc11aba3af1e8d73a7aa2a4633c78a71d1580836dc10c',
 'frozen_27': '55264f38c347155cc7e02114a5c57906f9bbf428a8b9a0520ce9bb6aa1da3483',
 'frozen_28': '6aaafc0768c0017ad8be21c4dfc5047b8febb63b4e8a716288a4a840c3e04386',
 'frozen_29': 'd441071b47932ad2672f1c7ad73b207e55b5fbc898db5eb5e2dc0b9c9f9ab5ba',
 'frozen_30': '72a5c06d9fa6f9696f0dfb1fbe1d54af1f397572f07f10866baa3d4d97ad4002',
 'frozen_31': '165710646cb70f741d74aab48a3baf11a6a06cca8220003d9a3989b60a6a9b0e',
 'frozen_32': '025f72a3173755061dcadc13afcfd41c145284f9228637953fe1d22aac43fdc8',
 'frozen_34': 'edd6c89655b87cca555ed18195521a72c385407b6d90d231b598a4b6ea702491',
 'frozen_35': '8aeadaf122acd10bfd41cf54454d4ccf11c74fd9a7dad75a88124a0527b574c2',
 'frozen_36': '463530a0f5449dc5f1684f21131f90ae5311fcf3353c5da2a4bc65271326681b',
 'governor': '0b9d7b4add19dd94c3138f3daad67c8ae8592f9ccb19a457dd67b866a3e92552',
 'initialReadProof': '3b9e922157e3eed866cbc11aba3af1e8d73a7aa2a4633c78a71d1580836dc10c',
 'ownerContract': '22005d861e00966c5371160b3bb5a7850f60453214d90f8161c90a95759990cf',
 'query': 'fad25e597812360188c30d52b9c0530f0e8666cf19d7c50d8628f05dc895b335',
 'receipt': 'c285db271192d1004cbf70fbdea0bdbb58d453bbe0eac91a486d54664f1474c1',
 'runtime': '6900073fa30306e59134dcb48a952796f358a893dd5ad4512cf0c15325a24d20',
 'sanitizer': 'fad25e597812360188c30d52b9c0530f0e8666cf19d7c50d8628f05dc895b335',
 'transport': 'c285db271192d1004cbf70fbdea0bdbb58d453bbe0eac91a486d54664f1474c1'}
INITIAL_SNAPSHOT_CONTRACT_SHA256 = (
    "cbecdacb6576218f744c0dd8a82e9b2ea4002d9adea1a80ec1b3bf853912e8fe")
INITIAL_SNAPSHOT_REQUIRED_SOURCE_ROLES = frozenset({
    "entrypoint", "contract", "runtime", "authority", "query",
    "sanitizer", "receipt", "claim", "governor", "transport",
})
INITIAL_SNAPSHOT_ALLOWED_ROLE_ALIASES = frozenset({
    frozenset({"query", "sanitizer"}),
    frozenset({"receipt", "claim", "transport"}),
})


class BufferOwnerOAuthError(ValueError):
    """Sanitized owner-transport failure retaining only typed public metadata."""

    def __init__(self, outcome="unknown", *, code=None, receipt=None):
        # Only the frozen catalog code may enter a public error string. Provider
        # messages and unknown codes are never surfaced.
        message = code if _OWNER_ERRORS.get(code) == outcome else "buffer_owner_transport_" + outcome
        super().__init__(message)
        self.outcome = outcome
        self.code = code
        self.receipt = copy.deepcopy(receipt)


def _require(condition, reason="invalid"):
    if not condition:
        raise BufferOwnerOAuthError("not_sent", code="client_" + reason)


def _safe_text(value, maximum, *, nonempty=True):
    return (isinstance(value, str) and len(value) <= maximum
            and (bool(value.strip()) if nonempty else True))


def _aware_utc(value):
    _require(isinstance(value, str) and len(value) <= 40 and not value.endswith("-00:00"), "datetime")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise BufferOwnerOAuthError("not_sent", code="client_datetime") from None
    _require(parsed.utcoffset() is not None and parsed.utcoffset().total_seconds() == 0, "datetime")
    return parsed


def _https(value):
    return isinstance(value, str) and len(value) <= 4096 and value.startswith("https://")


class BufferOwnerOAuthClient:
    """One context, one fixed owner CLI invocation, and never an automatic retry.

    The caller must persist its marker ordinal, then call ``set_call_context``
    immediately before every Buffer-compatible method.
    """

    def __init__(self):
        self.rate_limits = []
        self.retry_after = None
        self.last_receipt = None
        self.last_outcome = None
        self.last_error_code = None
        self._context = None
        self._used_contexts = set()

    @classmethod
    def initial_snapshot_capability(cls):
        entrypoint = REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT
        paths = REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS
        hashes = REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256
        if entrypoint is None and paths is None and hashes is None:
            return False
        if (not isinstance(entrypoint, Path) or not entrypoint.is_absolute()
                or not isinstance(paths, dict) or len(paths) < 2
                or not isinstance(hashes, dict) or set(paths) != set(hashes)
                or not INITIAL_SNAPSHOT_REQUIRED_SOURCE_ROLES.issubset(paths)
                or hashes.get("contract") != INITIAL_SNAPSHOT_CONTRACT_SHA256
                or any(not isinstance(name, str) or not isinstance(path, Path)
                       for name, path in paths.items())
                or str(entrypoint) != ENTRYPOINT):
            return False
        try:
            from buffer_admission_client import _reviewed_bytes
            resolved_entrypoint = entrypoint.resolve(strict=True)
            resolved = {name: path.resolve(strict=True) for name, path in paths.items()}
            owner_root = (Path(OWNER_HOME) / "x-auto-poster").resolve(strict=False)
            if (resolved["entrypoint"] != resolved_entrypoint
                    or not all(path.is_relative_to(owner_root) for path in resolved.values())):
                return False
            roles_by_path = {}
            for name, path in resolved.items():
                roles_by_path.setdefault(path, set()).add(name)
            if any(frozenset(names) not in INITIAL_SNAPSHOT_ALLOWED_ROLE_ALIASES
                   for names in roles_by_path.values() if len(names) > 1):
                return False
            expected_by_path = {}
            for name, path in paths.items():
                if (not isinstance(name, str)
                        or re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", name) is None
                        or not isinstance(path, Path) or not path.is_absolute()
                        or not isinstance(hashes[name], str)
                        or re.fullmatch(r"[a-f0-9]{64}", hashes[name]) is None
                        or path.is_symlink()):
                    return False
                if (resolved[name] in expected_by_path
                        and expected_by_path[resolved[name]] != hashes[name]):
                    return False
                expected_by_path[resolved[name]] = hashes[name]
                raw = _reviewed_bytes(
                    path, entrypoint=resolved[name] == resolved_entrypoint)
                if hashlib.sha256(raw).hexdigest() != hashes[name]:
                    return False
        except (OSError, RuntimeError, ValueError):
            return False
        return True

    def set_call_context(self, context):
        _require(self._context is None, "context_pending")
        _require(isinstance(context, dict) and set(context) == _CONTEXT_FIELDS, "context")
        context = copy.deepcopy(context)
        job_id, revision = context["jobId"], context["revision"]
        approval_request_id = context["approvalRequestId"]
        phase, ordinal = context["phase"], context["ordinal"]
        _require(isinstance(job_id, str) and re.fullmatch(r"(?:article|revision)-[a-f0-9]{24}", job_id),
                 "context")
        _require(isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{64}", revision), "context")
        _require(isinstance(approval_request_id, str)
                 and re.fullmatch(r"camp-[a-f0-9]{24}", approval_request_id), "context")
        _require(isinstance(phase, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", phase), "context")
        _require(type(ordinal) is int and 1 <= ordinal <= SAFE_INTEGER, "context")
        key = (job_id, revision, approval_request_id, phase, ordinal)
        _require(key not in self._used_contexts, "context_duplicate")
        self._context = context
        return self

    def preflight(self, organization_id, channel_id):
        return self._call("preflight", [organization_id, channel_id])

    def posts(self, organization_id, channel_id, start, end):
        start_at, end_at = _aware_utc(start), _aware_utc(end)
        _require(0 < (end_at - start_at).total_seconds() <= 91 * 86400, "posts_window")
        return self._call("posts", [organization_id, channel_id, start, end])

    def pending_posts(self, organization_id, channel_id):
        return self._call("pending_posts", [organization_id, channel_id])

    def initial_snapshot(self, organization_id, channel_id, start, end):
        _require(self.initial_snapshot_capability(), "initial_snapshot_capability")
        start_at, end_at = _aware_utc(start), _aware_utc(end)
        _require((end_at - start_at).total_seconds() == 31 * 86400,
                 "initial_snapshot_window")
        return self._call("initial_snapshot",
                          [organization_id, channel_id, start, end])

    def post(self, post_id):
        _require(_safe_text(post_id, 128) and re.fullmatch(r"[A-Za-z0-9_-]+", post_id), "post_id")
        return self._call("post", [post_id])

    def create_post(self, value):
        self._validate_create(value)
        return self._call("create_post", [copy.deepcopy(value)])

    def edit_post(self, value):
        self._validate_edit(value)
        return self._call("edit_post", [copy.deepcopy(value)])

    def _call(self, method, args):
        _require(method in {"preflight", "posts", "pending_posts", "initial_snapshot",
                            "post", "create_post", "edit_post"},
                 "method")
        context = self._context
        _require(isinstance(context, dict) and set(context) == _CONTEXT_FIELDS, "context_missing")
        self._validate_scope(method, args)
        key = tuple(context[field] for field in ("jobId", "revision", "approvalRequestId", "phase", "ordinal"))
        self._context = None
        self._used_contexts.add(key)  # Consumed before transport; unknown outcomes are never replayed.
        self.rate_limits = []
        self.retry_after = None
        self.last_receipt = None
        self.last_outcome = None
        self.last_error_code = None
        request = {"version": 1, "context": copy.deepcopy(context),
                   "method": method, "args": copy.deepcopy(args)}
        raw = json.dumps(request, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode()
        try:
            completed = subprocess.run(
                [NODE, *NODE_ARGUMENTS, ENTRYPOINT], input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env={"HOME": OWNER_HOME, "LANG": "C.UTF-8", "TZ": "UTC"}, cwd="/",
                timeout=TIMEOUT_SECONDS, check=False, close_fds=True)
        except (OSError, subprocess.SubprocessError):
            raise BufferOwnerOAuthError("unknown") from None
        stdout = completed.stdout
        stderr = completed.stderr
        if (not isinstance(stdout, (bytes, bytearray)) or len(stdout) > MAX_OUTPUT_BYTES
                or not isinstance(stderr, (bytes, bytearray)) or len(stderr) > MAX_STDERR_BYTES):
            raise BufferOwnerOAuthError("unknown")
        try:
            response = json.loads(stdout)
        except (UnicodeError, ValueError):
            raise BufferOwnerOAuthError("unknown") from None
        case_raw = json.dumps([context["jobId"], context["revision"],
                               context["approvalRequestId"]], ensure_ascii=False,
                              separators=(",", ":"), allow_nan=False).encode()
        case_sha = hashlib.sha256(case_raw).hexdigest()
        expected_operation = ("camp-buffer:v1:" + case_sha + ":" +
                              str(context["ordinal"]) + ":" + context["phase"] + ":" + method)
        try:
            value = self._validate_response(response, expected_operation, method, args)
        except BufferOwnerOAuthError as error:
            if completed.returncode != 0:
                # The fixed owner CLI intentionally exits 1 for every typed
                # failure. Preserve only the strictly validated pre-network
                # holds with no receipt or cost state; every other nonzero
                # result remains unknown.
                if (completed.returncode == 1 and error.outcome == "not_sent"
                        and error.code in _EXIT_ONE_PRE_NETWORK_HOLDS
                        and error.receipt is None and self.last_receipt is None
                        and self.rate_limits == [] and self.retry_after is None):
                    raise
                raise BufferOwnerOAuthError("unknown", receipt=self.last_receipt) from None
            if error.outcome == "not_sent" and isinstance(error.code, str) and error.code.startswith("client_"):
                raise BufferOwnerOAuthError("unknown") from None
            raise
        except Exception:
            raise BufferOwnerOAuthError("unknown") from None
        if completed.returncode != 0:
            raise BufferOwnerOAuthError("unknown", receipt=self.last_receipt)
        return value

    def _validate_response(self, response, operation_id, method, args):
        _require(isinstance(response, dict) and type(response.get("version")) is int
                 and response.get("version") == 1
                 and type(response.get("ok")) is bool, "response")
        success = response["ok"] is True
        expected = ({"version", "ok", "value", "rate_limits", "retry_after", "receipt"}
                    if success else {"version", "ok", "error", "rate_limits", "retry_after", "receipt"})
        _require(set(response) == expected, "response_shape")
        limits = self._validate_rate_limits(response["rate_limits"])
        retry = response["retry_after"]
        _require(retry is None or type(retry) is int and 0 <= retry <= SAFE_INTEGER, "retry_after")
        receipt = self._validate_receipt(response["receipt"], operation_id, required=success, successful=success)
        self.rate_limits = limits
        self.retry_after = retry
        self.last_receipt = copy.deepcopy(receipt)
        if not success:
            error = response["error"]
            _require(isinstance(error, dict) and set(error) == {"code", "outcome"}
                     and isinstance(error.get("code"), str)
                     and _OWNER_ERRORS.get(error["code"]) == error.get("outcome"),
                     "failure")
            self.last_outcome = error["outcome"]
            self.last_error_code = error["code"]
            raise BufferOwnerOAuthError(error["outcome"], code=error["code"], receipt=receipt)
        return self._validate_value(method, response["value"], args)

    @staticmethod
    def _validate_rate_limits(value):
        _require(isinstance(value, list) and len(value) in (0, 3), "rate_limits")
        if not value:
            return []
        required = {"name", "window", "quota", "remaining", "resetAfter"}
        _require(all(isinstance(item, dict) and set(item) == required for item in value), "rate_limits")
        _require({item["window"] for item in value} == {900, 86400, 2592000}
                 and len({item["name"] for item in value}) == 3, "rate_limits")
        for item in value:
            _require(_safe_text(item["name"], 128)
                     and all(type(item[key]) is int and 0 <= item[key] <= SAFE_INTEGER
                             for key in ("window", "quota", "remaining", "resetAfter"))
                     and item["remaining"] <= item["quota"], "rate_limits")
        return copy.deepcopy(value)

    @staticmethod
    def _validate_receipt(value, operation_id, *, required, successful=False):
        if value is None:
            _require(not required and not successful, "receipt")
            return None
        required_keys = {"receiptId", "operationId", "querySha256", "observedAt", "physicalCalls"}
        _require(isinstance(value, dict) and set(value) == required_keys
                 and _safe_text(value.get("receiptId"), 256)
                 and not re.search(r"[/\\]", value["receiptId"])
                 and value.get("operationId") == operation_id
                 and isinstance(value.get("querySha256"), str)
                 and re.fullmatch(r"[a-f0-9]{64}", value["querySha256"]), "receipt")
        observed = value.get("observedAt")
        if observed is not None:
            _aware_utc(observed)
        calls = value.get("physicalCalls")
        _require(isinstance(calls, dict) and set(calls) == {"graphql", "oauthRefresh", "total"}, "receipt")
        graph, refresh, total = calls["graphql"], calls["oauthRefresh"], calls["total"]
        _require((graph is None or type(graph) is int and graph in (0, 1))
                 and (refresh is None or type(refresh) is int and refresh in (0, 1))
                 and (total is None or type(total) is int and total in (0, 1, 2)), "receipt")
        if graph is None or refresh is None:
            _require(total is None, "receipt")
        else:
            _require(total == graph + refresh, "receipt")
        if successful:
            _require(observed is not None and graph == 1, "success_receipt")
        return copy.deepcopy(value)

    @staticmethod
    def _validate_scope(method, args):
        _require(isinstance(args, list), "args")
        if method in {"preflight", "pending_posts"}:
            _require(args == [ORGANIZATION_ID, CHANNEL_ID], "scope")
        elif method in {"posts", "initial_snapshot"}:
            _require(len(args) == 4 and args[:2] == [ORGANIZATION_ID, CHANNEL_ID], "scope")
        elif method == "post":
            _require(len(args) == 1, "args")
        else:
            _require(len(args) == 1 and isinstance(args[0], dict), "args")

    def _validate_value(self, method, value, args):
        if method == "preflight":
            return self._validate_channel(value)
        if method == "initial_snapshot":
            _require(isinstance(value, dict)
                     and set(value) == {"channel", "pendingPosts", "historyPosts"},
                     "initial_snapshot_value")
            channel = self._validate_channel(value["channel"], exact=True)
            pending = self._validate_posts(
                value["pendingPosts"], {"draft", "scheduled", "sending"})
            history = self._validate_posts(value["historyPosts"], _POST_STATUSES)
            pending_by_id = {item["id"]: item for item in pending}
            history_by_id = {item["id"]: item for item in history}
            _require(all(pending_by_id[key] == history_by_id[key]
                         for key in pending_by_id.keys() & history_by_id.keys()),
                     "initial_snapshot_overlap")
            return {"channel": channel, "pendingPosts": pending,
                    "historyPosts": history}
        if method in {"posts", "pending_posts"}:
            allowed_status = _POST_STATUSES if method == "posts" else {"draft", "scheduled", "sending"}
            return self._validate_posts(value, allowed_status)
        result = self._validate_post(value, _POST_STATUSES)
        if method == "post":
            _require(result["id"] == args[0], "post_value")
        elif method == "edit_post":
            _require(result["id"] == args[0]["id"], "post_value")
        return result

    @staticmethod
    def _validate_channel(value, *, exact=False):
        allowed = {"id", "organizationId", "name", "service", "serviceId", "isDisconnected",
                   "isLocked", "isQueuePaused", "timezone", "postingSchedule", "linkShortening"}
        _require(isinstance(value, dict)
                 and (set(value) == allowed if exact else set(value) <= allowed)
                 and value.get("id") == CHANNEL_ID and value.get("organizationId") == ORGANIZATION_ID
                 and value.get("service") == "twitter" and value.get("serviceId") == SERVICE_ID,
                 "preflight_value")
        return copy.deepcopy(value)

    @classmethod
    def _validate_posts(cls, value, statuses):
        _require(isinstance(value, list) and len(value) <= 100, "posts_value")
        result = [cls._validate_post(item, statuses) for item in value]
        _require(len({item["id"] for item in result}) == len(result), "posts_value")
        return result

    @staticmethod
    def _validate_incoming_asset(asset):
        required = {"type", "mimeType", "source", "thumbnail"}
        _require(isinstance(asset, dict) and set(asset) in (required, required | {"id"})
                 and ("id" not in asset or asset["id"] is None
                      or _safe_text(asset["id"], 256, nonempty=False))
                 and asset.get("type") in {"image", "video", "document"}
                 and _safe_text(asset.get("mimeType"), 256)
                 and _https(asset.get("source")) and _https(asset.get("thumbnail")),
                 "post_value")

    @staticmethod
    def _validate_post(value, statuses):
        _require(isinstance(value, dict) and set(value) <= _POST_FIELDS
                 and _safe_text(value.get("id"), 128)
                 and value.get("channelId") == CHANNEL_ID
                 and value.get("channelService") == "twitter"
                 and value.get("status") in statuses, "post_value")
        for key in ("dueAt", "sentAt"):
            if value.get(key) is not None:
                _aware_utc(value[key])
        if "text" in value:
            _require(_safe_text(value["text"], 100000, nonempty=False), "post_value")
        assets = value.get("assets", [])
        _require(isinstance(assets, list) and len(assets) <= 4, "post_value")
        for asset in assets:
            BufferOwnerOAuthClient._validate_incoming_asset(asset)
        metadata = value.get("metadata")
        if metadata is not None:
            _require(isinstance(metadata, dict) and set(metadata) == {"threadCount", "thread"}
                     and type(metadata["threadCount"]) is int
                     and 0 <= metadata["threadCount"] <= SAFE_INTEGER, "post_value")
            thread = metadata["thread"]
            _require(isinstance(thread, list), "post_value")
            for item in thread:
                _require(isinstance(item, dict) and set(item) == {"text", "assets"}
                         and _safe_text(item["text"], 100000, nonempty=False)
                         and isinstance(item["assets"], list), "post_value")
                for asset in item["assets"]:
                    BufferOwnerOAuthClient._validate_incoming_asset(asset)
        return copy.deepcopy(value)

    @staticmethod
    def _validate_asset(value):
        _require(isinstance(value, dict) and set(value) == {"image"}, "create_input")
        image = value["image"]
        _require(isinstance(image, dict) and set(image) == {"url", "thumbnailUrl", "metadata"}
                 and _https(image["url"]) and image["thumbnailUrl"] == image["url"]
                 and isinstance(image["metadata"], dict) and set(image["metadata"]) == {"altText"}
                 and _safe_text(image["metadata"]["altText"], 1000, nonempty=False), "create_input")

    @classmethod
    def _validate_create(cls, value):
        fields = {"channelId", "text", "assets", "metadata", "mode", "schedulingType",
                  "needsApproval", "saveToDraft", "aiAssisted", "source"}
        _require(isinstance(value, dict) and set(value) == fields
                 and value.get("channelId") == CHANNEL_ID and _safe_text(value.get("text"), 100000)
                 and value.get("mode") == "addToQueue" and value.get("schedulingType") == "automatic"
                 and value.get("needsApproval") is False and value.get("saveToDraft") is True
                 and value.get("aiAssisted") is True and value.get("source") == "camp-editorial-slack",
                 "create_input")
        assets = value.get("assets")
        _require(isinstance(assets, list) and 1 <= len(assets) <= 4, "create_input")
        for asset in assets: cls._validate_asset(asset)
        metadata = value.get("metadata")
        _require(isinstance(metadata, dict) and set(metadata) == {"twitter"}, "create_input")
        twitter = metadata["twitter"]
        _require(isinstance(twitter, dict) and set(twitter) == {"isAiGenerated", "thread"}
                 and twitter["isAiGenerated"] is False and isinstance(twitter["thread"], list)
                 and len(twitter["thread"]) == 2, "create_input")
        first, second = twitter["thread"]
        _require(isinstance(first, dict) and set(first) == {"text", "assets"}
                 and first["text"] == value["text"] and first["assets"] == assets
                 and isinstance(second, dict) and set(second) == {"text", "assets"}
                 and _safe_text(second["text"], 4096) and second["assets"] == [], "create_input")

    @staticmethod
    def _validate_edit(value):
        _require(isinstance(value, dict)
                 and set(value) == {"id", "mode", "saveToDraft", "schedulingType", "source"}
                 and _safe_text(value.get("id"), 128)
                 and re.fullmatch(r"[A-Za-z0-9_-]+", value["id"])
                 and value.get("mode") == "addToQueue" and type(value.get("saveToDraft")) is bool
                 and value.get("schedulingType") == "automatic"
                 and value.get("source") == "camp-editorial-slack", "edit_input")
