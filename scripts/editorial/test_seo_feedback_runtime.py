"""Offline runtime/report integration; no model or external-service calls."""
import json
import copy
import sqlite3
from unittest.mock import Mock, patch
import unittest

from analytics import _context
from test_analytics import snapshot, NOW
import test_runtime
from seo_feedback import build_feedback
from ledger import canonical, fingerprint
from test_seo_feedback import (NOW as FEEDBACK_NOW, OWNER,
                               analytics as feedback_analytics, job, receipts)


class SeoFeedbackRuntimeTests(unittest.TestCase):
    setUp = test_runtime.RuntimeTests.setUp
    tearDown = test_runtime.RuntimeTests.tearDown

    def prepare(self):
        root = self.runtime.root / 'metrics-source'
        (root / 'metrics').mkdir(parents=True)
        self.runtime.config['seoStateRoot'] = str(root)
        value = snapshot()
        (root / 'metrics' / 'latest.json').write_text(json.dumps(value))
        context = _context(value, NOW)
        self.runtime.analytics.load_context = Mock(return_value=context)
        return context

    def install_measured_feedback(self, waiting_rows=None):
        value = job()
        value['approval']['user_id'] = 'U'
        receipts(self.runtime.root, value)
        with sqlite3.connect(self.runtime.ledger.db_path) as db:
            db.execute('INSERT INTO jobs VALUES (?,?)', (value['id'], canonical(value)))
        metrics = feedback_analytics()
        self.runtime.analytics.load_context = Mock(return_value=metrics)
        self.runtime.clock = Mock(return_value=FEEDBACK_NOW)
        measured = build_feedback([value], self.runtime.root, metrics, FEEDBACK_NOW,
                                  owner_id='U')['planningRows'][0]
        rows = list(waiting_rows or [])
        semantic = {'schemaVersion': 1,
                    'summary': {'postchangePerformanceMeasured': 1,
                                'measurementWaiting': len(rows)},
                    'rows': rows, 'planningRows': [measured]}
        saved = {**semantic, 'generatedAt': FEEDBACK_NOW.isoformat(),
                 'semanticSha256': fingerprint(semantic)}
        path = self.runtime.root / 'seo-feedback/latest.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved))
        return metrics, measured

    def test_refresh_is_program_only_and_unchanged_evidence_is_not_rewritten(self):
        context = self.prepare()
        self.models.draft = Mock(side_effect=AssertionError('no model calls'))
        self.models.research = Mock(side_effect=AssertionError('no model calls'))
        first = self.runtime._refresh_seo_feedback([], context, NOW)
        path = self.runtime.root / 'seo-feedback' / 'latest.json'
        original = path.read_bytes()
        stat = path.stat().st_mtime_ns
        later = NOW.replace(minute=5)
        second = self.runtime._refresh_seo_feedback([], context, later)
        self.assertEqual(first['semanticSha256'], second['semanticSha256'])
        self.assertEqual(original, path.read_bytes())
        self.assertEqual(stat, path.stat().st_mtime_ns)
        report = json.loads((self.runtime.root / 'analytics/seo/latest.json').read_text())
        self.assertIn('GSC:', report['text'])
        self.assertEqual(context['collectedAt'], report['collectedAt'])
        self.assertNotIn('private@example', json.dumps(report))
        self.assertEqual([], self.writes)
        self.assertEqual([], self.slack.deliveries)

    def test_feedback_handoff_preserves_explicit_waiting_and_no_causal_claim(self):
        context = self.prepare()
        self.runtime._refresh_seo_feedback([], context, NOW)
        handed = self.runtime._analytics_context()
        self.assertEqual([], handed['priorPublicationFeedback']['rows'])
        self.assertFalse(handed['priorPublicationFeedback']['causalAttribution'])
        self.assertRegex(handed['priorPublicationFeedback']['projectionSha256'],
                         r'^[a-f0-9]{64}$')
        self.assertEqual(context['evidence'], handed['evidence'])
        self.assertEqual([], self.runtime.ledger.list_jobs())

    def test_owner_report_uses_current_jobs_without_counting_failed_quality(self):
        context = self.prepare()
        ready = dict(id='ready', stage='review', revision='ready-revision',
                     approval=None, publication=None, astraReview={
                         'passed': True, 'issues': [], 'reviewedBy': 'Astra',
                         'evidence': {'independentReview': True},
                         'fingerprint': 'ready-revision'})
        failed = dict(id='failed', stage='review', revision='failed-revision',
                      approval=None, publication=None, astraReview=None)

        self.runtime._refresh_seo_feedback([ready, failed], context, NOW)
        report = json.loads((self.runtime.root / 'analytics/seo/latest.json').read_text())

        self.assertIn('品質確認済み・本人承認前: 記事1件・SNS0件', report['text'])
        self.assertNotIn('記事2件', report['text'])

    def test_large_analysis_export_keeps_selected_evidence_without_losing_canonical_context(self):
        context = self.prepare()
        context['evidence']['current']['searchDemand'] = {
            'status': 'available', 'groups': [{'fixture': 'x' * 70000}],
            'coverage': {'marketDemand': False}}
        original = copy.deepcopy(context)
        handed = self.runtime._analytics_context()
        source = self.runtime.root / 'metrics-source/editorial-insights/latest.json'
        exported = json.loads(source.read_text())
        self.assertEqual('ok', exported['status'])
        self.assertEqual('selected_improvement_urls_only', exported['evidenceProjection'])
        self.assertEqual(original['opportunities'], exported['opportunities'])
        self.assertEqual(original, handed)
        self.assertLessEqual(len(source.read_bytes()), 65536)
        self.assertEqual([], exported['evidence']['current']['searchDemand']['groups'])

    @staticmethod
    def _published(index):
        value = job()
        url = 'https://camp-gear-lab.com/articles/target-' + str(index)
        value['id'] = 'revision-' + str(index).zfill(2)
        value['theme']['slug'] = 'target-' + str(index)
        value['publication']['url'] = url
        value['revisionContext']['baseArticle']['slug'] = 'target-' + str(index)
        value['revisionContext']['analysisBinding']['targetUrl'] = url
        return value

    def test_eleventh_published_target_outside_legacy_projection_is_measured(self):
        jobs = [self._published(index) for index in range(11)]
        for value in jobs:
            _, index_key = receipts(self.runtime.root, value)
            index_path = self.runtime.root / 'index-tracking' / (index_key + '.json')
            index_receipt = json.loads(index_path.read_text())
            index_receipt['url'] = value['publication']['url']
            index_path.write_text(json.dumps(index_receipt))
        projected = feedback_analytics()
        leaders = [{"url": 'https://camp-gear-lab.com/articles/leader-' + str(index),
                    "clicks": 10, "impressions": 1000 - index,
                    "ctr": .01, "position": 3.0} for index in range(30)]
        projected['evidence']['current']['pages'] = copy.deepcopy(leaders)
        projected['evidence']['previous']['pages'] = copy.deepcopy(leaders)
        raw = {'schemaVersion': 1, 'collectedAt': projected['collectedAt'],
               'current': copy.deepcopy(projected['evidence']['current']),
               'previous': copy.deepcopy(projected['evidence']['previous'])}
        target = jobs[-1]['publication']['url']
        raw['current']['pages'].append(
            {'url': target, 'clicks': 5, 'impressions': 125, 'ctr': .04, 'position': 7.0})
        raw['previous']['pages'].append(
            {'url': target, 'clicks': 2, 'impressions': 100, 'ctr': .02, 'position': 7.0})

        feedback = build_feedback(jobs, self.runtime.root, projected, FEEDBACK_NOW,
                                  owner_id=OWNER, metrics_snapshot=raw)

        self.assertEqual(10, len(feedback['rows']))
        self.assertTrue(all(row['status'] == 'waiting' for row in feedback['rows']))
        self.assertEqual('revision-10', feedback['planningRows'][0]['jobId'])
        self.assertEqual('postchange_performance_measured',
                         feedback['planningRows'][0]['status'])

    def test_three_waiting_report_rows_do_not_hide_measured_planning_row(self):
        waiting = [{'jobId': 'waiting-' + str(index), 'revision': 'a' * 64,
                    'targetUrl': 'https://camp-gear-lab.com/articles/waiting-' + str(index),
                    'status': 'waiting', 'reason': 'page_measurement_missing',
                    'workflow': {'status': 'publication_observed'},
                    'measurement': {'status': 'waiting'}, 'sourceEvidence': {}}
                   for index in range(10)]
        self.prepare()
        _, measured = self.install_measured_feedback(waiting)

        handed = self.runtime._analytics_context()

        self.assertEqual([measured['jobId']], [row['jobId'] for row in
                                               handed['priorPublicationFeedback']['rows']])
        self.assertFalse(handed['priorPublicationFeedback']['causalAttribution'])

    def test_changed_measured_row_with_rehashed_file_is_not_planning_evidence(self):
        self.prepare()
        _, measured = self.install_measured_feedback()
        path = self.runtime.root / 'seo-feedback/latest.json'
        value = json.loads(path.read_text())
        value['planningRows'][0]['sourceEvidence']['analyticsCurrentSha256'] = '0' * 64
        semantic = {key: value[key] for key in
                    ('schemaVersion', 'summary', 'rows', 'planningRows')}
        value['semanticSha256'] = fingerprint(semantic)
        path.write_text(json.dumps(value))

        handed = self.runtime._analytics_context()

        self.assertEqual([], handed['priorPublicationFeedback']['rows'])
        self.assertNotEqual(value['planningRows'][0], measured)

    def test_old_revision_feedback_is_not_planning_evidence(self):
        self.prepare()
        self.install_measured_feedback()
        path = self.runtime.root / 'seo-feedback/latest.json'
        value = json.loads(path.read_text())
        value['planningRows'][0]['revision'] = '0' * 64
        semantic = {key: value[key] for key in
                    ('schemaVersion', 'summary', 'rows', 'planningRows')}
        value['semanticSha256'] = fingerprint(semantic)
        path.write_text(json.dumps(value))

        handed = self.runtime._analytics_context()

        self.assertEqual([], handed['priorPublicationFeedback']['rows'])

    def test_waiting_planning_rows_never_become_next_proposal_evidence(self):
        waiting = {'jobId': 'waiting', 'revision': 'a' * 64,
                   'targetUrl': 'https://camp-gear-lab.com/articles/waiting',
                   'status': 'waiting', 'reason': 'after_period_includes_prepublication',
                   'workflow': {'status': 'reanalysis_observed'},
                   'measurement': {'status': 'waiting'}, 'sourceEvidence': {}}
        path = self.runtime.root / 'seo-feedback/latest.json'
        path.parent.mkdir(parents=True)
        semantic = {'schemaVersion': 1, 'summary': {'measurementWaiting': 1},
                    'rows': [waiting], 'planningRows': [waiting]}
        path.write_text(json.dumps({**semantic,
                                    'semanticSha256': fingerprint(semantic)}))
        self.prepare()

        handed = self.runtime._analytics_context()

        self.assertEqual([], handed['priorPublicationFeedback']['rows'])
        self.assertFalse(handed['priorPublicationFeedback']['causalAttribution'])

    def test_existing_improvement_receives_completed_feedback_without_model_call(self):
        self.prepare()
        context, measured = self.install_measured_feedback()
        old_semantic = json.loads((self.runtime.root /
                                   'seo-feedback/latest.json').read_text())[
                                       'semanticSha256']
        fresh = copy.deepcopy(context)
        current = fresh['evidence']['current']
        current['summary'].update(clicks=8, impressions=160, ctr=.05)
        current['pages'][0].update(clicks=8, impressions=160, ctr=.05)
        self.runtime.analytics.load_context = Mock(return_value=fresh)
        self.runtime.config['existingImprovementsEnabled'] = True
        now = FEEDBACK_NOW
        schedule = self.runtime.ledger.production_schedule
        with patch.object(schedule, 'is_due', return_value=True), \
             patch.object(schedule, 'period_key', return_value='2026-10-30'), \
             patch('runtime.daily_metrics_due', return_value=True), \
             patch('daily_metrics.require_fresh_daily_metrics'), \
             patch('existing_update_preparation.prepare_existing_update',
                   return_value={'status': 'hold'}) as prepare:
            result = self.runtime._prepare_existing_improvement(now)

        self.assertEqual({'status': 'hold'}, result)
        handed = prepare.call_args.args[1]
        self.assertEqual([measured['jobId']], [row['jobId'] for row in
                                               handed['priorPublicationFeedback']['rows']])
        measurement = handed['priorPublicationFeedback']['rows'][0]['measurement']
        self.assertEqual(6, measurement['observedChange']['clicks'])
        self.assertEqual(fresh['evidence'], handed['evidence'])
        refreshed = json.loads((self.runtime.root /
                                'seo-feedback/latest.json').read_text())
        self.assertNotEqual(old_semantic, refreshed['semanticSha256'])
        self.runtime.analytics.load_context.assert_called_once_with(now=now)


if __name__ == '__main__':
    unittest.main()
