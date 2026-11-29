"""Offline exact-version and unknown-result tests for Buffer scheduling."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from buffer_publisher import BufferPublisher
from account_fence import AccountFence
from ledger import canonical, fingerprint, Ledger
from test_catalog import PNG


JST = timezone(timedelta(hours=9))
URL = 'https://camp-gear-lab.com/articles/test'
IMAGE_SHA = hashlib.sha256(PNG).hexdigest()
IMAGE_URL = ('https://db.example/storage/v1/object/public/editorial-social-cards/'
             + IMAGE_SHA[:2] + '/' + IMAGE_SHA + '.png')
ORG = 'org-1'
CHANNEL = '6adfd45e2f1f5ed648e05a86'
ACCOUNT = '1343879420470206464'
DUE = '2026-11-16T03:00:00Z'


def approved_job():
    from wise_contract import load_policy
    policy = load_policy()
    image = dict(url=IMAGE_URL, finalUrl=IMAGE_URL, contentType='image/png',
                 sha256=IMAGE_SHA, size=len(PNG), verified=True, role='social-card')
    manifest = {key: image[key] for key in ('url', 'finalUrl', 'contentType', 'sha256', 'size')}
    bundle = {'article': {'title': 'Approved', 'generationMeta': {'socialCard': manifest}},
              'products': [], 'images': [image],
              'brief': {}, 'references': []}
    proposal = dict(text='新しい記事を公開しました。', replyText=URL, url=URL, images=[image],
                    platform='x', deliveryMode='buffer_x', targetAccountIdX=ACCOUNT,
                    buffer={'organizationId': ORG, 'channelId': CHANNEL,
                            'schedulingPolicy': 'next_available_slot'})
    proposal['wisePolicy'] = policy['id']
    bundle['wisePolicy'] = policy['id']
    revision = fingerprint(proposal)
    review = dict(passed=True, score=8.5, fingerprint=revision, wisePolicy=policy['id'],
                  wiseScores=dict(w=3, i=3, s=3, e=3, ai=3, sense=3),
                  evidence={key: True for key in ('facts', 'images', 'affiliate', 'medical', 'render')},
                  polish={'model': 'gemini-3.8-flash', 'validated': True})
    return dict(stage='social_approved', bundle=bundle, revision=fingerprint(bundle),
                publication={'verified': True, 'revision': fingerprint(bundle), 'url': URL,
                             'readback': {'verified': True, 'fingerprint': fingerprint(bundle)}},
                social={'proposal': proposal, 'revision': revision, 'review': review,
                        'approval': {'action': 'approved', 'revision': revision,
                                     'user_id': 'owner', 'request_id': 'req'}})


class Fetcher:
    def __init__(self):
        self.body = PNG
        self.x_body = PNG

    def request(self, url, headers):
        body = self.x_body if url.startswith('https://pbs.twimg.com/') else self.body
        return {'url': url, 'headers': {'content-type': 'image/png'}, 'body': body}


class BufferFake:
    def __init__(self, job):
        self.job = job
        self.calls = []
        self.fail = None
        self.posts_result = []
        self.status = 'draft'
        self.external = None
        self.rate_limits = [
            {'window': 900, 'remaining': 149, 'quota': 150},
            {'window': 86400, 'remaining': 599, 'quota': 600},
            {'window': 2592000, 'remaining': 2999, 'quota': 3000}]
        self.retry_after = None

    def preflight(self, organization_id, channel_id):
        self.calls.append(('preflight', (organization_id, channel_id)))
        return {'id': CHANNEL, 'organizationId': ORG, 'service': 'twitter', 'serviceId': ACCOUNT,
                'isDisconnected': False, 'isLocked': False, 'isQueuePaused': False,
                'linkShortening': {'isEnabled': False}}

    def posts(self, organization_id, channel_id, start, end):
        self.calls.append(('posts', (organization_id, channel_id, start, end)))
        return copy.deepcopy(self.posts_result)

    def _post(self, status=None):
        proposal = self.job['social']['proposal']
        assets = [{'id': 'asset', 'type': 'image', 'mimeType': 'image/png',
                   'source': image['url'], 'thumbnail': image['url']} for image in proposal['images']]
        return {'id': 'buffer-1', 'channelId': CHANNEL, 'channelService': 'twitter',
                'text': proposal['text'], 'status': status or self.status,
                'dueAt': None if (status or self.status) == 'draft' else DUE,
                'externalLink': self.external, 'assets': assets,
                'metadata': {'threadCount': 2, 'thread': [
                    {'text': proposal['text'], 'assets': assets},
                    {'text': proposal['replyText'], 'assets': []}]}}

    def create_post(self, value):
        self.calls.append(('create_post', copy.deepcopy(value)))
        if self.fail == 'create_post':
            raise TimeoutError('unknown')
        self.status = 'draft'
        return self._post()

    def post(self, post_id):
        self.calls.append(('post', post_id))
        if self.fail == 'post':
            raise TimeoutError('read failed')
        return self._post()

    def edit_post(self, value):
        self.calls.append(('edit_post', copy.deepcopy(value)))
        if self.fail == 'edit_post':
            raise TimeoutError('unknown')
        self.status = 'scheduled'
        return self._post()


class InitialSnapshotBufferFake(BufferFake):
    def initial_snapshot_capability(self):
        return True

    def initial_snapshot(self, organization_id, channel_id, start, end):
        self.calls.append(('initial_snapshot',
                           (organization_id, channel_id, start, end)))
        channel = {
            'id': CHANNEL, 'organizationId': ORG, 'service': 'twitter',
            'serviceId': ACCOUNT, 'isDisconnected': False, 'isLocked': False,
            'isQueuePaused': False, 'linkShortening': {'isEnabled': False},
            'timezone': 'Asia/Tokyo', 'postingSchedule': [
                {'day': day, 'paused': False, 'times': ['08:07', '12:17', '19:17']}
                for day in ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')]}
        return {'channel': channel, 'pendingPosts': [],
                'historyPosts': copy.deepcopy(self.posts_result)}


class ContextBufferFake(BufferFake):
    def __init__(self, job, marker):
        super().__init__(job)
        self.marker = marker
        self.contexts = []

    def set_call_context(self, context):
        saved = json.loads(self.marker.read_text())
        self.contexts.append(copy.deepcopy(context))
        if (saved.get('bufferRequests') != context.get('ordinal')
                or saved.get('phase') != context.get('phase')
                or saved.get('jobId') != context.get('jobId')
                or saved.get('approvalRequestId') != context.get('approvalRequestId')):
            raise AssertionError('context was not durably saved before hook')


class XFake:
    def __call__(self, action, payload):
        if action != 'threadread':
            raise ValueError('read only')
        token = 'https://t.co/article'
        return {'main': {'id': '111', 'authorId': ACCOUNT, 'text': '新しい記事を公開しました。',
                         'urls': [], 'mediaKeys': ['3_333'], 'replyTo': None},
                'replies': [{'id': '222', 'authorId': ACCOUNT, 'text': token,
                          'urls': [{'start': 0, 'end': len(token), 'url': token, 'expanded_url': URL}],
                          'mediaKeys': [], 'replyTo': '111'}],
                'media': [{'mediaKey': '3_333', 'type': 'photo',
                           'url': 'https://pbs.twimg.com/media/known.png'}]}


class BufferPublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'private'
        self.root.mkdir(mode=0o700)
        self.config = {'stateRoot': str(self.root), 'socialPostingEnabled': False,
                       'bufferPostingEnabled': True,
                       'slack': {'user_id': 'owner'}, 'buffer': {
                           'organizationId': ORG, 'channelId': CHANNEL,
                           'xAccountId': ACCOUNT, 'maxDuePolls': 2,
                           'duePollIntervalSeconds': 60, 'dedupLookbackDays': 30,
                           'maxBufferRequestsPerPost': 18, 'mutationRemainingFloor': 5}}
        self.job = approved_job()
        self.buffer = BufferFake(self.job)
        self.fetcher = Fetcher()
        self.publisher = BufferPublisher(self.config, {}, client=self.buffer,
                                         fetcher=self.fetcher, x_client=XFake())

    def tearDown(self):
        self.tmp.cleanup()

    def test_falsey_injected_client_never_falls_back_to_pat_api(self):
        class FalseyClient:
            def __bool__(self):
                return False

        client = FalseyClient()
        with patch('buffer_publisher.BufferAPI', side_effect=AssertionError('PAT fallback')):
            publisher = BufferPublisher(self.config, {}, client=client,
                                        fetcher=self.fetcher, x_client=XFake())
        self.assertIs(client, publisher.client)

    def _owner_receipt_call(self, failure=None):
        from buffer_owner_oauth_client import BufferOwnerOAuthClient
        from social_publisher import _atomic
        client = BufferOwnerOAuthClient()
        publisher = BufferPublisher(self.config, {}, client=client,
                                    fetcher=self.fetcher, x_client=XFake())
        state = {'jobId': 'article-' + 'a' * 24, 'revision': 'b' * 64,
                 'approvalRequestId': 'camp-' + 'c' * 24, 'phase': 'dedup',
                 'bufferRequests': 0, 'sharedRateLimits': []}
        marker = self.root / 'owner-receipt.json'
        _atomic(marker, state)

        def call(*_args):
            if failure is not None:
                client.last_receipt = None
                raise failure
            case = json.dumps([state['jobId'], state['revision'], state['approvalRequestId']],
                              separators=(',', ':')).encode()
            operation = ('camp-buffer:v1:' + hashlib.sha256(case).hexdigest()
                         + ':1:dedup:preflight')
            client.last_receipt = {
                'receiptId': 'owner-receipt-1', 'operationId': operation,
                'querySha256': 'd' * 64, 'observedAt': '2026-11-29T02:50:00Z',
                'physicalCalls': {'graphql': 1, 'oauthRefresh': 0, 'total': 1}}
            return {'verified': True}

        client.preflight = call
        return publisher, marker, state

    def test_owner_transport_redacted_receipt_is_durably_bound_to_ordinal(self):
        publisher, marker, state = self._owner_receipt_call()
        self.assertEqual({'verified': True},
                         publisher._buffer_call(marker, state, 'preflight', ORG, CHANNEL))
        saved = json.loads(marker.read_text())
        rows = saved['ownerTransportReceipts']
        self.assertEqual(1, len(rows))
        self.assertEqual({'ordinal': 1, 'phase': 'dedup', 'method': 'preflight',
                          'outcome': 'success', 'errorCode': None},
                         {key: rows[0][key] for key in
                          ('ordinal', 'phase', 'method', 'outcome', 'errorCode')})
        self.assertEqual('owner-receipt-1', rows[0]['receipt']['receiptId'])
        publisher._save_owner_transport_receipt(saved, copy.deepcopy(rows[0]))
        self.assertEqual(1, len(saved['ownerTransportReceipts']))
        saved['ownerTransportReceipts'].append(copy.deepcopy(rows[0]))
        with self.assertRaisesRegex(ValueError, 'buffer_owner_receipt_journal_invalid'):
            publisher._save_owner_transport_receipt(saved, copy.deepcopy(rows[0]))

    def test_owner_transport_success_without_receipt_is_unknown_and_holds(self):
        publisher, marker, state = self._owner_receipt_call()
        publisher.client.preflight = lambda *_args: {'verified': True}
        with self.assertRaisesRegex(ValueError, 'buffer_owner_receipt_missing'):
            publisher._buffer_call(marker, state, 'preflight', ORG, CHANNEL)
        row = json.loads(marker.read_text())['ownerTransportReceipts'][0]
        self.assertEqual('unknown', row['outcome'])
        self.assertEqual('buffer_owner_receipt_missing', row['errorCode'])
        self.assertIsNone(row['receipt'])

    def test_owner_transport_revalidates_every_saved_receipt_before_append(self):
        publisher, marker, state = self._owner_receipt_call()
        publisher._buffer_call(marker, state, 'preflight', ORG, CHANNEL)
        saved = json.loads(marker.read_text())
        mutations = {
            'operation': lambda row: row['receipt'].__setitem__('operationId', 'wrong'),
            'hash': lambda row: row['receipt'].__setitem__('querySha256', 'not-a-hash'),
            'physical_calls': lambda row: row['receipt']['physicalCalls'].__setitem__('graphql', True),
            'missing_success_receipt': lambda row: row.__setitem__('receipt', None),
        }
        for name, mutate in mutations.items():
            candidate = copy.deepcopy(saved)
            mutate(candidate['ownerTransportReceipts'][0])
            with self.subTest(name=name), self.assertRaisesRegex(
                    ValueError, 'buffer_owner_receipt_invalid'):
                publisher._save_owner_transport_receipt(
                    candidate, copy.deepcopy(saved['ownerTransportReceipts'][0]))

    def test_corrupt_saved_owner_receipt_blocks_before_counter_or_rpc(self):
        from social_publisher import _atomic
        mutations = {
            'operation': lambda row: row['receipt'].__setitem__('operationId', 'wrong'),
            'hash': lambda row: row['receipt'].__setitem__('querySha256', 'not-a-hash'),
            'physical_calls': lambda row: row['receipt']['physicalCalls'].__setitem__('graphql', True),
            'success_no_observation': lambda row: row['receipt'].__setitem__('observedAt', None),
            'success_zero_calls': lambda row: row['receipt'].__setitem__(
                'physicalCalls', {'graphql': 0, 'oauthRefresh': 0, 'total': 0}),
        }
        for name, mutate in mutations.items():
            publisher, marker, state = self._owner_receipt_call()
            publisher._buffer_call(marker, state, 'preflight', ORG, CHANNEL)
            corrupt = json.loads(marker.read_text())
            mutate(corrupt['ownerTransportReceipts'][0])
            _atomic(marker, corrupt)
            calls = []
            publisher.client.preflight = lambda *_args: calls.append(True)
            with self.subTest(name=name), self.assertRaisesRegex(
                    ValueError, 'buffer_owner_receipt_invalid'):
                publisher._buffer_call(marker, corrupt, 'preflight', ORG, CHANNEL)
            self.assertEqual([], calls)
            self.assertEqual(1, json.loads(marker.read_text())['bufferRequests'])

    def test_owner_transport_timeout_persists_unknown_without_raw_error(self):
        raw = 'raw stderr must not persist'
        publisher, marker, state = self._owner_receipt_call(TimeoutError(raw))
        with self.assertRaises(TimeoutError):
            publisher._buffer_call(marker, state, 'preflight', ORG, CHANNEL)
        text = marker.read_text()
        self.assertNotIn(raw, text)
        row = json.loads(text)['ownerTransportReceipts'][0]
        self.assertEqual('unknown', row['outcome'])
        self.assertIsNone(row['errorCode'])
        self.assertIsNone(row['receipt'])

    def marker(self):
        return self.root / 'buffer-publications' / (self.job['social']['revision'] + '.json')

    def schedule(self):
        return self.publisher.schedule_or_check(self.job, datetime(2026, 11, 16, 11, 0, tzinfo=JST))

    def legacy_policy(self):
        social = self.job['social']
        social['proposal']['wisePolicy'] = 'historical-policy'
        social['review']['wisePolicy'] = 'historical-policy'
        social['review'].pop('wiseScores', None)
        social['revision'] = fingerprint(social['proposal'])
        social['review']['fingerprint'] = social['revision']
        social['approval']['revision'] = social['revision']

    def test_optional_client_context_uses_schema_fields_after_durable_ordinal(self):
        self.job['id'] = 'article-' + 'a' * 24
        self.job['social']['approval']['request_id'] = 'camp-' + 'b' * 24
        marker = self.marker()
        client = ContextBufferFake(self.job, marker)
        publisher = BufferPublisher(self.config, {}, client=client,
                                    fetcher=self.fetcher, x_client=XFake())
        result = publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 11, 0, tzinfo=JST))
        self.assertEqual('scheduled', result['status'])
        self.assertEqual(list(range(1, len(client.contexts) + 1)),
                         [item['ordinal'] for item in client.contexts])
        self.assertEqual({'jobId', 'revision', 'approvalRequestId', 'phase', 'ordinal'},
                         set(client.contexts[0]))
        self.assertEqual(self.job['id'], client.contexts[0]['jobId'])
        self.assertEqual(self.job['social']['revision'], client.contexts[0]['revision'])
        self.assertEqual(self.job['social']['approval']['request_id'],
                         client.contexts[0]['approvalRequestId'])
        self.assertEqual('dedup', client.contexts[0]['phase'])
        state = json.loads(marker.read_text())
        self.assertEqual(len(client.contexts), state['bufferRequests'])
        self.assertEqual(self.job['id'], state['jobId'])
        self.assertEqual(self.job['social']['approval']['request_id'], state['approvalRequestId'])

    def test_client_without_context_hook_keeps_legacy_marker_shape(self):
        self.schedule()
        state = json.loads(self.marker().read_text())
        self.assertNotIn('jobId', state)
        self.assertNotIn('approvalRequestId', state)
        self.assertNotIn('ownerTransportReceipts', state)

    def test_legacy_scheduled_intent_allows_get_without_new_create_or_edit(self):
        self.legacy_policy()
        with patch('buffer_publisher.require_approved_social_review'):
            self.schedule()  # Synthetic historical intent created under its former policy.
        self.buffer.calls.clear()
        result = self.publisher.schedule_or_check(self.job, datetime(2026, 11, 16, 12, 0, tzinfo=JST))
        self.assertEqual('pending', result['status'])
        self.assertIn('post', [name for name, _ in self.buffer.calls])
        self.assertFalse({'create_post', 'edit_post'} & {name for name, _ in self.buffer.calls})
        state = json.loads(self.marker().read_text())
        self.assertEqual(self.job['social']['revision'], state['revision'])
        self.assertEqual('historical-policy', self.job['social']['proposal']['wisePolicy'])

    def test_legacy_draft_intent_allows_get_but_blocks_scheduling_patch(self):
        self.legacy_policy()
        with patch('buffer_publisher.require_approved_social_review'):
            self.schedule()
        self.buffer.status = 'draft'
        self.buffer.calls.clear()
        with self.assertRaisesRegex(ValueError, 'approved_social_policy_review_required'):
            self.publisher.schedule_or_check(self.job, datetime(2026, 11, 16, 12, 0, tzinfo=JST))
        self.assertIn('post', [name for name, _ in self.buffer.calls])
        self.assertFalse({'create_post', 'edit_post'} & {name for name, _ in self.buffer.calls})

    def test_legacy_new_approval_cannot_create_any_remote_intent(self):
        self.legacy_policy()
        with self.assertRaisesRegex(ValueError, 'approved_social_policy_review_required'):
            self.schedule()
        self.assertEqual([], self.buffer.calls)
        self.assertFalse(self.marker().exists())

    def test_fixed_legacy_policy_schedules_exact_owner_approved_revision_without_mutation(self):
        from social_policy_compat import LEGACY_APPROVED_SOCIAL_POLICY_ID
        social = self.job['social']
        social['proposal']['wisePolicy'] = LEGACY_APPROVED_SOCIAL_POLICY_ID
        social['review']['wisePolicy'] = LEGACY_APPROVED_SOCIAL_POLICY_ID
        social['revision'] = fingerprint(social['proposal'])
        social['review']['fingerprint'] = social['revision']
        social['approval']['revision'] = social['revision']
        before = copy.deepcopy(self.job)
        self.assertEqual('scheduled', self.schedule()['status'])
        self.assertEqual(before, self.job)

    def test_draft_exact_readback_then_minimal_add_to_queue(self):
        result = self.schedule()
        self.assertEqual(result['status'], 'scheduled')
        self.assertEqual(result['dueAt'], DUE)
        actions = [action for action, _ in self.buffer.calls]
        self.assertEqual(actions, ['preflight', 'posts', 'create_post', 'post', 'edit_post', 'post'])
        created = next(value for action, value in self.buffer.calls if action == 'create_post')
        self.assertTrue(created['saveToDraft'])
        self.assertTrue(created['aiAssisted'])
        self.assertFalse(created['metadata']['twitter']['isAiGenerated'])
        self.assertEqual(created['mode'], 'addToQueue')
        self.assertEqual(created['metadata']['twitter']['thread'][1]['text'], URL)
        edited = next(value for action, value in self.buffer.calls if action == 'edit_post')
        self.assertEqual(edited, {'id': 'buffer-1', 'mode': 'addToQueue', 'saveToDraft': False,
                                  'schedulingType': 'automatic', 'source': 'camp-editorial-slack'})
        self.assertFalse({'text', 'assets', 'metadata', 'dueAt'} & set(edited))
        state = json.loads(self.marker().read_text())
        self.assertEqual(state['phase'], 'scheduled')
        self.assertEqual(state['imageBindings'][0]['sha256'], hashlib.sha256(PNG).hexdigest())
        self.assertEqual(self.marker().stat().st_mode & 0o777, 0o600)

    def test_unknown_create_is_never_retried(self):
        self.buffer.fail = 'create_post'
        self.assertEqual(self.schedule()['reason'], 'buffer_create_result_unknown')
        first = [action for action, _ in self.buffer.calls].count('create_post')
        self.assertEqual(self.schedule()['reason'], 'buffer_effect_result_unknown')
        self.assertEqual([action for action, _ in self.buffer.calls].count('create_post'), first)

    def test_unknown_schedule_is_never_retried(self):
        self.buffer.fail = 'edit_post'
        self.assertEqual(self.schedule()['reason'], 'buffer_schedule_result_unknown')
        first = [action for action, _ in self.buffer.calls].count('edit_post')
        self.assertEqual(self.schedule()['reason'], 'buffer_effect_result_unknown')
        self.assertEqual([action for action, _ in self.buffer.calls].count('edit_post'), first)

    def test_changed_image_blocks_before_create(self):
        self.fetcher.body = PNG + b'changed'
        with self.assertRaisesRegex(ValueError, 'social_image_fetch_failed'):
            self.schedule()
        self.assertNotIn('create_post', [action for action, _ in self.buffer.calls])

    def test_mutable_social_card_url_blocks_before_any_buffer_call(self):
        mutable = 'https://maker.example.com/latest/card.png'
        manifest = self.job['bundle']['article']['generationMeta']['socialCard']
        for item in (self.job['social']['proposal']['images'][0],
                     self.job['bundle']['images'][0], manifest):
            item['url'] = mutable
            item['finalUrl'] = mutable
        self.job['revision'] = fingerprint(self.job['bundle'])
        self.job['publication']['revision'] = self.job['revision']
        self.job['publication']['readback']['fingerprint'] = self.job['revision']
        self.job['social']['revision'] = fingerprint(self.job['social']['proposal'])
        self.job['social']['review']['fingerprint'] = self.job['social']['revision']
        self.job['social']['approval']['revision'] = self.job['social']['revision']
        with self.assertRaisesRegex(ValueError, 'social_card_immutable_binding_invalid'):
            self.schedule()
        self.assertEqual(self.buffer.calls, [])

    def test_draft_readback_mismatch_blocks_schedule(self):
        original = self.buffer._post
        self.buffer._post = lambda status=None: dict(original(status), text='changed')
        with self.assertRaisesRegex(ValueError, 'buffer_draft_readback_mismatch'):
            self.schedule()
        self.assertNotIn('edit_post', [action for action, _ in self.buffer.calls])

    def test_existing_exact_draft_is_held_and_never_adopted(self):
        self.buffer.posts_result = [self.buffer._post('draft')]
        self.assertEqual(self.schedule()['reason'], 'buffer_duplicate_post_hold')
        calls = len(self.buffer.calls)
        self.assertEqual(self.schedule()['reason'], 'buffer_duplicate_post_hold')
        self.assertEqual(len(self.buffer.calls), calls)
        self.assertNotIn('create_post', [action for action, _ in self.buffer.calls])
        self.assertNotIn('edit_post', [action for action, _ in self.buffer.calls])

    def _guarded_pending(self, pending):
        self.publisher.settings['dailyRootLimit'] = 3
        self.publisher.clock = lambda: datetime(2026, 11, 16, 11, 0, tzinfo=JST)
        binding = {'organizationId': ORG, 'channelId': CHANNEL, 'xAccountId': ACCOUNT}
        fence = self.root / 'buffer-publications' / ('account-' + ACCOUNT + '.cross-route.json')
        fence.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fence.write_text(json.dumps({'version': 1, 'binding': binding, 'entries': []}) + '\n')
        fence.chmod(0o600)

        original_preflight = self.buffer.preflight
        def preflight(*args):
            value = original_preflight(*args)
            value.update(timezone='Asia/Tokyo', postingSchedule=[
                {'day': day, 'paused': False, 'times': ['08:07', '12:17', '19:17']}
                for day in ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')])
            return value
        self.buffer.preflight = preflight
        self.buffer.pending_posts = lambda *_: (
            self.buffer.calls.append(('pending_posts', None)) or copy.deepcopy(pending))
        self.publisher.x_client = lambda action, payload: (
            {'userId': ACCOUNT} if action == 'preflight' else
            {**payload, 'complete': True, 'roots': []})
        original_post = self.buffer._post
        def scheduled_post(status=None):
            value = original_post(status)
            if value['status'] != 'draft':
                value['dueAt'] = '2026-11-16T03:17:00Z'
            return value
        self.buffer._post = scheduled_post

    def test_guarded_pending_duplicate_holds_without_history_posts_call(self):
        self._guarded_pending([self.buffer._post('draft')])

        result = self.schedule()

        self.assertEqual('buffer_duplicate_post_hold', result['reason'])
        actions = [action for action, _ in self.buffer.calls]
        self.assertEqual(1, actions.count('pending_posts'))
        self.assertNotIn('posts', actions)
        self.assertFalse({'create_post', 'edit_post'} & set(actions))

    def test_guarded_future_scheduled_duplicate_holds_without_history_call(self):
        duplicate = self.buffer._post('scheduled')
        duplicate['dueAt'] = '2026-11-16T10:17:00Z'
        self._guarded_pending([duplicate])

        result = self.schedule()

        self.assertEqual('buffer_duplicate_post_hold', result['reason'])
        actions = [action for action, _ in self.buffer.calls]
        self.assertEqual(1, actions.count('pending_posts'))
        self.assertNotIn('posts', actions)
        self.assertFalse({'create_post', 'edit_post'} & set(actions))

    def test_guarded_pending_nonduplicate_keeps_history_and_fresh_postwrite_read(self):
        other = self.buffer._post('draft')
        other['text'] = '別の記事です。'
        other['metadata']['thread'] = [
            {'text': '別の記事です。', 'assets': other['assets']},
            {'text': 'https://example.com/other', 'assets': []}]
        self._guarded_pending([other])

        result = self.schedule()

        self.assertEqual('scheduled', result['status'])
        actions = [action for action, _ in self.buffer.calls]
        self.assertEqual(1, actions.count('posts'))
        self.assertEqual(2, actions.count('pending_posts'))
        self.assertEqual(1, actions.count('create_post'))
        self.assertEqual(1, actions.count('edit_post'))

    def test_opt_in_new_marker_uses_one_initial_snapshot_and_fresh_postwrite_pending(self):
        self.config['buffer']['initialSnapshotEnabled'] = True
        client = InitialSnapshotBufferFake(self.job)
        publisher = BufferPublisher(self.config, {}, client=client,
                                    fetcher=self.fetcher, x_client=XFake())
        self.buffer = client
        self.publisher = publisher
        self._guarded_pending([])

        result = self.schedule()

        self.assertEqual('scheduled', result['status'])
        actions = [action for action, _ in client.calls]
        self.assertEqual(1, actions.count('initial_snapshot'))
        self.assertNotIn('preflight', actions)
        self.assertNotIn('posts', actions)
        self.assertEqual(1, actions.count('pending_posts'))
        self.assertEqual('initial_snapshot_v1',
                         json.loads(self.marker().read_text())['initialReadMode'])

    def test_opt_in_invalid_lookback_stops_before_marker_ordinal_or_api(self):
        for lookback in (29, 31, True):
            with self.subTest(lookback=lookback):
                self.config['buffer'].update(initialSnapshotEnabled=True,
                                             dailyRootLimit=3,
                                             dedupLookbackDays=lookback)
                client = InitialSnapshotBufferFake(self.job)
                publisher = BufferPublisher(self.config, {}, client=client,
                                            fetcher=self.fetcher, x_client=XFake())
                with self.assertRaisesRegex(
                        ValueError, 'buffer_initial_snapshot_configuration_invalid'):
                    publisher.schedule_or_check(
                        self.job, datetime(2026, 11, 16, 11, 0, tzinfo=JST))
                self.assertFalse(self.marker().exists())
                self.assertEqual([], client.calls)

    def test_opt_in_does_not_upgrade_existing_legacy_marker(self):
        marker = self.marker()
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        proposal = self.job['social']['proposal']
        binding = {'organizationId': ORG, 'channelId': CHANNEL, 'xAccountId': ACCOUNT}
        self.publisher._state(marker, self.job['social']['revision'], proposal, binding)
        self.config['buffer']['initialSnapshotEnabled'] = True
        client = InitialSnapshotBufferFake(self.job)
        self.publisher.client = client

        self.schedule()

        actions = [action for action, _ in client.calls]
        self.assertIn('preflight', actions)
        self.assertIn('posts', actions)
        self.assertNotIn('initial_snapshot', actions)
        self.assertNotIn('initialReadMode', json.loads(marker.read_text()))

    def test_snapshot_deferred_prefix_rejects_mixed_read_methods(self):
        state = {'initialReadMode': 'initial_snapshot_v1', 'phase': 'deferred',
                 'postId': None, 'pending': None, 'dueAt': None,
                 'scheduleOperation': None, 'scheduleAttempt': 1,
                 'ownerTransportReceipts': [
                     {'ordinal': 1, 'phase': 'dedup', 'method': 'preflight',
                      'outcome': 'success', 'errorCode': None, 'receipt': {}}]}

        with self.assertRaisesRegex(ValueError,
                                    'buffer_initial_snapshot_prefix_invalid'):
            self.publisher._validate_initial_snapshot_prefix(state)

    def test_snapshot_mode_deferred_continues_with_fresh_snapshot_only(self):
        from social_publisher import _atomic
        self.config['buffer']['initialSnapshotEnabled'] = True
        client = InitialSnapshotBufferFake(self.job)
        self.buffer = client
        self.publisher = BufferPublisher(self.config, {}, client=client,
                                         fetcher=self.fetcher, x_client=XFake())
        self._guarded_pending([])
        marker = self.marker()
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        binding = {'organizationId': ORG, 'channelId': CHANNEL, 'xAccountId': ACCOUNT}
        state, _ = self.publisher._state(
            marker, self.job['social']['revision'], self.job['social']['proposal'], binding)
        self.publisher._defer(
            marker, state, 'buffer_daily_guard_budget_hold',
            next_eligible=datetime(2026, 11, 16, 1, 0, tzinfo=JST))

        result = self.schedule()

        self.assertEqual('scheduled', result['status'])
        actions = [action for action, _ in client.calls]
        self.assertEqual(1, actions.count('initial_snapshot'))
        self.assertNotIn('preflight', actions)
        self.assertNotIn('posts', actions)

    def test_unknown_initial_read_mode_holds_before_buffer_call(self):
        from social_publisher import _atomic
        marker = self.marker()
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        binding = {'organizationId': ORG, 'channelId': CHANNEL, 'xAccountId': ACCOUNT}
        state, _ = self.publisher._state(
            marker, self.job['social']['revision'], self.job['social']['proposal'], binding)
        state['initialReadMode'] = 'foreign-mode'
        _atomic(marker, state)

        with self.assertRaisesRegex(ValueError, 'buffer_initial_read_mode_invalid'):
            self.schedule()

        self.assertEqual([], self.buffer.calls)

    def test_guarded_invalid_pending_snapshot_holds_before_history_or_mutation(self):
        invalid = self.buffer._post('draft')
        invalid['channelId'] = 'other-channel'
        self._guarded_pending([invalid])

        result = self.schedule()

        self.assertEqual('buffer_daily_capacity_unverified', result['reason'])
        actions = [action for action, _ in self.buffer.calls]
        self.assertEqual(1, actions.count('pending_posts'))
        self.assertNotIn('posts', actions)
        self.assertFalse({'create_post', 'edit_post'} & set(actions))

    def test_article_url_match_from_other_automation_is_held(self):
        other = self.buffer._post('scheduled')
        other['text'] = 'different text'
        other['metadata']['thread'][0]['text'] = 'different text'
        self.buffer.posts_result = [other]
        self.assertEqual(self.schedule()['reason'], 'buffer_duplicate_post_hold')

    def test_article_url_in_other_automation_main_text_is_held(self):
        other = self.buffer._post('scheduled')
        other['text'] = '別の自動化による公開です: ' + URL + '。'
        other['metadata']['thread'] = [{'text': '別内容', 'assets': []}]
        self.buffer.posts_result = [other]
        self.assertEqual(self.schedule()['reason'], 'buffer_duplicate_post_hold')
        self.assertNotIn('create_post', [action for action, _ in self.buffer.calls])

    def test_social_scheduled_stage_can_poll_own_marker(self):
        self.schedule()
        self.job['stage'] = 'social_scheduled'
        result = self.publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 11, 30, tzinfo=JST))
        self.assertEqual(result['status'], 'pending')

    def test_before_due_returns_pending_without_x_read(self):
        self.schedule()
        state = json.loads(self.marker().read_text())
        state['initialReadMode'] = 'initial_snapshot_v1'
        from social_publisher import _atomic
        _atomic(self.marker(), state)
        self.buffer.initial_snapshot_capability = lambda: False
        calls = copy.deepcopy(self.buffer.calls)
        result = self.publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 11, 30, tzinfo=JST))
        self.assertEqual(result['status'], 'pending')
        self.assertFalse(result['verified'])
        self.assertEqual(calls, self.buffer.calls)

    def test_known_rollback_deferred_state_requires_exact_draft_identity(self):
        from buffer_publisher import known_rollback_deferred
        revision = 'a' * 64
        post = {'id': 'buffer-1', 'status': 'draft'}
        state = {'revision': revision, 'phase': 'deferred', 'pending': None,
                 'dueAt': None, 'postId': 'buffer-1',
                 'scheduleOperation': 'camp:schedule:' + revision,
                 'scheduleAttempt': 2, 'rollbackReadback': post,
                 'result': {'status': 'deferred', 'verified': False,
                            'fingerprint': revision, 'bufferPostId': 'buffer-1',
                            'dueAt': None, 'bufferStatus': 'draft',
                            'reason': 'buffer_daily_root_limit',
                            'nextEligibleAt': '2026-11-17T00:00:00+09:00'}}
        self.assertTrue(known_rollback_deferred(state))
        changed = copy.deepcopy(state)
        changed['rollbackReadback']['id'] = 'other'
        self.assertFalse(known_rollback_deferred(changed))

    def test_unknown_or_pending_rollback_is_never_known_success(self):
        from buffer_publisher import known_rollback_deferred
        revision = 'b' * 64
        state = {'revision': revision, 'phase': 'deferred',
                 'pending': {'action': 'saveToDraft'}, 'dueAt': None,
                 'postId': 'buffer-1', 'scheduleOperation': 'camp:schedule:' + revision,
                 'scheduleAttempt': 2,
                 'rollbackReadback': {'id': 'buffer-1', 'status': 'draft'},
                 'result': {'status': 'deferred', 'verified': False,
                            'fingerprint': revision, 'bufferPostId': 'buffer-1',
                            'dueAt': None, 'bufferStatus': 'draft',
                            'reason': 'buffer_daily_root_limit'}}
        self.assertFalse(known_rollback_deferred(state))

    def test_sent_requires_x_readback_for_verified(self):
        self.schedule()
        self.buffer.status = 'sent'
        self.buffer.external = 'https://x.com/camp/status/111'
        result = self.publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 12, 1, tzinfo=JST))
        self.assertEqual((result['status'], result['verified']), ('verified', True))
        self.assertEqual((result['mainId'], result['replyId']), ('111', '222'))

    def test_actual_buffer_publisher_evidence_records_in_real_ledger(self):
        scheduled = self.schedule()
        self.buffer.status = 'sent'
        self.buffer.external = 'https://x.com/camp/status/111'
        self.fetcher.x_body = PNG + b'non-pixel-metadata'
        evidence = self.publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 12, 1, tzinfo=JST))
        self.assertTrue(evidence['verified'])
        self.assertEqual(evidence['readback']['media']['items'][0]['identity']['kind'],
                         'decoded_rgba_sha256')

        stored = copy.deepcopy(self.job)
        stored['id'] = 'buffer-e2e'
        stored['stage'] = 'social_scheduled'
        stored['social']['bufferSchedule'] = {
            'fingerprint': stored['social']['revision'],
            'bufferPostId': scheduled['bufferPostId'], 'dueAt': scheduled['dueAt'],
            'status': 'scheduled', 'verified': False, 'duePolls': 0,
            'nextCheckAt': scheduled['dueAt']}
        ledger = Ledger(self.root, 'owner')
        with sqlite3.connect(ledger.db_path) as db:
            db.execute('INSERT INTO jobs VALUES (?,?)', (stored['id'], canonical(stored)))

        tampered = copy.deepcopy(evidence)
        tampered['readback']['media']['items'][0]['identity'] = {
            'kind': 'decoded_rgba_sha256',
            'approvedSha256': stored['social']['proposal']['images'][0]['sha256'],
            'pixelSha256': 'not-a-digest', 'width': 1, 'height': 1}
        with self.assertRaisesRegex(ValueError, 'Buffer X media identity'):
            ledger.record_buffer_social_publication(
                stored['id'], stored['social']['revision'], tampered)

        posted = ledger.record_buffer_social_publication(
            stored['id'], stored['social']['revision'], evidence)
        self.assertEqual(posted['stage'], 'social_posted')
        self.assertEqual(posted['social']['publication'], evidence | {
            'at': posted['social']['publication']['at'],
            'mainUrl': 'https://x.com/i/web/status/111',
            'replyUrl': 'https://x.com/i/web/status/222'})

    def test_buffer_sent_without_x_reader_is_explicitly_unverified(self):
        self.schedule()
        self.buffer.status = 'sent'
        self.buffer.external = 'https://x.com/camp/status/111'
        publisher = BufferPublisher(self.config, {}, client=self.buffer, fetcher=self.fetcher)
        result = publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 12, 1, tzinfo=JST))
        self.assertEqual((result['status'], result['verified'], result['reason']),
                         ('unverified', False, 'x_readback_unavailable'))

    def test_x_reencoded_identical_pixels_are_verified_but_changed_pixels_are_not(self):
        self.schedule()
        self.buffer.status = 'sent'
        self.buffer.external = 'https://x.com/camp/status/111'
        self.fetcher.x_body = PNG + b'non-pixel-metadata'
        same = self.publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 12, 1, tzinfo=JST))
        self.assertTrue(same['verified'])
        self.assertEqual(same['readback']['media']['items'][0]['identity']['kind'],
                         'decoded_rgba_sha256')

        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'private'
        self.root.mkdir(mode=0o700)
        self.config['stateRoot'] = str(self.root)
        self.buffer = BufferFake(self.job)
        self.publisher = BufferPublisher(self.config, {}, client=self.buffer,
                                         fetcher=self.fetcher, x_client=XFake())
        self.schedule()
        self.buffer.status = 'sent'
        self.buffer.external = 'https://x.com/camp/status/111'
        self.fetcher.x_body = b'not-an-image'
        changed = self.publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 12, 1, tzinfo=JST))
        self.assertFalse(changed['verified'])
        self.assertEqual(changed['reason'], 'x_media_pixels_mismatch')
        self.assertEqual(changed['mainId'], '111')
        self.assertEqual(changed['replyCandidateIds'], ['222'])
        self.assertTrue(changed['mainObservationVerified'])

    def test_sent_exact_main_and_reply_terminalizes_fence_despite_media_quality_failure(self):
        operation = 'camp:schedule:' + self.job['social']['revision']
        binding = {'organizationId': ORG, 'channelId': CHANNEL, 'xAccountId': ACCOUNT}
        fence_path = self.root / 'buffer-publications' / ('account-' + ACCOUNT + '.cross-route.json')
        fence_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fence_path.write_text(json.dumps({'version': 1, 'binding': binding, 'entries': []}) + '\n')
        fence_path.chmod(0o600)
        fence = AccountFence(fence_path, binding)
        fence.intent({'operationId': operation, 'route': 'camp', 'account': 'camp_gear_lab',
                      'channelId': CHANNEL, 'parentCount': 1, 'dueAt': None,
                      'requestHash': 'a' * 64})
        fence.accept(operation, 'buffer-1', DUE)
        marker = self.root / 'buffer-publications' / 'poll-fixture.json'
        state = {'revision': self.job['social']['revision'], 'scheduleOperation': operation}
        post = self.buffer._post(status='sent')
        post.update(externalLink='https://x.com/camp/status/111',
                    sentAt='2026-11-16T03:00:03Z')
        self.fetcher.x_body = b'not-an-image'
        result = self.publisher._poll_sent(
            marker, state, post, self.job['social']['proposal'],
            datetime.fromisoformat(DUE.replace('Z', '+00:00')), binding,
            datetime(2026, 11, 16, 12, 1, tzinfo=JST), fence=fence)
        self.assertEqual((False, True, 'x_media_pixels_mismatch'),
                         (result['verified'], result['mainObservationVerified'], result['reason']))
        self.assertEqual('unverified', json.loads(marker.read_text())['phase'])
        entry = fence.load()['entries'][0]
        self.assertEqual(('terminal_buffer_reported_sent', '111'),
                         (entry['phase'], entry['reportedPostId']))

    def test_invalid_main_reply_or_thread_fetch_never_reports_sent(self):
        valid = XFake()("threadread", {"id": "111"})
        cases = [
            lambda *_: {**copy.deepcopy(valid),
                        'main': {**copy.deepcopy(valid['main']), 'authorId': 'other'}},
            lambda *_: {**copy.deepcopy(valid), 'replies': []},
            lambda *_: (_ for _ in ()).throw(OSError('read failed')),
        ]
        post = self.buffer._post(status='sent')
        post.update(externalLink='https://x.com/camp/status/111',
                    sentAt='2026-11-16T03:00:03Z')
        binding = {'organizationId': ORG, 'channelId': CHANNEL, 'xAccountId': ACCOUNT}
        (self.root / 'buffer-publications').mkdir(mode=0o700, parents=True, exist_ok=True)
        for index, reader in enumerate(cases):
            with self.subTest(index=index):
                self.publisher.x_client = reader
                fence = Mock()
                marker = self.root / 'buffer-publications' / ('invalid-' + str(index) + '.json')
                result = self.publisher._poll_sent(
                    marker, {'revision': self.job['social']['revision']}, post,
                    self.job['social']['proposal'],
                    datetime.fromisoformat(DUE.replace('Z', '+00:00')), binding,
                    datetime(2026, 11, 16, 12, 1, tzinfo=JST), fence=fence)
                self.assertFalse(result.get('mainObservationVerified', False))
                fence.reported_sent.assert_not_called()

    def test_day_roots_counts_reported_sent_terminal_from_native_root(self):
        binding = {'organizationId': ORG, 'channelId': CHANNEL, 'xAccountId': ACCOUNT}
        path = self.root / 'buffer-publications' / ('account-' + ACCOUNT + '.cross-route.json')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_text(json.dumps({'version': 1, 'binding': binding, 'entries': []}) + '\n')
        path.chmod(0o600)
        fence = AccountFence(path, binding)
        operation = 'camp:schedule:' + self.job['social']['revision']
        fence.intent({'operationId': operation, 'route': 'camp', 'account': 'camp_gear_lab',
                      'channelId': CHANNEL, 'parentCount': 1, 'dueAt': None,
                      'requestHash': 'a' * 64})
        fence.accept(operation, 'buffer-1', DUE)
        fence.reported_sent(operation, 'buffer-1', '111', '2026-11-16T02:00:00Z',
                            'https://x.com/camp/status/111')
        now = datetime(2026, 11, 16, 12, 1, tzinfo=JST)

        def x_reader(action, payload):
            if action == 'preflight':
                return {'userId': ACCOUNT}
            self.assertEqual('dayroots', action)
            return {**payload, 'complete': True,
                    'roots': [{'id': '111', 'createdAt': '2026-11-16T02:00:00Z'}]}

        self.publisher.x_client = x_reader
        with patch.object(self.publisher, '_buffer_call', return_value=[]):
            count, observed, _ = self.publisher._day_roots(
                self.root / 'day-root-marker.json', {}, binding, now.date(), now,
                fence=fence)
        self.assertEqual(1, count)
        self.assertIn(datetime(2026, 11, 16, 11, tzinfo=JST), observed)

    def test_x_jpeg_encoding_reproduction_is_exact_and_rejects_wrong_image(self):
        from PIL import Image

        source_image = Image.new('RGB', (16, 16))
        source_image.putdata([
            ((x * 17 + y * 3) % 256, (x * 7 + y * 19) % 256, (x * 13 + y * 11) % 256)
            for y in range(16) for x in range(16)])
        source_file, native_file = BytesIO(), BytesIO()
        source_image.save(source_file, format='PNG')
        source_image.save(native_file, format='JPEG', quality=83, subsampling=2)
        source, native = source_file.getvalue(), native_file.getvalue()
        approved = {'url': IMAGE_URL, 'finalUrl': IMAGE_URL, 'contentType': 'image/png',
                    'sha256': hashlib.sha256(source).hexdigest(), 'size': len(source),
                    'verified': True, 'role': 'social-card'}
        self.fetcher.body, self.fetcher.x_body = source, native
        items = self.publisher._verify_x_media([
            {'mediaKey': '3_333', 'type': 'photo',
             'url': 'https://pbs.twimg.com/media/native.jpg'}], {'images': [approved]})
        identity = items[0]['identity']
        self.assertEqual(identity['kind'], 'jpeg_encoding_reproduced')
        self.assertEqual(identity['subsampling'], 2)
        self.assertRegex(identity['quantizationSha256'], r'^[a-f0-9]{64}$')

        wrong = Image.new('RGB', (16, 16), (255, 0, 0))
        wrong_file = BytesIO()
        wrong.save(wrong_file, format='JPEG', quality=83, subsampling=2)
        self.fetcher.x_body = wrong_file.getvalue()
        with self.assertRaisesRegex(ValueError, 'x_media_pixels_mismatch'):
            self.publisher._verify_x_media([
                {'mediaKey': '3_333', 'type': 'photo',
                 'url': 'https://pbs.twimg.com/media/wrong.jpg'}], {'images': [approved]})

    def test_per_post_buffer_request_budget_stops_before_next_call(self):
        self.publisher.settings['maxBufferRequestsPerPost'] = 6
        self.schedule()
        self.job['stage'] = 'social_scheduled'
        calls = len(self.buffer.calls)
        with self.assertRaisesRegex(ValueError, 'buffer_request_budget_exhausted'):
            self.publisher.schedule_or_check(
                self.job, datetime(2026, 11, 16, 12, 1, tzinfo=JST))
        self.assertEqual(len(self.buffer.calls), calls)

    def test_disabled_and_binding_mismatch_fail_before_mutation(self):
        disabled = copy.deepcopy(self.config)
        disabled['bufferPostingEnabled'] = False
        with self.assertRaisesRegex(ValueError, 'buffer_posting_disabled'):
            BufferPublisher(disabled, {}, client=self.buffer, fetcher=self.fetcher).publish(self.job)
        changed = copy.deepcopy(self.job)
        changed['social']['proposal']['buffer']['channelId'] = 'other'
        changed['social']['revision'] = fingerprint(changed['social']['proposal'])
        changed['social']['review']['fingerprint'] = changed['social']['revision']
        changed['social']['approval']['revision'] = changed['social']['revision']
        with self.assertRaisesRegex(ValueError, 'buffer_proposal_binding_mismatch'):
            self.publisher.publish(changed)
        self.assertNotIn('create_post', [action for action, _ in self.buffer.calls])

    def test_social_scheduled_without_owned_marker_never_calls_buffer(self):
        self.job['stage'] = 'social_scheduled'
        with self.assertRaisesRegex(ValueError, 'buffer_schedule_marker_required'):
            self.publisher.schedule_or_check(
                self.job, datetime(2026, 11, 16, 12, 1, tzinfo=JST))
        self.assertEqual(self.buffer.calls, [])

    def test_due_read_failures_consume_bounded_attempts_before_api(self):
        self.schedule()
        self.job['stage'] = 'social_scheduled'
        self.buffer.fail = 'post'
        for minute in (1, 2):
            with self.assertRaises(TimeoutError):
                self.publisher.schedule_or_check(
                    self.job, datetime(2026, 11, 16, 12, minute, tzinfo=JST))
        calls = [action for action, _ in self.buffer.calls].count('post')
        result = self.publisher.schedule_or_check(
            self.job, datetime(2026, 11, 16, 12, 3, tzinfo=JST))
        self.assertEqual(result['reason'], 'buffer_due_poll_exhausted')
        self.assertEqual([action for action, _ in self.buffer.calls].count('post'), calls)

    def test_link_shortening_blocks_before_dedup_or_create(self):
        original = self.buffer.preflight
        self.buffer.preflight = lambda organization_id, channel_id: dict(
            original(organization_id, channel_id), linkShortening={'isEnabled': True})
        with self.assertRaisesRegex(ValueError, 'buffer_link_shortening_must_be_disabled'):
            self.schedule()
        self.assertNotIn('posts', [action for action, _ in self.buffer.calls])
        self.assertNotIn('create_post', [action for action, _ in self.buffer.calls])

    def test_low_shared_quota_is_terminal_before_mutation(self):
        self.buffer.rate_limits[-1]['remaining'] = 5
        result = self.schedule()
        self.assertEqual(result['reason'], 'buffer_mutation_quota_hold')
        calls = len(self.buffer.calls)
        self.assertNotIn('create_post', [action for action, _ in self.buffer.calls])
        self.assertEqual(self.schedule()['reason'], 'buffer_mutation_quota_hold')
        self.assertEqual(len(self.buffer.calls), calls)


if __name__ == '__main__':
    unittest.main()
