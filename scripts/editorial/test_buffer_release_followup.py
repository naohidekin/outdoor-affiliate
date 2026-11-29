"""Offline tests for the finite Buffer release follow-up authorization."""
import copy
from datetime import timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

import buffer_preflight_reconciliation as base
import buffer_release_followup as followup
import buffer_admission_client as admission
import buffer_owner_oauth_client as owner_client
from ledger import canonical, fingerprint
import test_buffer_preflight_reconciliation as fixture


NOW = fixture.NOW
write = fixture.write
MAIN_SOURCE_PATHS = (
    "package-lock.json",
    "scripts/editorial/buffer_admission_client.py",
    "scripts/editorial/buffer_owner_oauth_client.py",
    "scripts/editorial/buffer_preflight_reconciliation.py",
    "scripts/editorial/buffer_publisher.py",
    "scripts/editorial/buffer_release_followup.py",
    "scripts/editorial/runtime.py",
)


class ReleaseFollowupTests(unittest.TestCase):
    def _status(self, **kwargs):
        return fixture.ReconciliationTests._status(self, **kwargs)

    def setUp(self):
        fixture.ReconciliationTests.setUp(self)
        for target, names in (
                (admission, (
                    "ENTRYPOINT", "REVIEWED_DEPENDENCY_ENTRYPOINT",
                    "REVIEWED_CONTROL_SOURCE_PATH", "REVIEWED_CONTROL_SOURCE_SHA256",
                    "REVIEWED_SOURCE_PATHS", "REVIEWED_SOURCE_CURRENT_SHA256")),
                (owner_client, (
                    "REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT",
                    "REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS",
                    "REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256"))):
            for name in names:
                self._start_patch(target, name, None)
        self._bind_image_bearing_proposals()

    def tearDown(self):
        fixture.ReconciliationTests.tearDown(self)

    def _start_patch(self, target, name, value):
        item = patch.object(target, name, value)
        item.start()
        self.constants.append(item)

    def _bind_image_bearing_proposals(self):
        for index, job_id in enumerate(tuple(base.TARGETS)):
            job = self.runtime.ledger.jobs[job_id]
            old_revision = job["social"]["revision"]
            old_path = self.root / "buffer-publications" / (old_revision + ".json")
            marker = json.loads(old_path.read_text())
            old_path.unlink()
            proposal = copy.deepcopy(job["social"]["proposal"])
            proposal["images"] = [{"sha256": str(index + 1) * 64,
                                   "url": f"https://cdn.example/{index}.png"}]
            revision = fingerprint(proposal)
            base.TARGETS[job_id] = revision
            job["social"]["proposal"] = proposal
            job["social"]["revision"] = revision
            job["social"]["approval"]["revision"] = revision
            marker["revision"] = marker["proposalFingerprint"] = revision
            write(self.root / "buffer-publications" / (revision + ".json"), marker)

    def _install_v2(self):
        old = fixture.ReconciliationTests._apply_v1(self)
        paths, release = fixture.ReconciliationTests._reviewed_release(self)
        for name, value in (
                ("REVIEWED_DEPENDENCY_PATHS", paths),
                ("REVIEWED_DEPENDENCY_RELEASE", release),
                ("REVIEWED_OWNER_FREEZE_RECEIPT_PATH", self.freeze_receipt),
                ("REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", self.freeze_sha)):
            self._start_patch(base, name, value)
        grant = fixture.ReconciliationTests._successor_grant(self)
        successor = base.prepare_successor(self.runtime, grant)
        base.apply_successor(self.runtime, successor, grant)
        path = (self.root / "buffer-preflight-reconciliation" / base.SUCCESSOR_NAME)
        self.v2_raw = path.read_bytes()
        self.v2_sha = hashlib.sha256(self.v2_raw).hexdigest()
        self.old_manifest = old
        self.old_release = release
        return path

    def _arm_followup(self):
        old_entrypoint = self.v2_entrypoint
        old_worker = self.shared_governor
        new_entrypoint = self.owner / "release-v3/execute-camp-buffer.mjs"
        new_worker = self.owner / "release-v3/release-manifest.json"
        write(new_entrypoint, {"entrypoint": "v3"})
        write(new_worker, {"worker": "v3"})
        paths = {
            "v2/execute-camp-buffer.mjs": old_entrypoint,
            "v2/shared-buffer-governor.mjs": old_worker,
            "v3/execute-camp-buffer.mjs": new_entrypoint,
            "v3/release-manifest.json": new_worker,
        }
        previous = {name: hashlib.sha256(paths[name].read_bytes()).hexdigest()
                    for name in ("v2/execute-camp-buffer.mjs",
                                 "v2/shared-buffer-governor.mjs")}
        current = {name: hashlib.sha256(paths[name].read_bytes()).hexdigest()
                   for name in ("v3/execute-camp-buffer.mjs",
                                "v3/release-manifest.json")}
        release = {"schemaVersion": 1, "reviewId": "owner-duplicate-prediction-v3",
                   "entrypoint": "v3/execute-camp-buffer.mjs",
                   "operationNamespace": "camp-buffer:v1",
                   "claimRoot": str(self.claims),
                   "previousSha256": previous, "currentSha256": current}
        receipt = {"schemaVersion": 1, "kind": followup.FOLLOWUP_OWNER_FREEZE_KIND,
                   "ownerInstruction": {
                       "reference": followup.FOLLOWUP_OWNER_INSTRUCTION,
                       "sha256": followup.FOLLOWUP_OWNER_INSTRUCTION_SHA256},
                   "paths": {name: str(path) for name, path in paths.items()},
                   "release": release}
        freeze = self.owner / "release-v3/freeze.json"
        raw = canonical(receipt).encode()
        fd = os.open(freeze, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
        values = {
            "EXPECTED_V2_AUTHORIZATION_SHA256": self.v2_sha,
            "REVIEWED_FOLLOWUP_DEPENDENCY_PATHS": paths,
            "REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE": release,
            "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH": freeze,
            "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256":
                hashlib.sha256(raw).hexdigest(),
            "REVIEWED_FOLLOWUP_ENTRYPOINT": new_entrypoint,
        }
        for name, value in values.items():
            self._start_patch(followup, name, value)
        self._start_patch(base, "OWNER_ENTRYPOINT", new_entrypoint)
        priority_contract = {
            "schemaVersion": 1,
            "predicateId": "camp-buffer-priority-followup-fixture-v1",
            "predicateSha256": "a" * 64,
            "ownerReleaseSha256": current["v3/release-manifest.json"],
        }
        self._start_patch(base, "REVIEWED_PRIORITY_STATUS_CONTRACT", priority_contract)
        self.followup_priority_contract = priority_contract
        self.followup_paths = paths
        self.followup_release = release
        self.followup_freeze = freeze
        self.followup_entrypoint = new_entrypoint
        self._install_main_source_receipt()

    def _install_main_source_receipt(self):
        repository = self.root / "main-deploy"
        source_paths = {}
        source_hashes = {}
        for relative in MAIN_SOURCE_PATHS:
            path = repository / relative
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(("fixture:" + relative).encode())
            path.chmod(0o600)
            source_paths[relative] = str(path)
            source_hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.runtime.config["buffer"] = {}
        bindings = {
            "admissionConfiguration": {
                "ENTRYPOINT": None,
                "REVIEWED_DEPENDENCY_ENTRYPOINT": None,
                "REVIEWED_CONTROL_SOURCE_PATH": None,
                "REVIEWED_CONTROL_SOURCE_SHA256": None,
                "REVIEWED_SOURCE_PATHS": None,
                "REVIEWED_SOURCE_CURRENT_SHA256": None,
                "REVIEWED_INITIAL_SNAPSHOT_ENTRYPOINT": None,
                "REVIEWED_INITIAL_SNAPSHOT_SOURCE_PATHS": None,
                "REVIEWED_INITIAL_SNAPSHOT_SOURCE_SHA256": None,
            },
            "initialSnapshotEnabled": False,
            "previousSuccessorSha256": self.v2_sha,
            "targets": copy.deepcopy(base.TARGETS),
        }
        manifest = {
            "schemaVersion": 1,
            "kind": "camp_main_buffer_runtime_source_manifest_v1",
            "repositoryRoot": str(repository),
            "deployCommit": "d" * 40,
            "sourcePaths": source_paths,
            "sourceSha256": source_hashes,
            "configSha256": fingerprint(self.runtime.config),
            "bindings": bindings,
        }
        path = self.root / "reviewed-main-source-manifest.json"
        write(path, manifest)
        self._start_patch(followup, "REVIEWED_MAIN_SOURCE_MANIFEST_PATH", path)
        self._start_patch(followup, "_current_deploy_commit", lambda _root: "d" * 40)
        receipt = followup.prepare_main_source_receipt(self.runtime)
        followup.apply_main_source_receipt(self.runtime, receipt)
        self.main_repository = repository
        self.main_source_manifest = path
        self.main_source_receipt = (
            self.root / "buffer-preflight-reconciliation" /
            followup.MAIN_SOURCE_RECEIPT_NAME)

    def _followup_status(self, *, available=8, refresh=False, contract=None):
        value = contract or self.followup_priority_contract
        priority = {**value,
                    "observedAt": NOW.astimezone(timezone.utc).isoformat(),
                    "state": "clear",
                    "expiresAt": (NOW + timedelta(seconds=90)).astimezone(
                        timezone.utc).isoformat()}
        self._status(available=available, refresh=refresh, priority=priority)

    @staticmethod
    def _grant():
        return {"schemaVersion": 1, "kind": followup.FOLLOWUP_GRANT_KIND,
                "scope": followup.FOLLOWUP_GRANT_SCOPE,
                "instructionReference": followup.FOLLOWUP_OWNER_INSTRUCTION,
                "instructionSha256": followup.FOLLOWUP_OWNER_INSTRUCTION_SHA256}

    def _chain(self):
        old_raw, old = base._authorization(self.runtime)
        v2_raw, v2 = base._read(
            self.root / "buffer-preflight-reconciliation" / base.SUCCESSOR_NAME)
        return old_raw, old, v2_raw, v2

    def _prepare_ready_fixture(self):
        self._install_v2()
        self._arm_followup()
        manifest = followup.prepare_release_successor_v3(self.runtime, self._grant())
        return followup.apply_release_successor_v3(
            self.runtime, manifest, self._grant())

    def _progress_target(self, job_id):
        self.runtime.ledger.jobs[job_id]["stage"] = "social_scheduled"
        revision = base.TARGETS[job_id]
        path = self.root / "buffer-publications" / (revision + ".json")
        marker = json.loads(path.read_text())
        marker["phase"] = "scheduled"
        marker["bufferRequests"] = 2
        path.write_text(canonical(marker))
        index = list(base.TARGETS).index(job_id)
        operation = self.old_manifest["ownerEvidence"]["operations"][index]
        with sqlite3.connect(self.governor) as db:
            db.execute("INSERT INTO buffer_requests VALUES (?)", (operation,))

    def _ready_claim_fixture(self):
        manifest = self._prepare_ready_fixture()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()
        return manifest, job, base.readiness(self.runtime, job, NOW)

    def test_prepare_apply_binds_chain_without_mutating_v2_or_runtime_state(self):
        v2_path = self._install_v2()
        self._arm_followup()
        jobs = copy.deepcopy(self.runtime.ledger.jobs)
        cancelled = copy.deepcopy(self.runtime.ledger.cancelled)
        markers = {job_id: (self.root / "buffer-publications" /
                   (revision + ".json")).read_bytes()
                   for job_id, revision in base.TARGETS.items()}
        manifest = followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.assertEqual(3, manifest["schemaVersion"])
        self.assertEqual(self.v2_sha, manifest["previousSuccessorSha256"])
        self.assertEqual(hashlib.sha256(self.main_source_receipt.read_bytes()).hexdigest(),
                         manifest["mainSourceReceiptSha256"])
        self.assertEqual(hashlib.sha256(canonical(self.old_release).encode()).hexdigest(),
                         manifest["previousReleaseSha256"])
        self.assertEqual(set(base.TARGETS), set(manifest["markers"]))
        applied = followup.apply_release_successor_v3(
            self.runtime, manifest, self._grant())
        self.assertEqual(manifest, applied)
        self.assertEqual(self.v2_raw, v2_path.read_bytes())
        self.assertEqual(jobs, self.runtime.ledger.jobs)
        self.assertEqual(cancelled, self.runtime.ledger.cancelled)
        for job_id, raw in markers.items():
            revision = base.TARGETS[job_id]
            self.assertEqual(raw, (self.root / "buffer-publications" /
                                   (revision + ".json")).read_bytes())
        with self.assertRaisesRegex(ValueError, "already_applied"):
            followup.apply_release_successor_v3(self.runtime, manifest, self._grant())

    def test_followup_rejects_base_grant_even_with_same_instruction(self):
        self._install_v2()
        self._arm_followup()
        base_grant = {"schemaVersion": 1, "kind": base.KIND, "scope": base.SCOPE,
                      "instructionReference": followup.FOLLOWUP_OWNER_INSTRUCTION,
                      "instructionSha256": followup.FOLLOWUP_OWNER_INSTRUCTION_SHA256}
        with self.assertRaisesRegex(ValueError, "owner_grant"):
            followup.prepare_release_successor_v3(self.runtime, base_grant)

    def test_main_source_receipt_is_write_once_and_requires_runtime_flock(self):
        self._install_v2()
        self._arm_followup()
        receipt = followup.prepare_main_source_receipt(self.runtime)
        with self.assertRaisesRegex(ValueError, "already_applied"):
            followup.apply_main_source_receipt(self.runtime, receipt)

        self.main_source_receipt.unlink()
        lock = (self.root / "runtime.flock").open("a+")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "runtime_lock"):
                followup.prepare_main_source_receipt(self.runtime)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()

    def test_main_source_receipt_rejects_source_manifest_config_and_admission_drift(self):
        self._install_v2()
        self._arm_followup()
        original_manifest = self.main_source_manifest.read_bytes()
        source = self.main_repository / "scripts/editorial/runtime.py"
        original_source = source.read_bytes()

        source.write_bytes(original_source + b"drift")
        with self.assertRaisesRegex(ValueError, "main_source_changed"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        source.write_bytes(original_source)

        real_source = source.with_suffix(".real")
        source.rename(real_source)
        source.symlink_to(real_source)
        with self.assertRaisesRegex(ValueError, "main_source_path"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        source.unlink()
        real_source.rename(source)

        self.runtime.config["buffer"]["initialSnapshotEnabled"] = True
        with self.assertRaisesRegex(ValueError, "main_source_binding"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.runtime.config["buffer"]["initialSnapshotEnabled"] = None
        with self.assertRaisesRegex(ValueError, "main_source_binding"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.runtime.config["buffer"].pop("initialSnapshotEnabled")

        with patch.object(admission, "ENTRYPOINT", Path("/tmp/unreviewed")):
            with self.assertRaisesRegex(ValueError, "main_source_binding"):
                followup.prepare_release_successor_v3(self.runtime, self._grant())

        self.main_source_manifest.write_bytes(original_manifest + b" ")
        with self.assertRaisesRegex(ValueError, "main_source_receipt"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.main_source_manifest.write_bytes(original_manifest)

    def test_main_source_receipt_rejects_receipt_commit_target_and_package_lock_drift(self):
        self._install_v2()
        self._arm_followup()
        receipt_raw = self.main_source_receipt.read_bytes()
        package_lock = self.main_repository / "package-lock.json"
        package_raw = package_lock.read_bytes()

        package_lock.write_bytes(package_raw + b"drift")
        with self.assertRaisesRegex(ValueError, "main_source_changed"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        package_lock.write_bytes(package_raw)

        with patch.object(followup, "_current_deploy_commit", lambda _root: "e" * 40):
            with self.assertRaisesRegex(ValueError, "main_source_commit"):
                followup.prepare_release_successor_v3(self.runtime, self._grant())

        original = base.TARGETS.copy()
        first = next(iter(base.TARGETS))
        base.TARGETS[first] = "f" * 64
        with self.assertRaisesRegex(ValueError, "main_source_binding"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        base.TARGETS.clear()
        base.TARGETS.update(original)

        self.main_source_receipt.write_bytes(receipt_raw + b" ")
        with self.assertRaisesRegex(ValueError, "main_source_receipt"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())

    def test_prepare_rejects_v2_freeze_release_and_dependency_bit_drift(self):
        v2_path = self._install_v2()
        self._arm_followup()
        cases = ((v2_path, "previous_successor_changed"),
                 (self.followup_freeze, "owner_freeze_receipt_changed"),
                 (self.followup_entrypoint, "owner_dependency_changed"))
        for path, reason in cases:
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
                with self.assertRaisesRegex(ValueError, reason):
                    followup.prepare_release_successor_v3(self.runtime, self._grant())
                path.write_bytes(raw)
        release = copy.deepcopy(self.followup_release)
        key = next(iter(release["currentSha256"]))
        release["currentSha256"][key] = "0" * 64
        receipt = json.loads(self.followup_freeze.read_text())
        receipt["release"] = release
        changed_freeze = canonical(receipt).encode()
        original_freeze = self.followup_freeze.read_bytes()
        self.followup_freeze.write_bytes(changed_freeze)
        with patch.object(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE", release), \
             patch.object(followup, "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256",
                          hashlib.sha256(changed_freeze).hexdigest()):
            with self.assertRaisesRegex(ValueError, "owner_dependency_changed"):
                followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.followup_freeze.write_bytes(original_freeze)

    def test_prepare_rejects_marker_approval_request_count_claim_and_owner_operation_drift(self):
        self._install_v2()
        self._arm_followup()
        first = next(iter(base.TARGETS))
        job = self.runtime.ledger.jobs[first]
        marker_path = self.root / "buffer-publications" / (base.TARGETS[first] + ".json")
        marker_raw = marker_path.read_bytes()
        approval = copy.deepcopy(job["social"]["approval"])
        proposal = copy.deepcopy(job["social"]["proposal"])

        job["social"]["approval"]["request_id"] = "changed-request"
        with self.assertRaisesRegex(ValueError, "marker_archive"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        job["social"]["approval"] = approval

        job["social"]["proposal"]["images"][0]["sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "job_state"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        job["social"]["proposal"] = proposal

        marker = json.loads(marker_raw)
        marker["bufferRequests"] = 2
        marker_path.write_text(json.dumps(marker))
        with self.assertRaisesRegex(ValueError, "marker_archive"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        marker_path.write_bytes(marker_raw)

        claim = (self.root / "buffer-preflight-reconciliation" /
                 (first + "-resume-claim.json"))
        claim.symlink_to(self.root / "missing-claim.json")
        with self.assertRaisesRegex(ValueError, "resume_claim_exists"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        claim.unlink()

        operation = self.old_manifest["ownerEvidence"]["operations"][0]
        with sqlite3.connect(self.governor) as db:
            db.execute("INSERT INTO buffer_requests VALUES (?)", (operation,))
        with self.assertRaisesRegex(ValueError, "owner_operation_exists"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())

    def test_readiness_rejects_third_target_and_v2_only_when_followup_enabled(self):
        manifest = self._prepare_ready_fixture()
        path = self.root / "buffer-preflight-reconciliation" / followup.FOLLOWUP_NAME
        old_raw, old, v2_raw, v2 = self._chain()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))

        tampered = copy.deepcopy(manifest)
        tampered["ownerGrantSha256"] = "0" * 64
        path.write_text(canonical(tampered))
        with self.assertRaisesRegex(ValueError, "followup_authorization"):
            followup.readiness_authorization(
                self.runtime, job, old_raw, old, v2_raw, v2)

        tampered = copy.deepcopy(manifest)
        tampered["markers"]["third-target"] = copy.deepcopy(
            next(iter(manifest["markers"].values())))
        path.write_text(canonical(tampered))
        with self.assertRaisesRegex(ValueError, "followup_authorization"):
            followup.readiness_authorization(
                self.runtime, job, old_raw, old, v2_raw, v2)

        path.unlink()
        with self.assertRaisesRegex(ValueError, "followup_missing"):
            followup.readiness_authorization(
                self.runtime, job, old_raw, old, v2_raw, v2)

    def test_valid_v3_uses_existing_claim_once_and_blocks_new_successor_after_claim(self):
        manifest = self._prepare_ready_fixture()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()
        ready = base.readiness(self.runtime, job, NOW)
        self.assertTrue(ready["ready"])
        self.assertEqual(fingerprint(manifest), ready["manifestSha256"])
        base.claim(self.runtime, job, ready)
        with self.assertRaisesRegex(ValueError, "already_applied"):
            base.claim(self.runtime, job, ready)
        with self.assertRaisesRegex(ValueError, "resume_claim_exists"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())

    def test_parent_readiness_requires_v3_when_followup_is_enabled(self):
        self._install_v2()
        self._arm_followup()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        with self.assertRaisesRegex(ValueError, "followup_missing"):
            base.readiness(self.runtime, job, NOW)

    def test_parent_readiness_keeps_v2_authorization_when_followup_is_disabled(self):
        self._install_v2()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._status(available=8, refresh=False)
        ready = base.readiness(self.runtime, job, NOW)
        self.assertTrue(ready["ready"])
        _, successor = base._read(
            self.root / "buffer-preflight-reconciliation" / base.SUCCESSOR_NAME)
        self.assertEqual(fingerprint(successor), ready["manifestSha256"])

    def test_followup_requires_live_client_to_select_reviewed_new_entrypoint(self):
        self._install_v2()
        self._arm_followup()
        with patch.object(base, "OWNER_ENTRYPOINT", self.v2_entrypoint):
            with self.assertRaisesRegex(ValueError, "owner_entrypoint_not_selected"):
                followup.prepare_release_successor_v3(self.runtime, self._grant())

    def test_disabled_legacy_still_requires_old_v2_entrypoint_selection(self):
        self._install_v2()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        replacement = self.owner / "unreviewed-new-entrypoint.mjs"
        write(replacement, {"entrypoint": "unreviewed"})
        with patch.object(base, "OWNER_ENTRYPOINT", replacement):
            with self.assertRaisesRegex(ValueError, "owner_entrypoint_not_selected"):
                base.readiness(self.runtime, job, NOW)

    def test_first_target_progress_does_not_block_second_target_one_shot_claim(self):
        manifest = self._prepare_ready_fixture()
        first, second = tuple(base.TARGETS)
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()

        first_job = self.runtime.ledger.get_job(first)
        first_ready = base.readiness(self.runtime, first_job, NOW)
        base.claim(self.runtime, first_job, first_ready)
        self._progress_target(first)

        second_job = self.runtime.ledger.get_job(second)
        second_ready = base.readiness(self.runtime, second_job, NOW)
        self.assertEqual(fingerprint(manifest), second_ready["manifestSha256"])
        base.claim(self.runtime, second_job, second_ready)
        with self.assertRaisesRegex(ValueError, "already_applied|job_state"):
            base.claim(self.runtime, first_job, first_ready)
        with self.assertRaisesRegex(ValueError, "job_state"):
            base.readiness(self.runtime, self.runtime.ledger.get_job(first), NOW)
        with self.assertRaisesRegex(ValueError, "resume_claim_exists|job_state"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        with self.assertRaisesRegex(ValueError, "resume_claim_exists|job_state"):
            followup.apply_release_successor_v3(
                self.runtime, manifest, self._grant())

    def test_second_target_drift_is_rejected_after_first_target_progress(self):
        self._prepare_ready_fixture()
        first, second = tuple(base.TARGETS)
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()
        first_job = self.runtime.ledger.get_job(first)
        base.claim(self.runtime, first_job, base.readiness(self.runtime, first_job, NOW))
        self._progress_target(first)

        revision = base.TARGETS[second]
        path = self.root / "buffer-publications" / (revision + ".json")
        marker = json.loads(path.read_text())
        marker["bufferRequests"] = 2
        path.write_text(canonical(marker))
        with self.assertRaisesRegex(ValueError, "marker_archive"):
            base.readiness(self.runtime, self.runtime.ledger.get_job(second), NOW)

    def test_followup_waits_when_priority_status_still_names_old_owner_release(self):
        self._prepare_ready_fixture()
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        stale = {**self.followup_priority_contract, "ownerReleaseSha256": "b" * 64}
        self._followup_status(contract=stale)
        self.assertEqual(
            {"ready": False, "reason": "buffer_owner_priority_status_wait"},
            base.readiness(self.runtime, job, NOW))

    def test_claim_revalidates_all_v3_authority_without_writing_on_drift(self):
        manifest, job, ready = self._ready_claim_fixture()
        claim = (self.root / "buffer-preflight-reconciliation" /
                 (job["id"] + "-resume-claim.json"))

        revision = base.TARGETS[job["id"]]
        marker_path = self.root / "buffer-publications" / (revision + ".json")
        marker_raw = marker_path.read_bytes()
        marker = json.loads(marker_raw)
        marker["bufferRequests"] = 2
        marker_path.write_text(canonical(marker))
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        marker_path.write_bytes(marker_raw)

        leaf = self.followup_entrypoint
        leaf_raw = leaf.read_bytes()
        leaf.write_bytes(leaf_raw + b" ")
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        leaf.write_bytes(leaf_raw)

        freeze_raw = self.followup_freeze.read_bytes()
        self.followup_freeze.write_bytes(freeze_raw + b" ")
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        self.followup_freeze.write_bytes(freeze_raw)

        with patch.object(base, "OWNER_ENTRYPOINT", self.v2_entrypoint):
            with self.assertRaises(ValueError):
                base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())

        successor_path = (self.root / "buffer-preflight-reconciliation" /
                          followup.FOLLOWUP_NAME)
        successor_raw = successor_path.read_bytes()
        changed = copy.deepcopy(manifest)
        changed["ownerGrantSha256"] = "0" * 64
        successor_path.write_text(canonical(changed))
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        successor_path.write_bytes(successor_raw)

        approval = copy.deepcopy(self.runtime.ledger.jobs[job["id"]]["social"]["approval"])
        self.runtime.ledger.jobs[job["id"]]["social"]["approval"]["request_id"] = "drift"
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        self.runtime.ledger.jobs[job["id"]]["social"]["approval"] = approval

        wrong_ready = {**ready, "manifestSha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "claim_authorization"):
            base.claim(self.runtime, job, wrong_ready)
        self.assertFalse(claim.exists() or claim.is_symlink())

    def test_v3_rejects_missing_symlink_dangling_or_public_owner_claim_root(self):
        self._install_v2()
        self._arm_followup()
        folder = self.root / "buffer-preflight-reconciliation"
        before = sorted(path.name for path in folder.iterdir())

        self.claims.rmdir()
        with self.assertRaisesRegex(ValueError, "owner_claim_root"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.claims.mkdir(mode=0o700)

        target = self.owner / "alternate-claims"
        target.mkdir(mode=0o700)
        self.claims.rmdir()
        self.claims.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "owner_claim_root"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.claims.unlink()
        target.rmdir()
        self.claims.mkdir(mode=0o700)

        self.claims.rmdir()
        self.claims.symlink_to(self.owner / "missing-claims", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "owner_claim_root"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.claims.unlink()
        self.claims.mkdir(mode=0o700)

        self.claims.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "owner_claim_root"):
            followup.prepare_release_successor_v3(self.runtime, self._grant())
        self.claims.chmod(0o700)

        self.assertEqual(before, sorted(path.name for path in folder.iterdir()))

    def test_wrong_owner_grant_and_partial_configuration_fail_closed(self):
        self._install_v2()
        self._arm_followup()
        bad = self._grant()
        bad["instructionSha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "owner_grant"):
            followup.prepare_release_successor_v3(self.runtime, bad)
        with patch.object(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE", None):
            self.assertTrue(followup.followup_enabled())
            with self.assertRaisesRegex(ValueError, "owner_release_review"):
                followup.prepare_release_successor_v3(self.runtime, self._grant())

        with patch.object(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_PATHS", None), \
             patch.object(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE", None), \
             patch.object(followup, "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH", None), \
             patch.object(followup, "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256", None), \
             patch.object(followup, "REVIEWED_FOLLOWUP_ENTRYPOINT", None):
            self.assertTrue(followup.followup_enabled())


if __name__ == "__main__":
    unittest.main()
