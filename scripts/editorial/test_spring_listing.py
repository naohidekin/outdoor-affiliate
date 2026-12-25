import unittest
from urllib.parse import urlencode

from quality import purchase_anchor_issues
from spring_listing import ARTICLE, KIND, OFFICIAL, PRODUCTS, SLUG, links


class SpringListingTests(unittest.TestCase):
    def test_only_two_bound_retailer_links_for_spring_article(self):
        references = [
            dict(kind=KIND, productId=i, model=m, jan=j, finalUrl=url, checkedAt='2026-12-25T20:00:00+09:00',
                 url='https://hb.afl.rakuten.co.jp/ichiba/abc.def/?'
                 + urlencode({'pc': url, 'link_type': 'text'}))
            for i, (m, j, url) in PRODUCTS.items()
        ]
        official = [dict(kind='manufacturer',productId=i,url=url) for i,url in OFFICIAL.items()]
        body = '\n'.join(f'[楽天市場]({r["url"]})' for r in references)
        bundle = dict(article=dict(id=ARTICLE, slug=SLUG, productIds=['tent-sp-amenity-dome-3'],content=body),
                      references=references+official)
        offers = links(bundle)
        self.assertEqual(len(offers), 2)
        self.assertEqual(purchase_anchor_issues(f'[楽天市場]({references[0]["url"]})', [],
                                                article_offers=offers), [])
        self.assertTrue(purchase_anchor_issues('[旧Amazon](https://www.amazon.co.jp/dp/B07NQQTCS1)', [],
                                               article_offers=offers))
        with self.assertRaises(ValueError):
            links(dict(bundle, article=dict(bundle['article'], slug='another-article')))
        for invalid in (dict(references[0], model='other'),
                        dict(references[0], url=references[0]['url'] + '&pc=https://example.com/')):
            with self.assertRaises(ValueError):
                links(dict(bundle, references=[invalid, references[1]]+official))
        with self.assertRaises(ValueError):
            links(dict(bundle, references=official))
