"""Offline tests for the append-only dispatcher source rebind V5."""
import copy
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import unittest

import buffer_dispatcher_source_rebind as rebind
import buffer_preflight_reconciliation as base
import buffer_release_transition as transition
from ledger import canonical, fingerprint
import test_buffer_release_transition as transition_fixture

NOW = transition_fixture.NOW


class DispatcherSourceRebindTests(transition_fixture.ReleaseTransitionTests):
    def _ready_parent(self):
        paths = transition_fixture.MAIN_PATHS
        if "scripts/editorial/dispatcher.py" not in paths:
            self._patch(transition_fixture, "MAIN_PATHS",
                        paths + ("scripts/editorial/dispatcher.py",))
        parent = self._ready_v4()
        self.parent_authorization = (self.root / "buffer-preflight-reconciliation" /
                                     transition.TRANSITION_NAME)
        self.parent_manifest = self.main_v2_manifest
        self.parent_receipt = self.main_v2_receipt
        for name, path in (
                ("REVIEWED_PARENT_AUTHORIZATION_SHA256", self.parent_authorization),
                ("REVIEWED_PARENT_MANIFEST_SHA256", self.parent_manifest),
                ("REVIEWED_PARENT_RECEIPT_SHA256", self.parent_receipt)):
            self._patch(rebind, name, hashlib.sha256(path.read_bytes()).hexdigest())
        return parent

    def _install_source_v3(self):
        repository = self.main_v2_repository
        manifest_path = (self.root / "buffer-preflight-reconciliation" /
                         rebind.SOURCE_MANIFEST_NAME)
        self._patch(rebind, "REVIEWED_SOURCE_MANIFEST_PATH", manifest_path)
        for name in rebind.SOURCE_DELTA["changed"]:
            source_path = repository / name
            source_path.write_bytes(source_path.read_bytes() + ("\nv5:" + name).encode())
        added = repository / rebind.SOURCE_DELTA["added"][0]
        added.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        added.write_bytes(b"v5 source rebind helper")
        subprocess.run(["/usr/bin/git", "-C", str(repository), "add", "."], check=True)
        subprocess.run(["/usr/bin/git", "-C", str(repository), "-c",
                        "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                        "commit", "-qm", "v5 fixture"], check=True)
        head = subprocess.run(["/usr/bin/git", "-C", str(repository),
                               "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True).stdout.strip()
        names = transition._tracked_main_sources(repository)
        source_paths = {name: str(repository / name) for name in names}
        source_hashes = {name: hashlib.sha256((repository / name).read_bytes()).hexdigest()
                         for name in names}
        old_raw, old = base._authorization(self.runtime)
        import buffer_release_followup as followup
        v2_raw, v2 = followup._read_v2(self.runtime)
        parent = rebind._parent_chain(self.runtime, old_raw, old, v2_raw, v2)
        manifest = {
            "schemaVersion": 3,
            "kind": rebind.SOURCE_MANIFEST_KIND,
            "repositoryRoot": str(repository),
            "deployCommit": head,
            "sourcePaths": source_paths,
            "sourceSha256": source_hashes,
            "configSha256": fingerprint(self.runtime.config),
            "sourceDelta": copy.deepcopy(rebind.SOURCE_DELTA),
            "bindings": rebind._source_bindings(self.runtime, parent),
        }
        manifest_path.write_bytes(canonical(manifest).encode())
        manifest_path.chmod(0o600)
        self._patch(rebind, "EXPECTED_SOURCE_COUNT", len(names))
        receipt = rebind.prepare_source_receipt_v3(self.runtime)
        rebind.apply_source_receipt_v3(self.runtime, receipt)
        self.source_repository = repository
        self.source_manifest = manifest_path
        self.source_receipt = (self.root / "buffer-preflight-reconciliation" /
                               rebind.SOURCE_RECEIPT_NAME)
        return manifest

    def _ready_v5(self):
        self._ready_parent()
        self._install_source_v3()
        grant = rebind.expected_owner_grant()
        manifest = rebind.prepare_release_successor_v5(self.runtime, grant)
        rebind.apply_release_successor_v5(self.runtime, manifest, grant)
        self.v5_path = self.root / "buffer-preflight-reconciliation" / rebind.REBIND_NAME
        return manifest

    def test_default_unarmed_keeps_v4_authorization(self):
        parent = self._ready_parent()
        for name in (
                "REVIEWED_SOURCE_MANIFEST_PATH",
                "REVIEWED_PARENT_AUTHORIZATION_SHA256",
                "REVIEWED_PARENT_MANIFEST_SHA256",
                "REVIEWED_PARENT_RECEIPT_SHA256"):
            self._patch(rebind, name, None)
        job = self.runtime.ledger.get_job(next(iter(base.TARGETS)))
        old_raw, old, v2_raw, v2 = self._chain()
        self.assertFalse(rebind.source_rebind_enabled())
        self.assertEqual(parent, transition.readiness_authorization(
            self.runtime, job, old_raw, old, v2_raw, v2))

    def test_prepare_apply_is_append_only_and_source_only(self):
        parent = self._ready_parent()
        self._install_source_v3()
        before = {path: path.read_bytes() for path in (
            self.parent_authorization, self.parent_manifest, self.parent_receipt,
            self.v3_path, self.coordination_proof)}
        jobs = copy.deepcopy(self.runtime.ledger.jobs)
        grant = rebind.expected_owner_grant()
        self.assertEqual("source_forward_only_not_post_approval",
                         grant["authorityLimit"])
        manifest = rebind.prepare_release_successor_v5(self.runtime, grant)
        self.assertEqual(5, manifest["schemaVersion"])
        self.assertEqual(hashlib.sha256(self.parent_authorization.read_bytes()).hexdigest(),
                         manifest["previousTransitionSha256"])
        rebind.apply_release_successor_v5(self.runtime, manifest, grant)
        self.assertEqual(before, {path: path.read_bytes() for path in before})
        self.assertEqual(jobs, self.runtime.ledger.jobs)
        with self.assertRaisesRegex(ValueError, "already_applied"):
            rebind.apply_release_successor_v5(self.runtime, manifest, grant)
        self.assertEqual(parent["markers"], manifest["markers"])

    def test_rejects_parent_source_config_and_unrelated_delta_drift(self):
        self._ready_parent()
        self._install_source_v3()
        grant = rebind.expected_owner_grant()
        for path, reason in ((self.parent_authorization, "parent_authorization"),
                             (self.parent_manifest, "parent_manifest"),
                             (self.parent_receipt, "parent_receipt")):
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                path.write_bytes(raw + b" ")
                with self.assertRaisesRegex(ValueError, reason):
                    rebind.prepare_release_successor_v5(self.runtime, grant)
                path.write_bytes(raw)
        self.runtime.config["buffer"]["maxBufferRequestsPerPost"] = 19
        with self.assertRaisesRegex(ValueError, "config_changed"):
            rebind.prepare_release_successor_v5(self.runtime, grant)
        self.runtime.config["buffer"].pop("maxBufferRequestsPerPost")
        extra = self.source_repository / "scripts/editorial/buffer_publisher.py"
        raw = extra.read_bytes()
        extra.write_bytes(raw + b"drift")
        with self.assertRaisesRegex(ValueError, "source_changed|main_source_dirty"):
            rebind.prepare_source_receipt_v3(self.runtime)

    def test_prepare_rejects_old_grant_claim_owner_effect_and_third_target(self):
        self._ready_parent()
        self._install_source_v3()
        with self.assertRaisesRegex(ValueError, "owner_grant"):
            rebind.prepare_release_successor_v5(
                self.runtime, transition.expected_owner_grant())
        first = next(iter(base.TARGETS))
        claim = self.root / "buffer-preflight-reconciliation" / (first + "-resume-claim.json")
        claim.symlink_to(self.root / "missing")
        with self.assertRaisesRegex(ValueError, "resume_claim_exists"):
            rebind.prepare_release_successor_v5(
                self.runtime, rebind.expected_owner_grant())
        claim.unlink()
        operation = self.old_manifest["ownerEvidence"]["operations"][0]
        with sqlite3.connect(self.governor) as db:
            db.execute("INSERT INTO buffer_requests VALUES (?)", (operation,))
        with self.assertRaisesRegex(ValueError, "owner_operation_exists"):
            rebind.prepare_release_successor_v5(
                self.runtime, rebind.expected_owner_grant())
        self.assertNotIn("third-target", base.TARGETS)

    def test_sibling_progress_allows_second_once_but_target_drift_fails(self):
        manifest = self._ready_v5()
        first, second = tuple(base.TARGETS)
        old_raw, old, v2_raw, v2 = self._chain()
        with self.assertRaisesRegex(ValueError, "target"):
            rebind.readiness_authorization(
                self.runtime, {'id': 'article-' + 'f' * 24},
                old_raw, old, v2_raw, v2)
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

    def test_claim_revalidates_source_manifest_and_current_target(self):
        self._ready_v5()
        first = next(iter(base.TARGETS))
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._followup_status()
        job = self.runtime.ledger.get_job(first)
        ready = base.readiness(self.runtime, job, NOW)
        claim = self.root / "buffer-preflight-reconciliation" / (first + "-resume-claim.json")
        raw = self.source_manifest.read_bytes()
        self.source_manifest.write_bytes(raw + b" ")
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())
        self.source_manifest.write_bytes(raw)
        marker_path = self.root / "buffer-publications" / (base.TARGETS[first] + ".json")
        marker = json.loads(marker_path.read_text())
        marker["bufferRequests"] = 2
        marker_path.write_bytes(canonical(marker).encode())
        with self.assertRaises(ValueError):
            base.claim(self.runtime, job, ready)
        self.assertFalse(claim.exists() or claim.is_symlink())

    def test_public_apply_refuses_busy_runtime_lock_without_write(self):
        self._ready_parent()
        self._install_source_v3()
        grant = rebind.expected_owner_grant()
        manifest = rebind.prepare_release_successor_v5(self.runtime, grant)
        target = self.root / "buffer-preflight-reconciliation" / rebind.REBIND_NAME
        stream = (self.root / "runtime.flock").open("a+")
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "runtime_lock"):
                rebind.apply_release_successor_v5(self.runtime, manifest, grant)
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)
            stream.close()
        self.assertFalse(target.exists() or target.is_symlink())


if __name__ == "__main__":
    unittest.main()
