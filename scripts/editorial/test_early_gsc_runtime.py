"""Offline collection, failure accounting, and planning hand-off."""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from daily_metrics import collect_daily_metrics
from early_gsc_runtime import collect_early_gsc, early_gsc_planning_evidence
from reporting import _atomic
from test_daily_metrics import JST, snapshot
from test_early_gsc_observation import audit_for, published


class EarlyGscRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name) / 'state'
        self.config = {'stateRoot': str(self.root), 'seoStateRoot': self.folder.name,
                       'seoRepo': self.folder.name, 'dailyMetricsEnabled': True,
                       'earlyGscObservationEnabled': True}
        self.now = datetime(2026, 11, 20, 8, 6, tzinfo=JST)
        self.job = published(at='2026-11-08T07:30:00Z')
        audit_key, audit = audit_for(self.job)
        self.audit = self.root / 'post-publication-audits' / (audit_key + '.json')
        _atomic(self.audit, audit)
        self.calls = []

    def daily(self, source='GSC metadata'):
        value = snapshot(self.now.date().isoformat())
        value['current']['settledSource'] = source
        def runner(*args, **kwargs):
            return type('Result', (), {'returncode': 0, 'stdout': json.dumps(value)})()
        collect_daily_metrics(self.config, {}, now=self.now, runner=runner)

    def collect(self, jobs=None, *, status='observed', final_dates=None):
        def query(config, env, scopes, settled, now):
            self.calls.append(scopes)
            return [dict(scope, status=status, clicks=2, impressions=5, finalDates=final_dates)
                    for scope in scopes]
        return collect_early_gsc(self.config, {}, [self.job] if jobs is None else jobs,
                                 self.root, self.now, query=query)

    def test_audited_exact_version_once_and_planning_revalidates_audit(self):
        self.daily()
        self.assertEqual('observed', self.collect()['observations'][0]['status'])
        self.assertEqual(1, len(self.calls))
        self.assertEqual('observed', self.collect()['observations'][0]['status'])
        self.assertEqual(1, len(self.calls))
        value = early_gsc_planning_evidence([self.job], self.root, self.now)
        self.assertEqual(2, value['rows'][0]['clicks'])
        self.assertFalse(value['causalAttribution'])
        self.audit.unlink()
        self.assertEqual([], early_gsc_planning_evidence([self.job], self.root, self.now)['rows'])

    def test_waits_without_current_daily_receipt_or_provider_watermark(self):
        self.assertEqual('waiting_daily_metrics', self.collect()['status'])
        self.daily('estimated')
        self.assertEqual('waiting_provider_reported_settlement', self.collect()['status'])
        self.assertFalse(self.calls)

    def test_empty_and_unavailable_never_feed_planning(self):
        self.daily()
        self.assertEqual('no_row', self.collect(status='no_row')['observations'][0]['status'])
        self.assertEqual([], early_gsc_planning_evidence([self.job], self.root, self.now)['rows'])

    def test_inflight_marker_does_not_requery(self):
        self.daily()
        marker = self.root / 'early-gsc/days/2026-11-20.json'
        _atomic(marker, {'status': 'in_flight'})
        self.assertEqual('requires_reconciliation', self.collect()['status'])
        self.assertFalse(self.calls)

    def test_more_recent_revision_hides_superseded_observation(self):
        self.daily()
        self.collect()
        newer = published('new', revision='b' * 64, at='2026-11-13T07:30:00Z')
        self.assertEqual([], early_gsc_planning_evidence([self.job, newer], self.root, self.now)['rows'])
        self.assertEqual([], early_gsc_planning_evidence(
            [self.job], self.root, self.now + timedelta(days=29))['rows'])

    def test_fallback_requires_explicit_provider_coverage_on_all_seven_days(self):
        self.daily('conservative PT today minus 3; metadata unavailable')
        self.assertEqual('measured', self.collect(final_dates=7)['status'])
        result = early_gsc_planning_evidence([self.job], self.root, self.now)
        self.assertEqual(7, result['rows'][0]['finalDates'])

    def test_fallback_incomplete_rows_are_never_imputed_or_planned(self):
        self.daily('conservative PT today minus 3; metadata unavailable')
        result = self.collect(status='coverage_unconfirmed')
        self.assertEqual('batch_has_unconfirmed_results', result['status'])
        self.assertEqual([], early_gsc_planning_evidence([self.job], self.root, self.now)['rows'])

    def test_incomplete_fallback_can_be_rechecked_when_provider_watermark_arrives(self):
        current = snapshot()['current'] | {
            'settledSource': 'conservative PT today minus 3; metadata unavailable'}
        with patch('early_gsc_runtime.read_fresh_daily_metrics', return_value={'current': current}):
            self.collect(status='coverage_unconfirmed')
            self.now += timedelta(days=1)
            self.assertEqual('no_due_windows', self.collect()['status'])
            self.assertEqual(1, len(self.calls))
            current['settledSource'] = 'GSC metadata'
            self.assertEqual('measured', self.collect()['status'])
        self.assertEqual(2, len(self.calls))

    def test_unavailable_provider_stops_after_three_days_without_planning(self):
        current = snapshot()['current'] | {'settledSource': 'GSC metadata'}
        with patch('early_gsc_runtime.read_fresh_daily_metrics', return_value={'current': current}):
            for _ in range(3):
                self.assertEqual('batch_has_unconfirmed_results',
                                 self.collect(status='unavailable')['status'])
                self.now += timedelta(days=1)
            self.assertEqual('no_due_windows', self.collect(status='unavailable')['status'])
        self.assertEqual(3, len(self.calls))
        self.assertEqual([], early_gsc_planning_evidence([self.job], self.root, self.now)['rows'])
