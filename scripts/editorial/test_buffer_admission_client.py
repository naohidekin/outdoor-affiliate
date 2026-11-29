"""Offline contract tests for the local Buffer admission hint."""
from datetime import datetime, timedelta, timezone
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
        self.home = Path(self.tmp.name).resolve() / "owner"
        root = self.home / "x-auto-poster"
        self.entrypoint = root / ".local/camp-fair-admission-v1/execute-camp-waiter.mjs"
        self.control = root / "release/release-manifest.json"
        runtime = root / ".local/camp-fair-admission-v1/waiter-runtime.mjs"
        waiter_authority = root / ".local/camp-fair-admission-v1/waiter-authority.py"
        owner_authority = root / ".local/camp-oauth-transport-v2/authority.py"
        read_helper = root / ".local/camp-fair-admission-v1/read-helper.mjs"
        fair = root / "release/src/camp-fair-admission.mjs"
        budget = root / "release/src/buffer-budget-projection.mjs"
        priority = root / "release/src/camp-buffer-priority.mjs"
        for path, raw in (
                (self.entrypoint, b'entrypoint'), (self.control, b'{"fixture":true}'),
                (runtime, b'runtime'), (waiter_authority, b'waiter-authority'),
                (owner_authority, b'owner-authority'), (read_helper, b'read-helper'),
                (fair, b'fair'),
                (budget, b'budget'), (priority, b'priority')):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            path.chmod(0o600)
        self.sources = {"entrypoint": self.entrypoint, "control": self.control,
                        "runtime": runtime, "waiterAuthority": waiter_authority,
                        "ownerAuthority": owner_authority, "readHelper": read_helper,
                        "fairAdmission": fair,
                        "budgetProjection": budget, "priority": priority}
        self.hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest()
                       for name, path in self.sources.items()}
        self.patches = [
            patch.object(module, "OWNER_HOME", str(self.home)),
            patch.object(module, "EXPECTED_ENTRYPOINT", self.entrypoint),
            patch.object(module, "ENTRYPOINT", self.entrypoint),
            patch.object(module, "REVIEWED_DEPENDENCY_ENTRYPOINT", self.entrypoint),
            patch.object(module, "REVIEWED_CONTROL_SOURCE_PATH", self.control),
            patch.object(module, "REVIEWED_CONTROL_SOURCE_SHA256",
                         hashlib.sha256(self.control.read_bytes()).hexdigest()),
            patch.object(module, "REVIEWED_SOURCE_PATHS", self.sources),
            patch.object(module, "REVIEWED_SOURCE_CURRENT_SHA256", self.hashes),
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

    @staticmethod
    def client(received_at=None):
        received_at = received_at or NOW + timedelta(seconds=1)
        return module.BufferAdmissionClient(clock=lambda: received_at)

    def test_disabled_is_noop_without_process(self):
        with patch.object(module, "ENTRYPOINT", None), \
             patch.object(module, "REVIEWED_DEPENDENCY_ENTRYPOINT", None), \
             patch.object(module, "REVIEWED_CONTROL_SOURCE_PATH", None), \
             patch.object(module, "REVIEWED_CONTROL_SOURCE_SHA256", None), \
             patch.object(module, "REVIEWED_SOURCE_PATHS", None), \
             patch.object(module, "REVIEWED_SOURCE_CURRENT_SHA256", None), \
             patch("buffer_admission_client.subprocess.run") as run:
            self.assertIsNone(self.client().upsert(
                CASE, "initial_schedule", 8, NOW))
        run.assert_not_called()

    def test_partial_or_changed_control_source_never_starts_process(self):
        with patch("buffer_admission_client.subprocess.run") as run:
            self.control.write_bytes(b'{"fixture":false}')
            result = self.client().upsert(
                CASE, "initial_schedule", 8, NOW)
        self.assertFalse(result["accepted"])
        self.assertEqual("buffer_admission_configuration_wait", result["reason"])
        run.assert_not_called()

    def test_transitive_source_tamper_or_entrypoint_symlink_never_runs_node(self):
        runtime = self.sources["runtime"]
        with patch("buffer_admission_client.subprocess.run") as run:
            runtime.write_bytes(b'tampered')
            self.assertFalse(self.client().upsert(
                CASE, "initial_schedule", 8, NOW)["accepted"])
        run.assert_not_called()

        runtime.write_bytes(b'runtime')
        target = self.entrypoint.with_name("target.mjs")
        target.write_bytes(self.entrypoint.read_bytes())
        target.chmod(0o600)
        self.entrypoint.unlink()
        self.entrypoint.symlink_to(target)
        with patch("buffer_admission_client.subprocess.run") as run:
            self.assertFalse(self.client().upsert(
                CASE, "initial_schedule", 8, NOW)["accepted"])
        run.assert_not_called()

    def test_incomplete_reviewed_source_set_never_runs_node(self):
        paths = dict(self.sources)
        hashes = dict(self.hashes)
        paths.pop("ownerAuthority")
        hashes.pop("ownerAuthority")
        with patch.object(module, "REVIEWED_SOURCE_PATHS", paths), \
             patch.object(module, "REVIEWED_SOURCE_CURRENT_SHA256", hashes), \
             patch("buffer_admission_client.subprocess.run") as run:
            self.assertFalse(self.client().upsert(
                CASE, "initial_schedule", 8, NOW)["accepted"])
        run.assert_not_called()

    def test_valid_upsert_uses_fixed_sanitized_process(self):
        def execute(*args, **kwargs):
            request = json.loads(kwargs["input"])
            return self.response(request)
        with patch("buffer_admission_client.subprocess.run", side_effect=execute) as run:
            result = self.client().upsert(
                CASE, "initial_schedule", 8, NOW)
        self.assertTrue(result["accepted"])
        args, kwargs = run.call_args
        self.assertEqual([module.NODE, *module.NODE_ARGUMENTS, str(self.entrypoint)], args[0])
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
            result = self.client().upsert(
                CASE, "initial_schedule", 8, NOW)
        self.assertTrue(result["accepted"])
        self.assertEqual("2026-11-29T01:05:00.000Z", result["expiresAt"])

    def test_active_collecting_is_valid_ticket_but_requires_local_wait(self):
        def execute(*args, **kwargs):
            request = json.loads(kwargs["input"])
            return self.response(request, code="collecting")
        with patch("buffer_admission_client.subprocess.run", side_effect=execute):
            result = self.client().upsert(CASE, "initial_schedule", 8, NOW)
        self.assertTrue(result["accepted"])
        self.assertTrue(result["wait"])
        self.assertEqual("buffer_admission_collecting_wait", result["reason"])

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
                    self.assertFalse(self.client().upsert(*values)["accepted"])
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
                result = self.client().upsert(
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
                    self.assertFalse(self.client().upsert(
                        CASE, "initial_schedule", 8, NOW)["accepted"])

    def test_response_rejects_stale_future_and_expired_root_times(self):
        cases = [
            (NOW + timedelta(seconds=10), {
                "observedAt": "2026-11-29T01:02:02.456Z"}),
            (NOW + timedelta(seconds=10), {
                "observedAt": "2026-11-29T01:02:14.456Z"}),
            (NOW + timedelta(seconds=10), {
                "observedAt": "2026-11-29T01:02:04.456Z",
                "expiresAt": "2026-11-29T01:02:08.456Z"}),
        ]
        for received_at, changes in cases:
            with self.subTest(changes=changes):
                def execute(*args, **kwargs):
                    return self.response(json.loads(kwargs["input"]), **changes)
                with patch("buffer_admission_client.subprocess.run", side_effect=execute):
                    self.assertFalse(self.client(received_at).upsert(
                        CASE, "initial_schedule", 8, NOW)["accepted"])

        for observed in ("2026-11-29T01:02:02.456Z",
                         "2026-11-29T01:02:14.456Z"):
            response = {"status": "wait", "code": "root_turn",
                        "observedAt": observed, "expiresAt": None}
            with self.subTest(wait_observed=observed), patch(
                    "buffer_admission_client.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        [], 0, json.dumps(response), "")):
                self.assertFalse(self.client(NOW + timedelta(seconds=10)).upsert(
                    CASE, "initial_schedule", 8, NOW)["accepted"])
            cleared = {"status": "cleared", "code": "ok",
                       "observedAt": observed, "expiresAt": None}
            with self.subTest(clear_observed=observed), patch(
                    "buffer_admission_client.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        [], 0, json.dumps(cleared), "")):
                self.assertFalse(self.client(NOW + timedelta(seconds=10)).clear(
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
                result = self.client().upsert(
                    CASE, "initial_schedule", 8, NOW)
            self.assertFalse(result["accepted"])
            self.assertIn(response["status"], result["reason"])
            self.assertEqual(response["status"] == "wait", result["wait"])

    def test_wire_wait_codes_use_single_wait_prefix(self):
        for code in ("another_case", "root_turn", "beyond_horizon"):
            response = {"status": "wait", "code": code,
                        "observedAt": "2026-11-29T01:02:03.500Z",
                        "expiresAt": None}
            with self.subTest(code=code), patch(
                    "buffer_admission_client.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        [], 0, json.dumps(response), "")):
                result = self.client().upsert(
                    CASE, "initial_schedule", 8, NOW)
            self.assertEqual("buffer_admission_wait_" + code, result["reason"])
            self.assertTrue(result["wait"])

    def test_clear_is_best_effort_and_records_only_sanitized_failure(self):
        client = self.client()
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
        client = self.client()
        with patch("buffer_admission_client.subprocess.run", side_effect=execute) as run:
            self.assertTrue(client.upsert(CASE, "initial_schedule", 8, NOW)["accepted"])
            self.assertTrue(client.clear(CASE, "initial_schedule", 8, NOW)["accepted"])
            self.assertTrue(client.upsert(second, "initial_schedule", 8, NOW)["accepted"])
        self.assertEqual(3, run.call_count)


if __name__ == "__main__":
    unittest.main()
