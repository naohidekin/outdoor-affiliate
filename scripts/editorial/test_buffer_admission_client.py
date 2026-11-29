"""Offline contract tests for the local Buffer admission hint."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import buffer_admission_client as module


NOW = datetime(2026, 11, 29, 1, 2, 3, 456000, tzinfo=timezone.utc)
CASE = {
    "jobId": "revision-" + "a" * 24,
    "revision": "b" * 64,
    "approvalRequestId": "camp-" + "c" * 24,
}


class BufferAdmissionClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.control = Path(self.tmp.name) / "control-source.json"
        self.control.write_bytes(b'{"fixture":true}')
        self.control.chmod(0o600)
        self.entrypoint = module.EXPECTED_ENTRYPOINT
        self.patches = [
            patch.object(module, "ENTRYPOINT", self.entrypoint),
            patch.object(module, "REVIEWED_DEPENDENCY_ENTRYPOINT", self.entrypoint),
            patch.object(module, "REVIEWED_CONTROL_SOURCE_PATH", self.control),
            patch.object(module, "REVIEWED_CONTROL_SOURCE_SHA256",
                         hashlib.sha256(self.control.read_bytes()).hexdigest()),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def response(self, request, **changes):
        returncode = changes.pop("returncode", 0)
        value = {"status": "active" if request["action"] == "upsert" else "cleared",
                 "code": "ok", "observedAt": request["observedAt"],
                 "expiresAt": request["expiresAt"]
                 if request["action"] == "upsert" else None}
        value.update(changes)
        return subprocess.CompletedProcess([], returncode, json.dumps(value), "")

    def test_disabled_is_noop_without_process(self):
        with patch.object(module, "ENTRYPOINT", None), \
             patch.object(module, "REVIEWED_DEPENDENCY_ENTRYPOINT", None), \
             patch.object(module, "REVIEWED_CONTROL_SOURCE_PATH", None), \
             patch.object(module, "REVIEWED_CONTROL_SOURCE_SHA256", None), \
             patch("buffer_admission_client.subprocess.run") as run:
            self.assertIsNone(module.BufferAdmissionClient().upsert(
                CASE, "initial_schedule", 8, NOW))
        run.assert_not_called()

    def test_partial_or_changed_control_source_never_starts_process(self):
        with patch("buffer_admission_client.subprocess.run") as run:
            self.control.write_bytes(b'{"fixture":false}')
            result = module.BufferAdmissionClient().upsert(
                CASE, "initial_schedule", 8, NOW)
        self.assertFalse(result["accepted"])
        self.assertEqual("buffer_admission_configuration_wait", result["reason"])
        run.assert_not_called()

    def test_valid_upsert_uses_fixed_sanitized_process(self):
        def execute(*args, **kwargs):
            request = json.loads(kwargs["input"])
            return self.response(request)
        with patch("buffer_admission_client.subprocess.run", side_effect=execute) as run:
            result = module.BufferAdmissionClient().upsert(
                CASE, "initial_schedule", 8, NOW)
        self.assertTrue(result["accepted"])
        args, kwargs = run.call_args
        self.assertEqual([module.NODE, str(self.entrypoint)], args[0])
        self.assertEqual({"HOME": module.OWNER_HOME, "LANG": "C.UTF-8", "TZ": "UTC"},
                         kwargs["env"])
        self.assertEqual(10, kwargs["timeout"])
        request = json.loads(kwargs["input"])
        self.assertEqual({"action", "case", "purpose", "graphqlCalls",
                          "observedAt", "expiresAt"}, set(request))
        self.assertEqual("2026-11-29T01:02:03.456Z", request["observedAt"])
        self.assertEqual("2026-11-29T01:08:33.456Z", request["expiresAt"])

    def test_active_accepts_root_shortened_nonrenewable_deadline(self):
        def execute(*args, **kwargs):
            request = json.loads(kwargs["input"])
            return self.response(request, expiresAt="2026-11-29T01:05:00.000Z")
        with patch("buffer_admission_client.subprocess.run", side_effect=execute):
            result = module.BufferAdmissionClient().upsert(
                CASE, "initial_schedule", 8, NOW)
        self.assertTrue(result["accepted"])
        self.assertEqual("2026-11-29T01:05:00.000Z", result["expiresAt"])

    def test_invalid_input_never_starts_process(self):
        mutations = [
            ({**CASE, "revision": "bad"}, "initial_schedule", 8, NOW),
            (CASE, "other", 8, NOW),
            (CASE, "initial_schedule", True, NOW),
            (CASE, "initial_schedule", 1, NOW),
            (CASE, "due_verification", 8, NOW),
            (CASE, "due_verification", 1, datetime(2026, 1, 1)),
        ]
        with patch("buffer_admission_client.subprocess.run") as run:
            for values in mutations:
                with self.subTest(values=values):
                    self.assertFalse(module.BufferAdmissionClient().upsert(*values)["accepted"])
        run.assert_not_called()

    def test_transport_and_schema_failures_wait_locally(self):
        failures = [
            subprocess.TimeoutExpired([], 10),
            subprocess.CompletedProcess([], 1, "", "refused"),
            subprocess.CompletedProcess([], 0, "not-json", ""),
        ]
        with patch("buffer_admission_client.subprocess.run") as run:
            for failure in failures:
                run.reset_mock()
                if isinstance(failure, Exception):
                    run.side_effect, run.return_value = failure, None
                else:
                    run.side_effect, run.return_value = None, failure
                result = module.BufferAdmissionClient().upsert(
                    CASE, "initial_schedule", 8, NOW)
                self.assertEqual((False, "buffer_admission_wait"),
                                 (result["accepted"], result["reason"]))

    def test_response_binding_rejects_wrong_status_time_or_extra_fields(self):
        changes = [
            {"status": "cleared"},
            {"code": "root_turn"},
            {"observedAt": "malformed"},
            {"expiresAt": "2026-11-29T01:08:34.456Z"},
            {"extra": 1},
        ]
        for change in changes:
            with self.subTest(change=change):
                def execute(*args, **kwargs):
                    return self.response(json.loads(kwargs["input"]), **change)
                with patch("buffer_admission_client.subprocess.run", side_effect=execute):
                    self.assertFalse(module.BufferAdmissionClient().upsert(
                        CASE, "initial_schedule", 8, NOW)["accepted"])

    def test_wait_and_refusal_are_typed_optional_nonacceptance(self):
        cases = [
            (0, {"status": "wait", "code": "root_turn",
                 "observedAt": "2026-11-29T01:02:03.500Z", "expiresAt": None}),
            (1, {"status": "refused", "code": "approval_unverified",
                 "observedAt": None, "expiresAt": None}),
        ]
        for returncode, response in cases:
            with self.subTest(response=response), patch(
                    "buffer_admission_client.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        [], returncode, json.dumps(response), "")):
                result = module.BufferAdmissionClient().upsert(
                    CASE, "initial_schedule", 8, NOW)
            self.assertFalse(result["accepted"])
            self.assertIn(response["status"], result["reason"])
            self.assertEqual(response["status"] == "wait", result["wait"])

    def test_clear_is_best_effort_and_records_only_sanitized_failure(self):
        client = module.BufferAdmissionClient()
        with patch("buffer_admission_client.subprocess.run",
                   return_value=subprocess.CompletedProcess([], 1, "secret", "secret")):
            result = client.clear(CASE, "initial_schedule", 8, NOW)
        self.assertFalse(result["accepted"])
        self.assertEqual({"action", "caseSha256", "purpose", "reason"},
                         set(client.last_failure))
        self.assertNotIn("secret", json.dumps(client.last_failure))

    def test_one_cleared_case_does_not_block_a_second_case(self):
        second = {**CASE, "jobId": "article-" + "d" * 24,
                  "revision": "e" * 64, "approvalRequestId": "camp-" + "f" * 24}
        def execute(*args, **kwargs):
            request = json.loads(kwargs["input"])
            return self.response(request)
        client = module.BufferAdmissionClient()
        with patch("buffer_admission_client.subprocess.run", side_effect=execute) as run:
            self.assertTrue(client.upsert(CASE, "initial_schedule", 8, NOW)["accepted"])
            self.assertTrue(client.clear(CASE, "initial_schedule", 8, NOW)["accepted"])
            self.assertTrue(client.upsert(second, "initial_schedule", 8, NOW)["accepted"])
        self.assertEqual(3, run.call_count)


if __name__ == "__main__":
    unittest.main()
