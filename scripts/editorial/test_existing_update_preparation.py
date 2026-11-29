"""Offline routine existing-improvement preparation contracts."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from existing_update_preparation import (prepare_existing_update,
                                         prepare_existing_update_recovery,
                                         prepare_existing_improvement_supersession,
                                         apply_existing_improvement_supersession,
                                         public_revision_reference,
                                         SourceVerificationError,
                                         _safe_source_diagnostics,
                                         _source_failure)
from ledger import Ledger, canonical, fingerprint
from model_budget import ModelBudget
from page_intent import project_page_intent
from revisions import validated_context

JST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 28, 9, tzinfo=JST)


def article(status='published'):
    return {'id': 'article-024', 'slug': 'firepit-beginner-guide',
            'title': '焚き火台の選び方', 'categoryId': 'firepit',
            'content': '公開済みの本文です。', 'excerpt': '既存記事',
            'productIds': ['product-1'], 'status': status,
            'createdAt': '2026-01-01T00:00:00+09:00',
            'updatedAt': '2026-10-01T00:00:00+09:00',
            'publishedAt': '2026-01-02T00:00:00+09:00'}


def product():
    return {'id': 'product-1', 'name': 'Verified firepit',
            'categoryId': 'firepit', 'updatedAt': '2026-11-20T00:00:00+09:00'}


def opportunity(url='https://camp-gear-lab.com/articles/firepit-beginner-guide'):
    return {'action': 'improve_existing', 'url': url,
            'reason': '表示実績と平均掲載順位を根拠に既存記事の見出し・内容を確認',
            'gsc': {'clicks': 4.0, 'impressions': 100.0, 'ctr': .04,
                    'position': 8.0, 'metricScope': 'page'},
            'ga4': {'path': '/articles/firepit-beginner-guide', 'sessions': 20.0,
                    'engagedSessions': 15.0, 'keyEvents': 1.0,
                    'sourcePeriod': {'startDate': '2026-10-20',
                                     'endDate': '2026-11-16',
                                     'dateBasis': 'Asia/Tokyo'}},
            'cannibalizationCheck': 'required', 'publication': 'manual_review'}


def analytics(target=None):
    target = target or opportunity()
    pages = [
        {'url': 'https://camp-gear-lab.com/articles/winner-one', 'clicks': 30.0,
         'impressions': 80.0, 'ctr': .3, 'position': 1.0},
        {'url': 'https://camp-gear-lab.com/articles/winner-two', 'clicks': 20.0,
         'impressions': 80.0, 'ctr': .2, 'position': 2.0},
        {'url': 'https://camp-gear-lab.com/articles/winner-three', 'clicks': 10.0,
         'impressions': 80.0, 'ctr': .1, 'position': 4.0},
        {'url': target['url'], 'clicks': target['gsc']['clicks'],
         'impressions': target['gsc']['impressions'], 'ctr': target['gsc']['ctr'],
         'position': target['gsc']['position']},
    ]
    dates = {'startDate': '2026-10-20', 'endDate': '2026-11-16'}
    return {'schemaVersion': 1, 'status': 'ok', 'collectedAt': NOW.isoformat(),
            'evidence': {
                'current': {**dates, 'dateBasis': 'America/Los_Angeles',
                            'status': 'ok', 'siteUrl': 'https://camp-gear-lab.com/',
                            'country': 'jpn', 'searchType': 'web',
                            'pages': pages, 'candidates': []},
                'previous': None,
                'ga4': {**dates, 'dateBasis': 'Asia/Tokyo',
                        'status': 'ok', 'landingPages': [],
                        'coverageVerified': True}},
            'opportunities': [target], 'uncertainty': [],
            'provenance': {'source': 'Google collector snapshot',
                           'operationTimezone': 'Asia/Tokyo'}}


class CatalogFake:
    def __init__(self, now=NOW, failure=None):
        self.now, self.failure = now, failure
        self.gather_revision = Mock(side_effect=self._gather)

    def _gather(self, theme, live, binding):
        if self.failure:
            raise self.failure
        pid = theme['productIds'][0]
        return {'blocked': False, 'productIds': [pid],
                'checks': {'facts': True, 'images': True, 'affiliate': True},
                'evidence': {'products': [{
                    'productId': pid, 'facts': True, 'images': True,
                    'affiliate': True, 'checkedAt': self.now.isoformat()}]},
                'products': copy.deepcopy(binding['candidateProducts']),
                'references': [], 'images': []}


class ExistingUpdatePreparationTests(unittest.TestCase):
    def test_public_reference_is_bounded_and_never_becomes_source_evidence(self):
        base = article()
        before = copy.deepcopy(base)
        value = public_revision_reference(base)
        self.assertFalse(value['isFactualEvidence'])
        self.assertEqual(base['content'], value['article']['content'])
        self.assertEqual(fingerprint(base), value['baseArticleHash'])
        self.assertEqual(fingerprint(value['article']), value['referenceHash'])
        self.assertEqual(before, base)
        self.assertNotIn('generationMeta', value['article'])

    def test_draft_or_oversized_public_reference_requires_upper_editor(self):
        for base in (article('draft'), dict(article(), content='本文' * 10000)):
            with self.assertRaises(ValueError):
                public_revision_reference(base)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'state'
        self.ledger = Ledger(self.root, 'owner')
        self.catalog = CatalogFake()
        self.runtime = SimpleNamespace(ledger=self.ledger, catalog=self.catalog)
        self.live = {'articles': [article()], 'products': [product()]}

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, metrics=None, live=None):
        return prepare_existing_update(
            self.runtime, metrics or analytics(), live or self.live, now=NOW)

    def manual_spec(self):
        base = article()
        products = [product()]
        return {'baseArticle': base, 'changeSummary': '手動訂正',
                'editorialCorrectionInstructions': '確認済み事実だけを訂正する。',
                'verifiedAuthorFacts': [], 'targetProductIds': ['product-1'],
                'productRemovalReasons': {}, 'baseProducts': products,
                'candidateProducts': copy.deepcopy(products)}

    def owner_grant(self, instruction='Recover the eligible immutable SEO hold once.'):
        receipt = {'schemaVersion': 1, 'ownerId': 'owner',
                   'source': 'codex_task_message', 'instruction': instruction,
                   'instructionSha256': hashlib.sha256(
                       instruction.encode('utf-8')).hexdigest(),
                   'evidence': {
                       'source': 'codex', 'kind': 'task_message',
                       'threadId': '01a19beb-c298-7b23-926f-bbae16a35acd',
                       'turnId': '01a2221b-29ff-7d91-923b-8ce12144715a',
                       'userMessageId': '01a2221b-2ba4-7ff2-9914-a7a627100a67'}}
        task_hash = fingerprint(receipt)
        folder = self.root / 'owner-instructions'
        folder.mkdir(mode=0o700)
        path = folder / (task_hash + '.json')
        raw = (canonical(receipt) + '\n').encode('utf-8')
        path.write_bytes(raw)
        path.chmod(0o600)
        return {'ownerId': 'owner', 'taskRef': 'owner-task:' + task_hash,
                'instructionSha256': receipt['instructionSha256'],
                'instructionReceiptSha256': hashlib.sha256(raw).hexdigest()}

    def test_queues_one_generic_revision_and_preserves_manual_gates(self):
        result = self.prepare()
        self.assertEqual('queued', result['status'])
        self.assertEqual('article-024', result['selectedId'])
        self.assertIsNotNone(result['revisionJobId'])
        job = self.ledger.get_job(result['revisionJobId'])
        self.assertEqual('candidate', job['stage'])
        self.assertIsNone(job['review'])
        self.assertIsNone(job.get('astraReview'))
        self.assertIsNone(job['approval'])
        self.assertIsNone(job['publication'])
        self.assertEqual(result['period'], job['week'])
        self.assertEqual(result['budgetArticleId'], job['budgetArticleId'])
        binding = job['revisionContext']['analysisBinding']
        self.assertEqual('America/Los_Angeles',
                         binding['metricsReceipt']['currentPeriod']['dateBasis'])
        self.assertEqual('Asia/Tokyo',
                         binding['metricsReceipt']['ga4Period']['dateBasis'])
        self.assertEqual('unconnected', binding['metricsReceipt']['intentEvidence']['status'])
        self.assertEqual({'siteUrl': 'https://camp-gear-lab.com/',
                          'country': 'jpn', 'searchType': 'web'},
                         binding['metricsReceipt']['observationScope'])
        self.assertFalse(binding['constraints']['causalGuarantee'])
        self.assertEqual(job['revisionContext']['baseProducts'],
                         job['revisionContext']['candidateProducts'])

    def test_page_bound_controlled_intent_is_bound_without_claiming_diagnosis(self):
        metrics = analytics()
        target = metrics['opportunities'][0]['url']
        period = {key: metrics['evidence']['current'][key]
                  for key in ('startDate', 'endDate', 'dateBasis')}
        metrics['opportunities'][0]['intentEvidence'] = project_page_intent([
            {'url': target, 'query': '焚き火台 選び方'}], period, [target])[target]

        result = self.prepare(metrics)
        intent = self.ledger.get_job(
            result['revisionJobId'])['revisionContext']['analysisBinding'][
                'metricsReceipt']['intentEvidence']

        self.assertEqual('observed_sample', intent['status'])
        self.assertFalse(intent['diagnosis'])
        self.assertFalse(intent['marketDemand'])
        self.assertFalse(intent['dominantQuery'])
        self.assertFalse(intent['causalGuarantee'])
        self.assertEqual('unconnected', intent['serpEvidence']['status'])

    def test_completed_feedback_is_bound_without_causal_attribution(self):
        metrics = analytics()
        row = {'jobId': 'revision-prior', 'revision': 'a' * 64,
               'targetUrl': 'https://camp-gear-lab.com/articles/prior-page',
               'status': 'postchange_performance_measured',
               'reason': 'complete_nonoverlapping_page_periods',
               'workflow': {'status': 'reanalysis_observed'},
               'measurement': {'status': 'measured_postchange_performance',
                               'effect': 'not_causally_attributed'},
               'sourceEvidence': {'auditReceiptSha256': 'b' * 64}}
        feedback = {
            'summary': {'postchangePerformanceMeasured': 1}, 'rows': [row],
            'causalAttribution': False}
        feedback['projectionSha256'] = fingerprint(feedback)
        metrics['priorPublicationFeedback'] = feedback

        result = self.prepare(metrics)
        binding = self.ledger.get_job(result['revisionJobId'])[
            'revisionContext']['analysisBinding']

        self.assertEqual({'status': 'observed_postchange',
                          'projectionSha256': feedback['projectionSha256'], 'rowCount': 1,
                          'targetUrls': [row['targetUrl']],
                          'causalAttribution': False},
                         binding['feedbackReceipt'])

    def test_recently_changed_article_waits_for_fully_postchange_metrics(self):
        live = copy.deepcopy(self.live)
        live['articles'][0]['updatedAt'] = '2026-10-20T18:00:00+09:00'
        result = self.prepare(live=live)
        self.assertEqual('hold', result['status'])
        self.assertIn('target_version_not_fully_observed', result['sourceHoldReasons'])
        self.catalog.gather_revision.assert_not_called()

    def test_once_per_period_and_same_input_never_repeats_source_call(self):
        first = self.prepare()
        changed = analytics()
        changed['opportunities'][0]['gsc']['impressions'] = 999
        second = self.prepare(changed)
        self.assertEqual(first, second)
        self.assertEqual(1, self.catalog.gather_revision.call_count)
        routine = [job for job in self.ledger.list_jobs()
                   if (job.get('revisionContext') or {}).get('analysisBinding')]
        self.assertEqual(1, len(routine))

    def test_direct_analysis_request_is_rejected_and_period_stays_single(self):
        prepared = self.prepare()
        job = self.ledger.get_job(prepared['revisionJobId'])
        specification = {key: copy.deepcopy(value)
                         for key, value in job['revisionContext'].items()
                         if key not in ('kind', 'baseHash', 'productPatches')}
        other_root = Path(self.temp.name) / 'other-state'
        other = Ledger(other_root, 'owner')
        with self.assertRaisesRegex(ValueError, 'claimed improvement attempt'):
            other.request_revision(specification, now=NOW)
        self.assertEqual([], other.list_jobs())
        with self.assertRaisesRegex(ValueError, 'claimed improvement attempt'):
            self.ledger.request_revision(specification, now=NOW)
        routine = [saved for saved in self.ledger.list_jobs()
                   if (saved.get('revisionContext') or {}).get('analysisBinding', {}).get('period')
                   == prepared['period']]
        self.assertEqual([prepared['revisionJobId']], [saved['id'] for saved in routine])

    def test_analysis_binding_rejects_stale_base_hash(self):
        result = self.prepare()
        job = self.ledger.get_job(result['revisionJobId'])
        raw = {key: copy.deepcopy(value) for key, value in job['revisionContext'].items()
               if key not in ('kind', 'baseHash', 'productPatches')}
        raw['analysisBinding']['baseArticleHash'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'baseline hash'):
            validated_context(raw)

    def test_analysis_binding_rejects_source_id_receipt_mismatch(self):
        result = self.prepare()
        job = self.ledger.get_job(result['revisionJobId'])
        raw = {key: copy.deepcopy(value) for key, value in job['revisionContext'].items()
               if key not in ('kind', 'baseHash', 'productPatches')}
        raw['analysisBinding']['sourceProof']['sourceId'] = 'catalog-gather:' + '0' * 64
        with self.assertRaisesRegex(ValueError, 'source proof'):
            validated_context(raw)

    def test_top_three_click_winner_is_protected(self):
        target = opportunity('https://camp-gear-lab.com/articles/winner-three')
        metrics = analytics(target)
        result = self.prepare(metrics)
        self.assertEqual('hold', result['status'])
        self.assertIn('winner_protected', result['sourceHoldReasons'])
        self.catalog.gather_revision.assert_not_called()
        self.assertEqual([], self.ledger.list_jobs())

    def test_pending_revision_blocks_without_reusing_it(self):
        pending = self.ledger.request_revision(self.manual_spec(), now=NOW)
        result = self.prepare()
        self.assertEqual('hold', result['status'])
        self.assertIn('pending_revision', result['sourceHoldReasons'])
        self.catalog.gather_revision.assert_not_called()
        self.assertEqual([pending['id']], [job['id'] for job in self.ledger.list_jobs()])

    def test_source_failure_is_durable_hold_and_not_retried(self):
        self.catalog.failure = ValueError('private source detail')
        first = self.prepare()
        second = self.prepare()
        self.assertEqual(first, second)
        self.assertEqual('hold', first['status'])
        self.assertEqual(['source_verification_failed'], first['sourceHoldReasons'])
        self.assertEqual({'category': 'unknown', 'retryable': False},
                         first['sourceFailure'])
        self.assertEqual(1, self.catalog.gather_revision.call_count)
        self.assertNotIn('private source detail', canonical(first))

    def test_image_failure_receipt_keeps_only_bounded_typed_diagnostics(self):
        gathered = self.catalog._gather(
            {'productIds': ['product-1']}, self.live,
            {'candidateProducts': [product()]})
        gathered['checks']['images'] = False
        gathered['evidence']['products'][0]['images'] = False
        gathered['images'] = [{
            'productId': 'product-1',
            'url': 'https://private.example/image.png?token=secret',
            'finalUrl': 'https://redirect.example/private',
            'identitySource': 'https://maker.example/product-1',
            'contentType': 'image/png', 'sha256': 'a' * 64,
            'size': 4321, 'verified': False,
            'text': 'must not enter the receipt'}]
        self.catalog.gather_revision.side_effect = lambda *_: copy.deepcopy(gathered)

        result = self.prepare()

        self.assertEqual('hold', result['status'])
        self.assertEqual('images_unverified', result['sourceFailure']['category'])
        diagnostics = result['sourceFailure']['diagnostics']
        self.assertEqual(['product-1'], diagnostics['failedProductIds'])
        self.assertEqual({'facts': True, 'images': False, 'affiliate': True},
                         diagnostics['checks'])
        self.assertEqual({
            'productId': 'product-1',
            'checks': {'facts': True, 'images': False, 'affiliate': True},
            'images': [{'identitySourcePresent': True,
                        'contentType': 'image/png', 'sha256': 'a' * 64,
                        'size': 4321, 'verified': False}]},
            diagnostics['failedProducts'][0])
        encoded = canonical(result['sourceFailure'])
        self.assertNotIn('http', encoded)
        self.assertNotIn('token', encoded)
        self.assertNotIn('text', encoded)

    def test_source_diagnostics_reject_untrusted_fields_and_bound_cardinality(self):
        products = []
        images = []
        for index in range(5):
            pid = 'product-' + str(index)
            products.append({'productId': pid, 'facts': True,
                             'images': False, 'affiliate': True,
                             'issues': ['raw failure detail']})
            for image_index in range(5):
                images.append({
                    'productId': pid, 'url': 'https://secret.example/' + str(index),
                    'identitySource': 'https://maker.example/' + pid,
                    'contentType': ('image/jpeg' if image_index == 0
                                    else ['text/html']),
                    'sha256': ('b' * 64 if image_index == 0 else 'not-a-hash'),
                    'size': (256 if image_index == 0 else 99 * 1024 * 1024),
                    'verified': (False if image_index == 0 else 'false')})
        products.insert(0, {'productId': '../unsafe', 'facts': False,
                            'images': False, 'affiliate': False})
        value = _safe_source_diagnostics({
            'checks': {'facts': True, 'images': False, 'affiliate': True,
                       'private': 'do not retain'},
            'evidence': {'products': products}, 'images': images,
            'rawException': 'provider secret'}, 'images_unverified')

        self.assertEqual(['product-0', 'product-1', 'product-2'],
                         value['failedProductIds'])
        self.assertEqual(3, len(value['failedProducts']))
        self.assertTrue(all(len(item['images']) == 3
                            for item in value['failedProducts']))
        self.assertEqual('image/jpeg', value['failedProducts'][0]['images'][0][
            'contentType'])
        self.assertIsNone(value['failedProducts'][0]['images'][1]['contentType'])
        self.assertIsNone(value['failedProducts'][0]['images'][1]['sha256'])
        self.assertIsNone(value['failedProducts'][0]['images'][1]['size'])
        self.assertIsNone(value['failedProducts'][0]['images'][1]['verified'])
        encoded = canonical(value)
        self.assertLess(len(encoded.encode('utf-8')), 4096)
        self.assertNotIn('http', encoded)
        self.assertNotIn('raw failure', encoded)
        self.assertNotIn('provider secret', encoded)
        self.assertEqual({'failedProductIds': [],
                          'checks': {'images': False}, 'failedProducts': []},
                         _safe_source_diagnostics(
                             {'checks': {'images': False}, 'evidence': 'invalid'},
                             'images_unverified'))
        arbitrary = _source_failure(SourceVerificationError(
            'images_unverified', {'url': 'https://secret.example',
                                  'rawException': 'provider secret'}))
        self.assertEqual({'category': 'images_unverified', 'retryable': False},
                         arbitrary)

    def test_facts_failure_remains_a_hold_and_success_still_queues(self):
        gathered = self.catalog._gather(
            {'productIds': ['product-1']}, self.live,
            {'candidateProducts': [product()]})
        gathered['checks']['facts'] = False
        gathered['evidence']['products'][0]['facts'] = False
        self.catalog.gather_revision.side_effect = lambda *_: copy.deepcopy(gathered)
        held = self.prepare()
        self.assertEqual('hold', held['status'])
        self.assertEqual('facts_unverified', held['sourceFailure']['category'])

        other_root = Path(self.temp.name) / 'successful-state'
        other = SimpleNamespace(ledger=Ledger(other_root, 'owner'),
                                catalog=CatalogFake())
        queued = prepare_existing_update(other, analytics(), self.live, now=NOW)
        self.assertEqual('queued', queued['status'])

    def test_malformed_evidence_becomes_bounded_hold_not_diagnostic_crash(self):
        gathered = self.catalog._gather(
            {'productIds': ['product-1']}, self.live,
            {'candidateProducts': [product()]})
        gathered['evidence'] = ['untrusted']
        self.catalog.gather_revision.side_effect = lambda *_: copy.deepcopy(gathered)

        result = self.prepare()

        self.assertEqual('hold', result['status'])
        self.assertEqual('binding_mismatch', result['sourceFailure']['category'])
        self.assertEqual({'failedProductIds': [],
                          'checks': {'facts': True, 'images': True,
                                     'affiliate': True},
                          'failedProducts': []},
                         result['sourceFailure']['diagnostics'])

    def test_source_checked_during_gather_uses_finish_clock(self):
        self.catalog.now = NOW + timedelta(minutes=1)
        self.runtime.clock = Mock(return_value=NOW + timedelta(minutes=2))

        result = self.prepare()

        self.assertEqual('queued', result['status'])
        self.assertEqual((NOW + timedelta(minutes=1)).isoformat(),
                         result['priorProof']['sourceCheckedAt'])

    def test_source_checked_after_finish_clock_holds(self):
        self.catalog.now = NOW + timedelta(minutes=3)
        self.runtime.clock = Mock(return_value=NOW + timedelta(minutes=2))
        result = self.prepare()
        self.assertEqual('hold', result['status'])
        self.assertEqual(['source_verification_failed'], result['sourceHoldReasons'])
        self.assertEqual('stale_evidence', result['sourceFailure']['category'])

    def test_source_checked_over_six_hours_before_finish_holds(self):
        self.catalog.now = NOW - timedelta(hours=6, seconds=1)
        self.runtime.clock = Mock(return_value=NOW)
        result = self.prepare()
        self.assertEqual('hold', result['status'])
        self.assertEqual(['source_verification_failed'], result['sourceHoldReasons'])

    def test_unpublished_target_holds_before_source_or_job(self):
        live = {'articles': [article('draft')], 'products': [product()]}
        result = self.prepare(live=live)
        self.assertEqual('hold', result['status'])
        self.assertIn('target_not_published_with_full_article',
                      result['sourceHoldReasons'])
        self.catalog.gather_revision.assert_not_called()

    def test_unsafe_target_url_is_blocked(self):
        target = opportunity('https://camp-gear-lab.com/articles/firepit-beginner-guide?private=1')
        result = self.prepare(analytics(target))
        self.assertEqual('hold', result['status'])
        self.assertIn('unsafe_target_url', result['sourceHoldReasons'])
        self.catalog.gather_revision.assert_not_called()

    def test_unsupported_observation_scope_holds_before_source(self):
        metrics = analytics()
        metrics['evidence']['current']['searchType'] = 'image'
        result = self.prepare(metrics)
        self.assertEqual('hold', result['status'])
        self.assertIn('unsupported_observation_scope',
                      result['sourceHoldReasons'])
        self.catalog.gather_revision.assert_not_called()

    def test_jpn_observation_scope_is_normalized_in_new_receipt(self):
        metrics = analytics()
        metrics['evidence']['current']['country'] = 'JPN'
        result = self.prepare(metrics)
        receipt = self.ledger.get_job(result['revisionJobId'])[\
            'revisionContext']['analysisBinding']['metricsReceipt']
        self.assertEqual({'siteUrl': 'https://camp-gear-lab.com/',
                          'country': 'jpn', 'searchType': 'web'},
                         receipt['observationScope'])

    def test_existing_article_and_period_budget_are_not_reset(self):
        budget = ModelBudget(self.root, self.ledger.production_schedule)
        alias = 'article:' + fingerprint({'slug': article()['slug']})
        with budget.scope(alias, 'draft', NOW):
            reservation = budget.reserve({'model': 'offline', 'max_tokens': 10,
                                          'messages': [{'role': 'user', 'content': 'fixture'}]})
        budget.settle(reservation, {'input_tokens': 4, 'output_tokens': 2},
                      outcome='success', response_id='existing-response')
        before = budget.inspect(NOW)
        result = self.prepare()
        after = budget.inspect(NOW)
        self.assertEqual('queued', result['status'])
        self.assertEqual(before['period'], after['period'])
        self.assertEqual(before['articles'][alias], after['articles'][alias])
        self.assertEqual(alias, result['budgetArticleId'])

    def test_unknown_related_budget_holds_without_source_call(self):
        budget = ModelBudget(self.root, self.ledger.production_schedule)
        alias = 'article:' + fingerprint({'slug': article()['slug']})
        with budget.scope(alias, 'draft', NOW):
            reservation = budget.reserve({'model': 'offline', 'max_tokens': 10,
                                          'messages': [{'role': 'user', 'content': 'fixture'}]})
        budget.settle(reservation, None, outcome='unknown')
        result = self.prepare()
        self.assertEqual('hold', result['status'])
        self.assertIn('related_budget_requires_reconciliation',
                      result['sourceHoldReasons'])
        self.catalog.gather_revision.assert_not_called()

    def test_attempt_and_result_rows_are_immutable(self):
        result = self.prepare()
        with sqlite3.connect(self.ledger.db_path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE existing_improvement_results SET data='{}' WHERE period=?",
                           (result['period'],))

    def test_explicit_recovery_queues_once_and_preserves_original_hold(self):
        empty = analytics()
        empty['opportunities'] = []
        original = self.prepare(empty)
        original_hash = fingerprint(original)
        grant = self.owner_grant()
        with sqlite3.connect(self.ledger.db_path) as db:
            old_row = db.execute(
                'SELECT input_hash,data FROM existing_improvement_results WHERE period=?',
                (original['period'],)).fetchone()

        recovered = prepare_existing_update_recovery(
            self.runtime, analytics(), self.live, owner_grant=grant,
            expected_original_result_hash=original_hash, now=NOW)
        repeated = prepare_existing_update_recovery(
            self.runtime, analytics(), self.live, owner_grant=grant,
            expected_original_result_hash=original_hash, now=NOW)

        self.assertEqual('queued', recovered['status'])
        self.assertEqual(recovered, repeated)
        self.assertEqual(original_hash, recovered['recovery']['originalResultHash'])
        self.assertEqual(grant, recovered['recovery']['ownerGrant'])
        self.assertEqual(recovered,
                         self.ledger.existing_improvement_receipt(original['period']))
        self.assertEqual(original,
                         self.ledger.original_existing_improvement_receipt(original['period']))
        self.assertEqual(1, self.catalog.gather_revision.call_count)
        self.assertEqual(1, len(self.ledger.list_jobs()))
        with sqlite3.connect(self.ledger.db_path) as db:
            self.assertEqual(old_row, db.execute(
                'SELECT input_hash,data FROM existing_improvement_results WHERE period=?',
                (original['period'],)).fetchone())
            self.assertEqual(1, db.execute(
                'SELECT COUNT(*) FROM existing_improvement_recovery_attempts').fetchone()[0])
            self.assertEqual(1, db.execute(
                'SELECT COUNT(*) FROM existing_improvement_recovery_results').fetchone()[0])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE existing_improvement_recovery_results SET data='{}' "
                           "WHERE period=?", (original['period'],))

    def test_explicit_recovery_source_uses_finish_clock(self):
        empty = analytics()
        empty['opportunities'] = []
        original = self.prepare(empty)
        grant = self.owner_grant()
        self.catalog.now = NOW + timedelta(minutes=1)
        self.runtime.clock = Mock(return_value=NOW + timedelta(minutes=2))

        recovered = prepare_existing_update_recovery(
            self.runtime, analytics(), self.live, owner_grant=grant,
            expected_original_result_hash=fingerprint(original), now=NOW)

        self.assertEqual('queued', recovered['status'])
        self.assertEqual((NOW + timedelta(minutes=1)).isoformat(),
                         recovered['priorProof']['sourceCheckedAt'])

    def test_recovery_rejects_nonselection_hold_outside_allowlist(self):
        self.catalog.failure = ValueError('offline source failure')
        original = self.prepare()
        self.catalog.failure = None
        grant = self.owner_grant()
        with self.assertRaisesRegex(ValueError, 'recovery original hold ineligible'):
            prepare_existing_update_recovery(
                self.runtime, analytics(), self.live, owner_grant=grant,
                expected_original_result_hash=fingerprint(original), now=NOW)
        self.assertEqual([], self.ledger.list_jobs())
        with sqlite3.connect(self.ledger.db_path) as db:
            self.assertEqual(0, db.execute(
                'SELECT COUNT(*) FROM existing_improvement_recovery_attempts').fetchone()[0])

    def test_recovery_rejects_current_pending_revision_before_claim(self):
        empty = analytics()
        empty['opportunities'] = []
        original = self.prepare(empty)
        self.ledger.request_revision(self.manual_spec(), now=NOW)
        grant = self.owner_grant()

        with self.assertRaisesRegex(ValueError, 'recovery current state ineligible'):
            prepare_existing_update_recovery(
                self.runtime, analytics(), self.live, owner_grant=grant,
                expected_original_result_hash=fingerprint(original), now=NOW)

        self.catalog.gather_revision.assert_not_called()
        with sqlite3.connect(self.ledger.db_path) as db:
            self.assertEqual(0, db.execute(
                'SELECT COUNT(*) FROM existing_improvement_recovery_attempts').fetchone()[0])

    def test_source_hold_can_only_be_append_only_superseded_by_live_approved_revision(self):
        empty = analytics()
        empty['opportunities'] = []
        original = self.prepare(empty)
        grant = self.owner_grant('Reconcile the stopped improvement with the approved publication.')
        self.catalog.failure = ValueError('source unavailable')
        held = prepare_existing_update_recovery(
            self.runtime, analytics(), self.live, owner_grant=grant,
            expected_original_result_hash=fingerprint(original), now=NOW)
        self.assertEqual(['source_verification_failed'], held['sourceHoldReasons'])

        context = validated_context(self.manual_spec())
        current = copy.deepcopy(context['baseArticle'])
        current['content'] = '本人承認後に公開された訂正版です。'
        current['author'] = 'ギア男'
        bundle = {'article': copy.deepcopy(current), 'products': [product()],
                  'images': [], 'brief': {}, 'references': [],
                  'revisionContext': context}
        revision = fingerprint(bundle)
        job_id = 'revision-superseding'
        job = {'id': job_id, 'kind': 'article_revision', 'stage': 'published',
               'theme': {'slug': current['slug'], 'productIds': current['productIds']},
               'revisionContext': context, 'bundle': bundle,
               'revision': revision,
               'review': {'score': 8.0, 'passed': True,
                          'evidence': {key: True for key in
                                       ('facts', 'images', 'affiliate', 'medical', 'render')},
                          'polish': {'model': 'gemini-3.8-flash', 'validated': True},
                          'fingerprint': revision},
               'astraReview': {'passed': True, 'issues': [], 'reviewedBy': 'Astra',
                               'evidence': {'independentReview': True},
                               'fingerprint': revision},
               'approval': {'user_id': 'owner', 'revision': revision,
                            'at': (NOW + timedelta(minutes=10)).isoformat()},
               'publication': {'verified': True, 'revision': revision,
                               'url': 'https://camp-gear-lab.com/articles/' + current['slug'],
                               'at': (NOW + timedelta(minutes=20)).isoformat(),
                               'readback': {'verified': True, 'fingerprint': revision}}}
        with sqlite3.connect(self.ledger.db_path) as db:
            db.execute('INSERT INTO jobs VALUES (?,?)', (job_id, canonical(job)))
        live = {'articles': [current], 'products': [product()]}

        bad_qa = copy.deepcopy(job)
        bad_qa['astraReview'] = None
        with sqlite3.connect(self.ledger.db_path) as db:
            db.execute('UPDATE jobs SET data=? WHERE id=?', (canonical(bad_qa), job_id))
        with patch('quality.inspect_bundle', return_value={'passed': True}), \
             self.assertRaisesRegex(ValueError, 'Astra quality review'):
            prepare_existing_improvement_supersession(
                self.runtime, live, owner_grant=grant,
                expected_recovery_result_hash=fingerprint(held),
                superseding_job_id=job_id, now=NOW + timedelta(minutes=30))
        with sqlite3.connect(self.ledger.db_path) as db:
            db.execute('UPDATE jobs SET data=? WHERE id=?', (canonical(job), job_id))
        with self.assertRaisesRegex(ValueError, 'source evidence invalid'):
            prepare_existing_improvement_supersession(
                self.runtime, live, owner_grant=grant,
                expected_recovery_result_hash=fingerprint(held),
                superseding_job_id=job_id, now=NOW + timedelta(minutes=30))

        with patch('quality.inspect_bundle', return_value={'passed': True}):
            manifest = prepare_existing_improvement_supersession(
                self.runtime, live, owner_grant=grant,
                expected_recovery_result_hash=fingerprint(held),
                superseding_job_id=job_id, now=NOW + timedelta(minutes=30))
            saved = apply_existing_improvement_supersession(
                self.runtime, live, manifest, now=NOW + timedelta(minutes=31))

        self.assertEqual('superseded', saved['status'])
        self.assertEqual('separately_verified_published_revision', saved['closureBasis'])
        self.assertEqual('unknown_not_retested', saved['originalSourceFailureResolution'])
        self.assertIs(saved['originalSourceHoldPreserved'], True)
        self.assertEqual(held, self.ledger.existing_improvement_recovery_receipt(held['period']))
        self.assertEqual(saved, self.ledger.existing_improvement_receipt(held['period']))
        with sqlite3.connect(self.ledger.db_path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('UPDATE existing_improvement_reconciliations SET data=?', ('{}',))
        changed = copy.deepcopy(live)
        changed['articles'][0]['content'] += ' drift'
        with self.assertRaisesRegex(ValueError, 'live article changed'):
            prepare_existing_improvement_supersession(
                self.runtime, changed, owner_grant=grant,
                expected_recovery_result_hash=fingerprint(held),
                superseding_job_id=job_id, now=NOW + timedelta(minutes=30))

    def test_recovery_rejects_changed_original_fingerprint(self):
        empty = analytics()
        empty['opportunities'] = []
        self.prepare(empty)
        grant = self.owner_grant()
        with self.assertRaisesRegex(ValueError, 'recovery original result changed'):
            prepare_existing_update_recovery(
                self.runtime, analytics(), self.live, owner_grant=grant,
                expected_original_result_hash='0' * 64, now=NOW)
        self.catalog.gather_revision.assert_not_called()

    def test_recovery_rejects_caller_invented_owner_grant_before_claim(self):
        empty = analytics()
        empty['opportunities'] = []
        original = self.prepare(empty)
        fake = {'ownerId': 'owner', 'taskRef': 'owner-task:' + 'a' * 64,
                'instructionSha256': 'b' * 64,
                'instructionReceiptSha256': 'c' * 64}
        with self.assertRaisesRegex(ValueError, 'owner instruction receipt'):
            prepare_existing_update_recovery(
                self.runtime, analytics(), self.live, owner_grant=fake,
                expected_original_result_hash=fingerprint(original), now=NOW)
        self.catalog.gather_revision.assert_not_called()


if __name__ == '__main__':
    unittest.main()
