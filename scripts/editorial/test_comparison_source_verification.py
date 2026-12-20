"""Exact source contracts for the two owned-comparison article pairs."""
import html
import json
import unittest

from apparel_identity import inspect_apparel_page
from catalog import (Catalog, inspect_amenity_official,
                     inspect_amenity_purchase)
from comparison_illustration import VERSION


TENTS = {
    'tent-sp-amenity-dome-2': ('SD-020', 'SNP0125A0645', '2人用',
        'B0FDB8QW62', '7005298105', '4960589865192', '5.9kg',
        '64×21×27(h)cm'),
    'tent-sp-amenity-dome-3': ('SD-030', 'SNP0125A0646', '3人用',
        'B0FDBB3PWK', '7005298115', '4960589865208', '9.0kg',
        '71×22×26(h)cm'),
}


def tent_product(pid):
    model, _, people, asin, item, _, weight, packed = TENTS[pid]
    return {'id': pid, 'name': 'Snow Peak アメニティドーム ' + people[0],
            'brand': 'snow peak', 'categoryId': 'tent',
            'specs': {'model': model, '重量': weight,
                      'サイズ': '収納サイズ:' + packed, '仕様': '対応人数：' + people},
            'imageUrl': 'https://third-party.example/' + model + '.jpg',
            'amazonUrl': 'https://www.amazon.co.jp/dp/' + asin + '?tag=OWNER',
            'affiliateUrl': 'https://hb.afl.rakuten.co.jp/ichiba/AFF/' + item}


def official(pid):
    model, sku, people, _, _, _, weight, packed = TENTS[pid]
    manual = {
        'SD-020': ('https://snowpeak-ec.s3.amazonaws.com/sys-master/'
                   'AmazonS3Images/h1b/h82/9029506990110/SD-020_manual.pdf'),
        'SD-030': ('https://snowpeak-ec.s3.amazonaws.com/sys-master/'
                   'AmazonS3Images/hc9/h37/9029507022878/SD-030_manual.pdf'),
    }[model]
    return (f'<title>アメニティドーム {people[0]}| スノーピーク(Snow Peak)</title>'
            '<div id="tab-size">'
            f'<dl><dt>メーカー品番</dt><dd>{model}</dd></dl>'
            f'<dl><dt>サイズ</dt><dd>収納サイズ:{packed}</dd></dl>'
            f'<dl><dt>重量</dt><dd>{weight}</dd></dl>'
            f'<dl><dt>仕様</dt><dd>対応人数：{people}</dd></dl>'
            f'<dl><dt>取扱方法</dt><dd><a href="{manual}">取り扱い方法</a></dd></dl>'
            f'</div><div data-bic="{sku}">関連商品ではない主商品</div>')


def amazon(pid):
    model, _, people, asin, _, _, _, _ = TENTS[pid]
    descriptor = html.escape(json.dumps(
        {'key': 'desktop-twister-sort-filter-data'}), quote=True)
    dimensions = {'sortedDimValuesForAllDims': {
        'size_name': [{'defaultAsin': asin, 'dimensionValueState': 'SELECTED',
                       'dimensionValueDisplayText': people}],
        'color_name': [{'defaultAsin': asin, 'dimensionValueState': 'SELECTED',
                        'dimensionValueDisplayText': 'ダークブラウン'}],
        'style_name': [{'defaultAsin': asin, 'dimensionValueState': 'SELECTED',
                        'dimensionValueDisplayText': 'テント'}],
    }}
    return ('<link rel="canonical" href="https://www.amazon.co.jp/family/dp/B0GKFF3JWQ">'
            '<span id="productTitle">スノーピーク(snow peak) アメニティドーム '
            'テントシリーズ キャンプ アウトドア 簡単設営</span>'
            f'<input name="ASIN" value="{asin}">'
            f'<img id="landingImage" alt="SD-020 / SD-030 {model}" src="exact.jpg">'
            f'<div id="iconfarm-pagestate-holder-0"><span data-a-state='
            f'\'{{"asin":"{asin}"}}\'></span></div>'
            f'<script type="a-state" data-a-state="{descriptor}">'
            f'{json.dumps(dimensions, ensure_ascii=False)}</script>')


def rakuten(pid):
    model, _, people, _, item, gtin, _, _ = TENTS[pid]
    url = 'https://item.rakuten.co.jp/alpen/' + item + '/'
    return (f'<link rel="canonical" href="{url}"><div itemscope '
            'itemtype="http://schema.org/Product">'
            f'<meta itemprop="name" content="スノーピーク アメニティドーム {people[0]} '
            f'{people} {model} キャンプ ドームテント snow peak">'
            f'<meta itemprop="sku" content="alpen:{item}_{item}0000000">'
            f'<meta itemprop="gtin13" content="{gtin}"></div>')


class AmenitySourceTests(unittest.TestCase):
    def test_pure_official_and_merchant_bindings_are_exact(self):
        for pid, values in TENTS.items():
            model, _, _, asin, item, gtin, _, _ = values
            product = tent_product(pid)
            official_url = 'https://ec.snowpeak.co.jp/item/' + values[1]
            self.assertEqual(model, inspect_amenity_official(
                product, official_url, official(pid))['model'])
            amazon_url = 'https://www.amazon.co.jp/dp/' + asin + '?tag=OWNER&th=1&psc=1'
            self.assertEqual(asin, inspect_amenity_purchase(
                product, amazon_url, amazon(pid), 'amazon')['merchantVariant'])
            rakuten_url = 'https://item.rakuten.co.jp/alpen/' + item + '/?variantId=' + item + '0000000&scid=af_pc_etc&sc2id=af_101_0_0'
            self.assertEqual(gtin, inspect_amenity_purchase(
                product, rakuten_url, rakuten(pid), 'rakuten')['gtin13'])

    def test_primary_identity_mutations_hold(self):
        pid = 'tent-sp-amenity-dome-2'
        product, body = tent_product(pid), amazon(pid)
        url = 'https://www.amazon.co.jp/dp/B0FDB8QW62?th=1&psc=1'
        for changed in (body.replace('"B0FDB8QW62"', '"B0FDBB3PWK"', 1),
                        body.replace('2人用', '3人用'),
                        body.replace('ダークブラウン', 'ブラウン'),
                        body.replace('テント"', '【セット】テント"')):
            self.assertIsNone(inspect_amenity_purchase(product, url, changed, 'amazon'))
        rbody = rakuten(pid)
        rurl = 'https://item.rakuten.co.jp/alpen/7005298105/?variantId=70052981050000000'
        for changed in (rbody.replace('SD-020', 'SD-030'),
                        rbody.replace('4960589865192', '4960589865208')):
            self.assertIsNone(inspect_amenity_purchase(product, rurl, changed, 'rakuten'))
        for changed in (rurl.split('?')[0], rurl + '&other=unknown'):
            self.assertIsNone(inspect_amenity_purchase(product, changed, rbody, 'rakuten'))

    def test_comparison_gather_skips_third_party_images_without_image_pass(self):
        products = [tent_product(pid) for pid in TENTS]
        hints = {p['id']: ['https://ec.snowpeak.co.jp/item/' + TENTS[p['id']][1]]
                 for p in products}
        calls = []

        def fetch(url, *_):
            calls.append(url)
            for pid, values in TENTS.items():
                if url == hints[pid][0]:
                    return {'status': 200, 'headers': {'content-type': 'text/html'},
                            'body': official(pid).encode()}
                if values[3] in url:
                    return {'status': 200, 'headers': {'content-type': 'text/html'},
                            'body': amazon(pid).encode()}
                if url == products[list(TENTS).index(pid)]['affiliateUrl']:
                    return {'status': 302, 'headers': {'location':
                        'https://item.rakuten.co.jp/alpen/' + values[4] + '/?variantId=' + values[4] + '0000000'}, 'body': b''}
                if url == 'https://item.rakuten.co.jp/alpen/' + values[4] + '/?variantId=' + values[4] + '0000000':
                    return {'status': 200, 'headers': {'content-type': 'text/html'},
                            'body': rakuten(pid).encode()}
            raise AssertionError('unexpected fetch ' + url)

        theme = {'comparisonIllustration': VERSION,
                 'slug': 'amenity-dome-2-3-sleep-layout',
                 'productIds': list(TENTS)}
        result = Catalog({'AMAZON_PARTNER_TAG': 'OWNER',
                          'RAKUTEN_AFFILIATE_ID': 'AFF'}, fetch, hints).gather(
                              theme, {'products': products})
        self.assertEqual({'facts': True, 'images': False, 'affiliate': True},
                         result['checks'])
        self.assertTrue(result['blocked'])
        self.assertEqual([], result['images'])
        self.assertFalse(any(url.startswith('https://third-party.example/') for url in calls))
        self.assertTrue(all(item['facts'] and item['affiliate'] and not item['images']
                            for item in result['evidence']['products']))


class RequestedApparelSourceTests(unittest.TestCase):
    def product(self, model, asin, color, variant):
        return {'id': 'apparel-montbell-' + model, 'brand': 'mont-bell',
                'categoryId': 'down', 'specs': {
                    'model': model, 'apparelClass': 'down', 'gender': "Men's",
                    'optionState': 'fixed', 'color': color, 'size': 'S',
                    'amazonOptionState': 'fixed', 'amazonVariant': asin,
                    'amazonColor': color, 'amazonSize': 'S',
                    'rakutenOptionState': 'fixed', 'rakutenVariant': variant,
                    'rakutenColor': color, 'rakutenSize': 'S'}}

    def test_requested_amazon_requires_active_holder(self):
        product = self.product('1101708', 'B0G7TR8HMN', 'OG', 'riv859-rs1101708og')
        descriptor = html.escape(json.dumps(
            {'key': 'desktop-twister-sort-filter-data'}), quote=True)
        state = {'sortedDimValuesForAllDims': {
            'size_name': [{'defaultAsin': 'B0G7TR8HMN', 'dimensionValueState': 'SELECTED',
                           'dimensionValueDisplayText': 'S'}],
            'color_name': [{'defaultAsin': 'B0G7TR8HMN', 'dimensionValueState': 'SELECTED',
                            'dimensionValueDisplayText': 'オレンジ(OG)'}]}}
        body = ('<link rel="canonical" href="https://www.amazon.co.jp/family/dp/B0G7XYGPJP">'
                '<span id="productTitle">[モンベル] メンズ 1101708</span>'
                '<input name="ASIN" value="B0G7TR8HMN">'
                '<img id="landingImage" alt="[モンベル] メンズ 1101708" src="exact.jpg">'
                '<div id="iconfarm-pagestate-holder-0"><span '
                'data-a-state=\'{"asin":"B0G7TR8HMN"}\'></span></div>'
                f'<script type="a-state" data-a-state="{descriptor}">'
                f'{json.dumps(state, ensure_ascii=False)}</script>')
        url = 'https://www.amazon.co.jp/dp/B0G7TR8HMN'
        self.assertIsNotNone(inspect_apparel_page(
            product, url, body, source_role='purchase', channel='amazon'))
        self.assertIsNone(inspect_apparel_page(
            product, url, body.replace('"B0G7TR8HMN"', '"B0G4QKS7GC"', 1),
            source_role='purchase', channel='amazon'))

    def test_riverall_fixed_variant_binds_primary_variant_projection(self):
        product = self.product('1101708', 'B0G7TR8HMN', 'OG', 'riv859-rs1101708og')
        canonical = 'https://item.rakuten.co.jp/riverall/riv859/'
        url = canonical + '?variantId=rs1101708og&scid=af_pc_etc&sc2id=af_101_0_0'
        info = {'variantSelectors': [
            {'label': 'サイズ', 'values': [{'value': 'S'}, {'value': 'M'}]},
            {'label': 'カラー', 'values': [{'value': 'オレンジ (OG)'}, {'value': 'ネイビー (NV)'}]}],
            'sku': [{'variantId': 'rs1101708og',
                     'merchantDefinedSkuId': 'riv859-rs1101708og',
                     'selectorValues': ['S', 'オレンジ (OG)'],
                     'images': [{'location':
                        'https://tshop.r10s.jp/riverall/cabinet/goen62/rxl1101708og.jpg',
                        'alt': 'rs1101708og.jpg'}]}]}
        body = (f'<link rel="canonical" href="{canonical}"><div itemscope '
                'itemtype="http://schema.org/Product">'
                '<meta itemprop="name" content="モンベル メンズ アルパインダウン パーカ 1101708 mont-bell">'
                '<meta itemprop="sku" content="riverall:riv859_rs1101708og">'
                '<meta itemprop="image" content="https://tshop.r10s.jp/riverall/cabinet/goen62/rxl1101708og.jpg">'
                '</div><script>window.x={"itemInfoSku":'
                + json.dumps(info, ensure_ascii=False) + '};</script>')
        binding = inspect_apparel_page(
            product, url, body, source_role='purchase', channel='rakuten')
        self.assertEqual(('rs1101708og', ['OG'], ['S']),
                         (binding['sourceVariant'], binding['colors'], binding['sizes']))
        self.assertIsNone(inspect_apparel_page(
            product, url, body.replace('riv859-rs1101708og', 'riv859-wrong'),
            source_role='purchase', channel='rakuten'))


if __name__ == '__main__':
    unittest.main()
