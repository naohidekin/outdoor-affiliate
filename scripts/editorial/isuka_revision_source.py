"""Fresh source verification for the approved scope of the winter sleeping bag revision."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
import re
import unicodedata

from catalog import CatalogError, _Page, _affiliate_route, _decode_html

PRODUCT_ID = 'sb-isuka-151614'
MAKER = 'https://www.isuka.co.jp/products/lineup/product.php?seq=234'
RAKUTEN = 'https://item.rakuten.co.jp/naturum/3061439/'
AMAZON = 'https://www.amazon.co.jp/dp/B08HXHNL96'
# The exact image-only resource emitted by Rakuten's product-link tool.
# Keeping this host preserves the approved bytes through every site image slot.
IMAGE_URL = (
    'https://hbb.afl.rakuten.co.jp/hgb/1e234e61.1b3d0d92.1e234e62.a786b838/'
    '?me_id=1196403&item_id=17515346&pc=https%3A%2F%2Fthumbnail.image.rakuten.co.jp'
    '%2F%400_mall%2Fnaturum%2Fcabinet%2Fgoods%2F030614%2F39_1.jpg%3F_ex%3D240x240'
    '&s=240x240&t=pict'
)
SPECIFICATIONS = {
    'model': '151614',
    'カラー': 'タン',
    '最大長': '80×213cm',
    '収納サイズ': 'φ20×34cm',
    '羽毛量': '670g',
}
HEADERS = {'User-Agent': 'Mozilla/5.0', 'Accept': 'text/html'}
JST = timezone(timedelta(hours=9))


def _require(ok, reason):
    if not ok:
        raise CatalogError('isuka_revision_' + reason)


def _compact(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', value)).casefold()


class _PurchaseControls(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.rakuten_in_stock = False
        self.amazon_has_cart = False
        self.feed(html)

    def handle_starttag(self, tag, raw_attrs):
        attrs = dict(raw_attrs)
        self.rakuten_in_stock |= attrs.get('itemprop') == 'availability' and attrs.get(
            'content', attrs.get('href')) in ('http://schema.org/InStock', 'https://schema.org/InStock')
        self.amazon_has_cart |= (tag in ('input', 'button') and attrs.get('id') == 'add-to-cart-button'
                                 and 'disabled' not in attrs and attrs.get('aria-disabled') != 'true')


def _page(result):
    content_type = result['headers'].get('content-type', '')
    _require(content_type.lower().startswith('text/html'), 'source_mime')
    html = _decode_html(result['body'], content_type)
    return _Page(html), _PurchaseControls(html)


def _path(url):
    parsed = urlsplit(url)
    return parsed.hostname, parsed.path.rstrip('/')


def gather(catalog_client, theme, current_catalog, binding):
    product, = binding['candidateProducts']
    cover, photo = (binding['isukaUpdate'][key] for key in ('cover', 'bodyPhoto'))
    _require(product['id'] == PRODUCT_ID and product['specs'] == SPECIFICATIONS
             and product.get('imageUrl') == photo['url'] == IMAGE_URL, 'catalog_binding')
    routes = {'rakuten': product['affiliateUrl'], 'amazon': product['amazonUrl']}
    _require(all(_affiliate_route(store, url, catalog_client.env)
                 for store, url in routes.items())
             and parse_qs(urlsplit(routes['rakuten']).query).get('pc') == [RAKUTEN]
             and _path(routes['amazon']) == _path(AMAZON), 'affiliate_owner_or_target')

    with ThreadPoolExecutor(max_workers=5) as pool:
        requests = {key: pool.submit(catalog_client.request, url, HEADERS)
                    for key, url in dict(routes, maker=MAKER).items()}
        images = {key: pool.submit(catalog_client.image_digest, proof['url'])
                  for key, proof in (('cover', cover), ('bodyPhoto', photo))}
        found = {key: request.result() for key, request in requests.items()}
        for key, proof in (('cover', cover), ('bodyPhoto', photo)):
            actual = images[key].result()
            _require(all(actual.get(field) == proof[field] for field in ('sha256', 'size', 'contentType')),
                     'image_readback_' + key)

    checked_at = datetime.now(JST).isoformat()
    maker, _ = _page(found['maker'])
    rakuten, rakuten_controls = _page(found['rakuten'])
    amazon, amazon_controls = _page(found['amazon'])
    maker_text = _compact(maker.text)
    maker_units = {_compact(unit['text']): unit['text'] for unit in maker.units}
    _require(found['maker']['url'] == MAKER and 'エアドライト670' in maker_text, 'manufacturer_model')
    maker_fields = {
        'カラー': 'カラータン',
        '最大長': '最大長80(肩幅)×213(全長)cm',
        '収納サイズ': '収納サイズφ20×34cm',
        '羽毛量': '羽毛量670g',
    }
    excerpts = {field: next((text for compact, text in maker_units.items()
                             if compact.startswith(prefix)), None)
                for field, prefix in maker_fields.items()}
    _require(all(excerpts.values()), 'manufacturer_spec')
    _require(_path(found['rakuten']['url']) == _path(RAKUTEN)
             and 'エアドライト670タン151614' in _compact(rakuten.title)
             and rakuten_controls.rakuten_in_stock
             and any(urlsplit(url).path.endswith('/naturum/cabinet/goods/030614/39_1.jpg')
                     for url in rakuten.images), 'rakuten_product_or_stock')
    _require(_path(found['amazon']['url']) == _path(AMAZON)
             and 'エアドライト670タン80(肩幅)×213(全長)cm' in _compact(amazon.title)
             and amazon_controls.amazon_has_cart, 'amazon_product_or_stock')
    excerpts['model'] = '楽天の販売ページで通常サイズ・タンのメーカー品番151614を確認。'
    claims = [{'field': key, 'text': SPECIFICATIONS[key], 'verified': True, 'checkedAt': checked_at,
               'url': RAKUTEN if key == 'model' else MAKER} for key in SPECIFICATIONS]
    references = [{'productId': PRODUCT_ID, 'kind': 'manufacturer-spec' if key != 'model' else 'purchase',
                   'field': key, 'url': RAKUTEN if key == 'model' else MAKER, 'text': text,
                   'checkedAt': checked_at, 'conditions': ['メーカー品番151614と通常サイズを販売先で照合。']}
                  for key, text in excerpts.items()]
    destinations = [{'channel': key, 'url': url, 'finalUrl': found[key]['url'], 'verified': True,
                     'checkedAt': checked_at, 'text': '通常サイズ213cm・タンの購入先を照合。'}
                    for key, url in routes.items()]
    return {
        'theme': theme, 'products': [product], 'catalog': [product], 'productIds': [PRODUCT_ID],
        'references': references,
        'images': [{**photo, 'productId': PRODUCT_ID}, cover],
        'checks': {'facts': True, 'images': True, 'affiliate': True},
        'evidence': {'products': [{'productId': PRODUCT_ID, 'model': '151614', 'facts': True,
                                   'images': True, 'affiliate': True, 'checkedAt': checked_at,
                                   'claims': claims, 'destinations': destinations, 'issues': [],
                                   'unverifiedFields': ['description', 'rating', 'price']}]},
        'existingArticles': catalog_client._existing_article_summaries(
            {**theme, 'selectionReason': ('/articles/spring-sleeping-bag-guide '
                                          '/articles/cot-vs-mat-comparison '
                                          '/articles/kids-sleeping-bag-ranking')},
            current_catalog.get('articles', []), [product]),
        'categories': [row for row in current_catalog.get('categories', []) if row.get('id') == 'sleeping-bag'],
        'merchantClicks': [], 'blocked': False,
    }
