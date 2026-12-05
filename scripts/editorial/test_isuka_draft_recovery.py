import unittest
from unittest.mock import patch

from isuka_draft_recovery import (bind_nite_reference, correct, correct_title, eligible,
                                  JOB_ID, NEW_TITLE, NITE_URL, OLD_TITLE, REASON)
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

    def test_title_correction_preserves_the_rest_of_the_article(self):
        article = {'title': OLD_TITLE, 'content': '承認に出す本文', 'productIds': ['sb-isuka-151614']}
        expected = {**article, 'title': NEW_TITLE}
        correct_title(article)
        self.assertEqual(article, expected)
        with self.assertRaisesRegex(ValueError, 'old title changed'):
            correct_title(article)

    def test_reference_is_exact_and_attached_to_render_and_source(self):
        bundle = {'article': {'content': f'[NITE]({NITE_URL})'}, 'references': []}
        gathered = {'references': []}

        def source(url, headers):
            self.assertEqual(url, NITE_URL)
            return {'url': url, 'headers': {'content-type': 'text/html; charset=utf-8'},
                    'body': ('電気マット、電気毛布、電気あんかの事故。'
                             '就寝中はスイッチを切って眠りましょう。').encode()}

        bind_nite_reference(bundle, gathered, source)
        self.assertEqual(bundle['references'], gathered['references'])
        self.assertEqual(bundle['references'][0]['url'], NITE_URL)
        with self.assertRaisesRegex(ValueError, 'already bound'):
            bind_nite_reference(bundle, gathered, source)
