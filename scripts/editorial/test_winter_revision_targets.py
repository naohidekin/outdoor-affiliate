from isuka_revision_source import IMAGE_URL
"""Exact revision targets, using synthetic snapshots only."""
import copy
import unittest
from unittest.mock import Mock

from ledger import fingerprint
import test_runtime
from revisions import TARGETS, validated_context, validate_context, validate_revision_bundle


EXISTING = [('article-024', 'firepit-beginner-guide'),
            ('article-005', 'single-burner-ranking'),
            ('article-002', 'landlock-vs-landnest-shelter')]
ADDITIONS = [
    ('3082b43c-a612-4ae0-926e-8bd86c6ab84e', 'autumn-camp-classic-fleece-comparison'),
    ('winter-camp-heating-comparison-p1', 'winter-camp-heating-comparison'),
    ('camp-kerosene-stove-8xzl2p', 'camp-kerosene-stove-comparison'),
    ('article-010', 'rainwear-ranking'),
    ('article-043', 'autumn-camp-clothing-layering-guide'),
    ('article-42e59288744a55545f896d2d', 'montbell-light-alpine-down-parka-1101606-guide'),
    ('article-8f054533b5f8f9b202caeb03', 'montbell-plasma1000-vs-light-alpine-down-comparison'),
    ('f8d6310b-ed5b-476c-b493-41db04b908cf', 'tent-setup-tips-spring'),
    ('e9755060-ccc7-43fe-8b60-c2563ce083da', 'winter-sleeping-bag-ranking'),
]


def fixture(id, slug):
    stamp = '2026-11-01T00:00:00+09:00'
    product = dict(id='fixture-product', updatedAt=stamp)
    return dict(baseArticle=dict(id=id, slug=slug, status='published', content='Fixture source',
                                 productIds=[product['id']], tags=[], createdAt=stamp,
                                 updatedAt=stamp, publishedAt=stamp),
                changeSummary='Fixture correction', editorialCorrectionInstructions='Fixture only',
                verifiedAuthorFacts=[], targetProductIds=[product['id']], productRemovalReasons={},
                baseProducts=[product], candidateProducts=[copy.deepcopy(product)])


def isuka_fixture():
    spec = fixture(*ADDITIONS[-1])
    spec['baseArticle'].update(title='既存の冬用寝袋ガイド', productIds=[], categoryId='sleeping-bag',
                               eyecatch='https://images.example.org/original.jpg')
    product = dict(id='sb-isuka-151614', categoryId='sleeping-bag',
                   name='イスカ エアドライト670 タン（151614）', brand='イスカ',
                   specs={'model': '151614', 'カラー': 'タン', '最大長': '80×213cm',
                          '収納サイズ': 'φ20×34cm', '羽毛量': '670g'},
                   updatedAt=spec['baseArticle']['updatedAt'], createdAt=spec['baseArticle']['createdAt'],
                   price=0, description='', rating=0,
                   imageUrl=IMAGE_URL,
                   affiliateUrl=('https://hb.afl.rakuten.co.jp/ichiba/ref/'
                                  '?pc=https%3A%2F%2Fitem.rakuten.co.jp%2Fnaturum%2F3061439%2F'),
                   amazonUrl='https://www.amazon.co.jp/dp/B08HXHNL96/?tag=camp78-22')
    proofs = dict(
        cover=dict(url='https://images.example.org/storage/v1/object/public/editorial-social-cards/aa/'
                       + 'a' * 64 + '.png', sha256='a' * 64,
                   size=256, contentType='image/png', verified=True, role='eyecatch'),
        bodyPhoto=dict(url=product['imageUrl'], sha256='b' * 64,
                       size=512, contentType='image/jpeg', verified=True, role='product'))
    spec.update(targetProductIds=[product['id']], baseProducts=[],
                candidateProducts=[product], isukaUpdate=proofs)
    spec['baseArticle']['content'] = 'Fixture source\n\n既存の安全上の注意。\n\n最後の段落。'
    spec['editorialCorrectionInstructions'] += (
        '\n[[ISUKA_PRESERVE]]\n既存の安全上の注意。\n[[/ISUKA_PRESERVE]]')
    return spec


class IsukaRuntimeTests(unittest.TestCase):
    setUp = test_runtime.RuntimeTests.setUp
    tearDown = test_runtime.RuntimeTests.tearDown

    def run_fixture(self, *, drift=None, product_rows=()):
        from test_inherited_advice import context as presentation

        spec = isuka_fixture()
        product = spec['candidateProducts'][0]
        base = spec['baseArticle']
        job = self.runtime.ledger.request_revision(spec)
        self.runtime.config['socialCardsEnabled'] = True
        self.runtime.env['SUPABASE_URL'] = 'https://images.example.org'
        self.runtime.env['RAKUTEN_AFFILIATE_ID'] = 'ref'
        self.runtime.social_cards = Mock()
        self.runtime.social_cards.build.side_effect = AssertionError('unexpected social card')
        draft = test_runtime.bundle()
        draft['article'].update(title='冬の寝袋を選ぶ', categoryId='sleeping-bag',
                                productIds=[product['id']], tags=[],
                                content='既存の安全上の注意。\n\n'
                                '[マット](/articles/mat-guide)と[寝袋](/articles/sleeping-guide)。\n\n'
                                + '根拠のある説明です。' * 340
                                + '\n\n{{product:sb-isuka-151614}}')
        draft['brief']['format'] = 'guide'
        draft['products'] = [product]
        self.models.draft = Mock(return_value=draft)
        cover, photo = (spec['isukaUpdate'][key] for key in ('cover', 'bodyPhoto'))
        source = dict(products=[product], catalog=[product], references=draft['references'],
                      images=[dict(photo, productId=product['id']), copy.deepcopy(cover)],
                      checks={'facts': True, 'images': True, 'affiliate': True})
        if drift == 'photo':
            source['images'][0]['sha256'] = 'c' * 64
        self.runtime.catalog.gather_revision = Mock(return_value=source)
        self.models.polish = Mock(wraps=self.models.polish)
        if drift == 'polish':
            self.models.polish.side_effect = lambda text, _: {
                'content': text.replace('既存の安全上の注意。', '違う注意。'), 'model': 'gemini-3.8-flash'}
        self.runtime.renderer = Mock(return_value={
            'passed': True, 'clicksVerified': {'desktop': [1], 'mobile': [1]},
            'inheritedPresentationContext': presentation(base['slug']),
            'imageReadback': [] if drift == 'render' else [cover, photo],
        })
        self.runtime._make_article(job, dict(
            revisionArticles=[base], products=list(product_rows),
            editorialRules='Fixture'))
        return self.runtime.ledger.get_job(job['id'])

    def test_native_pipeline_inserts_and_locks_block_before_polish_without_social_card(self):
        job = self.run_fixture()
        self.assertEqual('review', job['stage'])
        self.assertEqual([], self.writes)
        self.assertIsNone(job['approval'])
        self.runtime.catalog.gather_revision.assert_called_once()
        draft_context = self.models.draft.call_args.args[1]
        self.assertIn('フィルパワー', draft_context['editorialCorrectionInstructions'])
        source, brief = self.models.polish.call_args.args
        self.assertIn('既存の安全上の注意。', brief['protected'])
        self.assertIn('羽毛量は670g', source)
        self.assertIn('](' + job['bundle']['products'][0]['affiliateUrl'] + ')', source)
        self.assertEqual(source, job['bundle']['article']['content'])
        self.runtime.renderer.assert_called_once()
        self.runtime.social_cards.build.assert_not_called()

    def test_source_photo_digest_drift_stops_before_models(self):
        with self.assertRaisesRegex(ValueError, 'ISUKA image readback'):
            self.run_fixture(drift='photo')
        self.models.draft.assert_not_called()

    def test_changed_preserved_safety_prose_stops_before_renderer(self):
        with self.assertRaisesRegex(ValueError, 'ISUKA preserved baseline prose changed'):
            self.run_fixture(drift='polish')
        self.runtime.renderer.assert_not_called()

    def test_live_catalog_conflict_stops_before_gather(self):
        product = dict(isuka_fixture()['candidateProducts'][0], name='other')
        with self.assertRaisesRegex(ValueError, 'revision_live_product_baseline_changed'):
            self.run_fixture(product_rows=[product])
        self.runtime.catalog.gather_revision.assert_not_called()

    def test_duplicate_catalog_rows_stop_before_gather(self):
        product = isuka_fixture()['candidateProducts'][0]
        with self.assertRaisesRegex(ValueError, 'revision_live_product_baseline_changed'):
            self.run_fixture(product_rows=[product, product])
        self.runtime.catalog.gather_revision.assert_not_called()

    def test_read_only_stage_precedes_owner_delivery_for_exact_existing_row(self):
        product = isuka_fixture()['candidateProducts'][0]
        job = self.run_fixture(product_rows=[dict(product, yahooUrl=None, availability=None)])
        self.runtime.ledger.record_astra_review(job['id'], job['revision'], {
            'passed': True, 'issues': [], 'fingerprint': job['revision'], 'reviewedBy': 'Astra',
            'evidence': {'summary': 'Offline complete bundle review fixture'},
        })
        observed = []
        def publish(action, candidate):
            observed.append(action)
            self.assertEqual(job['revision'], candidate['revision'])
            return {'status': 'private_revision', 'revision': candidate['revision'],
                    'articleId': candidate['bundle']['article']['id']}
        def deliver(*args):
            observed.append('deliver')
            return [{'verified': True}], '1793000000.123456'
        self.runtime.publisher = publish
        self.runtime.slack.deliver = deliver
        self.assertEqual('delivered', self.runtime.deliver(job['id'])['status'])
        self.assertEqual(['stage-revision', 'deliver'], observed)
        self.assertIsNone(self.runtime.ledger.get_job(job['id'])['approval'])

    def test_staging_checks_exact_revision_before_opening_approval(self):
        job = self.run_fixture()
        self.runtime.ledger.record_astra_review(job['id'], job['revision'], {
            'passed': True, 'issues': [], 'fingerprint': job['revision'], 'reviewedBy': 'Astra',
            'evidence': {'summary': 'Offline complete bundle review fixture'},
        })
        self.runtime.publisher = Mock(return_value={
            'status': 'private_revision', 'articleId': job['bundle']['article']['id'],
            'revision': 'c' * 64,
        })
        with self.assertRaisesRegex(ValueError, 'ISUKA private revision staging failed'):
            self.runtime.deliver(job['id'])
        self.assertEqual([], self.slack.deliveries)
        self.assertIsNone(self.runtime.ledger.get_job(job['id'])['approval'])

    def test_render_requires_both_image_byte_receipts(self):
        with self.assertRaisesRegex(ValueError, 'ISUKA rendered image readback'):
            self.run_fixture(drift='render')


class IsukaRevisionTests(unittest.TestCase):
    def test_exact_scope_admits_new_product_without_patches(self):
        spec = isuka_fixture()
        context = validated_context(spec)
        self.assertEqual([], context['productPatches'])
        self.assertEqual(context, validate_context(context))
        self.assertEqual(spec['isukaUpdate'], context['isukaUpdate'])

    def test_rejects_scope_and_manifest_drift(self):
        for change in (
            lambda s: s['baseArticle'].update(id='article-024', slug='firepit-beginner-guide'),
            lambda s: s['baseArticle'].update(productIds=['sb-isuka-151614']),
            lambda s: s.update(baseProducts=s['candidateProducts']),
            lambda s: s['candidateProducts'][0].update(categoryId='tent'),
            lambda s: s['candidateProducts'][0].update(name='イスカ エアドライト480'),
            lambda s: s['candidateProducts'][0].update(brand='other'),
            lambda s: s['candidateProducts'][0]['specs'].update(羽毛量='480g'),
            lambda s: s['isukaUpdate']['cover'].update(url='https://images.example.org/other.png'),
            lambda s: s['baseArticle'].update(content='Excerpt changed'),
            lambda s: s['candidateProducts'][0].update(price=None),
            lambda s: s.update(targetProductIds=['sb-isuka-151614', 'sb-nanga-002']),
            lambda s: s.update(analysisBinding=None),
            lambda s: s['isukaUpdate']['cover'].update(verified=1),
            lambda s: s['isukaUpdate']['cover'].update(size=True),
            lambda s: s['isukaUpdate']['cover'].update(sha256='bad'),
            lambda s: s['isukaUpdate']['cover'].update(role='product'),
            lambda s: s['isukaUpdate']['bodyPhoto'].update(url='https://images.example.org/other.jpg'),
            lambda s: s['candidateProducts'][0].update(amazonUrl=''),
        ):
            spec = isuka_fixture()
            change(spec)
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                validated_context(spec)

    def test_bundle_binds_photo_caption_routes_and_cover_bytes(self):
        from revisions import isuka_body_block

        context = validated_context(isuka_fixture())
        job = dict(revisionContext=context)
        cover = context['isukaUpdate']['cover']
        photo = context['isukaUpdate']['bodyPhoto']
        article = dict(context['baseArticle'], author='ギア男', eyecatch=cover['url'],
                       productIds=context['targetProductIds'],
                       content='既存の安全上の注意。\n\n' + isuka_body_block(context))
        bundle = dict(article=article, products=context['candidateProducts'],
                      revisionContext=context,
                      images=[cover, dict(photo, productId=context['targetProductIds'][0])])
        validate_revision_bundle(job, bundle, require_presentation=False)
        for change in (
            lambda b: b['article'].update(eyecatch=photo['url']),
            lambda b: b['article'].update(content='```\n' + article['content'] + '\n```'),
            lambda b: b['article'].update(content=article['content'].replace(photo['url'], cover['url'])),
            lambda b: b['article'].update(content=article['content'].replace('camp78-22', 'different-22')),
            lambda b: b['article'].update(content=article['content'] + '\n\n[別の購入先](https://www.amazon.co.jp/dp/B000000002)'),
            lambda b: b['article'].update(content=article['content'] + '\n\n[別の購入先](https://store.shopping.yahoo.co.jp/example/item.html)'),
            lambda b: b['article'].update(excerpt='メーカーのフィルパワーは770FPです。'),
            lambda b: b['images'][0].update(sha256='c' * 64),
            lambda b: b['images'][1].pop('productId'),
            lambda b: b['article'].update(generationMeta={'socialCard': {}}),
        ):
            changed = copy.deepcopy(bundle)
            change(changed)
            self.assertNotEqual(fingerprint(bundle), fingerprint(changed))
            with self.subTest(bundle=changed), self.assertRaises(ValueError):
                validate_revision_bundle(job, changed, require_presentation=False)


class WinterRevisionTargetsTests(unittest.TestCase):
    def test_winter_sleeping_bag_adds_only_the_unchanged_exact_catalog_pair(self):
        spec = fixture(*ADDITIONS[-1])
        spec['baseArticle'].update(productIds=[], categoryId='sleeping-bag')
        ids = ['sb-nanga-002', 'sb-nanga-003']
        products = [dict(spec['baseProducts'][0], id=id, categoryId='sleeping-bag') for id in ids]
        spec.update(targetProductIds=ids, baseProducts=products, candidateProducts=copy.deepcopy(products))
        context = validated_context(spec)
        self.assertEqual([], context['baseArticle']['productIds'])
        self.assertEqual([], context['productPatches'])
        self.assertEqual(context, validate_context(context))
        wrong = copy.deepcopy(spec)
        wrong['candidateProducts'][0]['name'] = 'different'
        with self.assertRaisesRegex(ValueError, 'catalog rows must be unchanged'):
            validated_context(wrong)
        spec['targetProductIds'] = ids[::-1]
        with self.assertRaisesRegex(ValueError, 'revision target product set invalid'):
            validated_context(spec)

    def test_exact_allowlist_and_priority(self):
        self.assertEqual(EXISTING + ADDITIONS, list(TARGETS.items()))
        for id, slug in EXISTING + ADDITIONS:
            with self.subTest(id=id):
                context = validated_context(fixture(id, slug))
                self.assertEqual(context, validate_context(context))

    def test_swapped_slugs_and_unlisted_targets_rejected(self):
        pairs = EXISTING + ADDITIONS
        for id, slug in pairs:
            for other_id, other_slug in pairs:
                if other_id == id:
                    continue
                with self.subTest(id=id, slug=other_slug), self.assertRaisesRegex(ValueError, 'target invalid'):
                    validated_context(fixture(id, other_slug))
            for bad_id, bad_slug in [('unlisted', slug), (id, slug + '-unlisted'), ('unlisted', 'unlisted')]:
                with self.subTest(id=bad_id, slug=bad_slug), self.assertRaisesRegex(ValueError, 'target invalid'):
                    validated_context(fixture(bad_id, bad_slug))

    def test_new_targets_keep_product_subset_and_baseline_binding(self):
        for id, slug in ADDITIONS:
            with self.subTest(id=id):
                value = fixture(id, slug)
                value['targetProductIds'].append('new-product')
                with self.assertRaisesRegex(ValueError, 'target product set invalid'):
                    validated_context(value)
                context = validated_context(fixture(id, slug))
                context['baseArticle']['content'] += ' drift'
                with self.assertRaisesRegex(ValueError, 'baseline binding changed'):
                    validate_context(context)


if __name__ == '__main__':
    unittest.main()
