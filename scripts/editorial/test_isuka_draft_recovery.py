import unittest
from unittest.mock import patch

from isuka_draft_recovery import correct, eligible, JOB_ID, REASON
from ledger import fingerprint


class IsukaDraftRecoveryTest(unittest.TestCase):
    def test_exact_cache_removes_only_the_disputed_paragraph_and_faq(self):
        old = {'article': {
            'content': '前文\n\nメーカー公式に記載されている仕様で確認できたのは、フィルパワー以外です。\n\n後文',
            'faqs': [{'question': question, 'answer': '回答'} for question in
                     ('サイズは？', 'フィルパワーはどれくらいですか？', '色は？', '収納は？')],
        }, 'brief': {'format': 'guide'}}
        with patch('isuka_draft_recovery.OUTPUT_HASH', fingerprint(old)):
            new = correct(old)
            self.assertIn('フィルパワー', old['article']['content'])
            self.assertEqual(new['article']['content'], '前文\n\n後文')
            self.assertEqual(new['brief'], old['brief'])
            self.assertEqual(len(new['article']['faqs']), 3)
            old['article']['content'] += '改変'
            with self.assertRaisesRegex(ValueError, 'bytes changed'):
                correct(old)

    def test_excludes_other_jobs_known_approvals_and_other_errors(self):
        old = {'id': JOB_ID, 'kind': 'article_revision', 'revisionContext': {'isukaUpdate': {}},
               'stage': 'error', 'error': {'reason': REASON}}
        self.assertTrue(eligible(old))
        for edit in ({'id': 'other'}, {'approval': {}}, {'bundle': {}},
                     {'stage': 'candidate'}, {'error': {'reason': 'other'}}):
            self.assertFalse(eligible({**old, **edit}))
