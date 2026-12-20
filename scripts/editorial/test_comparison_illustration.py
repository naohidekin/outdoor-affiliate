import copy
import unittest

from comparison_illustration import VERSION, bind, references_binding, requested, validate_bundle, validate_source


class ComparisonIllustrationTests(unittest.TestCase):
    def setUp(self):
        self.slug = 'amenity-dome-2-3-sleep-layout'
        self.ids = ['tent-sp-amenity-dome-2', 'tent-sp-amenity-dome-3']
        refs = [{'productId': pid, 'kind': 'manufacturer-spec', 'url': 'https://example.test/spec',
                 'text': pid, 'checkedAt': '2026-12-20T12:00:00+09:00'} for pid in self.ids]
        self.bundle = {
            'article': {'slug': self.slug, 'productIds': self.ids},
            'products': [{'id': pid, 'affiliateUrl': 'https://example.test/r/' + pid,
                          'amazonUrl': 'https://example.test/a/' + pid} for pid in self.ids],
            'references': refs,
        }
        refs_ids, source_sha = references_binding(refs)
        digest = 'a' * 64
        url = 'https://example.test/storage/v1/object/public/editorial-social-cards/aa/' + digest + '.png'
        self.proof = {
            'id': 'illustration:' + digest[:20], 'url': url, 'finalUrl': url,
            'role': 'eyecatch', 'ownership': 'owned_editorial_illustration', 'depictsRealProduct': False,
            'sha256': digest, 'size': 40000, 'width': 1200, 'height': 630, 'contentType': 'image/png',
            'verified': True, 'referenceIds': refs_ids, 'compositionSha256': 'b' * 64,
            'rendererEvidence': {
                'version': 'editorial-illustration-v1', 'passed': True, 'evidencePassed': True,
                'networkRequests': 0, 'sourceIds': refs_ids, 'sourceReceiptSha256': source_sha,
                'pngSha256': digest, 'bytes': 40000, 'contentHash': 'b' * 64,
            },
        }

    def test_scope_cannot_be_reused_or_reordered(self):
        self.assertTrue(requested({'comparisonIllustration': VERSION, 'slug': self.slug, 'productIds': self.ids}))
        for slug, product_ids in [('other', self.ids), (self.slug, self.ids[::-1])]:
            with self.assertRaises(ValueError):
                requested({'comparisonIllustration': VERSION, 'slug': slug, 'productIds': product_ids})

    def test_binds_image_and_each_merchant(self):
        bind(self.bundle, self.proof)
        self.assertEqual(validate_bundle(self.bundle), self.proof)
        for field in ('affiliateUrl', 'amazonUrl'):
            revised = copy.deepcopy(self.bundle)
            revised['products'][0][field] = 'https://example.test/incorrect'
            with self.assertRaisesRegex(ValueError, 'approval links changed'):
                validate_bundle(revised)

    def test_requires_every_merchant(self):
        self.bundle['products'][0]['amazonUrl'] = ''
        with self.assertRaisesRegex(ValueError, 'requires both stores'):
            bind(self.bundle, self.proof)

    def test_approval_cannot_reuse_diagram_with_other_bytes_or_sources(self):
        bind(self.bundle, self.proof)
        revised = copy.deepcopy(self.bundle)
        revised['images'][0]['rendererEvidence']['pngSha256'] = 'c' * 64
        with self.assertRaisesRegex(ValueError, 'renderer binding invalid'):
            validate_bundle(revised)
        self.bundle['references'][0]['text'] = 'different evidence'
        with self.assertRaisesRegex(ValueError, 'renderer binding invalid'):
            validate_bundle(self.bundle)

    def test_source_rejects_inexact_or_unattributed_destination_before_rendering(self):
        env = {'RAKUTEN_AFFILIATE_ID': 'camp-ref', 'AMAZON_PARTNER_TAG': 'camp-22'}
        products = [
            {'id': pid, 'affiliateUrl': 'https://hb.afl.rakuten.co.jp/ichiba/camp-ref/?pc=https://item.rakuten.co.jp/alpen/' + str(i),
             'amazonUrl': 'https://www.amazon.co.jp/dp/B0FDBB3PW' + str(i) + '?tag=camp-22'}
            for i, pid in enumerate(self.ids)
        ]
        evidence = [{
            'productId': p['id'], 'facts': True,
            'destinations': [{'channel': 'rakuten', 'url': p['affiliateUrl'], 'verified': True},
                             {'channel': 'amazon', 'url': p['amazonUrl'], 'verified': True}],
        } for p in products]
        data = {'products': products, 'evidence': {'products': evidence}}
        validate_source(data, env)
        data['evidence']['products'][0]['destinations'][0]['url'] = products[1]['affiliateUrl']
        with self.assertRaisesRegex(ValueError, 'verified merchant route'):
            validate_source(data, env)
        data['evidence']['products'][0]['destinations'][0]['url'] = 'https://example.test/product'
        products[0]['affiliateUrl'] = 'https://example.test/product'
        with self.assertRaisesRegex(ValueError, 'verified merchant route'):
            validate_source(data, env)

    def test_photo_cannot_be_added(self):
        bind(self.bundle, self.proof)
        self.bundle['images'].append({'role': 'product'})
        with self.assertRaisesRegex(ValueError, 'exact product and image scope'):
            validate_bundle(self.bundle)
