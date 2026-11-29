"""Offline tests for the exact two preflight reconciliations."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import buffer_preflight_reconciliation as recovery
import buffer_release_followup as followup
import buffer_release_transition as transition
from ledger import canonical, fingerprint


NOW = datetime(2026, 11, 29, 12, tzinfo=timezone(timedelta(hours=9)))


def write(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream, ensure_ascii=False)


class Schedule:
    def period_key(self, _now):
        return "2026-11-27"


class Ledger:
    production_schedule = Schedule()

    def __init__(self, jobs):
        self.jobs = jobs
        self.reservations = {hold: 18 for hold in recovery.HOLDS}
        self.cancelled = []

    def get_job(self, job_id):
        return copy.deepcopy(self.jobs[job_id])

    def inspect_buffer_requests(self, _period):
        return {"reservations": copy.deepcopy(self.reservations)}

    def cancel_buffer_request_reservation(self, hold, *, now):
        self.cancelled.append((copy.deepcopy(hold), now))
        self.reservations.pop(hold["id"])


class Runtime:
    def __init__(self, root, jobs):
        self.root = root
        self.ledger = Ledger(jobs)
        self.config = {"slack": {"user_id": "owner"}}


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root, self.owner = base / "state", base / "owner"
        self.root.mkdir(mode=0o700)
        self.claims = self.owner / "claims"
        self.claims.mkdir(mode=0o700, parents=True)
        self.code_paths = (self.owner / "runtime.mjs", self.owner / "transport.mjs")
        for index, path in enumerate(self.code_paths):
            write(path, {"fixture": index})
        self.v1_entrypoint = self.owner / "execute-camp-buffer-v1.mjs"
        write(self.v1_entrypoint, {"entrypoint": "v1"})
        self.shared_governor = self.owner / "shared-buffer-governor.mjs"
        write(self.shared_governor, {"release": "old"})
        self.v2_entrypoint = self.owner / "execute-camp-buffer-v2.mjs"
        write(self.v2_entrypoint, {"entrypoint": "v2"})
        self.governor = self.owner / "governor.sqlite"
        with sqlite3.connect(self.governor) as db:
            db.execute("CREATE TABLE buffer_requests(operation_id TEXT)")
            db.execute("CREATE TABLE buffer_work_outbox(state TEXT,publish_at INTEGER,due_at INTEGER,lease_until INTEGER)")
            db.execute("INSERT INTO buffer_work_outbox VALUES ('queued',?,?,NULL)",
                       (int((NOW + timedelta(hours=4)).timestamp() * 1000),
                        int((NOW - timedelta(hours=1)).timestamp() * 1000)))
        self.jobs = {}
        self.original_targets = copy.deepcopy(recovery.TARGETS)
        for index, (job_id, revision) in enumerate(recovery.TARGETS.items()):
            proposal = {"fixture": index}
            recovery.TARGETS[job_id] = fingerprint(proposal)
            revision = recovery.TARGETS[job_id]
            request_id = "camp-" + str(index + 1) * 24
            self.jobs[job_id] = {"id": job_id, "stage": "social_approved",
                "social": {"revision": revision, "proposal": proposal,
                           "approval": {"action": "approved", "revision": revision,
                                        "user_id": "owner", "request_id": request_id}}}
            write(self.root / "buffer-publications" / (revision + ".json"), {
                "jobId": job_id, "revision": revision, "proposalFingerprint": revision,
                "approvalRequestId": request_id, "phase": "dedup", "bufferRequests": 1,
                "pending": None, "postId": None,
                "ownerTransportReceipts": [{"ordinal": 1, "method": "preflight",
                    "outcome": "unknown", "receipt": None}]})
        self.runtime = Runtime(self.root, self.jobs)
        self.grant = {"schemaVersion": 1, "kind": recovery.KIND, "scope": recovery.SCOPE,
                      "instructionReference": "codex-thread:buffer-recovery",
                      "instructionSha256": "a" * 64}
        self.status = self.owner / "status.json"
        self._status(available=6, refresh=True)
        self.constants = [patch.object(recovery, "GOVERNOR_DB", self.governor),
                          patch.object(recovery, "CLAIM_ROOT", self.claims),
                          patch.object(recovery, "STATUS_PATH", self.status),
                          patch.object(recovery, "OWNER_ROOT", self.owner),
                          patch.object(recovery, "OWNER_ENTRYPOINT", self.v2_entrypoint),
                          patch.object(recovery, "V1_ENTRYPOINT", self.v1_entrypoint),
                          patch.object(recovery, "CODE_PATHS", self.code_paths),
                          patch.object(recovery, "REVIEWED_DEPENDENCY_PATHS", None),
                          patch.object(recovery, "REVIEWED_DEPENDENCY_RELEASE", None),
                          patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_PATH", None),
                          patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", None),
                          patch.object(recovery, "REVIEWED_PRIORITY_STATUS_CONTRACT", None),
                          patch.object(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_PATHS", None),
                          patch.object(followup, "REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE", None),
                          patch.object(followup,
                                       "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH", None),
                          patch.object(followup,
                                       "REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256", None),
                          patch.object(followup, "REVIEWED_FOLLOWUP_ENTRYPOINT", None),
                          patch.object(followup, "REVIEWED_MAIN_SOURCE_MANIFEST_PATH", None)]
        self.constants.extend([
            patch.object(transition, "REVIEWED_TRANSITION_DEPENDENCY_PATHS", None),
            patch.object(transition, "REVIEWED_TRANSITION_DEPENDENCY_RELEASE", None),
            patch.object(transition, "REVIEWED_TRANSITION_ROOT_FREEZE_PATH", None),
            patch.object(transition, "REVIEWED_TRANSITION_ROOT_FREEZE_SHA256", None),
            patch.object(transition, "REVIEWED_TRANSITION_HANDOFF_PATH", None),
            patch.object(transition, "REVIEWED_TRANSITION_HANDOFF_SHA256", None),
            patch.object(transition, "REVIEWED_MAIN_SOURCE_MANIFEST_PATH", None),
            patch.object(transition, "REVIEWED_COORDINATION_PROOF_PATH", None),
            patch.object(transition, "REVIEWED_COORDINATION_PROOF_SHA256", None),
        ])
        for item in self.constants:
            item.start()

    def tearDown(self):
        for item in reversed(self.constants):
            item.stop()
        recovery.TARGETS.clear()
        recovery.TARGETS.update(self.original_targets)
        self.tmp.cleanup()

    def _status(self, *, available, refresh, priority=None, updated_at=None,
                auth_expires_at=None):
        if self.status.exists():
            self.status.unlink()
        value = {"connected": True, "schedulingEnabled": True,
            "updatedAt": updated_at or NOW.astimezone(timezone.utc).isoformat(),
            "bufferGovernor": {"state": "active", "canSpend": True, "available": available,
                               "auth": {"state": "ready", "refreshRequired": refresh,
                                        "expiresAt": auth_expires_at or (
                                            NOW + timedelta(hours=1)).astimezone(
                                                timezone.utc).isoformat()}}}
        if priority is not None:
            value["campBufferPriority"] = priority
        write(self.status, value)

    @staticmethod
    def _priority_contract():
        return {"schemaVersion": 1, "predicateId": "camp_buffer_priority_fixture_v1",
                "predicateSha256": "c" * 64, "ownerReleaseSha256": "d" * 64}

    def _priority_status(self, state="clear", **changes):
        observed = NOW.astimezone(timezone.utc).isoformat()
        value = {**self._priority_contract(), "observedAt": observed,
                 "state": state,
                 "expiresAt": (NOW + timedelta(seconds=90)).astimezone(timezone.utc).isoformat()}
        value.update(changes)
        return value

    def _apply_v1(self):
        manifest = recovery.prepare(self.runtime, self.grant, NOW)
        recovery.apply(self.runtime, manifest, self.grant, NOW)
        return manifest

    def _successor_grant(self):
        return {"schemaVersion": 1, "kind": recovery.KIND, "scope": recovery.SCOPE,
                "instructionReference": recovery.SUCCESSOR_OWNER_INSTRUCTION,
                "instructionSha256": recovery.SUCCESSOR_OWNER_INSTRUCTION_SHA256}

    def _reviewed_release(self):
        paths = {"v1/runtime.mjs": self.code_paths[0],
                 "v1/transport.mjs": self.code_paths[1],
                 "v1/execute-camp-buffer.mjs": self.v1_entrypoint,
                 "v2/execute-camp-buffer.mjs": self.v2_entrypoint,
                 "v2/shared-buffer-governor.mjs": self.shared_governor}
        old = {name: hashlib.sha256(paths[name].read_bytes()).hexdigest()
               for name in ("v1/runtime.mjs", "v1/transport.mjs",
                            "v1/execute-camp-buffer.mjs")}
        self.shared_governor.write_text('{"release":"new"}')
        new = {name: hashlib.sha256(paths[name].read_bytes()).hexdigest()
               for name in ("v2/execute-camp-buffer.mjs", "v2/shared-buffer-governor.mjs")}
        release = {"schemaVersion": 1, "reviewId": "owner-auth-counting-v2",
                   "entrypoint": "v2/execute-camp-buffer.mjs",
                   "operationNamespace": "camp-buffer:v1", "claimRoot": str(self.claims),
                   "previousSha256": old, "currentSha256": new}
        receipt = {"schemaVersion": 1, "kind": recovery.OWNER_FREEZE_KIND,
                   "ownerInstruction": {
                       "reference": recovery.SUCCESSOR_OWNER_INSTRUCTION,
                       "sha256": recovery.SUCCESSOR_OWNER_INSTRUCTION_SHA256},
                   "paths": {name: str(path) for name, path in paths.items()},
                   "release": release}
        self.freeze_receipt = self.owner / "owner-freeze-v2.json"
        if self.freeze_receipt.exists():
            self.freeze_receipt.unlink()
        raw = canonical(receipt).encode()
        fd = os.open(self.freeze_receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
        self.freeze_sha = hashlib.sha256(raw).hexdigest()
        return paths, release

    def test_prepare_apply_archives_bytes_and_cancels_only_exact_holds(self):
        manifest = recovery.prepare(self.runtime, self.grant, NOW)
        originals = {job_id: (self.root / "buffer-publications" /
                     (bound["revision"] + ".json")).read_bytes()
                     for job_id, bound in manifest["markers"].items()}
        recovery.apply(self.runtime, manifest, self.grant, NOW)
        self.assertEqual(recovery.HOLDS,
                         {item[0]["id"] for item in self.runtime.ledger.cancelled})
        self.assertEqual({}, self.runtime.ledger.reservations)
        for job_id, raw in originals.items():
            self.assertEqual(raw, (self.root / "buffer-preflight-reconciliation" /
                                   (job_id + "-original-marker.json")).read_bytes())

    def test_waits_for_priority_then_fresh_headroom_and_claims_once(self):
        manifest = recovery.prepare(self.runtime, self.grant, NOW)
        recovery.apply(self.runtime, manifest, self.grant, NOW)
        job = self.jobs[next(iter(recovery.TARGETS))]
        self.assertEqual("buffer_owner_priority_work",
                         recovery.readiness(self.runtime, job, NOW)["reason"])
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        waiting = recovery.readiness(self.runtime, job, NOW)
        self.assertEqual({"ready": False, "reason": "buffer_owner_headroom_wait",
                          "available": 6, "required": 9}, waiting)
        self._status(available=8, refresh=False)
        ready = recovery.readiness(self.runtime, job, NOW)
        self.assertTrue(ready["ready"])
        recovery.claim(self.runtime, job, ready)
        with self.assertRaisesRegex(ValueError, "already_applied"):
            recovery.claim(self.runtime, job, ready)

    def test_operation_claim_or_governor_row_blocks_prepare(self):
        manifest = recovery.prepare(self.runtime, self.grant, NOW)
        recovery.apply(self.runtime, manifest, self.grant, NOW)
        operation = next(iter(manifest["ownerEvidence"]["operations"]))
        write(self.claims / "foreign.claim.json", {"operationId": operation})
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        with self.assertRaisesRegex(ValueError, "owner_claim_exists"):
            recovery.readiness(self.runtime, self.jobs[next(iter(recovery.TARGETS))], NOW)

    def test_owner_runtime_code_drift_blocks_before_resume_claim(self):
        manifest = recovery.prepare(self.runtime, self.grant, NOW)
        recovery.apply(self.runtime, manifest, self.grant, NOW)
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self.code_paths[0].write_text('{"changed":true}')
        with self.assertRaisesRegex(ValueError, "owner_code_changed"):
            recovery.readiness(self.runtime, self.jobs[next(iter(recovery.TARGETS))], NOW)
        self.assertFalse(any((self.root / "buffer-preflight-reconciliation").glob("*-resume-claim.json")))

    def test_reviewed_underlying_change_requires_successor_even_when_wrappers_match(self):
        self._apply_v1()
        paths, release = self._reviewed_release()
        job = self.jobs[next(iter(recovery.TARGETS))]
        with patch.object(recovery, "REVIEWED_DEPENDENCY_PATHS", paths), \
             patch.object(recovery, "REVIEWED_DEPENDENCY_RELEASE", release), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_PATH", self.freeze_receipt), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", self.freeze_sha):
            with self.assertRaisesRegex(ValueError, "owner_successor_missing"):
                recovery.readiness(self.runtime, job, NOW)
        self.assertFalse(any((self.root / "buffer-preflight-reconciliation").glob("*-resume-claim.json")))

    def test_successor_is_immutable_and_changes_no_job_marker_hold_or_approval(self):
        old = self._apply_v1()
        paths, release = self._reviewed_release()
        grant = self._successor_grant()
        jobs_before = copy.deepcopy(self.runtime.ledger.jobs)
        markers_before = {job_id: (self.root / "buffer-publications" /
                          (bound["revision"] + ".json")).read_bytes()
                          for job_id, bound in old["markers"].items()}
        cancelled_before = copy.deepcopy(self.runtime.ledger.cancelled)
        with patch.object(recovery, "REVIEWED_DEPENDENCY_PATHS", paths), \
             patch.object(recovery, "REVIEWED_DEPENDENCY_RELEASE", release), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_PATH", self.freeze_receipt), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", self.freeze_sha):
            successor = recovery.prepare_successor(self.runtime, grant)
            recovery.apply_successor(self.runtime, successor, grant)
            with self.assertRaisesRegex(ValueError, "already_applied"):
                recovery.apply_successor(self.runtime, successor, grant)
        self.assertEqual(jobs_before, self.runtime.ledger.jobs)
        self.assertEqual(cancelled_before, self.runtime.ledger.cancelled)
        for job_id, raw in markers_before.items():
            revision = old["markers"][job_id]["revision"]
            self.assertEqual(raw, (self.root / "buffer-publications" /
                                   (revision + ".json")).read_bytes())

    def test_successor_rejects_archive_resume_claim_and_owner_operation_drift(self):
        old = self._apply_v1()
        paths, release = self._reviewed_release()
        grant = self._successor_grant()
        first = next(iter(recovery.TARGETS))
        folder = self.root / "buffer-preflight-reconciliation"
        with patch.object(recovery, "REVIEWED_DEPENDENCY_PATHS", paths), \
             patch.object(recovery, "REVIEWED_DEPENDENCY_RELEASE", release), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_PATH", self.freeze_receipt), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", self.freeze_sha):
            claim = folder / (first + "-resume-claim.json")
            claim.symlink_to(folder / "missing-claim-target.json")
            with self.assertRaisesRegex(ValueError, "successor_resume_claim_exists"):
                recovery.prepare_successor(self.runtime, grant)
            claim.unlink()
            archive = folder / (first + "-original-marker.json")
            original = archive.read_bytes()
            archive.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError, "successor_marker_archive"):
                recovery.prepare_successor(self.runtime, grant)
            archive.write_bytes(original)
            operation = old["ownerEvidence"]["operations"][0]
            with sqlite3.connect(self.governor) as db:
                db.execute("INSERT INTO buffer_requests VALUES (?)", (operation,))
            with self.assertRaisesRegex(ValueError, "owner_operation_exists"):
                recovery.prepare_successor(self.runtime, grant)

    def test_successor_readiness_binds_current_underlying_dependency_hash(self):
        self._apply_v1()
        paths, release = self._reviewed_release()
        grant = self._successor_grant()
        job = self.jobs[next(iter(recovery.TARGETS))]
        with patch.object(recovery, "REVIEWED_DEPENDENCY_PATHS", paths), \
             patch.object(recovery, "REVIEWED_DEPENDENCY_RELEASE", release), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_PATH", self.freeze_receipt), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", self.freeze_sha):
            successor = recovery.prepare_successor(self.runtime, grant)
            recovery.apply_successor(self.runtime, successor, grant)
            admission = recovery.admission_eligibility(self.runtime, job)
            self.assertTrue(admission["eligible"])
            self.assertEqual(fingerprint(successor), admission["manifestSha256"])
            self.assertEqual("buffer_owner_priority_work",
                             recovery.readiness(self.runtime, job, NOW)["reason"])
            with sqlite3.connect(self.governor) as db:
                db.execute("DELETE FROM buffer_work_outbox")
            self._status(available=8, refresh=False)
            ready = recovery.readiness(self.runtime, job, NOW)
            self.assertTrue(ready["ready"])
            self.assertEqual(fingerprint(successor), ready["manifestSha256"])
            frozen = self.freeze_receipt.read_bytes()
            self.freeze_receipt.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError, "owner_freeze_receipt_changed"):
                recovery.readiness(self.runtime, job, NOW)
            bad_sha = hashlib.sha256(b'{}').hexdigest()
            with patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", bad_sha):
                with self.assertRaisesRegex(ValueError, "owner_freeze_receipt_invalid"):
                    recovery.readiness(self.runtime, job, NOW)
            self.freeze_receipt.write_bytes(frozen)
            self.shared_governor.write_text('{"release":"drift"}')
            with self.assertRaisesRegex(ValueError, "owner_dependency_changed"):
                recovery.readiness(self.runtime, job, NOW)

    def test_successor_requires_exact_owner_instruction_approval_and_selected_entrypoint(self):
        self._apply_v1()
        paths, release = self._reviewed_release()
        grant = self._successor_grant()
        bad_grant = copy.deepcopy(grant)
        bad_grant["instructionReference"] = "codex-thread:other"
        with patch.object(recovery, "REVIEWED_DEPENDENCY_PATHS", paths), \
             patch.object(recovery, "REVIEWED_DEPENDENCY_RELEASE", release), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_PATH", self.freeze_receipt), \
             patch.object(recovery, "REVIEWED_OWNER_FREEZE_RECEIPT_SHA256", self.freeze_sha):
            with self.assertRaisesRegex(ValueError, "successor_owner_grant"):
                recovery.prepare_successor(self.runtime, bad_grant)
            bad_grant = copy.deepcopy(grant)
            bad_grant["instructionSha256"] = "c" * 64
            with self.assertRaisesRegex(ValueError, "successor_owner_grant"):
                recovery.prepare_successor(self.runtime, bad_grant)
            first = next(iter(recovery.TARGETS))
            self.runtime.ledger.jobs[first]["social"]["approval"]["user_id"] = "other"
            with self.assertRaisesRegex(ValueError, "successor_job_state"):
                recovery.prepare_successor(self.runtime, grant)
            self.runtime.ledger.jobs[first]["social"]["approval"]["user_id"] = "owner"
            with patch.object(recovery, "OWNER_ENTRYPOINT", self.code_paths[0]):
                with self.assertRaisesRegex(ValueError, "owner_entrypoint_not_selected"):
                    recovery.prepare_successor(self.runtime, grant)

    def test_initial_readiness_waits_for_priority_then_total_headroom(self):
        self.assertEqual({"ready": False, "reason": "buffer_owner_priority_work"},
                         recovery.initial_readiness(NOW))
        with sqlite3.connect(self.governor) as db:
            db.execute("DELETE FROM buffer_work_outbox")
        self._status(available=8, refresh=True)
        self.assertEqual({"ready": False, "reason": "buffer_owner_headroom_wait",
                          "available": 8, "required": 9},
                         recovery.initial_readiness(NOW))
        self._status(available=9, refresh=True)
        self.assertEqual({"ready": True}, recovery.initial_readiness(NOW))

    def test_status_after_attempt_requires_strictly_new_root_snapshot(self):
        self._status(available=9, refresh=False)
        self.assertEqual(
            {"ready": False, "reason": "buffer_owner_status_refresh_wait"},
            recovery.status_observed_after(NOW))
        self.assertEqual({"ready": True},
                         recovery.status_observed_after(NOW - timedelta(milliseconds=1)))

    def test_armed_priority_status_is_strict_fresh_and_purpose_bounded(self):
        contract = self._priority_contract()
        with patch.object(recovery, "REVIEWED_PRIORITY_STATUS_CONTRACT", contract):
            self._status(available=8, refresh=False, priority=self._priority_status())
            self.assertEqual({"ready": True}, recovery.initial_readiness(NOW))
            self._status(available=8, refresh=True, priority=self._priority_status())
            self.assertEqual({"ready": False, "reason": "buffer_owner_headroom_wait",
                              "available": 8, "required": 9},
                             recovery.initial_readiness(NOW))

            self._status(available=2, refresh=True, priority=self._priority_status())
            self.assertEqual({"ready": True}, recovery.scheduled_readiness(NOW, 1))
            self.assertEqual({"ready": False, "reason": "buffer_owner_headroom_wait",
                              "available": 2, "required": 3},
                             recovery.scheduled_readiness(NOW, 2))

            self._status(available=9, refresh=False,
                         priority=self._priority_status(state="blocked"))
            self.assertEqual({"ready": False, "reason": "buffer_owner_priority_work"},
                             recovery.initial_readiness(NOW))

    def test_armed_auth_expiry_recomputes_refresh_cost_at_sixty_second_boundary(self):
        contract = self._priority_contract()
        priority = self._priority_status()
        with patch.object(recovery, "REVIEWED_PRIORITY_STATUS_CONTRACT", contract):
            self._status(
                available=8, refresh=False, priority=priority,
                auth_expires_at=(NOW + timedelta(seconds=61)).astimezone(timezone.utc).isoformat())
            self.assertEqual({"ready": True}, recovery.initial_readiness(NOW))

            for expiry in (NOW + timedelta(seconds=60), NOW - timedelta(seconds=1)):
                with self.subTest(expiry=expiry):
                    self._status(
                        available=8, refresh=False, priority=priority,
                        auth_expires_at=expiry.astimezone(timezone.utc).isoformat())
                    self.assertEqual(
                        {"ready": False, "reason": "buffer_owner_headroom_wait",
                         "available": 8, "required": 9},
                        recovery.initial_readiness(NOW))

            self._status(
                available=8, refresh=True, priority=priority,
                auth_expires_at=(NOW + timedelta(hours=1)).astimezone(timezone.utc).isoformat())
            self.assertEqual(
                {"ready": False, "reason": "buffer_owner_headroom_wait",
                 "available": 8, "required": 9}, recovery.initial_readiness(NOW))

            for expiry in (None, "malformed", "2026-11-29T12:00:00+09:00"):
                value = {"connected": True, "schedulingEnabled": True,
                         "updatedAt": NOW.astimezone(timezone.utc).isoformat(),
                         "campBufferPriority": priority,
                         "bufferGovernor": {"state": "active", "canSpend": True,
                             "available": 9, "auth": {"state": "ready",
                                 "refreshRequired": False, "expiresAt": expiry}}}
                self.status.unlink()
                write(self.status, value)
                self.assertEqual(
                    {"ready": False, "reason": "buffer_owner_status_unready"},
                    recovery.initial_readiness(NOW))

    def test_armed_priority_status_missing_mismatch_or_expired_waits(self):
        contract = self._priority_contract()
        cases = [
            None,
            self._priority_status(predicateSha256="e" * 64),
            self._priority_status(expiresAt=(NOW - timedelta(seconds=1)).isoformat()),
            self._priority_status(observedAt=(NOW - timedelta(seconds=1)).isoformat()),
            self._priority_status(
                expiresAt=(NOW + timedelta(seconds=91)).astimezone(timezone.utc).isoformat()),
            self._priority_status(observedAt=NOW.replace(tzinfo=None).isoformat(),
                                  expiresAt=(NOW.replace(tzinfo=None)
                                             + timedelta(seconds=90)).isoformat()),
            self._priority_status(schemaVersion=True),
            {**self._priority_status(), "extra": True},
            self._priority_status(state="unknown"),
        ]
        with patch.object(recovery, "REVIEWED_PRIORITY_STATUS_CONTRACT", contract):
            for priority in cases:
                with self.subTest(priority=priority):
                    self._status(available=9, refresh=False, priority=priority)
                    self.assertEqual(
                        {"ready": False, "reason": "buffer_owner_priority_status_wait"},
                        recovery.initial_readiness(NOW))
            future = NOW + timedelta(seconds=1)
            self._status(
                available=9, refresh=False, updated_at=future.astimezone(timezone.utc).isoformat(),
                priority=self._priority_status(
                    observedAt=future.astimezone(timezone.utc).isoformat(),
                    expiresAt=(future + timedelta(seconds=120)).astimezone(timezone.utc).isoformat()))
            self.assertEqual({"ready": False, "reason": "buffer_owner_status_stale"},
                             recovery.initial_readiness(NOW))
            self.status.unlink()
            self.assertEqual(
                {"ready": False, "reason": "buffer_owner_priority_status_wait"},
                recovery.initial_readiness(NOW))

            write(self.status, [])
            self.assertEqual(
                {"ready": False, "reason": "buffer_owner_priority_status_wait"},
                recovery.initial_readiness(NOW))
            self.status.unlink()
            write(self.status, {
                "connected": True, "schedulingEnabled": True,
                "updatedAt": NOW.astimezone(timezone.utc).isoformat(),
                "campBufferPriority": self._priority_status(),
                "bufferGovernor": [{"unexpected": True}]})
            self.assertEqual(
                {"ready": False, "reason": "buffer_owner_priority_status_wait"},
                recovery.initial_readiness(NOW))

        invalid_expected = {**contract, "schemaVersion": True}
        self._status(available=9, refresh=False, priority=self._priority_status())
        with patch.object(recovery, "REVIEWED_PRIORITY_STATUS_CONTRACT", invalid_expected):
            self.assertEqual(
                {"ready": False, "reason": "buffer_owner_priority_status_wait"},
                recovery.initial_readiness(NOW))

    def test_armed_priority_status_accepts_ninety_seconds_but_not_expiry_instant(self):
        contract = self._priority_contract()
        with patch.object(recovery, "REVIEWED_PRIORITY_STATUS_CONTRACT", contract):
            self._status(available=8, refresh=False, priority=self._priority_status())
            self.assertEqual({"ready": True}, recovery.initial_readiness(NOW))

            observed = NOW - timedelta(seconds=90)
            self._status(
                available=9, refresh=False,
                updated_at=observed.astimezone(timezone.utc).isoformat(),
                priority=self._priority_status(
                    observedAt=observed.astimezone(timezone.utc).isoformat(),
                    expiresAt=NOW.astimezone(timezone.utc).isoformat()))
            self.assertEqual(
                {"ready": False, "reason": "buffer_owner_priority_status_wait"},
                recovery.initial_readiness(NOW))

    def test_armed_exact_reconciliation_uses_owner_priority_status_not_local_copy(self):
        manifest = self._apply_v1()
        job = self.jobs[next(iter(recovery.TARGETS))]
        self._status(available=8, refresh=False, priority=self._priority_status())
        with patch.object(recovery, "REVIEWED_PRIORITY_STATUS_CONTRACT",
                          self._priority_contract()):
            ready = recovery.readiness(self.runtime, job, NOW)
        self.assertTrue(ready["ready"])
        self.assertEqual(fingerprint(manifest), ready["manifestSha256"])


if __name__ == "__main__":
    unittest.main()
