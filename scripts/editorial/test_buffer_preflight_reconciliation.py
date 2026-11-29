"""Offline tests for the exact two preflight reconciliations."""
import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import buffer_preflight_reconciliation as recovery
from ledger import fingerprint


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
                           "approval": {"action": "approved", "request_id": request_id}}}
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
                          patch.object(recovery, "CODE_PATHS", self.code_paths)]
        for item in self.constants:
            item.start()

    def tearDown(self):
        for item in reversed(self.constants):
            item.stop()
        recovery.TARGETS.clear()
        recovery.TARGETS.update(self.original_targets)
        self.tmp.cleanup()

    def _status(self, *, available, refresh):
        if self.status.exists():
            self.status.unlink()
        write(self.status, {"connected": True, "schedulingEnabled": True,
            "updatedAt": NOW.astimezone(timezone.utc).isoformat(),
            "bufferGovernor": {"state": "active", "canSpend": True, "available": available,
                               "auth": {"state": "ready", "refreshRequired": refresh}}})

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


if __name__ == "__main__":
    unittest.main()
