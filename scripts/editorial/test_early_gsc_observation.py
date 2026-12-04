"""Offline tests for the early GSC observation planner."""
from copy import deepcopy
from datetime import date, datetime
import unittest

from early_gsc_observation import (
    Settlement,
    SettlementProvenance,
    plan_early_gsc_observations,
)
from ledger import fingerprint


def published(job_id="stove", *, slug="stove", revision="a" * 64,
              at="2026-11-01T06:30:00Z"):
    return {"id": job_id, "revision": revision, "stage": "published",
            "publication": {"at": at, "revision": revision, "verified": True,
                            "url": f"https://camp-gear-lab.com/articles/{slug}",
                            "readback": {"verified": True, "fingerprint": revision}}}


def audit_for(job):
    binding = {key: job[key] for key in ("id", "revision", "publication")}
    key = fingerprint(binding)
    return key, deepcopy({**binding, "auditKey": key, "schemaVersion": 1, "status": "success",
                          "attempts": [{"status": "success", "result": {"passed": True}}]})


def reported(day):
    return Settlement(date.fromisoformat(day), SettlementProvenance.PROVIDER_REPORTED)


class EarlyGscObservationTests(unittest.TestCase):
    def plan(self, jobs, **overrides):
        options = {"audits_by_key": dict(audit_for(job) for job in jobs if job.get("publication")),
                   "receipted_targets": set(), "settlement": reported("2026-11-10"),
                   "now": datetime.fromisoformat("2026-11-11T08:00:00+00:00")}
        return plan_early_gsc_observations(jobs, **(options | overrides))

    def assert_wait(self, plan, reason):
        self.assertEqual(plan.due, ())
        self.assertEqual([decision.reason for decision in plan.decisions], [reason])

    def test_complete_pacific_window_uses_calendar_days_across_dst(self):
        job = published()  # October 31 in Pacific time, just before the fall DST change.
        result = self.plan([job], settlement=reported("2026-11-07"),
                           now=datetime.fromisoformat("2026-11-08T08:00:00+00:00"))
        self.assertEqual(len(result.due), 1)
        target = result.due[0]
        self.assertEqual((target.start_date, target.end_date),
                         (date(2026, 11, 1), date(2026, 11, 7)))
        self.assertEqual((target.job_id, target.revision, target.url, target.audit_key),
                         (job["id"], job["revision"], job["publication"]["url"], audit_for(job)[0]))

    def test_day_seven_is_open_until_pacific_midnight(self):
        self.assert_wait(
            self.plan([published()], settlement=reported("2026-11-07"),
                      now=datetime.fromisoformat("2026-11-08T07:59:59+00:00")),
            "waiting_full_pacific_window")

    def test_settlement_waits(self):
        cases = (
            (None, "waiting_provider_settlement"),
            (reported("2026-11-06"), "waiting_window_settlement"),
            (Settlement(date(2026, 11, 10), SettlementProvenance.FALLBACK),
             "waiting_provider_reported_settlement"),
            (reported("2026-11-11"), "provider_settlement_invalid"),
            (reported("2026-11-12"), "provider_settlement_invalid"),
        )
        for settlement, reason in cases:
            with self.subTest(settlement=settlement):
                self.assert_wait(self.plan([published()], settlement=settlement), reason)

    def test_out_of_scope_url_does_not_consume_candidate_capacity(self):
        valid = published()
        other = published('external', at='2026-11-01T04:30:00Z')
        other['publication']['url'] = 'https://elsewhere.example/articles/stove'
        plan = self.plan([other, valid])
        self.assertEqual(['stove'], [target.job_id for target in plan.due])
        self.assertEqual(['verified_publication_invalid'], [item.reason for item in plan.decisions])

    def test_requires_exact_successful_audit(self):
        job = published()
        key, audit = audit_for(job)
        self.assert_wait(self.plan([job], audits_by_key={}), "waiting_postpublication_audit")
        for field, value in (("auditKey", "other"), ("id", "other"), ("revision", "b" * 64),
                             ("publication", job["publication"] | {"remoteUpdatedAt": "other"})):
            with self.subTest(field=field):
                self.assert_wait(self.plan([job], audits_by_key={key: audit | {field: value}}),
                                 "postpublication_audit_evidence_invalid")
        for latest in ({"status": "failed", "result": {"passed": True}},
                       {"status": "success", "result": {"passed": False}}, None):
            with self.subTest(latest=latest):
                self.assert_wait(self.plan([job], audits_by_key={
                    key: audit | {"attempts": audit["attempts"] + [latest]}}),
                    "waiting_postpublication_audit")

    def test_newer_publication_suppresses_old_even_while_waiting(self):
        old = published()
        new = published("stove-revision", revision="b" * 64, at="2026-11-02T10:00:00Z")
        self.assert_wait(self.plan([old, new], audits_by_key=dict([audit_for(old)])),
                         "waiting_postpublication_audit")
        plan = self.plan([new, old], receipted_targets={(old["id"], old["revision"])})
        self.assertEqual([target.job_id for target in plan.due], [new["id"]])
        self.assert_wait(self.plan([old, new], receipted_targets={(new["id"], new["revision"])}),
                         "already_receipted")

    def test_pending_revision_does_not_supersede_verified_publication(self):
        pending = {"id": "candidate", "stage": "pending_approval", "revision": "b" * 64,
                   "approval": {"action": "approved"}, "publication": None}
        unverified = published("unverified", revision="c" * 64, at="2026-11-02T10:00:00Z")
        unverified["publication"]["readback"]["fingerprint"] = "d" * 64
        self.assert_wait(self.plan([pending, unverified]), "no_verified_publication")
        self.assertEqual([target.job_id for target in self.plan(
            [pending, unverified, published()]).due], ["stove"])

    def test_ambiguous_or_invalid_publication_time_blocks_only_affected_url(self):
        independent = published("tent", slug="tent")
        for at in ("2026-11-01T06:30:00Z", "2026-11-02T05:00:00", "invalid"):
            with self.subTest(at=at):
                plan = self.plan([published(), published("stove-revision", at=at), independent])
                self.assertEqual([target.job_id for target in plan.due], ["tent"])
                self.assertEqual({decision.job_id for decision in plan.decisions},
                                 {"stove", "stove-revision"})
                self.assertEqual({decision.reason for decision in plan.decisions},
                                 {"publication_version_order_invalid"})

    def test_cap_deterministic_order_and_no_input_mutation(self):
        jobs = [published(str(i), slug=f"stove-{i}") for i in reversed(range(5))]
        audits = dict(audit_for(job) for job in jobs)
        receipts = {(jobs[-1]["id"], jobs[-1]["revision"])}
        before = deepcopy((jobs, audits, receipts))
        plan = self.plan(jobs, audits_by_key=audits, receipted_targets=receipts)
        self.assertEqual([target.job_id for target in plan.due], ["1", "2", "3"])
        self.assertEqual({(d.job_id, d.reason) for d in plan.decisions},
                         {("0", "already_receipted"), ("4", "deferred_capacity")})
        self.assertEqual((jobs, audits, receipts), before)

    def test_rejects_naive_clock(self):
        with self.assertRaisesRegex(ValueError, "observation_now_requires_timezone"):
            self.plan([], now=datetime(2026, 11, 11))


if __name__ == "__main__":
    unittest.main()
