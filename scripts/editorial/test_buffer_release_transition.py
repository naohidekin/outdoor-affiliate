"""Offline tests for the forward-only Buffer release transition V4."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

import buffer_admission_client as admission
import buffer_dispatcher_source_rebind as source_rebind
import buffer_owner_oauth_client as owner_client
import buffer_preflight_reconciliation as base
import buffer_release_followup as followup
import buffer_release_transition as transition
from ledger import canonical, fingerprint
import test_buffer_release_followup as followup_fixture


NOW = followup_fixture.NOW


ROOT_KEYS = (
    "contracts/fair-admission-contract-v1.md",
    "contracts/initial-snapshot-contract-v1.md",
    "installation/source-installed.json",
    "v1/execute-camp-buffer.mjs", "v1/runtime.mjs", "v1/transport.mjs",
    "v2/authority.py",
    "v3/authority.py", "v3/camp-initial-read-proof.py", "v3/contract.json",
    "v3/deadline.mjs", "v3/error-catalog.json", "v3/execute-camp-buffer.mjs",
    "v3/execution-policy-v1.json", "v3/fixture-request.json",
    "v3/fixture-response.json", "v3/package.json", "v3/protocol.mjs",
    "v3/request.schema.json", "v3/response.schema.json", "v3/runtime.mjs",
    "v3/test/authority-fixtures.py", "v3/test/protocol.test.mjs",
    "v3/test/runtime.test.mjs", "v3/test/transport.test.mjs", "v3/transport.mjs",
    "waiter/camp-initial-read-proof.py", "waiter/execute-camp-waiter.mjs",
    "waiter/waiter-authority.py", "waiter/waiter-production-schedule.py",
    "waiter/waiter-runtime.mjs", "worker/release-manifest.json",
    "worker/src/buffer-budget-projection.mjs", "worker/src/buffer-governor.mjs",
    "worker/src/camp-buffer-priority.mjs", "worker/src/camp-fair-admission.mjs",
    "worker/src/camp-waiter-binding.mjs",
)

MAIN_PATHS = (
    "package.json", "package-lock.json",
    "scripts/editorial/buffer_admission_client.py",
    "scripts/editorial/buffer_owner_oauth_client.py",
    "scripts/editorial/buffer_preflight_reconciliation.py",
    "scripts/editorial/buffer_publisher.py",
    "scripts/editorial/buffer_release_followup.py",
    "scripts/editorial/buffer_release_transition.py",
    "scripts/editorial/runtime.py",
)


class ReleaseTransitionTests(followup_fixture.ReleaseFollowupTests):
    def setUp(self):
        super().setUp()
        for name in (
                "REVIEWED_SOURCE_MANIFEST_PATH",
                "REVIEWED_PARENT_AUTHORIZATION_SHA256",
                "REVIEWED_PARENT_MANIFEST_SHA256",
                "REVIEWED_PARENT_RECEIPT_SHA256"):
            self._start_patch(source_rebind, name, None)

    def _patch(self, target, name, value):
        self._start_patch(target, name, value)

    def _prepare_v3_history(self):
        self._install_v2()
        self._arm_followup()
        # The production V3 rebind preserved the selected V12 release. Replace
        # the older fixture's synthetic owner-release change with that shape.
        old_paths, old_release = base._release_configuration(
            require_selected_entrypoint=False)
        freeze = {"schemaVersion": 1, "kind": followup.FOLLOWUP_OWNER_FREEZE_KIND,
                  "ownerInstruction": {
                      "reference": followup.FOLLOWUP_OWNER_INSTRUCTION,
                      "sha256": followup.FOLLOWUP_OWNER_INSTRUCTION_SHA256},
                  "paths": {name: str(path) for name, path in old_paths.items()},
                  "release": old_release}
        current_freeze = self.owner / "current-v12-followup-freeze.json"
        current_freeze.write_bytes(canonical(freeze).encode())
        current_freeze.chmod(0o600)
        self._patch(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_PATHS", old_paths)
        self._patch(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE", old_release)
        self._patch(followup, "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH",
                    current_freeze)
        self._patch(followup, "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256",
                    hashlib.sha256(current_freeze.read_bytes()).hexdigest())
        self._patch(followup, "REVIEWED_FOLLOWUP_ENTRYPOINT", self.v2_entrypoint)
        self._patch(base, "OWNER_ENTRYPOINT", self.v2_entrypoint)
        self.followup_paths = old_paths
        self.followup_release = old_release
        self.followup_freeze = current_freeze
        self.followup_entrypoint = self.v2_entrypoint
        self.runtime.config["buffer"]["dedupLookbackDays"] = 30
        old_manifest = json.loads(self.main_source_manifest.read_text())
        old_manifest["configSha256"] = fingerprint(self.runtime.config)
        self.main_source_manifest.write_bytes(canonical(old_manifest).encode())
        old_receipt = followup._prepare_main_source_receipt_unlocked(self.runtime)
        self.main_source_receipt.write_bytes(canonical(old_receipt).encode())
        v3 = followup.prepare_release_successor_v3(self.runtime, self._grant())
        followup.apply_release_successor_v3(self.runtime, v3, self._grant())
        self.old_main_manifest_raw = self.main_source_manifest.read_bytes()
        self.old_main_receipt_raw = self.main_source_receipt.read_bytes()
        self.v3_path = (self.root / "buffer-preflight-reconciliation" /
                        followup.FOLLOWUP_NAME)
        self.v3_raw = self.v3_path.read_bytes()
        return v3

    def _install_root_v13(self):
        root = self.owner.resolve(strict=False) / "x-auto-poster" / "root-v13"
        paths = {}
        for index, name in enumerate(ROOT_KEYS):
            path = root / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(("root-v13:" + str(index) + ":" + name).encode())
            path.chmod(0o600)
            paths[name] = path
        previous_names = set(ROOT_KEYS[3:6])
        previous = {name: hashlib.sha256(paths[name].read_bytes()).hexdigest()
                    for name in previous_names}
        current = {name: hashlib.sha256(paths[name].read_bytes()).hexdigest()
                   for name in ROOT_KEYS if name not in previous_names}
        release = {"schemaVersion": 1, "reviewId": "buffer-general-v13-fixture",
                   "entrypoint": "v3/execute-camp-buffer.mjs",
                   "operationNamespace": "camp-buffer:v1",
                   "claimRoot": str(self.claims),
                   "previousSha256": previous, "currentSha256": current}
        freeze = {"schemaVersion": 1, "kind": transition.ROOT_FREEZE_KIND,
                  "ownerInstruction": {
                      "reference": transition.ROOT_OWNER_INSTRUCTION,
                      "sha256": transition.ROOT_OWNER_INSTRUCTION_SHA256},
                  "paths": {name: str(path) for name, path in paths.items()},
                  "release": release}
        freeze_path = root / "root-freeze-v13.json"
        freeze_path.write_bytes(canonical(freeze).encode())
        freeze_path.chmod(0o600)
        handoff = {
            "schemaVersion": 1, "kind": transition.ROOT_HANDOFF_KIND,
            "selected": False, "approvalOrResumeAuthorityIssued": False,
            "ownerEntrypoint": str(paths[release["entrypoint"]]),
            "waiterEntrypoint": str(paths["waiter/execute-camp-waiter.mjs"]),
            "operationNamespace": "camp-buffer:v1", "claimRoot": str(self.claims),
            "freeze": {"path": str(freeze_path),
                       "sha256": hashlib.sha256(freeze_path.read_bytes()).hexdigest(),
                       "sourceCount": 37},
            "coordination": {
                "currentV12FreezePreservedSha256":
                    transition.EXPECTED_OLD_ROOT_FREEZE_SHA256,
                "oldFiniteV2PreservedSha256": self.v2_sha,
                "legacyExact2Mode":
                    "legacy eight-call workflow; no initial_snapshot retrofit"},
        }
        handoff_path = root / "root-handoff.json"
        handoff_path.write_bytes(canonical(handoff).encode())
        handoff_path.chmod(0o600)
        for name, value in {
                "REVIEWED_TRANSITION_DEPENDENCY_PATHS": paths,
                "REVIEWED_TRANSITION_DEPENDENCY_RELEASE": release,
                "REVIEWED_TRANSITION_ROOT_FREEZE_PATH": freeze_path,
                "REVIEWED_TRANSITION_ROOT_FREEZE_SHA256":
                    hashlib.sha256(freeze_path.read_bytes()).hexdigest(),
                "REVIEWED_TRANSITION_HANDOFF_PATH": handoff_path,
                "REVIEWED_TRANSITION_HANDOFF_SHA256":
                    hashlib.sha256(handoff_path.read_bytes()).hexdigest(),
        }.items():
            self._patch(transition, name, value)
        self._patch(transition, "EXPECTED_ROOT_HANDOFF_SHA256",
                    hashlib.sha256(handoff_path.read_bytes()).hexdigest())
        self._patch(transition, "EXPECTED_ROOT_FREEZE_SHA256",
                    hashlib.sha256(freeze_path.read_bytes()).hexdigest())
        self._patch(base, "OWNER_ENTRYPOINT", paths[release["entrypoint"]])
        self.root_v13_paths = paths
        self.root_v13_release = release
        self.root_v13_freeze = freeze_path
        self.root_v13_handoff = handoff_path
        self._arm_active_features(paths)

    def _arm_active_features(self, paths):
        self._patch(admission, "OWNER_HOME", str(self.owner.resolve(strict=False)))
        self._patch(owner_client, "OWNER_HOME", str(self.owner.resolve(strict=False)))
        waiter_paths = {
            "entrypoint": paths["waiter/execute-camp-waiter.mjs"],
            "runtime": paths["waiter/waiter-runtime.mjs"],
            "waiterAuthority": paths["waiter/waiter-authority.py"],
            "ownerAuthority": paths["v2/authority.py"],
            "control": paths["contracts/fair-admission-contract-v1.md"],
            "readHelper": paths["worker/src/camp-waiter-binding.mjs"],
            "fairAdmission": paths["worker/src/camp-fair-admission.mjs"],
            "budgetProjection": paths["worker/src/buffer-budget-projection.mjs"],
            "priority": paths["worker/src/camp-buffer-priority.mjs"],
        }
        waiter_hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for name, path in waiter_paths.items()}
        for name, value in {
                "ENTRYPOINT": waiter_paths["entrypoint"],
                "EXPECTED_ENTRYPOINT": waiter_paths["entrypoint"],
                "REVIEWED_DEPENDENCY_ENTRYPOINT": waiter_paths["entrypoint"],
                "REVIEWED_CONTROL_SOURCE_PATH": waiter_paths["control"],
                "REVIEWED_CONTROL_SOURCE_SHA256": waiter_hashes["control"],
                "REVIEWED_SOURCE_PATHS": waiter_paths,
                "REVIEWED_SOURCE_CURRENT_SHA256": waiter_hashes,
        }.items():
            self._patch(admission, name, value)
        owner_paths = {
            "entrypoint": paths["v3/execute-camp-buffer.mjs"],
            "contract": paths["contracts/initial-snapshot-contract-v1.md"],
            "runtime": paths["v3/runtime.mjs"],
            "authority": paths["v3/authority.py"],
            "query": paths["v3/protocol.mjs"],
            "sanitizer": paths["v3/protocol.mjs"],
            "receipt": paths["v3/transport.mjs"],
            "claim": paths["v3/transport.mjs"],
            "transport": paths["v3/transport.mjs"],
            "governor": paths["worker/src/buffer-governor.mjs"],
        }
        owner_hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest()
                        for name, path in owner_paths.items()}
        self._patch(owner_client, "ENTRYPOINT", str(owner_paths["entrypoint"]))
        self._patch(owner_client, "INITIAL_SNAPSHOT_CONTRACT_SHA256",
                    owner_hashes["contract"])
        self._patch(owner_client, "REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT",
                    owner_paths["entrypoint"])
        self._patch(owner_client, "REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS", owner_paths)
        self._patch(owner_client, "REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256", owner_hashes)

    def _install_main_v2(self):
        repository = self.root / "main-v4"
        for name in MAIN_PATHS:
            path = repository / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(("main-v4:" + name).encode())
        subprocess.run(["/usr/bin/git", "init", "-q", str(repository)], check=True)
        subprocess.run(["/usr/bin/git", "-C", str(repository), "add", "."], check=True)
        subprocess.run(["/usr/bin/git", "-C", str(repository), "-c", "user.name=Fixture",
                        "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture"],
                       check=True)
        head = subprocess.run(["/usr/bin/git", "-C", str(repository), "rev-parse", "HEAD"],
                              check=True, capture_output=True, text=True).stdout.strip()
        source_paths = {name: str(repository / name) for name in MAIN_PATHS}
        source_hashes = {name: hashlib.sha256((repository / name).read_bytes()).hexdigest()
                         for name in MAIN_PATHS}
        self.runtime.config["buffer"].update(
            {"dedupLookbackDays": 30, "initialSnapshotEnabled": True})
        bindings = transition._main_source_bindings(self.runtime, *transition._release_configuration())
        old_config_sha = json.loads(self.old_main_manifest_raw)["configSha256"]
        manifest = {
            "schemaVersion": 2, "kind": transition.MAIN_SOURCE_MANIFEST_KIND,
            "repositoryRoot": str(repository), "deployCommit": head,
            "sourcePaths": source_paths, "sourceSha256": source_hashes,
            "configSha256": fingerprint(self.runtime.config),
            "previousConfigSha256": old_config_sha,
            "configDelta": {"buffer.initialSnapshotEnabled": {"from": "absent", "to": True}},
            "bindings": bindings,
        }
        path = (self.root / "buffer-preflight-reconciliation" /
                transition.MAIN_SOURCE_MANIFEST_NAME)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(canonical(manifest).encode())
        path.chmod(0o600)
        self._patch(transition, "REVIEWED_MAIN_SOURCE_MANIFEST_PATH", path)
        receipt = transition.prepare_main_source_receipt(self.runtime)
        transition.apply_main_source_receipt(self.runtime, receipt)
        self.main_v2_repository = repository
        self.main_v2_manifest = path
        self.main_v2_receipt = (self.root / "buffer-preflight-reconciliation" /
                                transition.MAIN_SOURCE_RECEIPT_NAME)

    def _arm_history(self):
        self._patch(transition, "EXPECTED_V2_AUTHORIZATION_SHA256", self.v2_sha)
        self._patch(transition, "EXPECTED_V3_AUTHORIZATION_SHA256",
                    hashlib.sha256(self.v3_raw).hexdigest())
        self._patch(transition, "EXPECTED_OLD_MAIN_MANIFEST_SHA256",
                    hashlib.sha256(self.old_main_manifest_raw).hexdigest())
        self._patch(transition, "EXPECTED_OLD_MAIN_RECEIPT_SHA256",
                    hashlib.sha256(self.old_main_receipt_raw).hexdigest())
        self._patch(transition, "EXPECTED_OLD_ROOT_FREEZE_SHA256",
                    hashlib.sha256(self.followup_freeze.read_bytes()).hexdigest())
        self._patch(transition, "EXPECTED_OLD_DEPLOY_COMMIT", "d" * 40)
        self._install_coordination_proof()

    def _install_coordination_proof(self):
        answer = "fixture coordination answer"
        payload = [{"questionItemId": "fixture", "question": "fixture?",
                    "answer": answer}]
        raw_message = ("<send_user_message_question_reply>\n"
                       + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                       + "\n</send_user_message_question_reply>\n")
        raw_bytes = raw_message.encode("utf-8")
        answer_bytes = answer.encode("utf-8")
        proof = {
            "schemaVersion": 1,
            "kind": transition.COORDINATION_PROOF_KIND,
            "reference": transition.COORDINATION_INSTRUCTION,
            "rawMessage": raw_message,
            "rawMessageSha256": hashlib.sha256(raw_bytes).hexdigest(),
            "rawMessageUtf8Bytes": len(raw_bytes),
            "answer": answer,
            "answerSha256": hashlib.sha256(answer_bytes).hexdigest(),
            "answerUtf8Bytes": len(answer_bytes),
        }
        path = (self.root / "buffer-preflight-reconciliation" /
                transition.COORDINATION_PROOF_NAME)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(canonical(proof).encode())
        path.chmod(0o600)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self._patch(transition, "COORDINATION_RAW_MESSAGE_SHA256",
                    proof["rawMessageSha256"])
        self._patch(transition, "COORDINATION_RAW_MESSAGE_UTF8_BYTES",
                    proof["rawMessageUtf8Bytes"])
        self._patch(transition, "COORDINATION_ANSWER_SHA256", proof["answerSha256"])
        self._patch(transition, "COORDINATION_ANSWER_UTF8_BYTES",
                    proof["answerUtf8Bytes"])
        self._patch(transition, "EXPECTED_COORDINATION_PROOF_SHA256", digest)
        self._patch(transition, "REVIEWED_COORDINATION_PROOF_PATH", path)
        self._patch(transition, "REVIEWED_COORDINATION_PROOF_SHA256", digest)
        self.coordination_proof = path

    def _ready_v4(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        manifest = transition.prepare_release_successor_v4(
            self.runtime, transition.expected_owner_grant())
        transition.apply_release_successor_v4(
            self.runtime, manifest, transition.expected_owner_grant())
        return manifest

    def test_default_disabled_keeps_v3_selector(self):
        v3 = self._prepare_v3_history()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        old_raw, old, v2_raw, v2 = self._chain()
        self.assertFalse(transition.transition_enabled())
        self.assertEqual(v3, followup.readiness_authorization(
            self.runtime, job, old_raw, old, v2_raw, v2))

    def test_prepare_apply_binds_history_root_main_and_changes_no_existing_state(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        before = {path: path.read_bytes() for path in (
            self.v3_path, self.main_source_manifest, self.main_source_receipt)}
        jobs = copy.deepcopy(self.runtime.ledger.jobs)
        grant = transition.expected_owner_grant()
        self.assertEqual({
            "reference": transition.COORDINATION_INSTRUCTION,
            "answerSha256": transition.COORDINATION_ANSWER_SHA256,
        }, grant["coordinationGrant"])
        self.assertEqual(transition.COORDINATION_RAW_MESSAGE_SHA256,
                         grant["coordinationRawMessageSha256"])
        self.assertEqual(hashlib.sha256(self.coordination_proof.read_bytes()).hexdigest(),
                         grant["coordinationProofSha256"])
        manifest = transition.prepare_release_successor_v4(self.runtime, grant)
        v4_path = (self.root / "buffer-preflight-reconciliation" /
                   transition.TRANSITION_NAME)
        self.assertFalse(v4_path.exists() or v4_path.is_symlink())
        self.assertEqual(4, manifest["schemaVersion"])
        self.assertEqual(hashlib.sha256(self.v3_raw).hexdigest(),
                         manifest["previousFollowupSha256"])
        self.assertEqual(hashlib.sha256(self.main_v2_receipt.read_bytes()).hexdigest(),
                         manifest["mainSourceReceiptSha256"])
        self.assertEqual({
            "reference": transition.COORDINATION_INSTRUCTION,
            "answerSha256": transition.COORDINATION_ANSWER_SHA256,
        }, manifest["coordinationGrant"])
        self.assertEqual(transition.COORDINATION_RAW_MESSAGE_SHA256,
                         manifest["coordinationRawMessageSha256"])
        self.assertEqual(hashlib.sha256(self.coordination_proof.read_bytes()).hexdigest(),
                         manifest["coordinationProofSha256"])
        self.assertNotIn("coordinationReference", manifest)
        self.assertNotIn("coordinationAnswerSha256", manifest)
        transition.apply_release_successor_v4(self.runtime, manifest, grant)
        self.assertEqual(jobs, self.runtime.ledger.jobs)
        self.assertEqual(before, {path: path.read_bytes() for path in before})
        with self.assertRaisesRegex(ValueError, "already_applied"):
            transition.apply_release_successor_v4(self.runtime, manifest, grant)

    def test_rejects_old_grant_historical_raw_and_new_root_drift(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        with self.assertRaisesRegex(ValueError, "owner_grant"):
            transition.prepare_release_successor_v4(self.runtime, self._grant())
        cases = ((self.v3_path, "historical_v3"),
                 (self.main_source_manifest, "historical_main_manifest"),
                 (self.main_source_receipt, "historical_main_receipt"),
                 (self.followup_freeze, "historical_root_freeze"),
                 (self.root_v13_freeze, "root_freeze"),
                 (self.root_v13_handoff, "root_handoff"))
        grant = transition.expected_owner_grant()
        for path, reason in cases:
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                path.write_bytes(raw + b" ")
                with self.assertRaisesRegex(ValueError, reason):
                    transition.prepare_release_successor_v4(self.runtime, grant)
                path.write_bytes(raw)
        outside = self.root / "copied-root-handoff.json"
        outside.write_bytes(self.root_v13_handoff.read_bytes())
        outside.chmod(0o600)
        with patch.object(transition, "REVIEWED_TRANSITION_HANDOFF_PATH", outside):
            with self.assertRaisesRegex(ValueError, "root_handoff_path"):
                transition.prepare_release_successor_v4(self.runtime, grant)

    def test_rejects_config_source_approval_owner_effect_and_existing_claim(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        grant = transition.expected_owner_grant()
        source = self.main_v2_repository / "scripts/editorial/runtime.py"
        source_raw = source.read_bytes()
        source.write_bytes(source_raw + b"drift")
        with self.assertRaisesRegex(ValueError, "main_source_changed"):
            transition.prepare_release_successor_v4(self.runtime, grant)
        source.write_bytes(source_raw)
        self.runtime.config["buffer"]["maxBufferRequestsPerPost"] = 19
        with self.assertRaisesRegex(ValueError, "config_delta"):
            transition.prepare_release_successor_v4(self.runtime, grant)
        self.runtime.config["buffer"].pop("maxBufferRequestsPerPost")
        first = next(iter(base.TARGETS))
        approval = copy.deepcopy(self.runtime.ledger.jobs[first]["social"]["approval"])
        self.runtime.ledger.jobs[first]["social"]["approval"]["request_id"] = "changed"
        with self.assertRaises(ValueError):
            transition.prepare_release_successor_v4(self.runtime, grant)
        self.runtime.ledger.jobs[first]["social"]["approval"] = approval
        operation = self.old_manifest["ownerEvidence"]["operations"][0]
        with sqlite3.connect(self.governor) as db:
            db.execute("INSERT INTO buffer_requests VALUES (?)", (operation,))
        with self.assertRaisesRegex(ValueError, "owner_operation_exists"):
            transition.prepare_release_successor_v4(self.runtime, grant)
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_requests")
        claim = self.root / "buffer-preflight-reconciliation" / (first + "-resume-claim.json")
        claim.symlink_to(self.root / "missing")
        with self.assertRaisesRegex(ValueError, "resume_claim_exists"):
            transition.prepare_release_successor_v4(self.runtime, grant)

    def test_main_receipt_is_write_once_and_runtime_locked(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        receipt = transition.prepare_main_source_receipt(self.runtime)
        with self.assertRaisesRegex(ValueError, "already_applied"):
            transition.apply_main_source_receipt(self.runtime, receipt)
        self.main_v2_receipt.unlink()
        stream = (self.root / "runtime.flock").open("a+")
        import fcntl
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "runtime_lock"):
                transition.prepare_main_source_receipt(self.runtime)
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)
            stream.close()

    def test_v4_apply_holds_one_runtime_lease_and_writes_nothing_when_busy(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        grant = transition.expected_owner_grant()
        manifest = transition.prepare_release_successor_v4(self.runtime, grant)
        target = (self.root / "buffer-preflight-reconciliation" /
                  transition.TRANSITION_NAME)
        stream = (self.root / "runtime.flock").open("a+")
        import fcntl
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "runtime_lock"):
                transition.apply_release_successor_v4(
                    self.runtime, manifest, grant)
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)
            stream.close()
        self.assertFalse(target.exists() or target.is_symlink())

    def test_public_v4_operator_rejects_symlink_or_public_runtime_lock(self):
        lock = self.root / "runtime.flock"
        target = self.root / "alternate-runtime-lock"
        target.write_text("")
        target.chmod(0o600)
        lock.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "runtime_lock"):
            transition.prepare_release_successor_v4(self.runtime, {})
        lock.unlink()
        lock.write_text("")
        lock.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "runtime_lock"):
            transition.prepare_release_successor_v4(self.runtime, {})

    def test_coordination_proof_is_canonical_private_and_answer_bound(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        grant = transition.expected_owner_grant()
        raw = self.coordination_proof.read_bytes()
        self.coordination_proof.write_bytes(raw + b" ")
        with self.assertRaisesRegex(ValueError, "coordination_proof"):
            transition.prepare_release_successor_v4(self.runtime, grant)
        self.coordination_proof.write_bytes(raw)
        self.coordination_proof.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "coordination_proof"):
            transition.prepare_release_successor_v4(self.runtime, grant)
        self.coordination_proof.chmod(0o600)
        real = self.coordination_proof.with_suffix(".real")
        self.coordination_proof.rename(real)
        self.coordination_proof.symlink_to(real)
        with self.assertRaisesRegex(ValueError, "coordination_proof"):
            transition.prepare_release_successor_v4(self.runtime, grant)
        self.coordination_proof.unlink()
        real.rename(self.coordination_proof)
        hardlink = self.coordination_proof.with_suffix(".hardlink")
        os.link(self.coordination_proof, hardlink)
        with self.assertRaisesRegex(ValueError, "coordination_proof"):
            transition.prepare_release_successor_v4(self.runtime, grant)
        hardlink.unlink()
        proof = json.loads(raw)
        proof["answer"] = "different answer"
        proof["answerUtf8Bytes"] = len(proof["answer"].encode("utf-8"))
        proof["answerSha256"] = hashlib.sha256(
            proof["answer"].encode("utf-8")).hexdigest()
        changed = canonical(proof).encode()
        self.coordination_proof.write_bytes(changed)
        digest = hashlib.sha256(changed).hexdigest()
        with patch.object(transition, "EXPECTED_COORDINATION_PROOF_SHA256", digest), \
             patch.object(transition, "REVIEWED_COORDINATION_PROOF_SHA256", digest), \
             patch.object(transition, "COORDINATION_ANSWER_SHA256",
                          proof["answerSha256"]), \
             patch.object(transition, "COORDINATION_ANSWER_UTF8_BYTES",
                          proof["answerUtf8Bytes"]):
            with self.assertRaisesRegex(ValueError, "coordination_proof"):
                transition.prepare_release_successor_v4(
                    self.runtime, transition.expected_owner_grant())

    def test_main_manifest_cannot_bind_dirty_tracked_bytes_to_clean_head(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self._install_main_v2()
        source = self.main_v2_repository / "scripts/editorial/runtime.py"
        source.write_bytes(source.read_bytes() + b"dirty")
        manifest = json.loads(self.main_v2_manifest.read_text())
        manifest["sourceSha256"]["scripts/editorial/runtime.py"] = hashlib.sha256(
            source.read_bytes()).hexdigest()
        self.main_v2_manifest.write_bytes(canonical(manifest).encode())
        with self.assertRaisesRegex(ValueError, "main_source_dirty"):
            transition.prepare_main_source_receipt(self.runtime)

    def test_sibling_progress_allows_other_claim_but_drift_and_reclaim_fail(self):
        manifest = self._ready_v4()
        first, second = tuple(base.TARGETS)
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()
        first_job = self.runtime.ledger.get_job(first)
        first_ready = base.readiness(self.runtime, first_job, NOW)
        self.assertEqual(fingerprint(manifest), first_ready["manifestSha256"])
        base.claim(self.runtime, first_job, first_ready)
        self._progress_target(first)
        second_job = self.runtime.ledger.get_job(second)
        second_ready = base.readiness(self.runtime, second_job, NOW)
        base.claim(self.runtime, second_job, second_ready)
        with self.assertRaises(ValueError):
            base.claim(self.runtime, first_job, first_ready)
        second_claim = (self.root / "buffer-preflight-reconciliation" /
                        (second + "-resume-claim.json"))
        self.assertTrue(second_claim.is_file())

    def test_sibling_progress_does_not_hide_untouched_target_drift(self):
        self._ready_v4()
        first, second = tuple(base.TARGETS)
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()
        first_job = self.runtime.ledger.get_job(first)
        base.claim(self.runtime, first_job, base.readiness(self.runtime, first_job, NOW))
        self._progress_target(first)
        marker_path = (self.root / "buffer-publications" /
                       (base.TARGETS[second] + ".json"))
        marker = json.loads(marker_path.read_text())
        marker["bufferRequests"] = 2
        marker_path.write_bytes(canonical(marker).encode())
        with self.assertRaisesRegex(ValueError, "marker_archive|authorization"):
            base.readiness(self.runtime, self.runtime.ledger.get_job(second), NOW)

    def test_claim_revalidates_v4_source_root_marker_and_manifest(self):
        manifest = self._ready_v4()
        job_id = next(iter(base.TARGETS))
        job = self.runtime.ledger.get_job(job_id)
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()
        ready = base.readiness(self.runtime, job, NOW)
        claim = self.root / "buffer-preflight-reconciliation" / (job_id + "-resume-claim.json")
        source = self.main_v2_repository / "scripts/editorial/runtime.py"
        raw = source.read_bytes()
        source.write_bytes(raw + b"drift")
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        source.write_bytes(raw)
        leaf = self.root_v13_paths["v3/runtime.mjs"]
        raw = leaf.read_bytes()
        leaf.write_bytes(raw + b"drift")
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        leaf.write_bytes(raw)
        path = self.root / "buffer-preflight-reconciliation" / transition.TRANSITION_NAME
        raw = path.read_bytes()
        changed = copy.deepcopy(manifest)
        changed["markers"]["third-target"] = copy.deepcopy(
            next(iter(changed["markers"].values())))
        path.write_bytes(canonical(changed).encode())
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        path.write_bytes(raw)

    def test_partial_arm_and_active_feature_leaf_drift_fail_closed(self):
        self._prepare_v3_history()
        self._arm_history()
        with patch.object(transition, "REVIEWED_TRANSITION_HANDOFF_PATH",
                          self.root / "partial.json"):
            self.assertTrue(transition.transition_enabled())
            with self.assertRaisesRegex(ValueError, "root_release_review"):
                transition.prepare_release_successor_v4(
                    self.runtime, transition.expected_owner_grant())
        self._install_root_v13()
        leaf = self.root_v13_paths["waiter/waiter-runtime.mjs"]
        raw = leaf.read_bytes()
        leaf.write_bytes(raw + b"drift")
        with self.assertRaisesRegex(ValueError, "main_source_binding|owner_dependency_changed"):
            self._install_main_v2()

    def test_admission_waiter_and_owner_transport_entrypoints_stay_separate(self):
        self._prepare_v3_history()
        self._arm_history()
        self._install_root_v13()
        self.runtime.config["buffer"]["initialSnapshotEnabled"] = True
        self.assertNotEqual(Path(admission.ENTRYPOINT), Path(owner_client.ENTRYPOINT))
        with patch.object(admission, "REVIEWED_DEPENDENCY_ENTRYPOINT",
                          Path(owner_client.ENTRYPOINT)):
            with self.assertRaisesRegex(ValueError, "admission_entrypoint_unreviewed"):
                transition._main_source_bindings(
                    self.runtime, *transition._release_configuration())

    def test_global_snapshot_true_does_not_retrofit_legacy_markers_or_lower_eight(self):
        self._ready_v4()
        for revision in base.TARGETS.values():
            marker = json.loads((self.root / "buffer-publications" /
                                 (revision + ".json")).read_text())
            self.assertNotIn("initialReadMode", marker)
            self.assertEqual(1, marker["bufferRequests"])
        self.assertTrue(self.runtime.config["buffer"]["initialSnapshotEnabled"])
        self.assertEqual(30, self.runtime.config["buffer"]["dedupLookbackDays"])


if __name__ == "__main__":
    unittest.main()
