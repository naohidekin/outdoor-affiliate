"""Offline approval-card renewal and weekly-report tests."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from approval_delivery import EXPIRED_UNAPPROVED
from dispatcher import DeterministicDispatcher
from ledger import JST, Ledger, fingerprint
from reporting import Reporter
from runtime import Runtime
from test_reporting import SlackFake

NOW = datetime(2026, 12, 1, 10, tzinfo=JST)
SCOPE = dict(team_id='T', app_id='A', user_id='U', channel_id='C', thread_ts='1.0')


class ApprovalDeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'ledger'
        self.ledger = Ledger(self.root, 'U')
        self.config = {'stateRoot': str(self.root), 'reportsEnabled': True}
        self.dispatcher = DeterministicDispatcher(SimpleNamespace(ledger=self.ledger, root=self.root))

    def review(self, revision):
        return dict(passed=True, score=8, fingerprint=revision,
                    evidence=dict.fromkeys(('facts','images','affiliate','medical','render'), True),
                    polish={'model': 'gemini-3.8-flash', 'validated': True})

    def review_job(self, kind):
        job = self.ledger.create_candidate({'slug': kind+'-test', 'title': 'title'}, NOW)
        bundle = dict(article={'title': kind+' title', 'body': 'Body'}, products=[], images=[],
                      brief={'goal': 'test'}, references=['https://example.test/reference'])
        job = self.ledger.save_bundle(job['id'], bundle)
        self.ledger.record_review(job['id'], job['revision'], self.review(job['revision']))
        if kind == 'article':
            return self.ledger.get_job(job['id'])
        req = self.ledger.create_request(job['id'], now=NOW)
        self.ledger.mark_delivered(req['request_id'], SCOPE, '2.0')
        self.ledger.decide(dict(req['payload'], **SCOPE, event_id='article-approval',
                                action_id='camp_review_approve', card_ts='2.0'), SCOPE, NOW)
        url = 'https://camp-gear-lab.com/articles/social-test'
        self.ledger.record_publication(job['id'], job['revision'], {
            'verified': True, 'url': url,
            'readback': {'verified': True, 'fingerprint': job['revision']}})
        proposal = {'text':'X article announcement', 'url':url, 'replyText':url, 'platform':'x'}
        return self.ledger.record_social(job['id'], proposal, self.review(fingerprint(proposal)))

    def check_renewal(self, kind):
        job = self.review_job(kind)
        id = job['id']
        req = self.ledger.create_request(id, kind, NOW, limit_renewal=True)
        self.ledger.mark_delivered(req['request_id'], SCOPE, '3.0')
        expiry = NOW + timedelta(days=7)
        self.assertEqual((False, None), self.dispatcher._delivery_needed(id, kind, expiry-timedelta(seconds=1)))
        self.assertEqual((True, None), self.dispatcher._delivery_needed(id, kind, expiry))
        allowed = expiry.replace(hour=23,minute=59) + timedelta(days=1)
        renewed = self.ledger.create_request(id, kind, allowed, limit_renewal=True)
        self.assertEqual(req['request_id'], renewed['resendOf'])
        self.assertNotEqual(req['nonce'], renewed['nonce'])
        self.assertEqual(req['manifest_hash'], renewed['manifest_hash'])
        self.assertEqual(renewed, Ledger(self.root, 'U').create_request(
            id, kind, allowed, limit_renewal=True))
        self.ledger.mark_delivered(renewed['request_id'], SCOPE, '4.0')
        expired_twice = allowed + timedelta(days=7)
        self.assertEqual((False, EXPIRED_UNAPPROVED), self.dispatcher._delivery_needed(id, kind, expired_twice))
        with self.assertRaisesRegex(ValueError, EXPIRED_UNAPPROVED):
            self.ledger.create_request(id, kind, expired_twice, limit_renewal=True)
        latest = self.ledger.get_job(id)
        self.assertIsNone((latest if kind=='article' else latest['social'])['approval'])
        slack = SlackFake()
        self.assertEqual('verified', Reporter(self.config, slack).send(
            'weekly', [latest], now=expired_twice, manual=True)['status'])
        self.assertIn('【期限切れ・未承認】', slack.messages[0])
        self.assertIn(kind + ' title', slack.messages[0])
        self.assertNotIn(renewed['nonce'], slack.messages[0])

    def test_article_expired_once_then_no_third_card(self):
        self.check_renewal('article')

    def test_x_expired_once_then_no_third_card(self):
        self.check_renewal('social')

    def test_next_day_boundary_discards_unsent_renewal(self):
        job = self.review_job('article')
        id = job['id']
        req = self.ledger.create_request(id, now=NOW, limit_renewal=True)
        self.ledger.mark_delivered(req['request_id'], SCOPE, '3.0')
        deadline = (NOW + timedelta(days=9)).replace(hour=0)
        created = self.ledger.create_request(id, now=deadline-timedelta(seconds=1), limit_renewal=True)
        self.assertEqual(req['request_id'], created['resendOf'])
        self.assertEqual((False, EXPIRED_UNAPPROVED), self.dispatcher._delivery_needed(id, 'article', deadline))

    def test_recorded_delivery_uncertainty_does_not_replay(self):
        job = self.review_job('article')
        id = job['id']
        req = self.ledger.create_request(id, now=NOW, limit_renewal=True)
        self.ledger.mark_delivered(req['request_id'], SCOPE, '3.0')
        expiry = NOW + timedelta(days=7)
        renewed = self.ledger.create_request(id, now=expiry, limit_renewal=True)
        marker = self.root / 'deliveries' / (renewed['request_id']+'.json')
        marker.parent.mkdir()
        marker.write_text('{"status":"in_flight"}')
        self.assertEqual((False, 'delivery_requires_reconciliation'),
                         self.dispatcher._delivery_needed(id, 'article', expiry))

    def test_runtime_stops_before_contacting_slack_for_terminal_card(self):
        runtime = SimpleNamespace(ledger=self.ledger, root=self.root,
                                  _require_running=lambda:None)
        with patch.object(self.ledger,'approval_delivery',
                          return_value=(EXPIRED_UNAPPROVED,None)):
            self.assertEqual({'status':EXPIRED_UNAPPROVED,'deferred':True},
                             Runtime.deliver(runtime,'fixture','article'))


if __name__ == '__main__':
    unittest.main()
