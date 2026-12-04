import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from index_tracking import index_diagnosis, instant, track_publications


class IndexTrackingTests(unittest.TestCase):
    def test_index_diagnosis_uses_google_evidence_and_handles_old_receipts(self):
        url = 'https://camp-gear-lab.com/articles/example'
        cases = (
            ({'verdict': 'NEUTRAL', 'coverageState': 'URL is unknown to Google',
              'pageFetchState': 'PAGE_FETCH_STATE_UNSPECIFIED'}, 'google_has_no_url_record'),
            ({'verdict': 'FAIL', 'pageFetchState': 'SERVER_ERROR'}, 'google_fetch_issue'),
            ({'verdict': 'FAIL', 'robotsTxtState': 'DISALLOWED'}, 'robots_txt_blocked'),
            ({'verdict': 'FAIL', 'pageFetchState': 'BLOCKED_ROBOTS_TXT'}, 'robots_txt_blocked'),
            ({'verdict': 'FAIL', 'indexingState': 'BLOCKED_BY_ROBOTS_TXT'}, 'robots_txt_blocked'),
            ({'verdict': 'FAIL', 'indexingState': 'BLOCKED_BY_HTTP_HEADER'}, 'noindex_reported'),
            ({'verdict': 'PASS', 'pageFetchState': 'SUCCESSFUL',
              'googleCanonical': url + '-other'}, 'canonical_differs'),
            ({'verdict': 'NEUTRAL', 'lastCrawlTime': '2026-12-04T01:00:00Z'},
             'crawled_without_confirmed_index'),
            ({'verdict': 'NEUTRAL'}, 'not_indexed_reason_unconfirmed'),
            ({'error': 'access_denied'}, 'inspection_unavailable'),
        )
        for proof, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(expected, index_diagnosis(url, {'inspection': proof}))

    def test_validated_historical_index_proof_avoids_requery_and_preserves_source(self):
        from ledger import fingerprint
        from unittest.mock import Mock
        at = '2026-11-13T09:00:00+09:00'
        url = 'https://camp-gear-lab.com/articles/example'
        publication = dict(at=at, url=url, revision='rev', verified=True,
                           readback=dict(verified=True, fingerprint='rev'))
        job = dict(id='article', revision='rev', publication=publication)
        key = fingerprint(['article', 'rev', at])
        projection = {'reconciledSources': [{'recordType': 'index_tracking', 'jobId': 'article',
            'revision': 'rev', 'sourceIdentity': {'path': 'index-tracking/' + key + '.json'},
            'proofs': [{'kind': 'same_version_indexed', 'observedAt': '2026-11-14T01:00:00Z',
                        'evidenceIdentity': {'path': 'deployments/proof.json'}}]}]}
        with tempfile.TemporaryDirectory() as directory, \
                patch('record_reconciliation.project_reconciliations', return_value=projection), \
                patch('index_tracking.read_sitemap') as sitemap, \
                patch('index_tracking.inspect_url') as inspect:
            root = Path(directory)
            source = root / 'index-tracking' / (key + '.json')
            source.parent.mkdir()
            source.write_text('{"checks":[{"index":"not_indexed"}]}')
            original = source.read_bytes()
            save = Mock()
            result = track_publications([job], root, {},
                dict(indexTrackingEnabled=True, indexTrackingSince=at), instant(at), save)
            self.assertEqual('evidence_reconciled', result[0]['resolution'])
            self.assertEqual('indexed', result[0]['latest']['index'])
            self.assertEqual('confirmed', result[0]['diagnosis'])
            self.assertEqual(original, source.read_bytes())
            inspect.assert_not_called()
            sitemap.assert_not_called()
            save.assert_not_called()

    def test_verified_revision_is_inspected_at_publication_then_days_one_and_seven(self):
        at = '2026-11-10T09:00:00+09:00'
        url = 'https://camp-gear-lab.com/articles/example'
        publication = dict(at=at, url=url, revision='revision', verified=True,
                           remoteUpdatedAt='2026-11-10T00:00:00Z',
                           readback=dict(verified=True, fingerprint='revision'))
        job = dict(id='article', revision='revision', publication=publication)
        draft = dict(id='draft', revision='revision', publication=None)
        config = dict(indexTrackingEnabled=True, indexTrackingSince=at)
        started = instant(at)

        def save(path, value):
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(value))

        with (tempfile.TemporaryDirectory() as directory,
              patch('index_tracking.read_sitemap', return_value={url: at}),
              patch('index_tracking.inspect_url', side_effect=[
                  {'verdict': 'NEUTRAL'}, {'verdict': 'NEUTRAL'},
                  {'verdict': 'PASS', 'googleCanonical': url}]) as inspect):
            root = Path(directory)
            for day, calls in [(0, 1), (0, 1), (1, 2), (6, 2), (7, 3), (8, 3)]:
                result = track_publications([draft, job], root, {}, config,
                                            started + timedelta(days=day), save)
                self.assertEqual(len(result), 1)
                self.assertEqual(inspect.call_count, calls)
            self.assertEqual(result[0]['latest']['sitemap'], 'current')
            self.assertEqual(result[0]['latest']['index'], 'indexed')
            self.assertIsNone(result[0]['nextAt'])
