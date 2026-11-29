"""Forward-only finite V4 binding for the exact two Buffer recovery targets."""
from contextlib import contextmanager
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

import buffer_preflight_reconciliation as base
import buffer_release_followup as followup
from ledger import canonical, fingerprint


TRANSITION_KIND = "known_owner_transport_release_transition_v4"
TRANSITION_SCOPE = "exact_two_revision_root_v13_main_source_transition_v4"
TRANSITION_GRANT_KIND = "camp_buffer_release_transition_v4_owner_grant"
TRANSITION_GRANT_SCOPE = "exact_two_revision_source_transition_only"
TRANSITION_NAME = "authorization-successor-v4.json"
COORDINATION_PROOF_KIND = "camp_editorial_coordination_instruction_proof_v1"
COORDINATION_PROOF_NAME = "coordination-instruction-proof-v1.json"
MAIN_SOURCE_MANIFEST_KIND = "camp_main_buffer_runtime_source_manifest_v2"
MAIN_SOURCE_RECEIPT_KIND = "camp_main_buffer_runtime_source_receipt_v2"
MAIN_SOURCE_MANIFEST_NAME = "main-source-manifest-v2.json"
MAIN_SOURCE_RECEIPT_NAME = "main-source-receipt-v2.json"
ROOT_FREEZE_KIND = "camp_owner_oauth_release_freeze_v3"
ROOT_HANDOFF_KIND = "root_general_v13_unselected_handoff_v1"
ROOT_OWNER_INSTRUCTION = followup.FOLLOWUP_OWNER_INSTRUCTION
ROOT_OWNER_INSTRUCTION_SHA256 = followup.FOLLOWUP_OWNER_INSTRUCTION_SHA256
COORDINATION_INSTRUCTION = (
    "codex-thread:01a2019c-d3be-7a20-bfae-dc57035bbf84/"
    "user-message:01a2285e-db55-7762-b787-94867b6d5efd")
COORDINATION_RAW_MESSAGE_SHA256 = (
    "bfbed1a5d72bd546936b09842c3ac293eba7b23ccdb57ce2a2eeb66d5558c16e")
COORDINATION_ANSWER_SHA256 = (
    "9f35b58ddaf3501ccc189fcf52dcac52e00149ec36d4dea4bbe8c8c986aa6056")
COORDINATION_RAW_MESSAGE_UTF8_BYTES = 726  # Complete wrapper, final newline included.
COORDINATION_ANSWER_UTF8_BYTES = 130  # Selected answer only, no final newline.

EXPECTED_V2_AUTHORIZATION_SHA256 = (
    "e18f0597782233441b1f753239101cc2a0d1a13ea24f73a0d1eab4b41ff9d041")
EXPECTED_V3_AUTHORIZATION_SHA256 = (
    "6adc47e68f8b655c7c597c6b434348ac7ec9e9e8af16a0f28d41199f270e4dc5")
EXPECTED_OLD_MAIN_MANIFEST_SHA256 = (
    "479733f40b9925ef017f176fa4adcb2d8a461b83d651e324e88cc72dabf9505e")
EXPECTED_OLD_MAIN_RECEIPT_SHA256 = (
    "b454cb3c6c27a37af5e1a9a85905855c28d3026e1da21281463359a21676a681")
EXPECTED_OLD_ROOT_FREEZE_SHA256 = (
    "40d89ef2a9ce8fe2ad86be28fdf2f583db53521fdc94fb44ac6111f1423e28a1")
EXPECTED_OLD_DEPLOY_COMMIT = "2fef9183054275243dcb40b837a79b17ac706715"
EXPECTED_ROOT_HANDOFF_SHA256 = (
    "d4a3da6b38915d050a9126767dbc792e79a38437f56eaf1b0580549881fabc02")
EXPECTED_ROOT_FREEZE_SHA256 = (
    "f62ea32fc4d0aa4b788aa081eebc9c184a741f1b34016148fd8b0253e91f7726")
EXPECTED_COORDINATION_PROOF_SHA256 = (
    "ef3d3089f1c535eb330e902ff39d107e548b963adcab21b2dfa2f3829efaba3f")

# All V4 arming values remain absent until a separately reviewed Main change.
REVIEWED_TRANSITION_DEPENDENCY_PATHS = {
    'contracts/fair-admission-contract-v1.md': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/contracts/fair-admission-contract-v1.md'),
    'contracts/initial-snapshot-contract-v1.md': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/contracts/initial-snapshot-contract-v1.md'),
    'installation/source-installed.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/source-installed.json'),
    'v1/execute-camp-buffer.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/execute-camp-buffer.mjs'),
    'v1/runtime.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/runtime.mjs'),
    'v1/transport.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v1/transport.mjs'),
    'v2/authority.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v2/authority.py'),
    'v3/authority.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/authority.py'),
    'v3/camp-initial-read-proof.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/camp-initial-read-proof.py'),
    'v3/contract.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/contract.json'),
    'v3/deadline.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/deadline.mjs'),
    'v3/error-catalog.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/error-catalog.json'),
    'v3/execute-camp-buffer.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execute-camp-buffer.mjs'),
    'v3/execution-policy-v1.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/execution-policy-v1.json'),
    'v3/fixture-request.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/fixture-request.json'),
    'v3/fixture-response.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/fixture-response.json'),
    'v3/package.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/package.json'),
    'v3/protocol.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/protocol.mjs'),
    'v3/request.schema.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/request.schema.json'),
    'v3/response.schema.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/response.schema.json'),
    'v3/runtime.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/runtime.mjs'),
    'v3/test/authority-fixtures.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/authority-fixtures.py'),
    'v3/test/protocol.test.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/protocol.test.mjs'),
    'v3/test/runtime.test.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/runtime.test.mjs'),
    'v3/test/transport.test.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/test/transport.test.mjs'),
    'v3/transport.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-oauth-transport-v3/transport.mjs'),
    'waiter/camp-initial-read-proof.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/camp-initial-read-proof.py'),
    'waiter/execute-camp-waiter.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/execute-camp-waiter.mjs'),
    'waiter/waiter-authority.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-authority.py'),
    'waiter/waiter-production-schedule.py': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-production-schedule.py'),
    'waiter/waiter-runtime.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.local/camp-fair-admission-v1/waiter-runtime.mjs'),
    'worker/release-manifest.json': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/release-manifest.json'),
    'worker/src/buffer-budget-projection.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/buffer-budget-projection.mjs'),
    'worker/src/buffer-governor.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/buffer-governor.mjs'),
    'worker/src/camp-buffer-priority.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-buffer-priority.mjs'),
    'worker/src/camp-fair-admission.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-fair-admission.mjs'),
    'worker/src/camp-waiter-binding.mjs': Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/approval-bridge-fair-admission-v13-20261129/src/camp-waiter-binding.mjs'),
}
REVIEWED_TRANSITION_DEPENDENCY_RELEASE = {'claimRoot': '/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/camp-oauth-transport-v1',
 'currentSha256': {'contracts/fair-admission-contract-v1.md': '240f92600605bb503b2a8566915e70dbf4c4b7ec10e269c49e91eaedfcf1d27a',
                   'contracts/initial-snapshot-contract-v1.md': 'cbecdacb6576218f744c0dd8a82e9b2ea4002d9adea1a80ec1b3bf853912e8fe',
                   'installation/source-installed.json': '598591a6e38377af8126c157e12635afa68f35ccc9cac337215378db5867f66e',
                   'v2/authority.py': '8671c41753c395d56ef757ef79a2b63787d89b09074779d1d6e8707479f92840',
                   'v3/authority.py': 'cfb974b6a7bce31ca699c735520629957a162fbbf375cb8c31cd9ca4a30590c4',
                   'v3/camp-initial-read-proof.py': '3b9e922157e3eed866cbc11aba3af1e8d73a7aa2a4633c78a71d1580836dc10c',
                   'v3/contract.json': '22005d861e00966c5371160b3bb5a7850f60453214d90f8161c90a95759990cf',
                   'v3/deadline.mjs': '9487266ddc7c98ddfc62c0d9860fb3c8b48406787a78de41d5cc36ae26feb457',
                   'v3/error-catalog.json': '173f54d16b824a6aaead05ac4a70e6b0adca09ec391de446781f62b4c3475078',
                   'v3/execute-camp-buffer.mjs': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
                   'v3/execution-policy-v1.json': 'befd42675aa5adbc6bb9836225cd8f8f8e1a5dc58e27c017f9730c63eeeb0f9c',
                   'v3/fixture-request.json': '38bf4f7317d77412153e7fbbb3b77ca4aec2796c7f398f44d08d569f972ae126',
                   'v3/fixture-response.json': '54d987bc9ab465bf4cf5ee90d8e642eba05c131767179629ac6cb7f24ae32aba',
                   'v3/package.json': '340e25faf3a558f2b9228f0ffd5c9ede8e6560a08f1d9cba29e69e4c6acf4a09',
                   'v3/protocol.mjs': 'fad25e597812360188c30d52b9c0530f0e8666cf19d7c50d8628f05dc895b335',
                   'v3/request.schema.json': '438ef257851089a3fd90af8cfc714379640fe26cf8a8d3ba131ea312c2016b15',
                   'v3/response.schema.json': '4ea36cc2b746f8a166b0b2e104262c4b88bd4a18615aa936e22eb54332e9113c',
                   'v3/runtime.mjs': '6900073fa30306e59134dcb48a952796f358a893dd5ad4512cf0c15325a24d20',
                   'v3/test/authority-fixtures.py': '9e37706b473c803c38971eceb7e3873a1ef6494c046bbafd36279e893a6a9fa9',
                   'v3/test/protocol.test.mjs': 'a3ad4a7fa91698ece8888024d127440be2f88947a68bc10b5d057334003f131b',
                   'v3/test/runtime.test.mjs': 'a64c1aaf4d79f1cb18b7fb35581dd83314342b9659861b9db39ea3f74bde3cdd',
                   'v3/test/transport.test.mjs': 'f9f694e9e320e49e405f774eb7d4ced5fcc6ff0bea5db69078286f832ae68d23',
                   'v3/transport.mjs': 'c285db271192d1004cbf70fbdea0bdbb58d453bbe0eac91a486d54664f1474c1',
                   'waiter/camp-initial-read-proof.py': '3b9e922157e3eed866cbc11aba3af1e8d73a7aa2a4633c78a71d1580836dc10c',
                   'waiter/execute-camp-waiter.mjs': '55264f38c347155cc7e02114a5c57906f9bbf428a8b9a0520ce9bb6aa1da3483',
                   'waiter/waiter-authority.py': '6aaafc0768c0017ad8be21c4dfc5047b8febb63b4e8a716288a4a840c3e04386',
                   'waiter/waiter-production-schedule.py': 'd441071b47932ad2672f1c7ad73b207e55b5fbc898db5eb5e2dc0b9c9f9ab5ba',
                   'waiter/waiter-runtime.mjs': '72a5c06d9fa6f9696f0dfb1fbe1d54af1f397572f07f10866baa3d4d97ad4002',
                   'worker/release-manifest.json': '165710646cb70f741d74aab48a3baf11a6a06cca8220003d9a3989b60a6a9b0e',
                   'worker/src/buffer-budget-projection.mjs': '025f72a3173755061dcadc13afcfd41c145284f9228637953fe1d22aac43fdc8',
                   'worker/src/buffer-governor.mjs': '0b9d7b4add19dd94c3138f3daad67c8ae8592f9ccb19a457dd67b866a3e92552',
                   'worker/src/camp-buffer-priority.mjs': 'edd6c89655b87cca555ed18195521a72c385407b6d90d231b598a4b6ea702491',
                   'worker/src/camp-fair-admission.mjs': '8aeadaf122acd10bfd41cf54454d4ccf11c74fd9a7dad75a88124a0527b574c2',
                   'worker/src/camp-waiter-binding.mjs': '463530a0f5449dc5f1684f21131f90ae5311fcf3353c5da2a4bc65271326681b'},
 'entrypoint': 'v3/execute-camp-buffer.mjs',
 'operationNamespace': 'camp-buffer:v1',
 'previousSha256': {'v1/execute-camp-buffer.mjs': 'b4768e3f2a656085fc8a6e95646869ed043693696d804e427b34e3153b82c682',
                    'v1/runtime.mjs': '594e06b8ce3580b9a3c29b69f23e7d8becfe793fc92bcaf16300abade1ea305f',
                    'v1/transport.mjs': 'cda60e3b8d4016b27f334ae000cf42042b2db38459b49762aa765a0dc27c9cb2'},
 'reviewId': 'buffer-fair-admission-v13-20261130',
 'schemaVersion': 1}
REVIEWED_TRANSITION_ROOT_FREEZE_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/camp-owner-oauth-release-freeze-v3.json')
REVIEWED_TRANSITION_ROOT_FREEZE_SHA256 = 'f62ea32fc4d0aa4b788aa081eebc9c184a741f1b34016148fd8b0253e91f7726'
REVIEWED_TRANSITION_HANDOFF_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/x-auto-poster/.private/budget-v13-stage-20261130-v1/root-general-v13-handoff.json')
REVIEWED_TRANSITION_HANDOFF_SHA256 = 'd4a3da6b38915d050a9126767dbc792e79a38437f56eaf1b0580549881fabc02'
REVIEWED_MAIN_SOURCE_MANIFEST_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/Library/Application Support/CampGearLabCodex/editorial/buffer-preflight-reconciliation/main-source-manifest-v2.json')
REVIEWED_COORDINATION_PROOF_PATH = Path('/Users/yuueikaiakabaneshounikakurinikku/Library/Application Support/CampGearLabCodex/editorial/buffer-preflight-reconciliation/coordination-instruction-proof-v1.json')
REVIEWED_COORDINATION_PROOF_SHA256 = 'ef3d3089f1c535eb330e902ff39d107e548b963adcab21b2dfa2f3829efaba3f'

MAIN_SOURCE_REQUIRED_PATHS = frozenset({
    "package.json",
    "package-lock.json",
    "scripts/editorial/buffer_admission_client.py",
    "scripts/editorial/buffer_owner_oauth_client.py",
    "scripts/editorial/buffer_preflight_reconciliation.py",
    "scripts/editorial/buffer_publisher.py",
    "scripts/editorial/buffer_release_followup.py",
    "scripts/editorial/buffer_release_transition.py",
    "scripts/editorial/runtime.py",
})
MAX_MAIN_SOURCE_BYTES = 2 * 1024 * 1024
GIT = "/usr/bin/git"


def _require(value, reason):
    if not value:
        raise ValueError("buffer_release_transition_" + reason)


def transition_enabled():
    """Return true for a complete or partial V4 review configuration."""
    return any(value is not None for value in (
        REVIEWED_TRANSITION_DEPENDENCY_PATHS,
        REVIEWED_TRANSITION_DEPENDENCY_RELEASE,
        REVIEWED_TRANSITION_ROOT_FREEZE_PATH,
        REVIEWED_TRANSITION_ROOT_FREEZE_SHA256,
        REVIEWED_TRANSITION_HANDOFF_PATH,
        REVIEWED_TRANSITION_HANDOFF_SHA256,
        REVIEWED_COORDINATION_PROOF_PATH,
        REVIEWED_COORDINATION_PROOF_SHA256,
        REVIEWED_MAIN_SOURCE_MANIFEST_PATH,
    ))


def expected_owner_grant():
    _require(isinstance(REVIEWED_COORDINATION_PROOF_SHA256, str)
             and REVIEWED_COORDINATION_PROOF_SHA256
             == EXPECTED_COORDINATION_PROOF_SHA256,
             "coordination_proof_review")
    return {"schemaVersion": 1, "kind": TRANSITION_GRANT_KIND,
            "scope": TRANSITION_GRANT_SCOPE,
            "instructionReference": ROOT_OWNER_INSTRUCTION,
            "instructionSha256": ROOT_OWNER_INSTRUCTION_SHA256,
            "coordinationGrant": {
                "reference": COORDINATION_INSTRUCTION,
                "answerSha256": COORDINATION_ANSWER_SHA256},
            "coordinationRawMessageSha256": COORDINATION_RAW_MESSAGE_SHA256,
            "coordinationProofSha256": REVIEWED_COORDINATION_PROOF_SHA256}


def _owner_grant(value):
    fields = {"schemaVersion", "kind", "scope", "instructionReference",
              "instructionSha256", "coordinationGrant",
              "coordinationRawMessageSha256", "coordinationProofSha256"}
    _require(isinstance(value, dict) and set(value) == fields
             and type(value.get("schemaVersion")) is int
             and value.get("schemaVersion") == 1
             and value == expected_owner_grant(), "owner_grant")
    return json.loads(canonical(value))


def _safe_bytes(path, reason):
    try:
        info = path.stat()
        _require(path.is_file() and not path.is_symlink()
                 and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                 and not stat.S_IMODE(info.st_mode) & 0o022
                 and info.st_size <= MAX_MAIN_SOURCE_BYTES, reason)
        raw = path.read_bytes()
    except OSError:
        raise ValueError("buffer_release_transition_" + reason) from None
    _require(len(raw) <= MAX_MAIN_SOURCE_BYTES, reason)
    return raw


def _private_bytes(path, reason, *, maximum=32 * 1024):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                     and stat.S_IMODE(info.st_mode) == 0o600
                     and info.st_uid == os.getuid() and info.st_size <= maximum,
                     reason)
            raw = stream.read(maximum + 1)
    except OSError:
        raise ValueError("buffer_release_transition_" + reason) from None
    _require(len(raw) <= maximum, reason)
    return raw


def _coordination_proof(runtime):
    expected_path = (runtime.root / "buffer-preflight-reconciliation" /
                     COORDINATION_PROOF_NAME)
    _require(isinstance(REVIEWED_COORDINATION_PROOF_PATH, Path)
             and REVIEWED_COORDINATION_PROOF_PATH == expected_path
             and isinstance(REVIEWED_COORDINATION_PROOF_SHA256, str)
             and re.fullmatch(r"[a-f0-9]{64}",
                              REVIEWED_COORDINATION_PROOF_SHA256)
             and REVIEWED_COORDINATION_PROOF_SHA256
             == EXPECTED_COORDINATION_PROOF_SHA256,
             "coordination_proof_review")
    raw = _private_bytes(REVIEWED_COORDINATION_PROOF_PATH, "coordination_proof")
    _require(hashlib.sha256(raw).hexdigest()
             == REVIEWED_COORDINATION_PROOF_SHA256, "coordination_proof_changed")
    try:
        proof = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_release_transition_coordination_proof_invalid") from None
    fields = {"schemaVersion", "kind", "reference", "rawMessage",
              "rawMessageSha256", "rawMessageUtf8Bytes", "answer",
              "answerSha256", "answerUtf8Bytes"}
    _require(isinstance(proof, dict) and set(proof) == fields
             and raw == canonical(proof).encode()
             and type(proof.get("schemaVersion")) is int
             and proof.get("schemaVersion") == 1
             and proof.get("kind") == COORDINATION_PROOF_KIND
             and proof.get("reference") == COORDINATION_INSTRUCTION
             and isinstance(proof.get("rawMessage"), str)
             and isinstance(proof.get("answer"), str),
             "coordination_proof_invalid")
    raw_message = proof["rawMessage"].encode("utf-8")
    answer = proof["answer"].encode("utf-8")
    _require(type(proof.get("rawMessageUtf8Bytes")) is int
             and proof["rawMessageUtf8Bytes"] == len(raw_message)
             == COORDINATION_RAW_MESSAGE_UTF8_BYTES
             and proof.get("rawMessageSha256")
             == hashlib.sha256(raw_message).hexdigest()
             == COORDINATION_RAW_MESSAGE_SHA256
             and type(proof.get("answerUtf8Bytes")) is int
             and proof["answerUtf8Bytes"] == len(answer)
             == COORDINATION_ANSWER_UTF8_BYTES
             and proof.get("answerSha256")
             == hashlib.sha256(answer).hexdigest()
             == COORDINATION_ANSWER_SHA256,
             "coordination_proof_invalid")
    prefix = "<send_user_message_question_reply>\n"
    suffix = "\n</send_user_message_question_reply>\n"
    message = proof["rawMessage"]
    _require(message.startswith(prefix) and message.endswith(suffix),
             "coordination_proof_invalid")
    try:
        payload = json.loads(message[len(prefix):-len(suffix)])
    except (TypeError, ValueError):
        raise ValueError("buffer_release_transition_coordination_proof_invalid") from None
    _require(isinstance(payload, list) and len(payload) == 1
             and isinstance(payload[0], dict)
             and set(payload[0]) == {"questionItemId", "question", "answer"}
             and payload[0].get("answer") == proof["answer"],
             "coordination_proof_invalid")
    return raw, proof


def _json_bytes(path, expected_sha, reason):
    raw = base._bytes(path)
    _require(hashlib.sha256(raw).hexdigest() == expected_sha, reason)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_release_transition_" + reason) from None
    return raw, value


def _release_configuration():
    configured = (
        REVIEWED_TRANSITION_DEPENDENCY_PATHS,
        REVIEWED_TRANSITION_DEPENDENCY_RELEASE,
        REVIEWED_TRANSITION_ROOT_FREEZE_PATH,
        REVIEWED_TRANSITION_ROOT_FREEZE_SHA256,
        REVIEWED_TRANSITION_HANDOFF_PATH,
        REVIEWED_TRANSITION_HANDOFF_SHA256,
        REVIEWED_COORDINATION_PROOF_PATH,
        REVIEWED_COORDINATION_PROOF_SHA256,
    )
    if all(value is None for value in configured):
        return None
    _require(isinstance(REVIEWED_TRANSITION_DEPENDENCY_PATHS, dict)
             and len(REVIEWED_TRANSITION_DEPENDENCY_PATHS) == 37
             and isinstance(REVIEWED_TRANSITION_DEPENDENCY_RELEASE, dict)
             and isinstance(REVIEWED_TRANSITION_ROOT_FREEZE_PATH, Path)
             and REVIEWED_TRANSITION_ROOT_FREEZE_PATH.is_absolute()
             and isinstance(REVIEWED_TRANSITION_ROOT_FREEZE_SHA256, str)
             and re.fullmatch(r"[a-f0-9]{64}",
                              REVIEWED_TRANSITION_ROOT_FREEZE_SHA256)
             and isinstance(REVIEWED_TRANSITION_HANDOFF_PATH, Path)
             and REVIEWED_TRANSITION_HANDOFF_PATH.is_absolute()
             and isinstance(REVIEWED_TRANSITION_HANDOFF_SHA256, str)
             and re.fullmatch(r"[a-f0-9]{64}",
                              REVIEWED_TRANSITION_HANDOFF_SHA256)
             and isinstance(REVIEWED_COORDINATION_PROOF_PATH, Path)
             and REVIEWED_COORDINATION_PROOF_PATH.is_absolute()
             and isinstance(REVIEWED_COORDINATION_PROOF_SHA256, str)
             and REVIEWED_COORDINATION_PROOF_SHA256
             == EXPECTED_COORDINATION_PROOF_SHA256,
             "root_release_review")
    paths = REVIEWED_TRANSITION_DEPENDENCY_PATHS
    release = REVIEWED_TRANSITION_DEPENDENCY_RELEASE
    _require(all(isinstance(name, str)
                 and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", name)
                 and isinstance(path, Path) and path.is_absolute()
                 for name, path in paths.items()), "root_release_review")
    try:
        root = base.OWNER_ROOT.resolve(strict=False)
        resolved = {name: path.resolve(strict=False) for name, path in paths.items()}
        _require(len(set(resolved.values())) == 37
                 and all(path.is_relative_to(root) for path in resolved.values()),
                 "root_release_paths")
    except (OSError, RuntimeError, ValueError):
        raise ValueError("buffer_release_transition_root_release_paths") from None
    try:
        _require(REVIEWED_TRANSITION_ROOT_FREEZE_PATH.resolve(strict=False)
                 .is_relative_to(root), "root_freeze_path")
        _require(REVIEWED_TRANSITION_HANDOFF_PATH.resolve(strict=False)
                 .is_relative_to(root), "root_handoff_path")
    except (OSError, RuntimeError, ValueError) as error:
        if isinstance(error, ValueError) and str(error).startswith(
                "buffer_release_transition_"):
            raise
        raise ValueError("buffer_release_transition_root_handoff_path") from None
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
             and all(isinstance(value, str)
                     and re.fullmatch(r"[a-f0-9]{64}", value)
                     for value in (*previous.values(), *current.values())),
             "root_release_review")
    _require(base.OWNER_ENTRYPOINT.resolve(strict=False)
             == resolved[release["entrypoint"]], "root_entrypoint_not_selected")
    freeze_raw, freeze = _json_bytes(
        REVIEWED_TRANSITION_ROOT_FREEZE_PATH,
        REVIEWED_TRANSITION_ROOT_FREEZE_SHA256, "root_freeze_changed")
    _require(hashlib.sha256(freeze_raw).hexdigest() == EXPECTED_ROOT_FREEZE_SHA256,
             "root_freeze_changed")
    expected_freeze = {
        "schemaVersion": 1, "kind": ROOT_FREEZE_KIND,
        "ownerInstruction": {"reference": ROOT_OWNER_INSTRUCTION,
                             "sha256": ROOT_OWNER_INSTRUCTION_SHA256},
        "paths": {name: str(path) for name, path in paths.items()},
        "release": release,
    }
    _require(freeze == expected_freeze, "root_freeze_invalid")
    handoff_raw, handoff = _json_bytes(
        REVIEWED_TRANSITION_HANDOFF_PATH,
        REVIEWED_TRANSITION_HANDOFF_SHA256, "root_handoff_changed")
    _require(hashlib.sha256(handoff_raw).hexdigest() == EXPECTED_ROOT_HANDOFF_SHA256,
             "root_handoff_changed")
    _require(isinstance(handoff, dict), "root_handoff_invalid")
    freeze_binding = handoff.get("freeze") if isinstance(handoff, dict) else None
    coordination = handoff.get("coordination") if isinstance(handoff, dict) else None
    _require(handoff.get("schemaVersion") == 1
             and type(handoff.get("schemaVersion")) is int
             and handoff.get("kind") == ROOT_HANDOFF_KIND
             and handoff.get("selected") is False
             and handoff.get("approvalOrResumeAuthorityIssued") is False
             and handoff.get("operationNamespace") == "camp-buffer:v1"
             and handoff.get("claimRoot") == str(base.CLAIM_ROOT)
             and handoff.get("ownerEntrypoint")
             == str(paths[release["entrypoint"]])
             and handoff.get("waiterEntrypoint")
             == str(paths["waiter/execute-camp-waiter.mjs"])
             and isinstance(freeze_binding, dict)
             and freeze_binding.get("path")
             == str(REVIEWED_TRANSITION_ROOT_FREEZE_PATH)
             and freeze_binding.get("sha256") == EXPECTED_ROOT_FREEZE_SHA256
             and freeze_binding.get("sourceCount") == 37
             and isinstance(coordination, dict)
             and coordination.get("currentV12FreezePreservedSha256")
             == EXPECTED_OLD_ROOT_FREEZE_SHA256
             and coordination.get("oldFiniteV2PreservedSha256")
             == EXPECTED_V2_AUTHORIZATION_SHA256
             and coordination.get("legacyExact2Mode")
             == "legacy eight-call workflow; no initial_snapshot retrofit",
             "root_handoff_invalid")
    base._release_hashes(paths, release)
    return paths, json.loads(canonical(release))


def _historical_chain(runtime, old_raw, old, v2_raw, v2):
    _require(hashlib.sha256(v2_raw).hexdigest()
             == EXPECTED_V2_AUTHORIZATION_SHA256, "historical_v2_changed")
    configured = base._release_configuration(require_selected_entrypoint=False)
    _require(configured is not None, "historical_root_release_missing")
    old_paths, old_release = configured
    base._release_hashes(old_paths, old_release)
    previous_release = followup._v2_authorization(old_raw, old, v2_raw, v2)
    _require(previous_release == old_release, "historical_v2_invalid")
    old_freeze_raw, old_freeze = _json_bytes(
        followup.REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH,
        EXPECTED_OLD_ROOT_FREEZE_SHA256, "historical_root_freeze_changed")
    _require(hashlib.sha256(old_freeze_raw).hexdigest()
             == followup.REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256
             and old_freeze == {
                 "schemaVersion": 1,
                 "kind": followup.FOLLOWUP_OWNER_FREEZE_KIND,
                 "ownerInstruction": {
                     "reference": followup.FOLLOWUP_OWNER_INSTRUCTION,
                     "sha256": followup.FOLLOWUP_OWNER_INSTRUCTION_SHA256},
                 "paths": {name: str(path) for name, path in old_paths.items()},
                 "release": old_release}, "historical_root_freeze_invalid")
    old_manifest_raw, old_manifest = _json_bytes(
        followup.REVIEWED_MAIN_SOURCE_MANIFEST_PATH,
        EXPECTED_OLD_MAIN_MANIFEST_SHA256, "historical_main_manifest_changed")
    old_receipt_raw, old_receipt = _json_bytes(
        followup._main_source_receipt_path(runtime),
        EXPECTED_OLD_MAIN_RECEIPT_SHA256, "historical_main_receipt_changed")
    _require(isinstance(old_manifest, dict) and isinstance(old_receipt, dict)
             and type(old_manifest.get("schemaVersion")) is int
             and old_manifest.get("schemaVersion") == 1
             and type(old_receipt.get("schemaVersion")) is int
             and old_manifest.get("kind") == followup.MAIN_SOURCE_MANIFEST_KIND
             and old_manifest.get("deployCommit") == EXPECTED_OLD_DEPLOY_COMMIT
             and isinstance(old_manifest.get("configSha256"), str)
             and old_receipt == {
                 "schemaVersion": 1,
                 "kind": followup.MAIN_SOURCE_RECEIPT_KIND,
                 "sourceManifestPath":
                     str(followup.REVIEWED_MAIN_SOURCE_MANIFEST_PATH),
                 "sourceManifestSha256": hashlib.sha256(old_manifest_raw).hexdigest(),
                 "deployCommit": EXPECTED_OLD_DEPLOY_COMMIT,
                 "configSha256": old_manifest["configSha256"],
                 "bindings": old_manifest.get("bindings")},
             "historical_main_link_invalid")
    v3_path = (runtime.root / "buffer-preflight-reconciliation" /
               followup.FOLLOWUP_NAME)
    v3_raw, v3 = _json_bytes(
        v3_path, EXPECTED_V3_AUTHORIZATION_SHA256, "historical_v3_changed")
    markers, operations = followup._immutable_markers(old, v2)
    fields = {"schemaVersion", "kind", "scope", "baseAuthorizationSha256",
              "previousSuccessorSha256", "previousReleaseSha256",
              "ownerGrantSha256", "ownerInstructionReference",
              "ownerFreezeReceiptSha256", "mainSourceReceiptSha256",
              "markers", "operations", "release"}
    _require(isinstance(v3, dict) and set(v3) == fields
             and type(v3.get("schemaVersion")) is int
             and v3.get("schemaVersion") == 3
             and v3.get("kind") == followup.FOLLOWUP_KIND
             and v3.get("scope") == followup.FOLLOWUP_SCOPE
             and v3.get("baseAuthorizationSha256")
             == hashlib.sha256(old_raw).hexdigest()
             and v3.get("previousSuccessorSha256")
             == hashlib.sha256(v2_raw).hexdigest()
             and v3.get("previousReleaseSha256")
             == hashlib.sha256(canonical(old_release).encode()).hexdigest()
             and v3.get("ownerGrantSha256")
             == fingerprint(followup._expected_owner_grant())
             and v3.get("ownerInstructionReference")
             == followup.FOLLOWUP_OWNER_INSTRUCTION
             and v3.get("ownerFreezeReceiptSha256")
             == EXPECTED_OLD_ROOT_FREEZE_SHA256
             and v3.get("mainSourceReceiptSha256")
             == hashlib.sha256(old_receipt_raw).hexdigest()
             and v3.get("markers") == markers
             and v3.get("operations") == operations
             and v3.get("release") == old_release, "historical_v3_invalid")
    return {"v3Raw": v3_raw, "oldManifest": old_manifest,
            "oldManifestRaw": old_manifest_raw, "oldReceiptRaw": old_receipt_raw,
            "oldRelease": old_release, "markers": markers,
            "operations": operations}


def _bound_sources(paths, release, active_paths, active_hashes, reason):
    _require(isinstance(active_paths, dict) and isinstance(active_hashes, dict)
             and set(active_paths) == set(active_hashes), reason)
    expected = {**release["previousSha256"], **release["currentSha256"]}
    resolved = {name: path.resolve(strict=False) for name, path in paths.items()}
    for name, path in active_paths.items():
        _require(isinstance(name, str) and isinstance(path, Path)
                 and isinstance(active_hashes[name], str), reason)
        matches = [key for key, value in resolved.items()
                   if value == path.resolve(strict=False)]
        _require(len(matches) == 1 and expected[matches[0]] == active_hashes[name], reason)


def _main_source_bindings(runtime, paths, release):
    import buffer_admission_client as admission
    import buffer_owner_oauth_client as owner_client
    settings = runtime.config.get("buffer")
    _require(isinstance(settings, dict)
             and settings.get("initialSnapshotEnabled") is True
             and type(settings.get("dedupLookbackDays")) is int
             and settings.get("dedupLookbackDays") == 30,
             "main_source_binding")
    admission_entrypoint = admission._entrypoint()
    _require(admission_entrypoint is not None
             and admission_entrypoint.resolve(strict=False)
             == paths["waiter/execute-camp-waiter.mjs"].resolve(strict=False),
             "main_source_binding")
    _require(owner_client.BufferOwnerOAuthClient.initial_snapshot_capability() is True,
             "main_source_binding")
    owner_entrypoint = Path(owner_client.ENTRYPOINT)
    _require(owner_entrypoint.resolve(strict=False)
             == paths[release["entrypoint"]].resolve(strict=False),
             "main_source_binding")
    _bound_sources(paths, release, admission.REVIEWED_SOURCE_PATHS,
                   admission.REVIEWED_SOURCE_CURRENT_SHA256,
                   "main_source_binding")
    _bound_sources(paths, release, owner_client.REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS,
                   owner_client.REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256,
                   "main_source_binding")
    return {
        "admissionEntrypoint": str(admission_entrypoint),
        "admissionDependencyEntrypoint":
            str(admission.REVIEWED_DEPENDENCY_ENTRYPOINT),
        "admissionSourceSha256":
            json.loads(canonical(admission.REVIEWED_SOURCE_CURRENT_SHA256)),
        "admissionSourcePaths": {
            name: str(path) for name, path in admission.REVIEWED_SOURCE_PATHS.items()},
        "admissionControlSourcePath": str(admission.REVIEWED_CONTROL_SOURCE_PATH),
        "admissionControlSourceSha256": admission.REVIEWED_CONTROL_SOURCE_SHA256,
        "ownerEntrypoint": str(owner_entrypoint),
        "initialSnapshotEntrypoint":
            str(owner_client.REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT),
        "initialSnapshotSourceSha256": json.loads(canonical(
            owner_client.REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256)),
        "initialSnapshotSourcePaths": {
            name: str(path) for name, path in
            owner_client.REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS.items()},
        "initialSnapshotEnabled": True,
        "dedupLookbackDays": 30,
        "legacyExact2Mode": "legacy eight-call workflow; no initial_snapshot retrofit",
        "targets": json.loads(canonical(base.TARGETS)),
        "rootReleaseSha256": hashlib.sha256(canonical(release).encode()).hexdigest(),
    }


def _current_deploy_commit(repository):
    try:
        result = subprocess.run(
            [GIT, "-C", str(repository), "rev-parse", "--verify", "HEAD"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=False,
            env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/var/empty",
                 "LANG": "C", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        raise ValueError("buffer_release_transition_main_source_commit") from None
    value = result.stdout.decode("ascii", "strict").strip() if result.returncode == 0 else ""
    _require(re.fullmatch(r"[a-f0-9]{40}", value), "main_source_commit")
    return value


def _tracked_main_sources(repository):
    try:
        result = subprocess.run(
            [GIT, "-C", str(repository), "ls-files", "-z"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=False,
            env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/var/empty",
                 "LANG": "C", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        raise ValueError("buffer_release_transition_main_source_paths") from None
    _require(result.returncode == 0, "main_source_paths")
    names = result.stdout.decode("utf-8", "strict").split("\0")
    return frozenset(name for name in names if name in {"package.json", "package-lock.json"}
                     or name.startswith("scripts/editorial/")
                     and Path(name).suffix in {".py", ".mjs", ".js", ".json"}
                     and not Path(name).name.startswith("test_"))


def _require_tracked_clean(repository):
    try:
        result = subprocess.run(
            [GIT, "-C", str(repository), "status", "--porcelain",
             "--untracked-files=no"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=False,
            env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/var/empty",
                 "LANG": "C", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        raise ValueError("buffer_release_transition_main_source_dirty") from None
    _require(result.returncode == 0 and not result.stdout, "main_source_dirty")


def _config_delta(runtime, old_manifest):
    settings = runtime.config.get("buffer")
    _require(isinstance(settings, dict)
             and settings.get("initialSnapshotEnabled") is True
             and type(settings.get("dedupLookbackDays")) is int
             and settings.get("dedupLookbackDays") == 30, "config_delta")
    previous = copy.deepcopy(runtime.config)
    previous["buffer"].pop("initialSnapshotEnabled")
    _require(fingerprint(previous) == old_manifest.get("configSha256"), "config_delta")
    return {"buffer.initialSnapshotEnabled": {"from": "absent", "to": True}}


def _main_source_manifest(runtime):
    expected_path = (runtime.root / "buffer-preflight-reconciliation" /
                     MAIN_SOURCE_MANIFEST_NAME)
    _require(isinstance(REVIEWED_MAIN_SOURCE_MANIFEST_PATH, Path)
             and REVIEWED_MAIN_SOURCE_MANIFEST_PATH.is_absolute()
             and REVIEWED_MAIN_SOURCE_MANIFEST_PATH == expected_path,
             "main_source_manifest")
    raw = base._bytes(REVIEWED_MAIN_SOURCE_MANIFEST_PATH)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("buffer_release_transition_main_source_manifest") from None
    _require(isinstance(value, dict), "main_source_manifest")
    fields = {"schemaVersion", "kind", "repositoryRoot", "deployCommit",
              "sourcePaths", "sourceSha256", "configSha256",
              "previousConfigSha256", "configDelta", "bindings"}
    try:
        repository = Path(value.get("repositoryRoot"))
    except TypeError:
        repository = Path()
    sources = value.get("sourcePaths")
    hashes = value.get("sourceSha256")
    _require(set(value) == fields and type(value.get("schemaVersion")) is int
             and value.get("schemaVersion") == 2
             and value.get("kind") == MAIN_SOURCE_MANIFEST_KIND
             and repository.is_absolute() and repository.is_dir()
             and not repository.is_symlink()
             and isinstance(value.get("deployCommit"), str)
             and re.fullmatch(r"[a-f0-9]{40}", value["deployCommit"])
             and isinstance(sources, dict) and isinstance(hashes, dict)
             and set(sources) == set(hashes)
             and set(sources) == set(_tracked_main_sources(repository))
             and MAIN_SOURCE_REQUIRED_PATHS.issubset(sources)
             and isinstance(value.get("configSha256"), str)
             and re.fullmatch(r"[a-f0-9]{64}", value["configSha256"])
             and isinstance(value.get("previousConfigSha256"), str)
             and re.fullmatch(r"[a-f0-9]{64}", value["previousConfigSha256"]),
             "main_source_manifest")
    actual_hashes = {}
    for name, source in sources.items():
        _require(isinstance(name, str) and not name.startswith("/")
                 and ".." not in Path(name).parts
                 and isinstance(source, str) and Path(source).is_absolute()
                 and isinstance(hashes[name], str)
                 and re.fullmatch(r"[a-f0-9]{64}", hashes[name]),
                 "main_source_manifest")
        expected = (repository / name).resolve(strict=False)
        actual = Path(source).resolve(strict=False)
        _require(not Path(source).is_symlink() and actual == expected
                 and actual.is_relative_to(repository.resolve(strict=False)),
                 "main_source_path")
        actual_hashes[name] = hashlib.sha256(_safe_bytes(actual, "main_source_path")).hexdigest()
    _require(actual_hashes == hashes, "main_source_changed")
    _require(_current_deploy_commit(repository) == value["deployCommit"],
             "main_source_commit")
    _require_tracked_clean(repository)
    old_raw, old_manifest = _json_bytes(
        followup.REVIEWED_MAIN_SOURCE_MANIFEST_PATH,
        EXPECTED_OLD_MAIN_MANIFEST_SHA256, "historical_main_manifest_changed")
    del old_raw
    paths, release = _release_configuration()
    bindings = _main_source_bindings(runtime, paths, release)
    delta = _config_delta(runtime, old_manifest)
    _require(value.get("configSha256") == fingerprint(runtime.config)
             and value.get("previousConfigSha256") == old_manifest.get("configSha256")
             and value.get("configDelta") == delta
             and value.get("bindings") == bindings, "main_source_binding")
    return raw, value, bindings


def _main_source_receipt_path(runtime):
    return runtime.root / "buffer-preflight-reconciliation" / MAIN_SOURCE_RECEIPT_NAME


def _prepare_main_source_receipt_unlocked(runtime):
    raw, manifest, bindings = _main_source_manifest(runtime)
    return {"schemaVersion": 2, "kind": MAIN_SOURCE_RECEIPT_KIND,
            "sourceManifestPath": str(REVIEWED_MAIN_SOURCE_MANIFEST_PATH),
            "sourceManifestSha256": hashlib.sha256(raw).hexdigest(),
            "deployCommit": manifest["deployCommit"],
            "configSha256": manifest["configSha256"],
            "previousConfigSha256": manifest["previousConfigSha256"],
            "bindings": bindings}


@contextmanager
def _runtime_flock(runtime):
    path = runtime.root / "runtime.flock"
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                 and stat.S_IMODE(info.st_mode) == 0o600
                 and info.st_uid == os.getuid(), "runtime_lock")
    except (OSError, ValueError):
        if "fd" in locals():
            os.close(fd)
        raise ValueError("buffer_release_transition_runtime_lock") from None
    stream = os.fdopen(fd, "a+")
    try:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("buffer_release_transition_runtime_lock") from None
        yield
    finally:
        try:
            fcntl.flock(stream, fcntl.LOCK_UN)
        finally:
            stream.close()


def prepare_main_source_receipt(runtime):
    with _runtime_flock(runtime):
        return _prepare_main_source_receipt_unlocked(runtime)


def apply_main_source_receipt(runtime, receipt):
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
        raise ValueError("buffer_release_transition_main_source_receipt") from None
    _require(raw == canonical(receipt).encode() and receipt == expected,
             "main_source_receipt")
    return raw, receipt


def _legacy_exact_markers(runtime, old, *, require_no_claim):
    markers, operations = followup._exact_markers(
        runtime, old, require_no_claim=require_no_claim)
    for job_id, revision in base.TARGETS.items():
        path = runtime.root / "buffer-publications" / (revision + ".json")
        _, marker = base._read(path)
        _require("initialReadMode" not in marker
                 and marker.get("phase") == "dedup"
                 and marker.get("bufferRequests") == 1,
                 "legacy_marker_mode")
        _require(markers[job_id]["revision"] == revision, "legacy_marker_mode")
    return markers, operations


def _chain(runtime):
    old_raw, old = base._authorization(runtime)
    v2_raw, v2 = followup._read_v2(runtime)
    history = _historical_chain(runtime, old_raw, old, v2_raw, v2)
    return old_raw, old, v2_raw, v2, history


def _prepare_release_successor_v4(runtime, owner_grant):
    proof_raw, _proof = _coordination_proof(runtime)
    grant = _owner_grant(owner_grant)
    configured = _release_configuration()
    _require(configured is not None, "root_release_review")
    paths, release = configured
    main_raw, _ = _main_source_receipt(runtime)
    old_raw, old, v2_raw, _v2, history = _chain(runtime)
    markers, operations = _legacy_exact_markers(runtime, old, require_no_claim=True)
    return {
        "schemaVersion": 4, "kind": TRANSITION_KIND, "scope": TRANSITION_SCOPE,
        "baseAuthorizationSha256": hashlib.sha256(old_raw).hexdigest(),
        "previousSuccessorSha256": hashlib.sha256(v2_raw).hexdigest(),
        "previousFollowupSha256": hashlib.sha256(history["v3Raw"]).hexdigest(),
        "previousMainManifestSha256": hashlib.sha256(
            history["oldManifestRaw"]).hexdigest(),
        "previousMainReceiptSha256": hashlib.sha256(
            history["oldReceiptRaw"]).hexdigest(),
        "previousRootFreezeSha256": EXPECTED_OLD_ROOT_FREEZE_SHA256,
        "ownerGrantSha256": fingerprint(grant),
        "ownerInstructionReference": ROOT_OWNER_INSTRUCTION,
        "coordinationGrant": {
            "reference": COORDINATION_INSTRUCTION,
            "answerSha256": COORDINATION_ANSWER_SHA256},
        "coordinationRawMessageSha256": COORDINATION_RAW_MESSAGE_SHA256,
        "coordinationProofSha256": hashlib.sha256(proof_raw).hexdigest(),
        "rootHandoffSha256": EXPECTED_ROOT_HANDOFF_SHA256,
        "rootFreezeSha256": EXPECTED_ROOT_FREEZE_SHA256,
        "mainSourceReceiptSha256": hashlib.sha256(main_raw).hexdigest(),
        "markers": markers, "operations": operations, "release": release,
    }


def prepare_release_successor_v4(runtime, owner_grant):
    """Read-only V4 candidate; it never calls Root or a provider."""
    with _runtime_flock(runtime):
        return _prepare_release_successor_v4(runtime, owner_grant)


def apply_release_successor_v4(runtime, manifest, owner_grant):
    with _runtime_flock(runtime):
        _require(manifest == _prepare_release_successor_v4(runtime, owner_grant),
                 "state_drift")
        path = runtime.root / "buffer-preflight-reconciliation" / TRANSITION_NAME
        base._write_once(path, canonical(manifest).encode())
        return manifest


def _readiness_authorization_v4(runtime, job, old_raw, old, v2_raw, v2):
    proof_raw, _proof = _coordination_proof(runtime)
    configured = _release_configuration()
    _require(configured is not None, "root_release_review")
    _paths, release = configured
    main_raw, _ = _main_source_receipt(runtime)
    history = _historical_chain(runtime, old_raw, old, v2_raw, v2)
    _require(job.get("id") in base.TARGETS, "target")
    markers = history["markers"]
    operations = history["operations"]
    index = list(base.TARGETS).index(job["id"])
    current = followup._exact_target_marker(
        runtime, old, job["id"], operations[index], require_no_claim=False)
    _require(current == markers[job["id"]], "authorization")
    _, marker = base._read(runtime.root / "buffer-publications" /
                           (base.TARGETS[job["id"]] + ".json"))
    _require("initialReadMode" not in marker, "legacy_marker_mode")
    path = runtime.root / "buffer-preflight-reconciliation" / TRANSITION_NAME
    _require(path.is_file() and not path.is_symlink(), "authorization_missing")
    _, successor = base._read(path)
    expected = {
        "schemaVersion": 4, "kind": TRANSITION_KIND, "scope": TRANSITION_SCOPE,
        "baseAuthorizationSha256": hashlib.sha256(old_raw).hexdigest(),
        "previousSuccessorSha256": hashlib.sha256(v2_raw).hexdigest(),
        "previousFollowupSha256": hashlib.sha256(history["v3Raw"]).hexdigest(),
        "previousMainManifestSha256": hashlib.sha256(
            history["oldManifestRaw"]).hexdigest(),
        "previousMainReceiptSha256": hashlib.sha256(
            history["oldReceiptRaw"]).hexdigest(),
        "previousRootFreezeSha256": EXPECTED_OLD_ROOT_FREEZE_SHA256,
        "ownerGrantSha256": fingerprint(expected_owner_grant()),
        "ownerInstructionReference": ROOT_OWNER_INSTRUCTION,
        "coordinationGrant": {
            "reference": COORDINATION_INSTRUCTION,
            "answerSha256": COORDINATION_ANSWER_SHA256},
        "coordinationRawMessageSha256": COORDINATION_RAW_MESSAGE_SHA256,
        "coordinationProofSha256": hashlib.sha256(proof_raw).hexdigest(),
        "rootHandoffSha256": EXPECTED_ROOT_HANDOFF_SHA256,
        "rootFreezeSha256": EXPECTED_ROOT_FREEZE_SHA256,
        "mainSourceReceiptSha256": hashlib.sha256(main_raw).hexdigest(),
        "markers": markers, "operations": operations, "release": release,
    }
    _require(successor == expected, "authorization")
    return successor


def readiness_authorization(runtime, job, old_raw, old, v2_raw, v2):
    from buffer_dispatcher_source_rebind import (
        readiness_authorization as rebind_authorization,
        source_rebind_enabled,
    )
    if source_rebind_enabled():
        return rebind_authorization(runtime, job, old_raw, old, v2_raw, v2)
    return _readiness_authorization_v4(runtime, job, old_raw, old, v2_raw, v2)


def claim_authorization(runtime, job):
    old_raw, old = base._authorization(runtime)
    v2_raw, v2 = followup._read_v2(runtime)
    return readiness_authorization(runtime, job, old_raw, old, v2_raw, v2)
