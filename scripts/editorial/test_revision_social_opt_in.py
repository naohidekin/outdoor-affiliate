"""Offline exact revision-SNS opt-in and owner-priority retirement contracts."""
import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from dispatcher import (buffer_social_eligible, buffer_social_outstanding,
                        prioritize_buffer_social_generation)
from ledger import Ledger, fingerprint
import revision_social_opt_in as optin
from test_social_publisher import approved_job


JOB = "revision-test000000000000000001"
REVISION = "a" * 64
NOW = "2026-11-29T04:06:44+09:00"
URL = "https://camp-gear-lab.com/articles/test"


def grant(job_id, revision, *, retirement=False, kind=None, scope=None):
    return {
        "schemaVersion": 1,
        "kind": kind or (optin.RETIREMENT_KIND if retirement else optin.OPT_IN_KIND),
        "scope": scope or (optin.RETIREMENT_SCOPE if retirement else optin.OPT_IN_SCOPE),
        "jobId": job_id,
        "revision": revision,
        "instructionReference": "codex-thread:owner-priority-20261129",
        "instructionSha256": "b" * 64,
    }


def revision_job(revision=REVISION):
    return {
        "id": JOB, "kind": "article_revision", "stage": "published",
        "revision": revision, "social": None, "theme": {"slug": "test"},
        "publication": {"verified": True, "revision": revision, "url": URL,
            "at": NOW, "remoteUpdatedAt": NOW,
            "readback": {"verified": True, "fingerprint": revision}},
    }


def buffer_job(index):
    return {"id": "article-" + str(index), "stage": "social_approved",
            "social": {"proposal": {"deliveryMode": "buffer_x"}}}


class Budget:
    config = {"article": {"calls": 32}, "period": {"calls": 128}}


class FakeLedger:
    def __init__(self, job, jobs=None):
        self.job = copy.deepcopy(job)
        self.jobs = copy.deepcopy(jobs if jobs is not None else [job])

    def get_job(self, job_id):
        if job_id != self.job["id"]:
            raise KeyError(job_id)
        return copy.deepcopy(self.job)

    def list_jobs(self):
        return copy.deepcopy(self.jobs)

    def arm_revision_social_opt_in(self, manifest):
        self.job["revisionSocialOptIn"] = copy.deepcopy(manifest)
        return copy.deepcopy(self.job)


class FakeRuntime:
    def __init__(self, root, job, jobs=None, ledger=None):
        self.root = root
        self.ledger = ledger or FakeLedger(job, jobs)
        self.model_budget = Budget()

    def _social_audit_success(self, job):
        return True

    def _budget_article_id(self, job_id):
        return "article:" + "c" * 64


def private_json(root, relative, value):
    path = root / relative
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream, ensure_ascii=False)
    return path


def evidence(runtime, job, *, sitemap="current", verdict="PASS",
             crawl="2026-11-29T03:00:00+09:00"):
    publication = job["publication"]
    audit_key = fingerprint({"id": job["id"], "revision": job["revision"],
                             "publication": publication})
    audit = {"schemaVersion": 1, "id": job["id"], "revision": job["revision"],
             "publication": publication, "auditKey": audit_key, "status": "success",
             "result": {"passed": True, "status": "passed", "issues": []}}
    private_json(runtime.root, "post-publication-audits/" + audit_key + ".json", audit)
    index_key = fingerprint([job["id"], job["revision"], publication["at"]])
    inspection = {"verdict": verdict, "coverageState": "fixture",
                  "googleCanonical": URL, "lastCrawlTime": crawl}
    check = {"at": NOW, "day": 0, "sitemap": sitemap, "lastmod": NOW,
             "expectedLastmod": NOW,
             "index": "indexed" if verdict == "PASS" else "not_indexed",
             "inspection": inspection}
    private_json(runtime.root, "index-tracking/" + index_key + ".json",
                 {"id": job["id"], "revision": job["revision"], "url": URL,
                  "startedAt": NOW, "checks": [check]})


class RevisionSocialOptInTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "private"
        self.root.mkdir(mode=0o700)
        self.job = revision_job()
        self.runtime = FakeRuntime(self.root, self.job)
        evidence(self.runtime, self.job)
        self.targets = patch.dict(optin.TARGETS, {JOB: REVISION}, clear=True)
        self.targets.start()

    def tearDown(self):
        self.targets.stop()
        self.tmp.cleanup()

    def test_prepare_binds_owner_publication_audit_and_actual_stale_gsc_without_index_gate(self):
        manifest = optin.prepare(self.runtime, JOB, grant(JOB, REVISION))
        self.assertEqual("indexed_before_current_revision",
                         manifest["indexObservation"]["gscObservation"])
        self.assertEqual("current", manifest["indexObservation"]["sitemap"])
        self.assertEqual(fingerprint(self.job["publication"]), manifest["publicationSha256"])
        self.assertNotIn("instructionReference", json.dumps(manifest))
        wrong = grant(JOB, REVISION)
        wrong["instructionSha256"] = "d" * 64
        with self.assertRaisesRegex(ValueError, "owner_grant"):
            optin.arm(self.runtime, manifest, wrong)

    def test_sitemap_must_be_current_but_actual_nonpass_gsc_is_allowed(self):
        root = Path(self.tmp.name) / "other"
        root.mkdir(mode=0o700)
        runtime = FakeRuntime(root, self.job)
        evidence(runtime, self.job, verdict="NEUTRAL")
        manifest = optin.prepare(runtime, JOB, grant(JOB, REVISION))
        self.assertEqual("not_indexed", manifest["indexObservation"]["gscObservation"])

        root = Path(self.tmp.name) / "missing"
        root.mkdir(mode=0o700)
        runtime = FakeRuntime(root, self.job)
        evidence(runtime, self.job, sitemap="missing")
        with self.assertRaisesRegex(ValueError, "index_observation"):
            optin.prepare(runtime, JOB, grant(JOB, REVISION))

    def test_outstanding_three_and_existing_attempt_block_without_model_or_approval(self):
        self.runtime.ledger.jobs = [self.job, buffer_job(1), buffer_job(2), buffer_job(3)]
        with self.assertRaisesRegex(ValueError, "outstanding_cap"):
            optin.prepare(self.runtime, JOB, grant(JOB, REVISION))
        self.runtime.ledger.jobs[-1]["stage"] = "social_rejected"
        self.assertEqual(JOB, optin.prepare(
            self.runtime, JOB, grant(JOB, REVISION))["jobId"])
        folder = self.root / "social-attempts"
        folder.mkdir(mode=0o700)
        private_json(self.root, "social-attempts/" + JOB + ".json", {"status": "in_flight"})
        with self.assertRaisesRegex(ValueError, "prior_attempt"):
            optin.prepare(self.runtime, JOB, grant(JOB, REVISION))

    def test_real_ledger_consumes_grant_into_separate_unapproved_social(self):
        root = Path(self.tmp.name) / "ledger"
        ledger = Ledger(root, "owner", target_account_id="123")
        fixture = approved_job()
        proposal, review = copy.deepcopy(fixture["social"]["proposal"]), copy.deepcopy(fixture["social"]["review"])
        fixture.update(id=JOB, kind="article_revision", stage="published", social=None,
                       theme={"slug": "test"}, week="2026-11-27", error=None,
                       approval={"article": "preserved"})
        fixture["publication"].update(at=NOW, remoteUpdatedAt=NOW)
        revision = fixture["revision"]
        with patch.dict(optin.TARGETS, {JOB: revision}, clear=True):
            with ledger._tx() as db:
                ledger._put(db, copy.deepcopy(fixture), "fixture")
            runtime = FakeRuntime(root, fixture, ledger=ledger)
            evidence(runtime, fixture)
            owner = grant(JOB, revision)
            manifest = optin.prepare(runtime, JOB, owner)
            armed = optin.arm(runtime, manifest, owner)
            self.assertIsNone(armed["social"])
            with patch("revisions.validate_revision_bundle", return_value=True):
                updated = ledger.record_social(JOB, proposal, review)
            self.assertEqual("social_review", updated["stage"])
            self.assertIsNone(updated["social"]["approval"])
            self.assertEqual("consumed", updated["revisionSocialOptInResult"]["status"])
            self.assertTrue(buffer_social_eligible(
                updated, {"bufferSocialStartPeriod": "2026-11-27"}))

    def test_cap_resume_binds_separate_owner_grant_marker_receipt_and_zero_paid_calls(self):
        old_grant = grant(JOB, REVISION)
        manifest = optin.prepare(self.runtime, JOB, old_grant)
        self.runtime.ledger.job["revisionSocialOptIn"] = copy.deepcopy(manifest)
        marker = private_json(self.root, "social-attempts/" + JOB + ".json",
                              {"status": "in_flight", "at": NOW})
        observation = {"at": NOW, "reason": "buffer_social_outstanding_cap",
            "replayed": False, "observations": [{"id": JOB, "inputTokens": 0,
                "outputTokens": 0, "socialCallsSinceArming": 0}]}
        private_json(self.root, optin.CAP_OBSERVATION, observation)
        budget = self.root / "budget.sqlite3"
        with sqlite3.connect(budget) as db:
            db.execute("CREATE TABLE model_budget_reservations "
                       "(article_id TEXT, stage TEXT, created_at TEXT)")
        self.runtime.model_budget.db_path = budget
        resume_grant = grant(JOB, REVISION, kind=optin.CAP_RESUME_KIND,
                             scope=optin.CAP_RESUME_SCOPE)
        plan = optin.prepare_cap_resume(self.runtime, JOB, resume_grant)
        old_bytes = marker.read_bytes()
        optin.arm_cap_resume(self.runtime, plan, resume_grant)
        attempt = optin.resume_attempt(self.runtime, self.runtime.ledger.get_job(JOB))
        self.assertEqual(old_bytes, marker.read_bytes())
        self.assertEqual(plan["state"]["markerSha256"], attempt["lineage"]["markerSha256"])
        private_json(self.root, str(attempt["path"].relative_to(self.root)), {"status": "in_flight"})
        with self.assertRaisesRegex(ValueError, "resume_already_attempted"):
            optin.resume_attempt(self.runtime, self.runtime.ledger.get_job(JOB))


class SocialPriorityRetirementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "private"
        self.ledger = Ledger(self.root, "owner", target_account_id="123")
        self.job = approved_job()
        self.job.update(id="article-retire", theme={"slug": "retire"}, week="2026-11-27",
                        error=None, approval={"article": "preserved"})
        proposal = self.job["social"]["proposal"]
        proposal.pop("targetAccountId")
        proposal.update(deliveryMode="buffer_x", targetAccountIdX="123",
                        buffer={"organizationId": "org", "channelId": "channel",
                                "schedulingPolicy": "next_available_slot"})
        revision = fingerprint(proposal)
        self.job["social"]["revision"] = revision
        self.job["social"]["review"]["fingerprint"] = revision
        self.job["social"]["approval"]["revision"] = revision
        self.revision = revision
        self.retirements = patch.dict(optin.RETIREMENTS, {self.job["id"]: revision}, clear=True)
        self.retirements.start()
        with self.ledger._tx() as db:
            self.ledger._put(db, copy.deepcopy(self.job), "fixture")
        self.request = self.ledger.create_request(self.job["id"], "social")
        with self.ledger._tx() as db:
            db.execute("INSERT INTO effects VALUES (?,?,?,?)",
                       (self.job["id"], "publish", "success",
                        json.dumps({"status": "success", "verified": True})))
        folder = self.root / "buffer-publications"
        folder.mkdir(mode=0o700)
        self.marker = private_json(self.root, "buffer-publications/" + revision + ".json", {
            "revision": revision, "proposalFingerprint": revision, "phase": "unverified",
            "pending": None, "dueAt": None, "bufferRequests": 4,
            "result": {"status": "unverified", "verified": False,
                       "reason": "buffer_daily_capacity_unverified"}})

    def tearDown(self):
        self.retirements.stop()
        self.tmp.cleanup()

    def test_retirement_preserves_article_social_history_requests_and_marker_bytes(self):
        owner = grant(self.job["id"], self.revision, retirement=True)
        manifest = optin.prepare_retirement(self.ledger, self.job["id"], owner)
        original_marker = self.marker.read_bytes()
        before = self.ledger.get_job(self.job["id"])
        updated = optin.apply_retirement(self.ledger, manifest, owner)
        self.assertEqual("social_rejected", updated["stage"])
        self.assertIsNone(updated["social"])
        for key in ("bundle", "revision", "publication", "approval"):
            self.assertEqual(before[key], updated[key])
        history = updated["socialHistory"][-1]
        self.assertEqual(before["social"], history["social"])
        self.assertEqual("owner_priority_retirement", history["reason"])
        self.assertEqual(["publish"], [item["kind"] for item in history["sourceEffects"]])
        self.assertEqual(original_marker, self.marker.read_bytes())
        with self.ledger._tx() as db:
            request = json.loads(db.execute(
                "SELECT data FROM requests WHERE id=?", (self.request["request_id"],)).fetchone()[0])
        self.assertEqual("invalidated", request["status"])
        self.assertEqual("created", history["requests"][0]["status"])
        self.assertEqual(0, buffer_social_outstanding([updated]))
        self.assertEqual(updated, optin.apply_retirement(self.ledger, manifest, owner))

    def test_remote_id_or_effect_blocks_retirement_and_preserves_state(self):
        value = json.loads(self.marker.read_text())
        value["postId"] = "remote"
        self.marker.write_text(json.dumps(value))
        before = self.ledger.get_job(self.job["id"])
        with self.assertRaisesRegex(ValueError, "retirement_remote_effect"):
            optin.prepare_retirement(
                self.ledger, self.job["id"], grant(self.job["id"], self.revision, retirement=True))
        self.assertEqual(before, self.ledger.get_job(self.job["id"]))

    def test_social_effect_blocks_but_successful_article_publish_effect_does_not(self):
        owner = grant(self.job["id"], self.revision, retirement=True)
        self.assertEqual("publish", optin.prepare_retirement(
            self.ledger, self.job["id"], owner)["state"]["sourceEffects"][0]["kind"])
        with self.ledger._tx() as db:
            db.execute("INSERT INTO effects VALUES (?,?,?,?)",
                       (self.job["id"], "social", "unknown",
                        json.dumps({"status": "unknown"})))
        with self.assertRaisesRegex(ValueError, "retirement_effect"):
            optin.prepare_retirement(self.ledger, self.job["id"], owner)


class GeneratedSocialDeferralTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "private"
        self.ledger = Ledger(self.root, "owner", target_account_id="123")
        self.job = approved_job()
        self.job.update(id="article-defer", stage="social_review", error=None,
                        approval={"article": "preserved"}, week="2026-11-27")
        self.job["social"]["approval"] = None
        self.revision = self.job["social"]["revision"]
        self.targets = patch.dict(optin.DEFER_TARGETS,
                                  {self.job["id"]: self.revision}, clear=True)
        self.targets.start()
        with self.ledger._tx() as db:
            self.ledger._put(db, copy.deepcopy(self.job), "fixture")
            db.execute("INSERT INTO effects VALUES (?,?,?,?)", (self.job["id"], "publish",
                       "success", json.dumps({"status": "success"})))
        self.request = self.ledger.create_request(self.job["id"], "social")

    def tearDown(self):
        self.targets.stop()
        self.tmp.cleanup()

    def _grant(self, kind=optin.DEFERRAL_KIND, scope=optin.DEFERRAL_SCOPE):
        return grant(self.job["id"], self.revision, kind=kind, scope=scope)

    def test_deferral_preserves_social_article_effect_and_invalidates_old_card(self):
        owner = self._grant()
        manifest = optin.prepare_deferral(self.ledger, self.job["id"], owner)
        before = self.ledger.get_job(self.job["id"])
        updated = optin.apply_deferral(self.ledger, manifest, owner)
        self.assertEqual("social_deferred", updated["stage"])
        self.assertEqual(before["social"], updated["social"])
        self.assertEqual(before["social"], updated["socialHistory"][-1]["social"])
        self.assertEqual(["publish"], [item["kind"] for item in
                                       updated["socialHistory"][-1]["sourceEffects"]])
        with self.ledger._tx() as db:
            saved = json.loads(db.execute("SELECT data FROM requests WHERE id=?",
                                         (self.request["request_id"],)).fetchone()[0])
        self.assertEqual("invalidated", saved["status"])

    def test_social_effect_blocks_without_mutation(self):
        with self.ledger._tx() as db:
            db.execute("INSERT INTO effects VALUES (?,?,?,?)", (self.job["id"], "social",
                       "unknown", json.dumps({"status": "unknown"})))
        before = self.ledger.get_job(self.job["id"])
        with self.assertRaisesRegex(ValueError, "deferral_effect"):
            optin.prepare_deferral(self.ledger, self.job["id"], self._grant())
        self.assertEqual(before, self.ledger.get_job(self.job["id"]))

    def test_any_remote_journal_or_dangling_symlink_blocks_deferral(self):
        owner = self._grant()
        for index, folder in enumerate(("buffer-publications", "social-outbox",
                                        "social-publications")):
            with self.subTest(folder=folder):
                path = self.root / folder / (self.revision + ".json")
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if index == 0:
                    path.symlink_to(self.root / "missing-target")
                else:
                    path.write_text("{}")
                with self.assertRaisesRegex(ValueError, "deferral_remote_journal"):
                    optin.prepare_deferral(self.ledger, self.job["id"], owner)
                path.unlink()

    def test_priority_is_exact_and_limited_to_real_slots(self):
        exact = {"id": next(iter(optin.TARGETS)), "kind": "article_revision",
                 "revision": next(iter(optin.TARGETS.values())), "stage": "published"}
        exact["revisionSocialOptIn"] = {"jobId": exact["id"], "revision": exact["revision"]}
        ordinary = {"id": "ordinary", "stage": "published"}
        actions = [{"kind": "make_social", "jobId": "ordinary"},
                   {"kind": "make_social", "jobId": exact["id"]}]
        with patch.object(optin, "authorized", side_effect=lambda job: job.get("id") == exact["id"]):
            selected = prioritize_buffer_social_generation(
                actions, [ordinary, exact, buffer_job(1), buffer_job(2)],
                {"bufferSocialStartPeriod": "2026-11-27"})
        self.assertEqual([exact["id"]], [item["jobId"] for item in selected])


class RuntimeCapResumeIntegrationTests(unittest.TestCase):
    setUp = __import__("test_runtime").RuntimeTests.setUp
    tearDown = __import__("test_runtime").RuntimeTests.tearDown

    def _published_revision(self, job_id, revision):
        job = approved_job()
        job.update(id=job_id, kind="article_revision", stage="published", social=None,
                   theme={"slug": job_id}, week="2026-11-27", error=None)
        job["revision"] = revision
        job["publication"] = {"verified": True, "revision": revision, "url": URL,
            "at": NOW, "remoteUpdatedAt": NOW,
            "readback": {"verified": True, "fingerprint": revision}}
        with self.runtime.ledger._tx() as db:
            self.runtime.ledger._put(db, copy.deepcopy(job), "fixture")
        evidence(self.runtime, job)
        self.runtime._social_audit_success = Mock(return_value=True)
        owner = grant(job_id, revision)
        manifest = optin.prepare(self.runtime, job_id, owner)
        optin.arm(self.runtime, manifest, owner)
        return self.runtime.ledger.get_job(job_id)

    def _outstanding(self, index):
        job = approved_job()
        job.update(id="outstanding-" + str(index), stage="social_review", error=None,
                   theme={"slug": "outstanding-" + str(index)}, week="2026-11-27")
        job["social"]["approval"] = None
        job["social"]["proposal"]["deliveryMode"] = "buffer_x"
        with self.runtime.ledger._tx() as db:
            self.runtime.ledger._put(db, job, "fixture")

    def _tick(self, actions, make_social):
        self.config.update(executionPolicy={"mode": "deterministic", "suspended": False,
                                           "exceptions": {"autoAI": False}},
                           bufferSocialStartPeriod="2026-11-27", generationEnabled=False)
        with patch.object(self.runtime, "consume", return_value=[]), \
             patch("runtime.collect_daily_metrics", return_value={"status": "not_due"}), \
             patch.object(self.runtime, "_prepare_existing_improvement", return_value={"status": "not_due"}), \
             patch.object(self.runtime, "_post_publication_audits", return_value=[]), \
             patch("runtime.DeterministicDispatcher.plan", return_value={"actions": actions, "blocked": []}), \
             patch.object(self.runtime, "make_social", side_effect=make_social) as model:
            result = self.runtime.tick()
        return result, model

    def test_tick_keeps_old_markers_uses_one_resume_marker_and_rechecks_live_cap(self):
        targets = {"revision-a": "1" * 64, "revision-b": "2" * 64}
        with patch.dict(optin.TARGETS, targets, clear=True):
            jobs = [self._published_revision(job_id, revision)
                    for job_id, revision in targets.items()]
            self._outstanding(1)
            self._outstanding(2)
            old = {}
            for job in jobs:
                marker = private_json(self.runtime.root, "social-attempts/" + job["id"] + ".json",
                                      {"status": "in_flight", "at": NOW})
                old[job["id"]] = marker.read_bytes()
            observation = {"at": NOW, "reason": "buffer_social_outstanding_cap", "replayed": False,
                "observations": [{"id": job["id"], "inputTokens": 0, "outputTokens": 0,
                                  "socialCallsSinceArming": 0} for job in jobs]}
            private_json(self.runtime.root, optin.CAP_OBSERVATION, observation)
            for job in jobs:
                cap_grant = grant(job["id"], job["revision"], kind=optin.CAP_RESUME_KIND,
                                  scope=optin.CAP_RESUME_SCOPE)
                plan = optin.prepare_cap_resume(self.runtime, job["id"], cap_grant)
                optin.arm_cap_resume(self.runtime, plan, cap_grant)

            def consume_first(job):
                with self.runtime.ledger._tx() as db:
                    current = self.runtime.ledger._get(db, job["id"])
                    current["stage"] = "social_review"
                    current["social"] = {"proposal": {"deliveryMode": "buffer_x"},
                                         "revision": "3" * 64, "review": {}, "approval": None}
                    self.runtime.ledger._put(db, current, "fixture_social")

            actions = [{"kind": "make_social", "jobId": job["id"]} for job in jobs]
            result, model = self._tick(actions, consume_first)
            self.assertEqual(1, model.call_count)
            first, second = jobs
            self.assertEqual(old[first["id"]], (self.runtime.root / "social-attempts" /
                                                (first["id"] + ".json")).read_bytes())
            resume = self.runtime.root / "revision-social-opt-in" / first["id"] / "resume-attempt.json"
            self.assertEqual("completed", json.loads(resume.read_text())["status"])
            self.assertEqual(old[second["id"]], (self.runtime.root / "social-attempts" /
                                                 (second["id"] + ".json")).read_bytes())
            self.assertFalse((self.runtime.root / "revision-social-opt-in" / second["id"] /
                              "resume-attempt.json").exists())
            self.assertIn({"id": second["id"], "status": "waiting_dependency",
                           "reason": "buffer_social_outstanding_cap"}, result["results"])

    def test_tick_at_cap_three_creates_no_marker_and_calls_no_model(self):
        with patch.dict(optin.TARGETS, {"revision-cap": "4" * 64}, clear=True):
            job = self._published_revision("revision-cap", "4" * 64)
            for index in range(3):
                self._outstanding(index)
            result, model = self._tick([{"kind": "make_social", "jobId": job["id"]}], None)
            model.assert_not_called()
            self.assertFalse((self.runtime.root / "social-attempts" / (job["id"] + ".json")).exists())
            self.assertIn({"id": job["id"], "status": "waiting_dependency",
                           "reason": "buffer_social_outstanding_cap"}, result["results"])


if __name__ == "__main__":
    unittest.main()
