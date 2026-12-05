import unittest

from catalog import CatalogError
from isuka_revision_source import AMAZON, IMAGE_URL, MAKER, PRODUCT_ID, RAKUTEN, SPECIFICATIONS, gather
from urllib.parse import quote


class IsukaSourceTest(unittest.TestCase):
    def setUp(self):
        self.rakuten = 'https://hb.afl.rakuten.co.jp/ichiba/camp/?pc=' + quote(RAKUTEN, safe='')
        self.amazon = AMAZON + '?tag=camp'
        self.cover = {'url': 'https://example.org/cover.png', 'sha256': 'a'*64, 'size': 44,
                      'contentType': 'image/png', 'role': 'eyecatch', 'verified': True}
        self.photo = {'url': IMAGE_URL, 'sha256': 'b'*64, 'size': 45,
                      'contentType': 'image/jpeg', 'role': 'product', 'verified': True}
        self.product = {'id': PRODUCT_ID, 'specs': SPECIFICATIONS, 'categoryId': 'sleeping-bag',
                        'imageUrl': IMAGE_URL, 'affiliateUrl': self.rakuten, 'amazonUrl': self.amazon}
        self.binding = {'candidateProducts': [self.product],
                        'isukaUpdate': {'cover': self.cover, 'bodyPhoto': self.photo}}
        self.stock = 'InStock'
        self.amazon_title = 'Amazon | イスカ エアドライト670 タン 80(肩幅)×213(全長)cm'
        self.photo_path = 'https://shop.r10s.jp/naturum/cabinet/goods/030614/39_1.jpg'
        self.env = {'RAKUTEN_AFFILIATE_ID': 'camp', 'AMAZON_PARTNER_TAG': 'camp'}

    def request(self, url, headers):
        data = {MAKER: (MAKER, '<h1>エアドライト670</h1><table>'
                '<tr><td>最大長</td><td>80（肩幅）×213（全長）cm</td></tr>'
                '<tr><td>カラー</td><td>タン</td></tr>'
                '<tr><td>収納サイズ</td><td>φ20×34cm</td></tr>'
                '<tr><td>羽毛量</td><td>670g</td></tr></table>'),
                self.rakuten: (RAKUTEN, f'<title>イスカ エア ドライト 670 タン 151614</title>'
                               f'<meta itemprop="availability" content="https://schema.org/{self.stock}">'
                               f'<meta property="og:image" content="{self.photo_path}">'),
                self.amazon: (AMAZON, f'<title>{self.amazon_title}</title>'
                              '<input id="add-to-cart-button" type="submit">')}
        target, html = data[url]
        return {'url': target, 'headers': {'content-type': 'text/html'}, 'body': html.encode()}

    def image_digest(self, url):
        image = self.cover if url == self.cover['url'] else self.photo
        return {key: image[key] for key in ('sha256', 'size', 'contentType')}

    @staticmethod
    def _existing_article_summaries(*args):
        return []

    def test_exact_sources_are_usable(self):
        result = gather(self, {}, {}, self.binding)
        self.assertEqual(result['checks'], {'facts': True, 'images': True, 'affiliate': True})
        self.assertEqual(result['images'][0]['url'], IMAGE_URL)

    def test_holds_on_stock_or_manufacturer_variant_mismatch(self):
        self.stock = 'OutOfStock'
        with self.assertRaisesRegex(CatalogError, 'rakuten_product_or_stock'):
            gather(self, {}, {}, self.binding)
        self.stock = 'InStock'
        self.amazon_title = self.amazon_title.replace('213', '195')
        with self.assertRaisesRegex(CatalogError, 'amazon_product_or_stock'):
            gather(self, {}, {}, self.binding)

    def test_rejects_retargeted_shop_image_and_affiliate_tag(self):
        self.photo_path = self.photo_path.replace('39_1', 'other')
        with self.assertRaisesRegex(CatalogError, 'rakuten_product_or_stock'):
            gather(self, {}, {}, self.binding)
        self.product['amazonUrl'] = self.amazon.replace('camp', 'other')
        with self.assertRaisesRegex(CatalogError, 'affiliate_owner_or_target'):
            gather(self, {}, {}, self.binding)
