"""Offline contracts for the Buffer-bound social workflow."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import unittest

from dispatcher import DeterministicDispatcher
from ledger import fingerprint, valid_social_mode
from runtime import JST, Runtime, atomic
from slack import Slack
from buffer_publisher import BufferPublisher
from test_buffer_publisher import (ACCOUNT, ORG, ContextBufferFake, Fetcher, XFake,
                                   approved_job)
from test_catalog import PNG
import test_runtime
from test_runtime import bundle


NOW = datetime(2026, 11, 20, 10, tzinfo=JST)
CHANNEL = '6adfd45e2f1f5ed648e05a86'


class AdmissionFake:
    def __init__(self, *, upsert=True, clear=True, wait=False):
        self.upsert_ok = upsert
        self.clear_ok = clear
        self.wait = wait
        self.upserts = []
        self.clears = []

    @staticmethod
    def enabled():
        return True

    def upsert(self, case, purpose, calls, now):
        self.upserts.append((copy.deepcopy(case), purpose, calls, now))
        return {'accepted': self.upsert_ok, 'wait': self.wait,
                'reason': 'buffer_admission_wait'}

    def clear(self, case, purpose, calls, now):
        self.clears.append((copy.deepcopy(case), purpose, calls, now))
        return {'accepted': self.clear_ok, 'reason': 'buffer_admission_wait'}


class BufferSocialCoreTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        import buffer_preflight_reconciliation as recovery
        import buffer_release_followup as followup
        import buffer_admission_client as admission
        import buffer_dispatcher_source_rebind as source_rebind
        test_runtime.RuntimeTests.setUp(self)
        self.recovery_constants = [
            patch.object(recovery, 'REVIEWED_DEPENDENCY_PATHS', None),
            patch.object(recovery, 'REVIEWED_DEPENDENCY_RELEASE', None),
            patch.object(recovery, 'REVIEWED_OWNER_FREEZE_RECEIPT_PATH', None),
            patch.object(recovery, 'REVIEWED_OWNER_FREEZE_RECEIPT_SHA256', None),
            patch.object(recovery, 'REVIEWED_PRIORITY_STATUS_CONTRACT', None),
            patch.object(followup, 'REVIEWED_FOLLOWUP_DEPENDENCY_PATHS', None),
            patch.object(followup, 'REVIEWED_FOLLOWUP_DEPENDENCY_RELEASE', None),
            patch.object(followup, 'REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_PATH', None),
            patch.object(followup, 'REVIEWED_FOLLOWUP_OWNER_FREEZE_RECEIPT_SHA256', None),
            patch.object(followup, 'REVIEWED_FOLLOWUP_ENTRYPOINT', None),
            patch.object(followup, 'REVIEWED_MAIN_SOURCE_MANIFEST_PATH', None),
            patch.object(admission, 'ENTRYPOINT', None),
            patch.object(admission, 'REVIEWED_DEPENDENCY_ENTRYPOINT', None),
            patch.object(admission, 'REVIEWED_CONTROL_SOURCE_PATH', None),
            patch.object(admission, 'REVIEWED_CONTROL_SOURCE_SHA256', None),
            patch.object(admission, 'REVIEWED_SOURCE_PATHS', None),
            patch.object(admission, 'REVIEWED_SOURCE_CURRENT_SHA256', None),
            patch.object(source_rebind, 'REVIEWED_SOURCE_MANIFEST_PATH', None),
            patch.object(source_rebind, 'REVIEWED_PARENT_AUTHORIZATION_SHA256', None),
            patch.object(source_rebind, 'REVIEWED_PARENT_MANIFEST_SHA256', None),
            patch.object(source_rebind, 'REVIEWED_PARENT_RECEIPT_SHA256', None),
        ]
        for item in self.recovery_constants:
            item.start()
        self.config.update(
            executionPolicy={'mode': 'deterministic', 'suspended': False,
                             'exceptions': {'autoAI': False}},
            socialGenerationEnabled=True,
            socialReviewEnabled=True,
            socialPostingEnabled=False,
            bufferPostingEnabled=False,
            bufferSocialStartPeriod='2026-11-20',
            buffer={'organizationId': 'org_verified', 'channelId': CHANNEL,
                    'xAccountId': '123', 'schedulingPolicy': 'next_available_slot',
                    'maxOutstanding': 3, 'duePollIntervalSeconds': 1800,
                    'maxDuePolls': 3})
        def draft(theme, context):
            value = bundle()
            value['images'][0].update(sha256='a' * 64, size=10)
            digest = hashlib.sha256(PNG).hexdigest()
            url = ('https://db.example/storage/v1/object/public/editorial-social-cards/'
                   + digest[:2] + '/' + digest + '.png')
            manifest = {'url': url, 'finalUrl': url, 'sha256': digest, 'size': len(PNG),
                        'contentType': 'image/png'}
            value['article'].setdefault('generationMeta', {})['socialCard'] = manifest
            value['images'].append({**manifest, 'role': 'social-card', 'verified': True})
            return value
        self.models.draft = draft

    def tearDown(self):
        for item in reversed(self.recovery_constants):
            item.stop()
        test_runtime.RuntimeTests.tearDown(self)

    def published_job(self):
        return test_runtime.RuntimeTests.published_job(self)

    def approve(self, job, user='U'):
        return test_runtime.RuntimeTests.approve(self, job, user)

    def _save(self, job):
        with sqlite3.connect(self.runtime.ledger.db_path) as db:
            db.execute('UPDATE jobs SET data=? WHERE id=?',
                       (json.dumps(job, ensure_ascii=False, sort_keys=True,
                                   separators=(',', ':')), job['id']))

    def _owner_not_sent_fixture(self, *, code='buffer_priority_work', outcome='not_sent',
                                calls=None, method='preflight', include_row=True, mixed=False):
        from buffer_owner_oauth_client import BufferOwnerOAuthClient, BufferOwnerOAuthError
        job = self._published_for_period()
        self.runtime.make_social(job)
        job = self.runtime.ledger.get_job(job['id'])
        self.approve(job)
        self.runtime.consume()
        job = self.runtime.ledger.get_job(job['id'])
        self.config['buffer'].update(transport='owner_oauth_v1', maxBufferRequestsPerPost=18)
        self.config['bufferPostingEnabled'] = True
        self.config['socialPostingEnabled'] = False
        client = BufferOwnerOAuthClient()
        publisher = BufferPublisher(self.config, {}, client=client,
                                    fetcher=Fetcher(), x_client=XFake())
        social = job['social']
        identity = [job['id'], social['revision'], social['approval']['request_id']]
        ordinal = 2 if mixed else 1
        operation = ('camp-buffer:v1:' + fingerprint(identity) + ':' + str(ordinal)
                     + ':dedup:' + method)
        receipt = None if calls is None else {
            'receiptId': 'fixture-owner-receipt', 'operationId': operation,
            'querySha256': 'a' * 64,
            'observedAt': NOW.astimezone(timezone.utc).isoformat(),
            'physicalCalls': calls,
        }
        row = {'ordinal': ordinal, 'phase': 'dedup', 'method': method,
               'outcome': outcome, 'errorCode': code, 'receipt': receipt}
        rows = []
        if mixed:
            rows.append({'ordinal': 1, 'phase': 'dedup', 'method': 'preflight',
                         'outcome': 'success', 'errorCode': None, 'receipt': {
                             'receiptId': 'fixture-owner-success',
                             'operationId': ('camp-buffer:v1:' + fingerprint(identity)
                                             + ':1:dedup:preflight'),
                             'querySha256': 'b' * 64,
                             'observedAt': NOW.astimezone(timezone.utc).isoformat(),
                             'physicalCalls': {'graphql': 1, 'oauthRefresh': 0, 'total': 1}}})
        if include_row:
            rows.append(row)

        def attempt(current, now=None):
            client.last_outcome = outcome
            client.last_error_code = code
            client.last_receipt = copy.deepcopy(receipt)
            atomic(self.runtime.root / 'buffer-publications' /
                   (current['social']['revision'] + '.json'), {
                'revision': current['social']['revision'], 'phase': 'dedup', 'pending': None,
                'jobId': current['id'],
                'approvalRequestId': current['social']['approval']['request_id'],
                'bufferRequests': ordinal, 'sharedRateLimits': [], 'retryAfter': None,
                'ownerTransportReceipts': rows,
            })
            raise BufferOwnerOAuthError(outcome, code=code, receipt=receipt)

        publisher.schedule_or_check = attempt
        self.runtime.buffer_publisher = publisher
        self.runtime._buffer_initial_readiness = lambda _now: {'ready': True}
        period = self.runtime.ledger.production_schedule.period_key(NOW)
        return job, period

    def _published_for_period(self, period='2026-11-20', *, audit=True):
        job = self.published_job()
        job['week'] = period
        manifest = job['bundle']['article']['generationMeta']['socialCard']
        job['publication']['readback']['socialCard'] = manifest
        self._save(job)
        job = self.runtime.ledger.get_job(job['id'])
        if audit:
            key = fingerprint({'id': job['id'], 'revision': job['revision'],
                               'publication': job['publication']})
            atomic(self.runtime.root / 'post-publication-audits' / (key + '.json'),
                   {'schemaVersion': 1, 'status': 'success', 'id': job['id'],
                    'revision': job['revision'], 'auditKey': key,
                    'publication': job['publication'], 'attempts': [],
                    'startedAt': NOW.isoformat(), 'completedAt': NOW.isoformat(),
                    'nextAttemptAt': None, 'action': None,
                    'result': {'passed': True, 'status': 'passed', 'issues': [],
                               'checks': [{'name': 'public_title', 'status': 'passed'},
                                          {'name': 'approved_body', 'status': 'passed'}]}})
        return job

    def _approved_buffer_job(self):
        job = self._published_for_period()
        self.runtime.make_social(job)
        job = self.runtime.ledger.get_job(job['id'])
        self.approve(job)
        self.runtime.consume()
        job = self.runtime.ledger.get_job(job['id'])
        self.config['bufferPostingEnabled'] = True
        self.config['socialPostingEnabled'] = False
        self.config['buffer'].update(transport='owner_oauth_v1',
                                     maxBufferRequestsPerPost=18)
        return job

    def test_admission_disabled_keeps_existing_initial_path_without_io(self):
        job = self._approved_buffer_job()
        self.runtime._buffer_initial_readiness = lambda _now: {
            'ready': False, 'reason': 'legacy_wait'}
        self.assertEqual({'status': 'waiting_dependency', 'reason': 'legacy_wait'},
                         self.runtime.publish_buffer_social(job, now=NOW))
        self.assertIsNone(self.runtime.buffer_admission_client)

    def test_snapshot_opt_in_waits_before_marker_when_admission_is_not_active(self):
        job = self._approved_buffer_job()
        self.config['buffer']['initialSnapshotEnabled'] = True
        hint = AdmissionFake(upsert=False)
        self.runtime.buffer_admission_client = hint
        self.runtime.buffer_publisher = unittest.mock.Mock(
            schedule_or_check=unittest.mock.Mock(
                side_effect=AssertionError('no Buffer call')))
        before = self.runtime.ledger.inspect_buffer_requests(
            self.runtime.ledger.production_schedule.period_key(NOW))

        result = self.runtime.publish_buffer_social(job, now=NOW)

        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_initial_snapshot_capability_wait'}, result)
        self.assertEqual(1, len(hint.upserts))
        self.runtime.buffer_publisher.schedule_or_check.assert_not_called()
        self.assertFalse((self.runtime.root / 'buffer-publications' /
                          (job['social']['revision'] + '.json')).exists())
        self.assertEqual(before, self.runtime.ledger.inspect_buffer_requests(
            self.runtime.ledger.production_schedule.period_key(NOW)))

    def test_snapshot_opt_in_active_ticket_still_requires_source_capability(self):
        job = self._approved_buffer_job()
        self.config['buffer']['initialSnapshotEnabled'] = True
        self.runtime.buffer_admission_client = AdmissionFake(upsert=True)
        client = unittest.mock.Mock()
        client.initial_snapshot_capability.return_value = False
        self.runtime.buffer_publisher = unittest.mock.Mock(client=client)

        result = self.runtime.publish_buffer_social(job, now=NOW)

        self.assertEqual('buffer_initial_snapshot_capability_wait', result['reason'])
        self.runtime.buffer_publisher.schedule_or_check.assert_not_called()
        self.assertFalse((self.runtime.root / 'buffer-publications' /
                          (job['social']['revision'] + '.json')).exists())

    def test_admission_upsert_precedes_headroom_without_marker_budget_or_transport(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = lambda _now: {
            'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        publisher = unittest.mock.Mock(side_effect=AssertionError('no Buffer call'))
        self.runtime.buffer_publisher = unittest.mock.Mock(schedule_or_check=publisher)
        period = self.runtime.ledger.production_schedule.period_key(NOW)
        before = self.runtime.ledger.inspect_buffer_requests(period)

        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_owner_headroom_wait'},
                         self.runtime.publish_buffer_social(job, now=NOW))
        self.assertEqual(1, len(hint.upserts))
        self.assertEqual(('initial_schedule', 8), hint.upserts[0][1:3])
        publisher.assert_not_called()
        self.assertEqual(before, self.runtime.ledger.inspect_buffer_requests(period))
        self.assertFalse((self.runtime.root / 'buffer-publications' /
                          (job['social']['revision'] + '.json')).exists())

    def test_source_rebind_cache_never_intercepts_new_marker_admission(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = lambda _now: {
            'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        with unittest.mock.patch(
                'buffer_dispatcher_source_rebind.source_rebind_enabled',
                return_value=True), \
             unittest.mock.patch.object(
                 self.runtime, '_buffer_admission_cache',
                 side_effect=AssertionError('new marker must not use legacy cache')):
            result = self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_owner_headroom_wait'}, result)
        self.assertEqual(1, len(hint.upserts))

    def test_admission_rejection_falls_through_to_existing_root_wait(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake(upsert=False)
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = unittest.mock.Mock(return_value={
            'ready': False, 'reason': 'buffer_owner_headroom_wait'})
        publisher = unittest.mock.Mock(side_effect=AssertionError('no Buffer call'))
        self.runtime.buffer_publisher = unittest.mock.Mock(schedule_or_check=publisher)
        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_owner_headroom_wait'},
                         self.runtime.publish_buffer_social(job, now=NOW))
        self.assertEqual(1, len(hint.upserts))
        self.runtime._buffer_initial_readiness.assert_called_once()
        publisher.assert_not_called()

    def test_admission_explicit_root_wait_never_reaches_existing_ready_gate(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake(upsert=False, wait=True)
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = unittest.mock.Mock(
            side_effect=AssertionError('explicit Root wait cannot authorize'))
        publisher = unittest.mock.Mock(side_effect=AssertionError('no Buffer call'))
        self.runtime.buffer_publisher = unittest.mock.Mock(schedule_or_check=publisher)
        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_admission_wait'},
                         self.runtime.publish_buffer_social(job, now=NOW))
        publisher.assert_not_called()

    def test_admission_collecting_ticket_waits_before_claim_and_buffer(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake(upsert=True, wait=True)
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = unittest.mock.Mock(
            side_effect=AssertionError('collecting cannot authorize'))
        publisher = unittest.mock.Mock(side_effect=AssertionError('no Buffer call'))
        self.runtime.buffer_publisher = unittest.mock.Mock(schedule_or_check=publisher)
        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_admission_wait'},
                         self.runtime.publish_buffer_social(job, now=NOW))
        publisher.assert_not_called()

    def test_admission_requires_root_snapshot_after_prior_runtime_attempt(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = lambda _now: {'ready': True}

        def schedule(current, now=None):
            atomic(self.runtime.root / 'buffer-publications' /
                   (current['social']['revision'] + '.json'), {
                       'revision': current['social']['revision'], 'phase': 'scheduled',
                       'pending': None, 'bufferRequests': 1,
                       'sharedRateLimits': [
                           {'name': str(seconds), 'quota': limit, 'window': seconds,
                            'remaining': limit - 1, 'resetAfter': 600}
                           for seconds, limit in ((900, 12), (86400, 30), (2592000, 900))],
                       'retryAfter': None})
            return {'status': 'scheduled', 'verified': False,
                    'fingerprint': current['social']['revision'],
                    'bufferPostId': 'buffer-' + current['id'][-8:],
                    'dueAt': (NOW + timedelta(hours=1)).isoformat()}

        publisher = unittest.mock.Mock()
        publisher.schedule_or_check = unittest.mock.Mock(side_effect=schedule)
        self.runtime.buffer_publisher = publisher
        self.runtime.publish_buffer_social(job, now=NOW)
        self.assertIsNotNone(self.runtime._buffer_last_attempt_completed_at)

        second = copy.deepcopy(job)
        second['id'] = 'article-' + 'd' * 24
        second['social']['proposal']['text'] += ' 別案件'
        revision = fingerprint(second['social']['proposal'])
        second['social']['revision'] = revision
        second['social']['review']['fingerprint'] = revision
        second['social']['approval'].update(
            revision=revision, request_id='camp-' + 'e' * 24)
        second['stage'] = 'social_approved'
        with sqlite3.connect(self.runtime.ledger.db_path) as db:
            db.execute('INSERT INTO jobs VALUES (?,?)', (
                second['id'], json.dumps(second, ensure_ascii=False, sort_keys=True,
                                         separators=(',', ':'))))
        audit_key = fingerprint({'id': second['id'], 'revision': second['revision'],
                                 'publication': second['publication']})
        atomic(self.runtime.root / 'post-publication-audits' / (audit_key + '.json'), {
            'schemaVersion': 1, 'status': 'success', 'id': second['id'],
            'revision': second['revision'], 'auditKey': audit_key,
            'publication': second['publication'], 'attempts': [],
            'startedAt': NOW.isoformat(), 'completedAt': NOW.isoformat(),
            'nextAttemptAt': None, 'action': None,
            'result': {'passed': True, 'status': 'passed', 'issues': [],
                       'checks': [{'name': 'public_title', 'status': 'passed'},
                                  {'name': 'approved_body', 'status': 'passed'}]}})

        # Even a local hint failure cannot let the second case reuse the old Root snapshot.
        hint.upsert_ok = False
        with unittest.mock.patch('buffer_preflight_reconciliation.status_observed_after',
                                 return_value={'ready': False,
                                               'reason': 'buffer_owner_status_refresh_wait'}):
            self.assertEqual({'status': 'waiting_dependency',
                              'reason': 'buffer_owner_status_refresh_wait'},
                             self.runtime.publish_buffer_social(second, now=NOW))
        self.assertEqual(1, publisher.schedule_or_check.call_count)
        self.assertFalse((self.runtime.root / 'buffer-publications' /
                          (revision + '.json')).exists())

        with unittest.mock.patch('buffer_preflight_reconciliation.status_observed_after',
                                 return_value={'ready': True}):
            saved = self.runtime.publish_buffer_social(second, now=NOW)
        self.assertEqual('social_scheduled', saved['stage'])
        self.assertEqual(2, publisher.schedule_or_check.call_count)

    def test_admission_due_ticket_uses_known_call_count_before_root_wait(self):
        job = self._approved_buffer_job()
        revision = job['social']['revision']
        due = NOW + timedelta(hours=1)
        scheduled = self.runtime.ledger.record_buffer_social_schedule(
            job['id'], revision, {
                'status': 'scheduled', 'verified': False, 'fingerprint': revision,
                'bufferPostId': 'buffer-post-due', 'dueAt': due.isoformat()}, now=NOW)
        atomic(self.runtime.root / 'buffer-publications' / (revision + '.json'), {
            'revision': revision, 'phase': 'scheduled', 'pending': None,
            'bufferRequests': 1, 'polls': 0, 'nextCheckAt': due.isoformat(),
            'preflightAt': NOW.isoformat(), 'sharedRateLimits': [], 'retryAfter': None})
        marker = self.runtime.root / 'buffer-publications' / (revision + '.json')
        value = json.loads(marker.read_text())
        value.update(jobId=job['id'],
                     approvalRequestId=job['social']['approval']['request_id'],
                     postId='buffer-post-due')
        atomic(marker, value)
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_scheduled_readiness = lambda _now, _calls: {
            'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        publisher = unittest.mock.Mock(side_effect=AssertionError('no Buffer call'))
        self.runtime.buffer_publisher = unittest.mock.Mock(schedule_or_check=publisher)

        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_owner_headroom_wait'},
                         self.runtime.publish_buffer_social(scheduled, now=due))
        self.assertEqual(('due_verification', 1), hint.upserts[0][1:3])
        publisher.assert_not_called()

        value = json.loads(marker.read_text())
        value['approvalRequestId'] = 'camp-' + 'f' * 24
        atomic(marker, value)
        hint.upserts.clear()
        self.runtime._buffer_scheduled_readiness = unittest.mock.Mock(
            side_effect=AssertionError('binding drift blocks before Root status'))
        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_admission_binding_wait'},
                         self.runtime.publish_buffer_social(scheduled, now=due))
        self.assertEqual([], hint.upserts)
        publisher.assert_not_called()

    def test_admission_never_registers_unapproved_unknown_or_unrelated_dedup(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        job['social']['approval']['action'] = 'held'
        self._save(job)
        with self.assertRaisesRegex(ValueError, 'current_social_owner_approval_required'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([], hint.upserts)

    def test_admission_known_recovery_metadata_failure_holds_without_claim_or_api(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        marker = self.runtime.root / 'buffer-publications' / (job['social']['revision'] + '.json')
        atomic(marker, {'revision': job['social']['revision'], 'phase': 'dedup',
                        'pending': None, 'bufferRequests': 1,
                        'sharedRateLimits': [], 'retryAfter': None})
        publisher = unittest.mock.Mock(side_effect=AssertionError('no Buffer call'))
        self.runtime.buffer_publisher = unittest.mock.Mock(schedule_or_check=publisher)
        with unittest.mock.patch.dict('buffer_preflight_reconciliation.TARGETS', {
                job['id']: job['social']['revision']}), \
             unittest.mock.patch('buffer_preflight_reconciliation.admission_eligibility',
                                 side_effect=ValueError('fixture metadata drift')), \
             unittest.mock.patch('buffer_preflight_reconciliation.claim') as claim:
            self.assertEqual({'status': 'waiting_dependency',
                              'reason': 'buffer_admission_binding_wait'},
                             self.runtime.publish_buffer_social(job, now=NOW))
        self.assertEqual([], hint.upserts)
        claim.assert_not_called()
        publisher.assert_not_called()

        job['social']['approval']['action'] = 'approved'
        self._save(job)
        marker = self.runtime.root / 'buffer-publications' / (job['social']['revision'] + '.json')
        for phase in ('unknown', 'dedup'):
            atomic(marker, {'revision': job['social']['revision'], 'phase': phase,
                            'pending': None, 'bufferRequests': 1,
                            'sharedRateLimits': [], 'retryAfter': None})
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([], hint.upserts)

    def test_admission_excludes_local_cap_future_and_poll_max(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = lambda _now: {
            'ready': False, 'reason': 'legacy_wait'}
        with unittest.mock.patch.object(self.runtime.ledger, 'inspect_buffer_requests',
                                        return_value={'limit': 60, 'remaining': 17,
                                                      'retryAfterUntil': None}):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([], hint.upserts)

        job['stage'] = 'social_scheduled'
        future = NOW + timedelta(minutes=30)
        job['social']['bufferSchedule'] = {'nextCheckAt': future.isoformat(), 'duePolls': 0}
        self._save(job)
        atomic(self.runtime.root / 'buffer-publications' /
               (job['social']['revision'] + '.json'), {
                   'revision': job['social']['revision'], 'phase': 'scheduled',
                   'pending': None, 'bufferRequests': 1, 'polls': 0,
                   'nextCheckAt': future.isoformat(), 'preflightAt': NOW.isoformat(),
                   'sharedRateLimits': [], 'retryAfter': None})
        with self.assertRaises(ValueError):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([], hint.upserts)

        job['social']['bufferSchedule']['duePolls'] = 3
        job['social']['bufferSchedule']['nextCheckAt'] = None
        self._save(job)
        with self.assertRaises(ValueError):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([], hint.upserts)

    def test_schedule_success_clear_failure_preserves_scheduled_stage(self):
        job = self._approved_buffer_job()
        hint = AdmissionFake(clear=False)
        self.runtime.buffer_admission_client = hint
        self.runtime._buffer_initial_readiness = lambda _now: {'ready': True}

        def schedule(current, now=None):
            atomic(self.runtime.root / 'buffer-publications' /
                   (current['social']['revision'] + '.json'), {
                       'revision': current['social']['revision'], 'phase': 'scheduled',
                       'pending': None, 'bufferRequests': 1,
                       'sharedRateLimits': [
                           {'name': str(seconds), 'quota': limit, 'window': seconds,
                            'remaining': limit - 1, 'resetAfter': 600}
                           for seconds, limit in ((900, 12), (86400, 30), (2592000, 900))],
                       'retryAfter': None})
            return {'status': 'scheduled', 'verified': False,
                    'fingerprint': current['social']['revision'],
                    'bufferPostId': 'buffer-post-hint',
                    'dueAt': (NOW + timedelta(hours=1)).isoformat()}

        self.runtime.buffer_publisher = unittest.mock.Mock(schedule_or_check=schedule)
        saved = self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual('social_scheduled', saved['stage'])
        self.assertEqual(1, len(hint.upserts))
        self.assertEqual(1, len(hint.clears))

    @staticmethod
    def _buffer_proposal():
        return {
            'deliveryMode': 'buffer_x', 'platform': 'x',
            'targetAccountIdX': '123',
            'buffer': {'organizationId': 'org_verified', 'channelId': CHANNEL,
                       'schedulingPolicy': 'next_available_slot'},
        }

    def test_buffer_mode_requires_exact_nested_binding_and_next_available_policy(self):
        valid_social_mode(self._buffer_proposal())
        mutations = [
            lambda p: p['buffer'].pop('channelId'),
            lambda p: p['buffer'].update(channelId=''),
            lambda p: p['buffer'].update(organizationId=''),
            lambda p: p['buffer'].update(schedulingPolicy='fixed_time'),
            lambda p: p.update(targetAccountIdX=''),
            lambda p: p.update(targetAccountId='123'),
            lambda p: p.update(targetAccountId=''),
            lambda p: p.update(dueAt=''),
            lambda p: p.update(scheduledAt=''),
        ]
        for mutation in mutations:
            proposal = copy.deepcopy(self._buffer_proposal())
            mutation(proposal)
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                valid_social_mode(proposal)

    def test_generation_binds_buffer_before_review_and_rejects_old_period_without_models(self):
        old = self._published_for_period('2026-11-13')
        with unittest.mock.patch.object(self.models, 'social') as social:
            with self.assertRaisesRegex(ValueError, 'buffer_social_period_ineligible'):
                self.runtime.make_social(old)
            social.assert_not_called()

        old['week'] = '2026-11-20'
        self._save(old)
        with unittest.mock.patch.object(self.models, 'review', wraps=self.models.review) as review:
            self.runtime.make_social(self.runtime.ledger.get_job(old['id']))
        proposal = review.call_args.args[0]['proposal']
        self.assertEqual(self._buffer_proposal(), {key: proposal[key] for key in
            ('deliveryMode', 'platform', 'targetAccountIdX', 'buffer')})
        self.assertNotIn('dueAt', proposal)
        self.assertNotIn('scheduledAt', proposal)
        saved = self.runtime.ledger.get_job(old['id'])['social']
        self.assertEqual(fingerprint(proposal), saved['revision'])

    def test_missing_current_public_audit_blocks_before_social_models(self):
        job = self._published_for_period(audit=False)
        with unittest.mock.patch.object(self.models, 'social') as social:
            with self.assertRaisesRegex(ValueError, 'successful_public_audit'):
                self.runtime.make_social(job)
            social.assert_not_called()
        self.assertNotIn('make_social', {action['kind'] for action in
            DeterministicDispatcher(self.runtime).plan(NOW)['actions']})

    def test_partial_or_wrong_public_audit_never_authorizes_buffer_social(self):
        job = self._published_for_period()
        key = fingerprint({'id': job['id'], 'revision': job['revision'],
                           'publication': job['publication']})
        path = self.runtime.root / 'post-publication-audits' / (key + '.json')
        valid = json.loads(path.read_text())
        mutations = [
            lambda value: value.pop('schemaVersion'),
            lambda value: value.update(publication={'verified': True}),
            lambda value: value['result'].update(passed=False),
            lambda value: value['result'].update(issues=['mismatch']),
            lambda value: value['result'].pop('checks'),
            lambda value: value['result'].update(checks=[]),
            lambda value: value['result']['checks'][0].update(status='failed'),
        ]
        for mutation in mutations:
            changed = copy.deepcopy(valid)
            mutation(changed)
            atomic(path, changed)
            with self.subTest(changed=changed), unittest.mock.patch.object(
                    self.models, 'social') as social:
                with self.assertRaisesRegex(ValueError, 'successful_public_audit'):
                    self.runtime.make_social(job)
                social.assert_not_called()

    def test_buffer_social_requires_content_addressed_current_social_card_before_models(self):
        job = self._published_for_period()
        mutations = [
            lambda value: value['bundle']['article']['generationMeta'].pop('socialCard'),
            lambda value: value['bundle']['images'][-1].update(url='https://maker.example/card.png'),
            lambda value: value['bundle']['images'][-1].update(sha256='c' * 64),
            lambda value: value['bundle']['images'][-1].update(size=999),
        ]
        for mutation in mutations:
            changed = copy.deepcopy(job)
            mutation(changed)
            with self.subTest(changed=changed), unittest.mock.patch.object(
                    self.models, 'social') as social:
                with self.assertRaisesRegex(ValueError, 'buffer_social_card_binding_invalid'):
                    self.runtime.make_social(changed)
                social.assert_not_called()

    def test_buffer_journal_blocks_social_replacement_without_mutating_approval_or_reservation(self):
        job = self._published_for_period()
        self.runtime.make_social(job)
        job = self.runtime.ledger.get_job(job['id'])
        self.approve(job)
        self.runtime.consume()
        job = self.runtime.ledger.get_job(job['id'])
        revision = job['social']['revision']
        marker = self.runtime.root / 'buffer-publications' / (revision + '.json')
        atomic(marker, {'revision': revision, 'phase': 'unknown', 'pending': {'action': 'createPost'}})
        hold = self.runtime.ledger.reserve_buffer_requests('2026-11-20', 18, now=NOW)
        before_job = copy.deepcopy(job)
        before_budget = self.runtime.ledger.inspect_buffer_requests('2026-11-20')
        before_marker = marker.read_bytes()

        self.assertEqual(before_job, self.runtime.ledger.record_social(
            job['id'], job['social']['proposal'], job['social']['review']))
        proposal = copy.deepcopy(job['social']['proposal'])
        proposal['text'] += ' 修正版'
        review = copy.deepcopy(job['social']['review'])
        review['fingerprint'] = fingerprint(proposal)
        with self.assertRaisesRegex(ValueError, 'social effect requires explicit reconciliation'):
            self.runtime.ledger.record_social(job['id'], proposal, review)
        self.assertEqual(before_job, self.runtime.ledger.get_job(job['id']))
        self.assertEqual(before_budget, self.runtime.ledger.inspect_buffer_requests('2026-11-20'))
        self.assertEqual(before_marker, marker.read_bytes())
        self.assertIn(hold['id'], before_budget['reservations'])

    def test_dispatcher_caps_buffer_proposals_and_never_routes_buffer_to_direct_x(self):
        published = self._published_for_period()
        jobs = []
        for index, stage in enumerate(('social_review', 'social_approved', 'social_scheduled')):
            item = copy.deepcopy(published)
            item['id'] = 'buffer-pending-' + str(index)
            item['stage'] = stage
            proposal = self._buffer_proposal()
            item['social'] = {'proposal': proposal, 'revision': fingerprint(proposal),
                              'review': {}, 'approval': None}
            jobs.append(item)
        with sqlite3.connect(self.runtime.ledger.db_path) as db:
            for item in jobs:
                db.execute('INSERT INTO jobs VALUES (?,?)', (item['id'], json.dumps(item)))
        plan = DeterministicDispatcher(self.runtime).plan(NOW)
        self.assertNotIn('make_social', {item['kind'] for item in plan['actions']})
        self.assertNotIn('publish_social', {item['kind'] for item in plan['actions']})

    def test_consume_leaves_old_social_spool_untouched_but_accepts_current_buffer_request(self):
        old = self._published_for_period('2026-11-13')
        self.config.pop('bufferSocialStartPeriod')
        self.runtime.make_social(old)
        old_path = Path(self.config['spoolDir']) / 'old-social.json'
        old_req = self.slack.deliveries[-1][1]
        old_event = dict(old_req['payload'], **self.scope)
        old_event.update(user_id='U', event_id='old-event',
                         action_id='camp_review_approve', message_ts='1793000000.123456')
        atomic(old_path, old_event)
        self.config['bufferSocialStartPeriod'] = '2026-11-20'
        self.assertEqual(0, self.runtime.consume())
        self.assertTrue(old_path.exists())
        self.assertEqual('social_review', self.runtime.ledger.get_job(old['id'])['stage'])

        old['week'] = '2026-11-20'
        old['social'] = None
        old['stage'] = 'published'
        self._save(old)
        self.runtime.make_social(self.runtime.ledger.get_job(old['id']))
        current_req = self.slack.deliveries[-1][1]
        current_path = Path(self.config['spoolDir']) / 'buffer-social.json'
        event = dict(current_req['payload'], **self.scope)
        event.update(user_id='U', event_id='buffer-event',
                     action_id='camp_review_approve', message_ts='1793000000.123456')
        atomic(current_path, event)
        self.assertEqual(1, self.runtime.consume())
        self.assertFalse(current_path.exists())
        self.assertTrue(old_path.exists())
        self.assertEqual('social_approved', self.runtime.ledger.get_job(old['id'])['stage'])

    def test_rollout_never_redelivers_old_auto_x_or_preperiod_buffer_review(self):
        source = self._published_for_period()
        old_auto = copy.deepcopy(source)
        old_auto.update(id='old-auto-review', stage='social_review')
        old_auto['social'] = {'proposal': {'deliveryMode': 'auto_x'},
                              'revision': 'a' * 64, 'review': {}, 'approval': None}
        old_buffer = copy.deepcopy(source)
        old_buffer.update(id='old-buffer-review', week='2026-11-13', stage='social_review')
        old_buffer['social'] = {'proposal': self._buffer_proposal(),
                                'revision': 'b' * 64, 'review': {}, 'approval': None}
        with sqlite3.connect(self.runtime.ledger.db_path) as db:
            for item in (old_auto, old_buffer):
                db.execute('INSERT INTO jobs VALUES (?,?)',
                           (item['id'], json.dumps(item, ensure_ascii=False)))

        deliveries = len(self.slack.deliveries)
        plan = DeterministicDispatcher(self.runtime).plan(NOW)
        delivered_ids = {item['jobId'] for item in plan['actions']
                         if item['kind'] == 'deliver' and item.get('deliveryKind') == 'social'}
        self.assertFalse({'old-auto-review', 'old-buffer-review'} & delivered_ids)
        for job_id in ('old-auto-review', 'old-buffer-review'):
            with self.subTest(job_id=job_id), self.assertRaisesRegex(
                    ValueError, 'social_review_disabled'):
                self.runtime.deliver(job_id, 'social')
        self.assertEqual(deliveries, len(self.slack.deliveries))
        with sqlite3.connect(self.runtime.ledger.db_path) as db:
            self.assertEqual(0, db.execute(
                "SELECT count(*) FROM requests WHERE job_id IN (?,?)",
                ('old-auto-review', 'old-buffer-review')).fetchone()[0])

    def test_schedule_is_distinct_from_posted_and_due_check_is_bounded(self):
        job = self._published_for_period()
        self.runtime.make_social(job)
        job = self.runtime.ledger.get_job(job['id'])
        self.approve(job)
        self.runtime.consume()
        job = self.runtime.ledger.get_job(job['id'])
        due = NOW + timedelta(hours=2)

        class Adapter:
            def __init__(inner):
                inner.calls = 0
                inner.result = {'status': 'scheduled', 'verified': False,
                                'fingerprint': job['social']['revision'],
                                'bufferPostId': 'buffer-post-1', 'dueAt': due.isoformat()}

            def schedule_or_check(inner, current, now=None):
                inner.calls += 1
                atomic(self.runtime.root / 'buffer-publications' /
                       (current['social']['revision'] + '.json'), {
                    'revision': current['social']['revision'],
                    # An incomplete readback cannot produce a verified journal.
                    'phase': ('verified' if (inner.result.get('readback') or {}).get('media')
                              else 'scheduled'),
                    'pending': None,
                    'bufferRequests': 3 + inner.calls,
                    'sharedRateLimits': [
                        {'name': str(seconds), 'quota': limit, 'window': seconds,
                         'remaining': remaining, 'resetAfter': 600}
                        for seconds, limit, remaining in
                        ((900, 150, 149), (86400, 600, 599), (2592000, 3000, 1147))
                    ],
                    'retryAfter': None,
                })
                return copy.deepcopy(inner.result)

        adapter = Adapter()
        self.runtime.buffer_publisher = adapter
        self.config['bufferPostingEnabled'] = True
        self.config['socialPostingEnabled'] = True
        with self.assertRaisesRegex(ValueError, 'direct_x_must_remain_disabled'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.config['socialPostingEnabled'] = False
        scheduled = self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual('social_scheduled', scheduled['stage'])
        budget_period = self.runtime.ledger.production_schedule.period_key(NOW)
        self.assertEqual(4, self.runtime.ledger.inspect_buffer_requests(budget_period)['used'])
        self.assertIsNone(scheduled['social'].get('publication'))
        notice = self.runtime.root / 'buffer-scheduled-notices' / (
            scheduled['social']['revision'] + '.json')
        self.assertEqual('requires_reconciliation', json.loads(notice.read_text())['status'])
        self.assertTrue(any(text.startswith('【Buffer予約確認済み】') for text in self.slack.notices))
        with unittest.mock.patch.object(self.slack, 'notice') as resend:
            self.assertEqual('requires_reconciliation', self.runtime._notify_buffer_scheduled(scheduled))
            resend.assert_not_called()
        with unittest.mock.patch('runtime.datetime', wraps=datetime) as clock:
            clock.now.return_value = NOW
            health = self.runtime.tick()
        self.assertTrue(any(item.get('reason') == 'buffer_schedule_notice_requires_reconciliation'
                            for item in health['results']))
        self.assertEqual([], DeterministicDispatcher(self.runtime).plan(NOW + timedelta(minutes=30))['actions'])
        self.assertEqual([{'kind': 'publish_buffer_social', 'jobId': job['id']}],
                         DeterministicDispatcher(self.runtime).plan(due)['actions'])

        proposal = scheduled['social']['proposal']
        adapter.result = {
            'status': 'verified', 'verified': True,
            'fingerprint': scheduled['social']['revision'], 'bufferPostId': 'buffer-post-1',
            'accountId': proposal['targetAccountIdX'], 'mainId': '111', 'replyId': '222',
            'readback': {
                'verified': True, 'fingerprint': scheduled['social']['revision'],
                'accountId': proposal['targetAccountIdX'],
                'main': {'id': '111', 'authorId': proposal['targetAccountIdX'],
                         'text': proposal['text'], 'mediaKeys': ['media-1'], 'replyTo': None},
                'reply': {'id': '222', 'authorId': proposal['targetAccountIdX'],
                          'text': proposal['replyText'], 'mediaKeys': [], 'replyTo': '111'},
            },
        }
        with self.assertRaisesRegex(ValueError, 'Buffer X media identity'):
            self.runtime.publish_buffer_social(scheduled, now=due)
        self.assertEqual('social_scheduled', self.runtime.ledger.get_job(job['id'])['stage'])
        adapter.result['readback']['media'] = {
            'verified': True,
            'items': [{'mediaKey': 'media-1', 'url': 'https://pbs.twimg.com/media/known.png',
                       'actualSha256': proposal['images'][0]['sha256'],
                       'identity': {'kind': 'byte_sha256',
                                    'approvedSha256': proposal['images'][0]['sha256']}}],
        }
        with unittest.mock.patch.object(self.slack, 'notice', return_value={
                'verified': True, 'message_ts': '1793000002.123456'}):
            posted = self.runtime.publish_buffer_social(scheduled, now=due)
        self.assertEqual('social_posted', posted['stage'])
        self.assertEqual(6, self.runtime.ledger.inspect_buffer_requests(budget_period)['used'])
        self.assertEqual('buffer-post-1', posted['social']['publication']['bufferPostId'])

    def test_three_due_polls_terminally_require_reconciliation_without_adapter_call(self):
        job = self._published_for_period()
        self.runtime.make_social(job)
        job = self.runtime.ledger.get_job(job['id'])
        self.approve(job)
        self.runtime.consume()
        job = self.runtime.ledger.get_job(job['id'])
        revision = job['social']['revision']
        due = NOW + timedelta(hours=1)
        scheduled = {'status': 'scheduled', 'verified': False, 'fingerprint': revision,
                     'bufferPostId': 'buffer-post-terminal', 'dueAt': due.isoformat()}
        with self.assertRaisesRegex(ValueError, 'buffer due poll limit invalid'):
            self.runtime.ledger.record_buffer_social_schedule(
                job['id'], revision, scheduled, now=NOW, max_due_polls=3.0)
        self.runtime.ledger.record_buffer_social_schedule(job['id'], revision, scheduled, now=NOW)
        pending = dict(scheduled, status='pending')
        for offset in (0, 30, 60):
            terminal = self.runtime.ledger.record_buffer_social_schedule(
                job['id'], revision, pending, now=due + timedelta(minutes=offset))
        self.assertEqual(3, terminal['social']['bufferSchedule']['duePolls'])
        self.assertIsNone(terminal['social']['bufferSchedule']['nextCheckAt'])
        self.assertEqual('requires_reconciliation', terminal['social']['bufferSchedule']['status'])

        marker = self.runtime.root / 'buffer-publications' / (revision + '.json')
        atomic(marker, {'revision': revision, 'phase': 'scheduled', 'pending': None,
                        'bufferRequests': 3, 'sharedRateLimits': [], 'retryAfter': None})
        self.config['bufferPostingEnabled'] = True
        self.config['socialPostingEnabled'] = False
        plan = DeterministicDispatcher(self.runtime).plan(due + timedelta(hours=2))
        self.assertNotIn('publish_buffer_social', {item['kind'] for item in plan['actions']})
        self.assertIn({'jobId': job['id'],
                       'reason': 'buffer_publication_requires_reconciliation'}, plan['blocked'])

        adapter = unittest.mock.Mock()
        self.runtime.buffer_publisher = adapter
        before_budget = self.runtime.ledger.inspect_buffer_requests('2026-11-20')
        with self.assertRaisesRegex(ValueError, 'buffer_publication_requires_reconciliation'):
            self.runtime.publish_buffer_social(terminal, now=due + timedelta(hours=2))
        adapter.schedule_or_check.assert_not_called()
        self.assertEqual(before_budget, self.runtime.ledger.inspect_buffer_requests('2026-11-20'))

    def test_real_buffer_publisher_flows_through_runtime_and_ledger(self):
        source = approved_job()
        from PIL import Image
        image = Image.new('RGB', (16, 16))
        image.putdata([
            ((x * 17 + y * 3) % 256, (x * 7 + y * 19) % 256,
             (x * 13 + y * 11) % 256)
            for y in range(16) for x in range(16)])
        approved_file, native_file = BytesIO(), BytesIO()
        image.save(approved_file, format='PNG')
        image.save(native_file, format='JPEG', quality=83, subsampling=2)
        approved_bytes = approved_file.getvalue()
        approved_sha = hashlib.sha256(approved_bytes).hexdigest()
        approved_url = ('https://db.example/storage/v1/object/public/editorial-social-cards/'
                        + approved_sha[:2] + '/' + approved_sha + '.png')
        approved_image = {'url': approved_url, 'finalUrl': approved_url,
                          'contentType': 'image/png', 'sha256': approved_sha,
                          'size': len(approved_bytes), 'verified': True,
                          'role': 'social-card'}
        source['bundle']['images'] = [copy.deepcopy(approved_image)]
        source['bundle']['article']['generationMeta']['socialCard'] = {
            key: approved_image[key]
            for key in ('url', 'finalUrl', 'contentType', 'sha256', 'size')}
        source['social']['proposal']['images'] = [copy.deepcopy(approved_image)]
        source['revision'] = fingerprint(source['bundle'])
        source['publication']['revision'] = source['revision']
        source['publication']['readback']['fingerprint'] = source['revision']
        source['social']['revision'] = fingerprint(source['social']['proposal'])
        source['social']['review']['fingerprint'] = source['social']['revision']
        source['social']['approval']['revision'] = source['social']['revision']
        job = self._published_for_period(audit=False)
        job.update(stage='social_approved', bundle=copy.deepcopy(source['bundle']),
                   revision=source['revision'], publication=copy.deepcopy(source['publication']),
                   social=copy.deepcopy(source['social']))
        job['social']['approval'].update(user_id=self.config['slack']['user_id'],
                                         request_id='camp-' + '1' * 24)
        self.config['buffer'].update(organizationId=ORG, channelId=CHANNEL,
                                     xAccountId=ACCOUNT, maxBufferRequestsPerPost=18,
                                     dedupLookbackDays=30, mutationRemainingFloor=5)
        self.config['bufferPostingEnabled'] = True
        self.config['socialPostingEnabled'] = False
        self._save(job)
        job = self.runtime.ledger.get_job(job['id'])
        key = fingerprint({'id': job['id'], 'revision': job['revision'],
                           'publication': job['publication']})
        atomic(self.runtime.root / 'post-publication-audits' / (key + '.json'), {
            'schemaVersion': 1, 'id': job['id'], 'revision': job['revision'],
            'publication': job['publication'], 'auditKey': key, 'status': 'success',
            'attempts': [], 'startedAt': NOW.isoformat(), 'completedAt': NOW.isoformat(),
            'nextAttemptAt': None, 'action': None,
            'result': {'passed': True, 'status': 'passed', 'issues': [],
                       'checks': [{'name': 'public_title', 'status': 'passed'},
                                  {'name': 'approved_body', 'status': 'passed'}]},
        })
        marker = self.runtime.root / 'buffer-publications' / (job['social']['revision'] + '.json')
        client = ContextBufferFake(job, marker)
        for limit in client.rate_limits:
            limit['resetAfter'] = 600
        fetcher = Fetcher()
        fetcher.body = approved_bytes
        self.runtime.buffer_publisher = BufferPublisher(
            self.config, {}, client=client, fetcher=fetcher, x_client=XFake())

        schedule_at = datetime(2026, 11, 20, 11, 0, tzinfo=JST)
        with unittest.mock.patch('test_buffer_publisher.DUE', '2026-11-20T03:00:00Z'):
            scheduled = self.runtime.publish_buffer_social(job, now=schedule_at)
            period = self.runtime.ledger.production_schedule.period_key(schedule_at)
            self.assertEqual(6, self.runtime.ledger.inspect_buffer_requests(period)['used'])
            client.status = 'sent'
            client.external = 'https://x.com/camp/status/111'
            fetcher.x_body = native_file.getvalue()
            due_poll = datetime(2026, 11, 20, 12, 1, tzinfo=JST)
            with unittest.mock.patch.object(self.runtime.ledger, 'record_buffer_social_publication',
                                            side_effect=ValueError('interrupted ledger write')):
                with self.assertRaisesRegex(ValueError, 'interrupted ledger write'):
                    self.runtime.publish_buffer_social(scheduled, now=due_poll)
            self.assertEqual('verified', json.loads(marker.read_text())['phase'])
            calls = list(client.calls)
            posted = self.runtime.publish_buffer_social(scheduled, now=due_poll)
            self.assertEqual(calls, client.calls)
        self.assertEqual('social_posted', posted['stage'])
        self.assertEqual('111', posted['social']['publication']['mainId'])
        self.assertEqual('jpeg_encoding_reproduced',
                         posted['social']['publication']['readback']['media']['items'][0]
                         ['identity']['kind'])
        # Six schedule calls plus one due readback; X readback itself is not a Buffer request.
        self.assertEqual(7, self.runtime.ledger.inspect_buffer_requests(period)['used'])

    def test_buffer_slack_card_is_exact_version_consent_for_next_available_slot(self):
        proposal = dict(self._buffer_proposal(), text='広告 告知',
                        replyText='https://example.com/article',
                        url='https://example.com/article', images=[])
        job = {'id': 'article-buffer', 'bundle': {'article': {'title': '記事'}, 'images': []},
               'social': {'proposal': proposal, 'revision': fingerprint(proposal)}}
        request = {'kind': 'social', 'request_id': 'request', 'article_id': job['id'],
                   'manifest_hash': job['social']['revision'], 'nonce': 'nonce'}
        with unittest.mock.patch.object(Slack, 'post', return_value={
                'message_ts': '1793000000.123456'}) as post:
            Slack(self.config, call=lambda *_: None).deliver(job, request)
        card = post.call_args_list[-1].args[1]
        self.assertEqual('本文・画像を承認してBuffer予約',
                         card[1]['elements'][0]['text']['text'])
        self.assertIn('Bufferの次の空き枠', card[0]['text']['text'])
        self.assertNotIn('X接続の復旧待ち', card[0]['text']['text'])

    def test_missing_optional_buffer_env_does_not_block_article_production(self):
        config = dict(self.config, bufferEnvFile=str(self.runtime.root / 'missing-buffer.env'),
                      socialGenerationEnabled=False, socialReviewEnabled=False,
                      bufferPostingEnabled=False)
        runtime = Runtime(config, models=self.models, catalog=self.runtime.catalog,
                          slack=self.slack, renderer=self.runtime.renderer,
                          publisher=self.runtime.publisher)
        result = runtime.produce(limit=1)
        self.assertEqual(1, len(result['articles']))

    def test_ledger_buffer_request_budget_reserves_settles_and_holds_at_sixty(self):
        usage = {
            'requestCount': 4, 'observedAt': NOW.isoformat(),
            'rateLimitWindows': [
                {'windowSeconds': 900, 'limit': 100, 'remaining': 96, 'resetAt': NOW.isoformat()},
                {'windowSeconds': 86400, 'limit': 1000, 'remaining': 900, 'resetAt': NOW.isoformat()},
                {'windowSeconds': 2592000, 'limit': 3000, 'remaining': 1852, 'resetAt': NOW.isoformat()},
            ],
        }
        hold = self.runtime.ledger.reserve_buffer_requests('2026-11-20', 18, now=NOW)
        self.runtime.ledger.settle_buffer_requests(hold, usage, outcome='success', now=NOW)
        state = self.runtime.ledger.inspect_buffer_requests('2026-11-20')
        self.assertEqual((4, 56, {}), (state['used'], state['remaining'], state['reservations']))
        self.assertEqual(usage['rateLimitWindows'], state['rateLimitWindows'])
        for count in (18, 18, 18):
            hold = self.runtime.ledger.reserve_buffer_requests('2026-11-20', 18, now=NOW)
            value = copy.deepcopy(usage)
            value['requestCount'] = count
            self.runtime.ledger.settle_buffer_requests(hold, value, outcome='success', now=NOW)
        self.assertEqual(58, self.runtime.ledger.inspect_buffer_requests('2026-11-20')['used'])
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_hold'):
            self.runtime.ledger.reserve_buffer_requests('2026-11-20', 18, now=NOW)

    def test_ledger_buffer_429_is_retained_without_retry_or_fake_usage(self):
        hold = self.runtime.ledger.reserve_buffer_requests('2026-11-20', 18, now=NOW)
        usage = {
            'requestCount': 1, 'observedAt': NOW.isoformat(), 'statusCode': 429,
            'retryAfterSeconds': 900,
            'rateLimitWindows': [
                {'windowSeconds': seconds, 'limit': 100, 'remaining': 0,
                 'resetAt': (NOW + timedelta(minutes=15)).isoformat()}
                for seconds in (900, 86400, 2592000)
            ],
        }
        self.runtime.ledger.settle_buffer_requests(hold, usage, outcome='failed', now=NOW)
        state = self.runtime.ledger.inspect_buffer_requests('2026-11-20')
        self.assertEqual(1, state['used'])
        self.assertEqual(429, state['lastObservation']['statusCode'])
        self.assertEqual(900, state['lastObservation']['retryAfterSeconds'])
        self.assertEqual('buffer_rate_limit_429', state['holdReason'])

    def test_owner_not_sent_graphql_zero_closes_native_graphql_reservation(self):
        from buffer_owner_oauth_client import BufferOwnerOAuthError
        job, period = self._owner_not_sent_fixture(
            calls={'graphql': 0, 'oauthRefresh': 1, 'total': 1})
        with self.assertRaises(BufferOwnerOAuthError) as caught:
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual('buffer_priority_work', caught.exception.code)
        budget = self.runtime.ledger.inspect_buffer_requests(period)
        self.assertEqual((0, {}), (budget['used'], budget['reservations']))
        marker = self.runtime._buffer_request_snapshot(job['social']['revision'])
        self.assertEqual((1, None, 'dedup'),
                         (marker['requestCount'], marker['retryAfter'], marker['phase']))

    def test_owner_not_sent_preclaim_null_receipt_closes_native_graphql_reservation(self):
        from buffer_owner_oauth_client import BufferOwnerOAuthError
        job, period = self._owner_not_sent_fixture(code='buffer_quota_unavailable')
        with self.assertRaises(BufferOwnerOAuthError) as caught:
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual('not_sent', caught.exception.outcome)
        self.assertEqual((0, {}), tuple(
            self.runtime.ledger.inspect_buffer_requests(period)[key]
            for key in ('used', 'reservations')))

    def test_first_owner_schedule_waits_before_marker_budget_or_transport(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        publisher = Mock(side_effect=AssertionError('transport must not run'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        waits = [
            {'ready': False, 'reason': 'buffer_owner_priority_work'},
            {'ready': False, 'reason': 'buffer_owner_headroom_wait',
             'available': 7, 'required': 9},
        ]
        for waiting in waits:
            with self.subTest(reason=waiting['reason']), \
                 patch.object(self.runtime, '_buffer_initial_readiness',
                              return_value=waiting) as readiness:
                self.assertEqual({'status': 'waiting_dependency',
                                  'reason': waiting['reason']},
                                 self.runtime.publish_buffer_social(job, now=NOW))
                readiness.assert_called_once()
            self.assertFalse(marker.exists())
            self.assertEqual((0, {}), tuple(
                self.runtime.ledger.inspect_buffer_requests(period)[key]
                for key in ('used', 'reservations')))
        publisher.assert_not_called()

    def test_first_owner_schedule_ready_enters_normal_path_once_without_claim(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        publisher = Mock(side_effect=ValueError('fixture_normal_path'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        with patch.object(self.runtime, '_buffer_initial_readiness',
                          return_value={'ready': True}) as readiness, \
             patch('buffer_preflight_reconciliation.claim') as claim:
            with self.assertRaisesRegex(ValueError, 'fixture_normal_path'):
                self.runtime.publish_buffer_social(job, now=NOW)
        readiness.assert_called_once()
        publisher.assert_called_once()
        claim.assert_not_called()
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

    def test_scheduled_owner_verification_skips_first_schedule_precheck(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        job['stage'] = 'social_scheduled'
        job['social']['bufferSchedule'] = {
            'nextCheckAt': (NOW + timedelta(minutes=30)).isoformat(), 'duePolls': 0}
        self._save(job)
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        atomic(marker, {'revision': job['social']['revision'], 'phase': 'scheduled',
                        'pending': None, 'bufferRequests': 0,
                        'sharedRateLimits': [], 'retryAfter': None})
        publisher = Mock(side_effect=ValueError('fixture_scheduled_path'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        with patch.object(self.runtime, '_buffer_initial_readiness',
                          side_effect=AssertionError('first schedule precheck must not run')), \
             patch.object(self.runtime, '_buffer_scheduled_readiness',
                          side_effect=AssertionError('future check must not run')):
            with self.assertRaisesRegex(ValueError, 'fixture_scheduled_path'):
                self.runtime.publish_buffer_social(job, now=NOW)
        publisher.assert_called_once()
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

    def test_due_owner_verification_waits_before_budget_poll_or_transport(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        job['stage'] = 'social_scheduled'
        job['social']['bufferSchedule'] = {
            'nextCheckAt': (NOW - timedelta(seconds=1)).isoformat(), 'duePolls': 0}
        self._save(job)
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        publisher = Mock(side_effect=AssertionError('transport must not run'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        cases = [
            (NOW.isoformat(), 1),
            ((NOW - timedelta(days=1)).isoformat(), 2),
            (None, 2),
        ]
        for preflight_at, required in cases:
            value = {'revision': job['social']['revision'], 'phase': 'scheduled',
                     'pending': None, 'bufferRequests': 2, 'polls': 0,
                     'nextCheckAt': job['social']['bufferSchedule']['nextCheckAt'],
                     'sharedRateLimits': [], 'retryAfter': None}
            if preflight_at is not None:
                value['preflightAt'] = preflight_at
            atomic(marker, value)
            before = marker.read_bytes()
            waiting = {'ready': False, 'reason': 'buffer_owner_priority_work'}
            with self.subTest(preflight_at=preflight_at), \
                 patch.object(self.runtime, '_buffer_scheduled_readiness',
                              return_value=waiting) as readiness:
                self.assertEqual({'status': 'waiting_dependency',
                                  'reason': 'buffer_owner_priority_work'},
                                 self.runtime.publish_buffer_social(job, now=NOW))
                readiness.assert_called_once_with(NOW, required)
            self.assertEqual(before, marker.read_bytes())
            self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])
        publisher.assert_not_called()

    def test_due_owner_verification_ready_enters_normal_path_once(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        job['stage'] = 'social_scheduled'
        job['social']['bufferSchedule'] = {
            'nextCheckAt': (NOW - timedelta(seconds=1)).isoformat(), 'duePolls': 0}
        self._save(job)
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        atomic(marker, {'revision': job['social']['revision'], 'phase': 'scheduled',
                        'pending': None, 'bufferRequests': 2, 'polls': 0,
                        'nextCheckAt': job['social']['bufferSchedule']['nextCheckAt'],
                        'preflightAt': NOW.isoformat(),
                        'sharedRateLimits': [], 'retryAfter': None})
        publisher = Mock(side_effect=ValueError('fixture_due_path'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        with patch.object(self.runtime, '_buffer_scheduled_readiness',
                          return_value={'ready': True}) as readiness:
            with self.assertRaisesRegex(ValueError, 'fixture_due_path'):
                self.runtime.publish_buffer_social(job, now=NOW)
        readiness.assert_called_once_with(NOW, 1)
        publisher.assert_called_once()
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

    def test_malformed_due_time_armed_waits_but_unarmed_keeps_legacy_path(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        job['stage'] = 'social_scheduled'
        job['social']['bufferSchedule'] = {'nextCheckAt': 'malformed', 'duePolls': 0}
        self._save(job)
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        atomic(marker, {'revision': job['social']['revision'], 'phase': 'scheduled',
                        'pending': None, 'bufferRequests': 2, 'polls': 0,
                        'preflightAt': NOW.isoformat(),
                        'sharedRateLimits': [], 'retryAfter': None})
        before = marker.read_bytes()
        publisher = Mock(side_effect=ValueError('legacy_malformed_path'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        waiting = {'ready': False, 'reason': 'buffer_owner_priority_status_wait'}
        with patch.object(self.runtime, '_buffer_scheduled_readiness',
                          return_value=waiting) as readiness:
            self.assertEqual({'status': 'waiting_dependency',
                              'reason': 'buffer_owner_priority_status_wait'},
                             self.runtime.publish_buffer_social(job, now=NOW))
        readiness.assert_called_once_with(NOW, 0)
        publisher.assert_not_called()
        self.assertEqual(before, marker.read_bytes())
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

        with self.assertRaisesRegex(ValueError, 'legacy_malformed_path'):
            self.runtime.publish_buffer_social(job, now=NOW)
        publisher.assert_called_once()

    def test_invalid_due_poll_count_armed_waits_but_unarmed_keeps_legacy_path(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        job['stage'] = 'social_scheduled'
        job['social']['bufferSchedule'] = {
            'nextCheckAt': (NOW - timedelta(seconds=1)).isoformat(), 'duePolls': 0}
        self._save(job)
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        waiting = {'ready': False, 'reason': 'buffer_owner_priority_status_wait'}
        for invalid_polls in (True, 0.5, -1):
            with self.subTest(polls=invalid_polls):
                atomic(marker, {'revision': job['social']['revision'], 'phase': 'scheduled',
                                'pending': None, 'bufferRequests': 2,
                                'polls': invalid_polls,
                                'nextCheckAt': job['social']['bufferSchedule']['nextCheckAt'],
                                'preflightAt': NOW.isoformat(),
                                'sharedRateLimits': [], 'retryAfter': None})
                before = marker.read_bytes()
                publisher = Mock(side_effect=ValueError('legacy_invalid_poll_path'))
                self.runtime.buffer_publisher.schedule_or_check = publisher
                with patch.object(self.runtime, '_buffer_scheduled_readiness',
                                  return_value=waiting) as readiness:
                    self.assertEqual({'status': 'waiting_dependency',
                                      'reason': 'buffer_owner_priority_status_wait'},
                                     self.runtime.publish_buffer_social(job, now=NOW))
                readiness.assert_called_once_with(NOW, 0)
                publisher.assert_not_called()
                self.assertEqual(before, marker.read_bytes())
                self.assertEqual(
                    {}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

                with self.assertRaisesRegex(ValueError, 'legacy_invalid_poll_path'):
                    self.runtime.publish_buffer_social(job, now=NOW)
                publisher.assert_called_once()

        current = self.runtime.ledger.get_job(job['id'])
        before = self.runtime._buffer_request_snapshot(job['social']['revision'])
        for invalid_max in (True, 1.5, 0, -1):
            with self.subTest(max_polls=invalid_max):
                self.assertEqual(
                    0, self.runtime._buffer_due_readiness_calls(
                        current, before, NOW, invalid_max))

    def test_incomplete_verified_and_unverified_markers_never_call_adapter(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        job['stage'] = 'social_scheduled'
        job['social']['bufferSchedule'] = {
            'nextCheckAt': (NOW - timedelta(seconds=1)).isoformat(), 'duePolls': 0}
        self._save(job)
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        for phase in ('verified', 'unverified'):
            atomic(marker, {'revision': job['social']['revision'], 'phase': phase,
                            'pending': None, 'bufferRequests': 0,
                            'sharedRateLimits': [], 'retryAfter': None})
            publisher = Mock(side_effect=ValueError('fixture_' + phase))
            self.runtime.buffer_publisher.schedule_or_check = publisher
            with self.subTest(phase=phase), \
                 patch.object(self.runtime, '_buffer_scheduled_readiness',
                              side_effect=AssertionError('excluded phase')):
                with self.assertRaisesRegex(ValueError, 'buffer_publication_requires_reconciliation'):
                    self.runtime.publish_buffer_social(job, now=NOW)
            publisher.assert_not_called()
            self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

    def _verified_replay_fixture(self):
        job = self._approved_buffer_job()
        social = job['social']
        proposal, revision = social['proposal'], social['revision']
        account = proposal['targetAccountIdX']
        due = dict(status='scheduled', verified=False, fingerprint=revision,
                   bufferPostId='buffer-verified', dueAt=NOW.isoformat())
        ledger = self.runtime.ledger
        ledger.record_buffer_social_schedule(job['id'], revision, due, now=NOW)
        for _ in range(3):
            scheduled = ledger.record_buffer_social_schedule(
                job['id'], revision, dict(due, status='pending'), now=NOW)
        self.assertIsNone(scheduled['social']['bufferSchedule']['nextCheckAt'])
        self.assertEqual(3, scheduled['social']['bufferSchedule']['duePolls'])

        image = proposal['images'][0]
        result = {
            'status': 'verified', 'verified': True, 'fingerprint': revision,
            'bufferPostId': 'buffer-verified', 'accountId': account,
            'mainId': '111', 'replyId': '222',
            'readback': {
                'verified': True, 'fingerprint': revision, 'accountId': account,
                'main': {'id': '111', 'authorId': account, 'text': proposal['text'],
                         'mediaKeys': ['media-1'], 'replyTo': None},
                'reply': {'id': '222', 'authorId': account, 'text': proposal['replyText'],
                          'mediaKeys': [], 'replyTo': '111'},
                'media': {'verified': True, 'items': [{
                    'mediaKey': 'media-1', 'url': 'https://pbs.twimg.com/media/approved.png',
                    'actualSha256': image['sha256'],
                    'identity': {'kind': 'byte_sha256', 'approvedSha256': image['sha256']},
                }]},
            },
        }
        fields = ('url', 'finalUrl', 'contentType', 'size', 'sha256')
        receipt = dict(
            revision=revision, proposalFingerprint=revision, phase='verified',
            initialReadMode='initial_snapshot_v1', pending=None, polls=3,
            jobId=job['id'], approvalRequestId=social['approval']['request_id'],
            postId='buffer-verified', dueAt=NOW.astimezone(timezone.utc).isoformat(),
            bufferRequests=12, result=result,
            imageBindings=[{key: image[key] for key in fields}],
            binding={key: self.config['buffer'][key]
                     for key in ('organizationId', 'channelId', 'xAccountId')})
        marker = self.runtime.root / 'buffer-publications' / (revision + '.json')
        atomic(marker, receipt)
        return scheduled, marker, receipt

    def test_verified_journal_replays_after_poll_limit_without_provider_or_budget(self):
        from unittest.mock import patch

        job, marker, receipt = self._verified_replay_fixture()
        result = receipt['result']
        ledger = self.runtime.ledger
        action = {'kind': 'publish_buffer_social', 'jobId': job['id']}
        period = ledger.production_schedule.period_key(NOW)
        budget_before = ledger.inspect_buffer_requests(period)
        with (
            patch.object(self.runtime, '_buffer_admission_registration',
                         side_effect=AssertionError('admission is external')),
            patch.object(self.runtime, '_buffer_owner_status_refresh',
                         side_effect=AssertionError('provider status is unnecessary')),
            patch.object(self.runtime, '_buffer_social_publisher',
                         side_effect=AssertionError('transport is unnecessary')),
            patch.object(self.runtime, 'notify_social_posted',
                         side_effect=AssertionError('replay is local')),
            patch.object(ledger, 'reserve_buffer_requests',
                         side_effect=AssertionError('replay requires no reservation')),
        ):
            for overrides in (
                {'phase': 'unverified'}, {'pending': {'action': 'post'}},
                {'postId': 'other'}, {'dueAt': (NOW + timedelta(hours=1)).isoformat()},
                {'approvalRequestId': 'old-request'}, {'jobId': 'other'},
                {'proposalFingerprint': 'other'}, {'binding': {}}, {'imageBindings': []},
                {'result': dict(result, bufferPostId='other')},
            ):
                with self.subTest(overrides=overrides):
                    atomic(marker, dict(receipt, **overrides))
                    with self.assertRaises(ValueError):
                        self.runtime.publish_buffer_social(job, now=NOW)
                    self.assertEqual('social_scheduled', ledger.get_job(job['id'])['stage'])

            for field in ('text', 'replyTo', 'mediaKeys', 'actualSha256', 'identity'):
                with self.subTest(field=field):
                    bad = copy.deepcopy(result)
                    rb = bad['readback']
                    target = (rb['reply'] if field == 'replyTo' else rb['main']
                              if field in ('text', 'mediaKeys') else rb['media']['items'][0])
                    target[field] = 'wrong'
                    atomic(marker, dict(receipt, result=bad))
                    with self.assertRaises(ValueError):
                        self.runtime.publish_buffer_social(job, now=NOW)
                    self.assertEqual('social_scheduled', ledger.get_job(job['id'])['stage'])

            atomic(marker, dict(receipt, phase='unverified'))
            self.assertNotIn(action, DeterministicDispatcher(self.runtime).plan(NOW)['actions'])
            atomic(marker, receipt)
            self.assertIn(action, DeterministicDispatcher(self.runtime).plan(NOW)['actions'])
            marker_before = marker.read_bytes()
            posted = self.runtime.publish_buffer_social(job, now=NOW)

        self.assertEqual('social_posted', posted['stage'])
        self.assertEqual('buffer-verified', posted['social']['publication']['bufferPostId'])
        self.assertEqual(marker_before, marker.read_bytes())
        self.assertEqual(budget_before, ledger.inspect_buffer_requests(period))
        self.assertNotIn(action, DeterministicDispatcher(self.runtime).plan(NOW)['actions'])

    def test_verified_replay_rejects_nonprivate_and_symlinked_journal_paths(self):
        from unittest.mock import patch

        job, marker, _ = self._verified_replay_fixture()
        action = {'kind': 'publish_buffer_social', 'jobId': job['id']}

        def assert_rejected():
            self.assertNotIn(action, DeterministicDispatcher(self.runtime).plan(NOW)['actions'])
            with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
                self.runtime.publish_buffer_social(job, now=NOW)
            self.assertEqual('social_scheduled', self.runtime.ledger.get_job(job['id'])['stage'])

        with patch.object(self.runtime, '_buffer_social_publisher',
                          side_effect=AssertionError('transport is unnecessary')):
            for path, private_mode, public_mode in (
                (self.runtime.root, 0o700, 0o750),
                (marker.parent, 0o700, 0o711),
                (marker, 0o600, 0o640),
            ):
                with self.subTest(path=path.name, issue='permissions'):
                    path.chmod(public_mode)
                    try:
                        assert_rejected()
                    finally:
                        path.chmod(private_mode)
                with self.subTest(path=path.name, issue='symlink'):
                    target = path.with_name(path.name + '-real')
                    path.rename(target)
                    path.symlink_to(target)
                    try:
                        assert_rejected()
                    finally:
                        path.unlink()
                        target.rename(path)

    def test_verified_replay_waits_with_ambiguous_holds_across_periods(self):
        from unittest.mock import patch

        job, marker, _ = self._verified_replay_fixture()
        ledger = self.runtime.ledger
        earlier = NOW - timedelta(days=7)
        periods = [ledger.production_schedule.period_key(when) for when in (earlier, NOW)]
        holds = [ledger.reserve_buffer_requests(period, amount, now=when)
                 for period, amount, when in zip(periods, (6, 12), (earlier, NOW))]
        budgets = [ledger.inspect_buffer_requests(period) for period in periods]
        marker_before = marker.read_bytes()
        with (
            patch.object(self.runtime, '_buffer_social_publisher',
                         side_effect=AssertionError('replay is local')),
            patch.object(ledger, 'reserve_buffer_requests',
                         side_effect=AssertionError('replay requires no new reservation')),
            patch.object(self.runtime, 'notify_social_posted',
                         side_effect=AssertionError('replay is local')),
        ):
            expected = {'status': 'waiting_dependency',
                        'reason': 'buffer_request_budget_requires_reconciliation',
                        'possibleReservations': holds.copy()}
            self.assertEqual(expected, self.runtime.publish_buffer_social(job, now=NOW))
            self.assertEqual(budgets, [ledger.inspect_buffer_requests(p) for p in periods])
            self.assertEqual(marker_before, marker.read_bytes())
            self.assertEqual('social_scheduled', ledger.get_job(job['id'])['stage'])

            usage = {'requestCount': 2, 'observedAt': NOW.isoformat(),
                     'rateLimitWindows': [
                         {'windowSeconds': seconds, 'limit': 100, 'remaining': 98,
                          'resetAt': (NOW + timedelta(seconds=seconds)).isoformat()}
                         for seconds in (900, 86400, 2592000)]}
            for hold in reversed(holds):
                ledger.settle_buffer_requests(hold, usage, outcome='success', now=NOW)
                expected['possibleReservations'].remove(hold)
                if expected['possibleReservations']:
                    self.assertEqual(expected, self.runtime.publish_buffer_social(job, now=NOW))
            self.assertEqual('social_posted', self.runtime.publish_buffer_social(job, now=NOW)['stage'])
            self.assertEqual([2, 2], [ledger.inspect_buffer_requests(p)['used'] for p in periods])

    def test_non_target_dedup_marker_never_enters_legacy_recovery_or_replays(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture()
        marker = (self.runtime.root / 'buffer-publications' /
                  (job['social']['revision'] + '.json'))
        atomic(marker, {'revision': job['social']['revision'], 'phase': 'dedup',
                        'pending': None, 'bufferRequests': 1,
                        'sharedRateLimits': [], 'retryAfter': None})
        publisher = Mock(side_effect=AssertionError('transport must not replay'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        with patch.object(self.runtime, '_buffer_initial_readiness',
                          side_effect=AssertionError('not a first schedule')), \
             patch.object(self.runtime, '_buffer_scheduled_readiness',
                          side_effect=AssertionError('dedup is excluded')), \
             patch('buffer_preflight_reconciliation.readiness',
                   side_effect=AssertionError('legacy recovery is target-only')):
            with self.assertRaisesRegex(ValueError, 'buffer_publication_requires_reconciliation'):
                self.runtime.publish_buffer_social(job, now=NOW)
        publisher.assert_not_called()
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

    def test_owner_not_sent_graphql_one_keeps_reconciliation_hold(self):
        job, period = self._owner_not_sent_fixture(
            calls={'graphql': 1, 'oauthRefresh': 0, 'total': 1})
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def test_owner_unknown_never_uses_zero_graphql_exception(self):
        job, period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown',
            calls={'graphql': 0, 'oauthRefresh': 0, 'total': 0})
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def test_reconciled_dedup_waits_locally_without_publisher_or_new_reservation(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        publisher = Mock(side_effect=AssertionError('publisher must not run'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        candidate = self.runtime.ledger.create_candidate(
            {'slug': 'waiting-must-not-starve', 'title': 'Waiting must not starve'})
        self.config['generationEnabled'] = True
        gate_now = NOW + timedelta(minutes=2)
        self.runtime.clock = Mock(return_value=gate_now)
        with patch('buffer_preflight_reconciliation.readiness', return_value={
                'ready': False, 'reason': 'buffer_owner_priority_work'}) as readiness, \
             patch('runtime.collect_daily_metrics', return_value={'status': 'not_due'}), \
             patch.object(self.runtime, '_prepare_existing_improvement', return_value={'status': 'not_due'}), \
             patch.object(self.runtime, '_post_publication_audits', return_value=[]), \
             patch.object(self.runtime, 'produce', return_value={'status': 'completed'}) as produce:
            result = self.runtime.tick()
        self.assertIn({'id': job['id'], 'status': 'waiting_dependency',
                       'reason': 'buffer_owner_priority_work'}, result['results'])
        self.assertIn('produce', {item['kind'] for item in result['dispatch']['actions']})
        self.assertNotIn('publish_buffer_social',
                         {item['kind'] for item in result['dispatch']['actions']})
        produce.assert_called_once_with(limit=1)
        publisher.assert_not_called()
        self.assertTrue(all(call.args[2] == gate_now for call in readiness.call_args_list))
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def test_admission_enabled_reconciled_dedup_plans_metadata_and_production(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        publisher = Mock(side_effect=AssertionError('publisher must not run in plan'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        candidate = self.runtime.ledger.create_candidate(
            {'slug': 'admission-metadata-does-not-starve',
             'title': 'Admission metadata does not starve'})
        self.config['generationEnabled'] = True
        gate_now = NOW + timedelta(minutes=2)
        self.runtime.clock = Mock(return_value=gate_now)
        state = {'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        with patch('buffer_preflight_reconciliation.readiness', return_value=state), \
             patch('buffer_admission_client.BufferAdmissionClient.enabled', return_value=True), \
             patch('buffer_dispatcher_source_rebind.source_rebind_enabled',
                   return_value=True):
            plan = DeterministicDispatcher(self.runtime).plan(gate_now)
        self.assertIn({'kind': 'register_buffer_admission', 'jobId': job['id']},
                      plan['actions'])
        self.assertTrue(any(action.get('kind') == 'produce'
                            for action in plan['actions']))
        self.assertFalse(any(item.get('jobId') == job['id']
                             for item in plan.get('waiting', [])))
        publisher.assert_not_called()
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def test_admission_metadata_tick_reaches_hint_without_buffer_claim_or_hold(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        hint = AdmissionFake(upsert=True, wait=True)
        self.runtime.buffer_admission_client = hint
        publisher = Mock(side_effect=AssertionError('Buffer HTTP must not run'))
        self.runtime.buffer_publisher.schedule_or_check = publisher
        candidate = self.runtime.ledger.create_candidate(
            {'slug': 'admission-metadata-tick-production',
             'title': 'Admission metadata tick production'})
        self.config['generationEnabled'] = True
        self.runtime.produce = Mock(return_value={'status': 'completed'})
        gate_now = NOW + timedelta(minutes=2)
        self.runtime.clock = Mock(return_value=gate_now)
        state = {'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        with patch.dict('buffer_preflight_reconciliation.TARGETS', {
                job['id']: job['social']['revision']}), \
             patch('buffer_preflight_reconciliation.admission_eligibility',
                   return_value={'eligible': True}), \
             patch('buffer_preflight_reconciliation.readiness', return_value=state), \
             patch('buffer_preflight_reconciliation.status_observed_after',
                   return_value={'ready': True}), \
             patch('buffer_admission_client.BufferAdmissionClient.enabled', return_value=True), \
             patch('buffer_dispatcher_source_rebind.source_rebind_enabled',
                   return_value=True), \
             patch.object(self.runtime, '_buffer_admission_cache', return_value={
                 'call': True, 'caseSha256': 'a' * 64,
                 'bindingSha256': 'b' * 64, 'folder': self.runtime.root}), \
             patch.object(self.runtime, '_buffer_admission_record',
                          side_effect=lambda _cache, value, *_args: value), \
             patch('buffer_preflight_reconciliation.claim') as claim, \
             patch('runtime.collect_daily_metrics', return_value={'status': 'not_due'}), \
             patch.object(self.runtime, '_prepare_existing_improvement',
                          return_value={'status': 'not_due'}), \
             patch.object(self.runtime, '_post_publication_audits', return_value=[]):
            result = self.runtime.tick()
        self.assertIn({'kind': 'register_buffer_admission', 'jobId': job['id']},
                      result['dispatch']['actions'])
        self.assertTrue(any(action.get('kind') == 'produce'
                            for action in result['dispatch']['actions']))
        self.assertEqual(1, len(hint.upserts))
        self.assertEqual(('initial_schedule', 8), hint.upserts[0][1:3])
        publisher.assert_not_called()
        claim.assert_not_called()
        self.runtime.produce.assert_called_once_with(limit=1)
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def _admission_metadata_fixture(self, job):
        import buffer_preflight_reconciliation as recovery
        import buffer_dispatcher_source_rebind as rebind
        main_ready = self.runtime.root / 'fixture-main-ready.json'
        atomic(main_ready, {'fixture': 'main-ready-v5'})
        authorization = (self.runtime.root / 'buffer-preflight-reconciliation' /
                         rebind.REBIND_NAME)
        atomic(authorization, {'fixture': 'authorization-v5'})
        status_path = self.runtime.root / 'fixture-owner-status.json'
        status = {
            'connected': True, 'schedulingEnabled': True,
            'updatedAt': NOW.astimezone(timezone.utc).isoformat(),
            'bufferGovernor': {
                'state': 'active', 'canSpend': True, 'used': 4,
                'available': 8, 'held': 0,
                'windows': [{'seconds': 900, 'limit': 12, 'used': 4}],
                'oauthWindows': [{'seconds': 900, 'limit': 12, 'used': 0}],
                'auth': {'state': 'ready', 'grantId': 'grant-v13',
                         'expiresAt': (NOW + timedelta(hours=1)).isoformat(),
                         'refreshRequired': False}},
            'campBufferPriority': {
                'schemaVersion': 1, 'predicateId': 'camp-buffer-priority-v1',
                'predicateSha256': 'a' * 64, 'ownerReleaseSha256': 'b' * 64,
                'state': 'clear',
                'observedAt': NOW.astimezone(timezone.utc).isoformat(),
                'expiresAt': (NOW + timedelta(seconds=90)).isoformat()},
        }
        atomic(status_path, status)
        case = {'jobId': job['id'], 'revision': job['social']['revision'],
                'approvalRequestId': job['social']['approval']['request_id']}
        before = self.runtime._buffer_request_snapshot(job['social']['revision'])
        return case, before, main_ready, status_path, status

    def test_admission_metadata_active_renewal_and_semantic_binding(self):
        from unittest.mock import patch
        import buffer_preflight_reconciliation as recovery
        job, _period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        case, before, main_ready, status_path, status = self._admission_metadata_fixture(job)
        with patch('runtime.BUFFER_ADMISSION_MAIN_READY', main_ready), \
             patch.object(recovery, 'STATUS_PATH', status_path):
            cache = self.runtime._buffer_admission_cache(case, before, NOW)
            self.assertTrue(cache['call'])
            expires = (NOW + timedelta(seconds=390)).isoformat()
            result = self.runtime._buffer_admission_record(
                cache, {'accepted': True, 'status': 'active', 'expiresAt': expires},
                case, 'initial_schedule', NOW)
            self.assertTrue(result['accepted'])
            self.assertFalse(self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(seconds=269))['call'])
            status['updatedAt'] = (NOW + timedelta(minutes=1)).isoformat()
            status['campBufferPriority']['observedAt'] = status['updatedAt']
            status['campBufferPriority']['expiresAt'] = (
                NOW + timedelta(minutes=1, seconds=90)).isoformat()
            atomic(status_path, status)
            self.assertFalse(self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(seconds=269))['call'])
            self.assertTrue(self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(seconds=270))['call'])
            status['bufferGovernor']['available'] = 7
            status['bufferGovernor']['used'] = 5
            atomic(status_path, status)
            self.assertTrue(self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(seconds=30))['call'])

    def test_admission_metadata_same_tick_never_renews_short_active_ticket(self):
        from unittest.mock import patch
        import buffer_preflight_reconciliation as recovery
        job, _period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        case, before, main_ready, status_path, _status = self._admission_metadata_fixture(job)
        with patch('runtime.BUFFER_ADMISSION_MAIN_READY', main_ready), \
             patch.object(recovery, 'STATUS_PATH', status_path):
            cache = self.runtime._buffer_admission_cache(case, before, NOW)
            self.runtime._buffer_admission_record(
                cache, {'accepted': True, 'status': 'active',
                        'expiresAt': (NOW + timedelta(seconds=60)).isoformat()},
                case, 'initial_schedule', NOW)
            self.assertFalse(self.runtime._buffer_admission_cache(
                case, before, NOW)['call'])

    def test_admission_metadata_known_wait_and_unknown_require_correct_retry_trigger(self):
        from unittest.mock import patch
        import buffer_preflight_reconciliation as recovery
        job, _period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        case, before, main_ready, status_path, _status = self._admission_metadata_fixture(job)
        with patch('runtime.BUFFER_ADMISSION_MAIN_READY', main_ready), \
             patch.object(recovery, 'STATUS_PATH', status_path):
            cache = self.runtime._buffer_admission_cache(case, before, NOW)
            self.runtime._buffer_admission_record(
                cache, {'accepted': False, 'wait': True,
                        'reason': 'buffer_admission_wait_root_turn'},
                case, 'initial_schedule', NOW)
            self.assertFalse(self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(seconds=299))['call'])
            retry = self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(seconds=300))
            self.assertTrue(retry['call'])
            self.runtime._buffer_admission_record(
                retry, {'accepted': False, 'reason': 'buffer_admission_wait'},
                case, 'initial_schedule', NOW + timedelta(seconds=300))
            self.assertFalse(self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(hours=1))['call'])
            main_ready.write_bytes(b'new-main-ready-epoch')
            self.assertTrue(self.runtime._buffer_admission_cache(
                case, before, NOW + timedelta(hours=1))['call'])

    def test_admission_metadata_rejects_root_and_case_directory_symlinks(self):
        from unittest.mock import patch
        from buffer_admission_client import case_sha256
        import buffer_preflight_reconciliation as recovery
        job, _period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        case, before, main_ready, status_path, _status = self._admission_metadata_fixture(job)
        metadata_root = self.runtime.root / 'buffer-admission-metadata'
        outside = self.runtime.root.parent / 'outside-buffer-admission-metadata'
        outside.mkdir(mode=0o700)
        metadata_root.symlink_to(outside, target_is_directory=True)
        with patch('runtime.BUFFER_ADMISSION_MAIN_READY', main_ready), \
             patch.object(recovery, 'STATUS_PATH', status_path):
            with self.assertRaisesRegex(ValueError, 'metadata_invalid'):
                self.runtime._buffer_admission_cache(case, before, NOW)
            metadata_root.unlink()
            metadata_root.mkdir(mode=0o700)
            case_folder = metadata_root / case_sha256(case)
            case_folder.symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'metadata_invalid'):
                self.runtime._buffer_admission_cache(case, before, NOW)

    def test_admission_metadata_rejects_dangling_current_and_foreign_receipt(self):
        from unittest.mock import patch
        import buffer_preflight_reconciliation as recovery
        job, _period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        case, before, main_ready, status_path, _status = self._admission_metadata_fixture(job)
        with patch('runtime.BUFFER_ADMISSION_MAIN_READY', main_ready), \
             patch.object(recovery, 'STATUS_PATH', status_path):
            cache = self.runtime._buffer_admission_cache(case, before, NOW)
            current = cache['folder'] / 'current.json'
            current.symlink_to(cache['folder'] / 'missing.json')
            with self.assertRaises(ValueError):
                self.runtime._buffer_admission_cache(case, before, NOW)
            current.unlink()
            self.runtime._buffer_admission_record(
                cache, {'accepted': True, 'status': 'active',
                        'expiresAt': (NOW + timedelta(seconds=390)).isoformat()},
                case, 'initial_schedule', NOW)
            pointer = json.loads(current.read_text())
            pointer['receiptPath'] = str(self.runtime.root / 'foreign-receipt.json')
            atomic(current, pointer)
            with self.assertRaisesRegex(ValueError, 'metadata_invalid'):
                self.runtime._buffer_admission_cache(case, before, NOW)

    def test_admission_enabled_does_not_register_unrelated_reconciliation(self):
        from unittest.mock import patch
        job, _period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        marker_path = (self.runtime.root / 'buffer-publications' /
                       (job['social']['revision'] + '.json'))
        marker = json.loads(marker_path.read_text())
        marker['phase'] = 'unknown'
        atomic(marker_path, marker)
        with patch('buffer_admission_client.BufferAdmissionClient.enabled',
                   return_value=True), \
             patch('buffer_dispatcher_source_rebind.source_rebind_enabled',
                   return_value=True):
            plan = DeterministicDispatcher(self.runtime).plan(NOW)
        self.assertFalse(any(action.get('kind') == 'register_buffer_admission'
                             and action.get('jobId') == job['id']
                             for action in plan['actions']))
        self.assertIn({'jobId': job['id'],
                       'reason': 'buffer_publication_requires_reconciliation'},
                      plan['blocked'])

    def test_admission_ipc_interruption_persists_unknown_before_next_tick(self):
        from unittest.mock import Mock, patch
        import buffer_preflight_reconciliation as recovery
        job, _period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        case, before, main_ready, status_path, _status = self._admission_metadata_fixture(job)
        client = Mock()
        client.enabled.return_value = True
        client.upsert.side_effect = KeyboardInterrupt('fixture interruption')
        self.runtime.buffer_admission_client = client
        settings = self.config['buffer']
        with patch('runtime.BUFFER_ADMISSION_MAIN_READY', main_ready), \
             patch.object(recovery, 'STATUS_PATH', status_path), \
             patch.dict('buffer_preflight_reconciliation.TARGETS', {
                 job['id']: job['social']['revision']}), \
             patch('buffer_dispatcher_source_rebind.source_rebind_enabled',
                   return_value=True), \
             patch('buffer_preflight_reconciliation.admission_eligibility',
                   return_value={'eligible': True}), \
             patch.object(self.runtime.ledger, 'inspect_buffer_requests',
                          return_value={'limit': self.runtime.ledger.BUFFER_REQUEST_LIMIT,
                                        'remaining': 60, 'retryAfterUntil': None,
                                        'reservations': {}}):
            with self.assertRaises(KeyboardInterrupt):
                self.runtime._buffer_admission_registration(
                    job, before, NOW, settings)
            client.upsert.side_effect = AssertionError('unknown cannot be resent')
            held = self.runtime._buffer_admission_registration(
                job, before, NOW + timedelta(minutes=5), settings)
        self.assertEqual('buffer_admission_unknown_hold', held['reason'])
        self.assertEqual(1, client.upsert.call_count)

    def test_reconciled_dedup_keeps_normal_remaining_seventeen_reservation(self):
        from unittest.mock import Mock, patch
        job, period = self._owner_not_sent_fixture(
            code='buffer_transport_unknown', outcome='unknown')
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertIsNotNone(self.runtime._buffer_last_attempt_completed_at)
        budget = self.runtime.ledger.inspect_buffer_requests(period)
        hold_id, amount = next(iter(budget['reservations'].items()))
        self.runtime.ledger.cancel_buffer_request_reservation(
            {'id': hold_id, 'period': period, 'reserved': amount}, now=NOW)

        def observe(_job, now=None):
            self.assertEqual([17], list(
                self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))
            raise ValueError('fixture_stop_before_transport')

        self.runtime.buffer_publisher.schedule_or_check = Mock(side_effect=observe)
        gate_now = NOW + timedelta(minutes=3)
        self.runtime.clock = Mock(return_value=gate_now)
        wait = {'ready': False, 'reason': 'buffer_owner_status_refresh_wait'}
        with patch.dict('buffer_preflight_reconciliation.TARGETS', {
                job['id']: job['social']['revision']}), \
             patch('buffer_preflight_reconciliation.status_observed_after',
                   return_value=wait) as status_after, \
             patch('buffer_preflight_reconciliation.readiness',
                   side_effect=AssertionError('stale status cannot reach recovery')), \
             patch('buffer_preflight_reconciliation.claim') as claim:
            self.assertEqual({'status': 'waiting_dependency', 'reason': wait['reason']},
                             self.runtime.publish_buffer_social(job, now=gate_now))
        status_after.assert_called_once_with(self.runtime._buffer_last_attempt_completed_at)
        claim.assert_not_called()
        self.runtime.buffer_publisher.schedule_or_check.assert_not_called()
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

        with patch.dict('buffer_preflight_reconciliation.TARGETS', {
                job['id']: job['social']['revision']}), \
             patch('buffer_preflight_reconciliation.status_observed_after',
                   return_value={'ready': True}), \
             patch('buffer_preflight_reconciliation.readiness', return_value={
                'ready': True, 'manifestSha256': 'a' * 64}) as readiness, \
             patch('buffer_preflight_reconciliation.claim') as claim, \
             patch('runtime.collect_daily_metrics', return_value={'status': 'not_due'}), \
             patch.object(self.runtime, '_prepare_existing_improvement', return_value={'status': 'not_due'}), \
             patch.object(self.runtime, '_post_publication_audits', return_value=[]):
            result = self.runtime.tick()
        self.assertIn({'kind': 'publish_buffer_social', 'jobId': job['id']},
                      result['dispatch']['actions'])
        self.assertEqual(1, self.runtime.buffer_publisher.schedule_or_check.call_count)
        self.assertTrue(all(call.args[2] == gate_now for call in readiness.call_args_list))
        claim.assert_called_once()
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

    def test_owner_write_method_never_uses_zero_graphql_exception(self):
        job, period = self._owner_not_sent_fixture(
            method='create_post', calls={'graphql': 0, 'oauthRefresh': 0, 'total': 0})
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def test_owner_not_sent_missing_new_ordinal_row_keeps_reconciliation_hold(self):
        job, period = self._owner_not_sent_fixture(include_row=False)
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def test_owner_not_sent_mixed_new_rows_keeps_reconciliation_hold(self):
        job, period = self._owner_not_sent_fixture(
            mixed=True, calls={'graphql': 0, 'oauthRefresh': 0, 'total': 0})
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_requires_reconciliation'):
            self.runtime.publish_buffer_social(job, now=NOW)
        self.assertEqual([18], list(
            self.runtime.ledger.inspect_buffer_requests(period)['reservations'].values()))

    def test_elapsed_prepost_deferred_resume_rechecks_fresh_initial_headroom(self):
        job = self._approved_buffer_job()
        revision = job['social']['revision']
        approval_id = job['social']['approval']['request_id']
        eligible = NOW + timedelta(minutes=55)
        hint = AdmissionFake()
        self.runtime.buffer_admission_client = hint
        readiness = unittest.mock.Mock(return_value={'ready': True})
        self.runtime._buffer_initial_readiness = readiness
        result = {'status': 'deferred', 'verified': False,
                  'fingerprint': revision, 'bufferPostId': None, 'dueAt': None,
                  'bufferStatus': 'not_created', 'reason': 'buffer_minimum_root_gap',
                  'nextEligibleAt': eligible.isoformat()}

        class Adapter:
            calls = 0

            def schedule_or_check(inner, current, now=None):
                inner.calls += 1
                if inner.calls != 1:
                    raise AssertionError('deferred continuation reached Buffer before readiness')
                atomic(self.runtime.root / 'buffer-publications' / (revision + '.json'), {
                    'revision': revision, 'phase': 'deferred', 'pending': None,
                    'bufferRequests': 2, 'jobId': job['id'],
                    'approvalRequestId': approval_id, 'postId': None,
                    'scheduleOperation': None, 'result': copy.deepcopy(result),
                    'sharedRateLimits': [
                        {'name': str(seconds), 'quota': limit, 'window': seconds,
                         'remaining': limit - 2, 'resetAfter': 600}
                        for seconds, limit in ((900, 12), (86400, 30), (2592000, 900))],
                    'retryAfter': None})
                return copy.deepcopy(result)

        adapter = Adapter()
        self.runtime.buffer_publisher = adapter
        self.assertEqual(result, self.runtime.publish_buffer_social(job, now=NOW))
        self.assertEqual(1, adapter.calls)
        self.assertEqual(1, len(hint.upserts))

        readiness.reset_mock()
        readiness.return_value = {'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        # A refused/unavailable advisory call still falls through to the common gate.
        hint.upsert_ok = False
        period = self.runtime.ledger.production_schedule.period_key(eligible)
        with unittest.mock.patch('buffer_preflight_reconciliation.status_observed_after',
                                 return_value={'ready': True}) as status_after:
            self.assertEqual({'status': 'waiting_dependency',
                              'reason': 'buffer_owner_headroom_wait'},
                             self.runtime.publish_buffer_social(job, now=eligible))
        status_after.assert_called_once_with(self.runtime._buffer_last_attempt_completed_at)
        readiness.assert_called_once()
        self.assertEqual(1, adapter.calls)
        self.assertEqual(2, len(hint.upserts))
        self.assertEqual(('initial_schedule', 8), hint.upserts[-1][1:3])
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

        # An accepted collecting ticket is itself a local wait, never execution authority.
        hint.upsert_ok = True
        hint.wait = True
        readiness.reset_mock()
        readiness.side_effect = AssertionError('collecting cannot reach headroom execution gate')
        self.assertEqual({'status': 'waiting_dependency',
                          'reason': 'buffer_admission_wait'},
                         self.runtime.publish_buffer_social(job, now=eligible))
        self.assertEqual(3, len(hint.upserts))
        self.assertEqual(1, adapter.calls)
        readiness.assert_not_called()

        hint.wait = False
        readiness.side_effect = None
        readiness.return_value = {'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        with unittest.mock.patch.object(self.runtime.ledger, 'inspect_buffer_requests',
                                        return_value={'limit': 60, 'remaining': 15,
                                                      'retryAfterUntil': None,
                                                      'reservations': {}}), \
             unittest.mock.patch('buffer_preflight_reconciliation.status_observed_after',
                                 return_value={'ready': True}):
            self.assertEqual({'status': 'waiting_dependency',
                              'reason': 'buffer_owner_headroom_wait'},
                             self.runtime.publish_buffer_social(job, now=eligible))
        self.assertEqual(3, len(hint.upserts))
        self.assertEqual(1, adapter.calls)

        self.runtime.buffer_admission_client = None
        readiness.reset_mock()
        readiness.side_effect = None
        readiness.return_value = {'ready': False, 'reason': 'buffer_owner_headroom_wait'}
        with unittest.mock.patch('buffer_preflight_reconciliation.status_observed_after',
                                 return_value={'ready': True}):
            self.assertEqual({'status': 'waiting_dependency',
                              'reason': 'buffer_owner_headroom_wait'},
                             self.runtime.publish_buffer_social(job, now=eligible))
        readiness.assert_called_once()
        self.assertEqual(1, adapter.calls)
        self.assertEqual({}, self.runtime.ledger.inspect_buffer_requests(period)['reservations'])

    def test_deferred_capacity_wait_preserves_stage_budget_and_dispatches_no_error(self):
        job = self._published_for_period()
        self.runtime.make_social(job)
        job = self.runtime.ledger.get_job(job['id'])
        self.approve(job)
        self.runtime.consume()
        job = self.runtime.ledger.get_job(job['id'])
        original = copy.deepcopy(job)
        result = {'status': 'deferred', 'verified': False,
                  'fingerprint': job['social']['revision'], 'bufferPostId': None,
                  'dueAt': None, 'bufferStatus': 'not_created',
                  'reason': 'buffer_daily_root_limit',
                  'nextEligibleAt': (NOW + timedelta(days=1)).isoformat()}
        class Adapter:
            calls = 0
            def schedule_or_check(inner, current, now=None):
                inner.calls += 1
                atomic(self.runtime.root / 'buffer-publications' /
                       (job['social']['revision'] + '.json'), {
                    'revision': job['social']['revision'], 'phase': 'deferred',
                    'pending': None, 'bufferRequests': 0, 'result': result})
                return copy.deepcopy(result)
        adapter = Adapter()
        self.runtime.buffer_publisher = adapter
        self.config['bufferPostingEnabled'] = True
        self.assertEqual(result, self.runtime.publish_buffer_social(job, now=NOW))
        self.assertEqual(original, self.runtime.ledger.get_job(job['id']))
        self.assertEqual(result, self.runtime.publish_buffer_social(job, now=NOW))
        self.assertEqual(1, adapter.calls)
        plan = DeterministicDispatcher(self.runtime).plan(NOW)
        self.assertFalse(any(item.get('jobId') == job['id'] for item in plan['blocked']))
        self.assertFalse(any(item.get('jobId') == job['id'] for item in plan['actions']))
        period = self.runtime.ledger.production_schedule.period_key(NOW)
        self.assertEqual(0, self.runtime.ledger.inspect_buffer_requests(period)['used'])
        plan = DeterministicDispatcher(self.runtime).plan(NOW + timedelta(days=1))
        self.assertTrue(any(item.get('kind') == 'publish_buffer_social'
                            and item.get('jobId') == job['id'] for item in plan['actions']))


if __name__ == '__main__':
    unittest.main()
