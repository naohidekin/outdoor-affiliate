"""Offline only. Run with python3 scripts/editorial/test_weekly_mix.py."""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ledger import Ledger
from production_schedule import JST, ProductionSchedule
import topic_selection as topics
from regular_backfill import backfill, load_selection
from weekly_mix import record_draft, regular_due, reserve, revision_period, summary

NOW = datetime(2026, 12, 11, 9, tzinfo=JST)
WEEK = '2026-12-11'


class Weekly(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        # Isolated schema for these ledger methods only. No runner initialization.
        self.db = Ledger.__new__(Ledger)
        self.db.root = self.root
        self.db.db_path = self.root / 'fixture.sqlite3'
        with self.db._tx() as db:
            db.executescript("""
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE jobs (id TEXT PRIMARY KEY, data TEXT);
                CREATE TABLE effects (status TEXT);
                CREATE TABLE events (id INTEGER PRIMARY KEY, at TEXT, job_id TEXT, kind TEXT, data TEXT);
            """)
        self.db.production_schedule = ProductionSchedule({
            'initialProductionAt': '2026-11-20T09:00:00+09:00',
            'effectiveFrom': '2026-11-27', 'weekday': 4, 'hour': 9})
        self.runtime = SimpleNamespace(root=self.root, ledger=self.db)
        for name in ['production-attempts', 'period-receipts']:
            (self.root / name).mkdir()
        self.path = self.root / 'production-attempts' / (WEEK + '.json')

    def select(self, n):
        proposals = [dict(slug=str(i), priority=i, title='テント', readerQuestion='選び方',
                          sourceIds=[], productIds=['example'], outline=[], overlapArticleIds=[],
                          proposedAction='new', needsStatus='observed') for i in range(n)]
        with patch.object(topics, '_rich_overlap', return_value=None), patch.object(
                topics, '_need_evidence', return_value=('related_page_proxy', {}, [], [])):
            result = topics.select_proposals(proposals, signals=[], existing=[], queued=[], feed={},
                                             allow_partial=True)
        themes = result['selected']
        self.assertEqual(len(themes), min(n, 3))
        self.assertEqual(result['unfilled'], max(0, 3-n))
        common = dict(period=WEEK, eligibleCount=len(themes), unfilled=result['unfilled'])
        self.path.write_text(json.dumps(dict(common, status='generated', weeklyMix=1,
                                             selection=result['status'], themes=themes)))
        receipt = dict(common, status=result['status'], selectedSlugs=[t['slug'] for t in themes])
        (self.root / 'period-receipts' / self.path.name).write_text(json.dumps(receipt))
        return load_selection(self.root, WEEK)

    def start(self, n):
        themes = self.select(n)
        if themes:
            created = backfill(self.db, WEEK, themes, NOW)
            self.assertEqual(len(created), min(n, 3))
            self.assertEqual(backfill(self.db, WEEK, themes, NOW), [])
            for job in created:
                record_draft(self.db, job, WEEK)
                with self.db._tx() as db:
                    job['stage'] = 'awaiting_approval'
                    self.db._put(db, job, 'fixture')
        self.assertFalse(regular_due(self.root, WEEK, min(n, 3)))

    def revision(self, i, stage='candidate'):
        job = dict(id=f'r{i}', kind='article_revision', week='2026-12-07',
                   theme={'slug': f'r{i}'}, stage=stage, publication=None)
        with self.db._tx() as db:
            self.db._put(db, job, 'fixture')
        return job

    def report(self):
        return summary(self.root, self.db.list_jobs(), NOW + timedelta(days=3))

    def test_two_plus_held(self):
        self.start(2)
        self.revision(1, 'error')
        self.assertIn('候補不足のため 2 本で実施', self.report())

    def test_zero(self):
        self.start(0)
        self.assertIn('候補不足のため 0 本で実施', self.report())
        self.assertEqual(revision_period(self.runtime, NOW, []), WEEK)

    def test_one(self):
        self.start(1)
        self.assertIn('候補不足のため 1 本で実施', self.report())

    def test_mixed(self):
        self.start(2)
        job = self.revision(1)
        self.assertIsNone(revision_period(self.runtime, NOW - timedelta(seconds=1), self.db.list_jobs()))
        self.assertEqual(revision_period(self.runtime, NOW, self.db.list_jobs()), WEEK)
        reserve(self.db, job, WEEK, NOW)
        self.assertNotIn('候補不足', self.report())
        record_draft(self.db, job, WEEK)
        self.assertIn('新規2本＋改稿1本', self.report())
        with self.assertRaises(ValueError):
            reserve(self.db, self.revision(2), WEEK, NOW)

    def test_revisions_only(self):
        self.start(0)
        for i in range(3):
            job = self.revision(i)
            reserve(self.db, job, WEEK, NOW)
            record_draft(self.db, job, WEEK)
        self.assertIn('新規0本＋改稿3本', self.report())
        self.assertIsNone(revision_period(self.runtime, NOW, self.db.list_jobs()))

    def test_carryover(self):
        with self.db._tx() as db:
            for i in range(2):
                self.db._put(db, dict(id=f'old{i}', stage='awaiting_approval', week='2026-12-04',
                                      theme={'slug': f'old{i}'}, publication=None), 'fixture')
        themes = self.select(2)
        self.assertEqual(len(backfill(self.db, WEEK, themes, NOW)), 1)
        self.assertIsNone(revision_period(self.runtime, NOW, self.db.list_jobs()))
        self.assertNotIn('候補不足', self.report())

    def test_published_slot_is_not_reused(self):
        self.start(2)
        job = self.revision(1)
        reserve(self.db, job, WEEK, NOW)
        record_draft(self.db, job, WEEK)
        with self.db._tx() as db:
            job.update(publication={'verified': True}, stage='published')
            self.db._put(db, job, 'fixture')
        self.assertIsNone(revision_period(self.runtime, NOW, self.db.list_jobs()))

    def test_limit(self):
        self.start(4)
        self.assertIsNone(revision_period(self.runtime, NOW, self.db.list_jobs()))
        self.assertIn('新規3本＋改稿0本', self.report())

    def test_old_hold(self):
        self.path.write_text(json.dumps(dict(status='selection_hold', eligibleCount=2)))
        self.assertIsNone(load_selection(self.root, WEEK))
        self.assertIsNone(revision_period(self.runtime, NOW, []))
        self.assertFalse(regular_due(self.root, WEEK, 0))

    def test_corruption(self):
        themes = self.select(2)
        data = json.loads(self.path.read_text())
        for bad in [themes[:1], [themes[0]] * 2]:
            self.path.write_text(json.dumps(dict(data, themes=bad)))
            with self.assertRaises(ValueError):
                load_selection(self.root, WEEK)


if __name__ == '__main__':
    unittest.main()
