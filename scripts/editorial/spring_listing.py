"""Article-scoped retailer links for the spring setup correction."""
import re
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

ARTICLE = 'f8d6310b-ed5b-476c-b493-41db04b908cf'
SLUG = 'tent-setup-tips-spring'
KIND = 'spring-rakuten-inline-v1'
PRODUCTS = {
    'tent-001': ('2000038141', '4992826114862', 'https://item.rakuten.co.jp/toppin/cm-2000038141/'),
    'tent-003': ('T2-466', '4589946133646', 'https://item.rakuten.co.jp/premoa/4589946133646/'),
}
OFFICIAL = {'tent-001': 'https://ec.coleman.co.jp/item/2000038141.html',
            'tent-003': 'https://www.dod.camp/product/t2_466/'}


def links(bundle):
    article = bundle.get('article', {})
    refs = [r for r in bundle.get('references', []) if isinstance(r, dict) and r.get('kind') == KIND]
    scoped = (article.get('id') == ARTICLE and article.get('slug') == SLUG
              and article.get('productIds') == ['tent-sp-amenity-dome-3'])
    if not refs and not scoped:
        return {}
    if not scoped or len(refs) != len(PRODUCTS) or {r.get('productId') for r in refs} != set(PRODUCTS):
        raise ValueError('spring_inline_offer_scope')
    result = {}
    for ref in refs:
        product_id = ref['productId']
        model, jan, target = PRODUCTS[product_id]
        href = ref.get('url', '')
        url = urlsplit(href)
        query = parse_qs(url.query, keep_blank_values=True)
        checked = datetime.fromisoformat(ref.get('checkedAt', ''))
        official = [r for r in bundle['references'] if isinstance(r, dict)
                    and r.get('kind') == 'manufacturer' and r.get('productId') == product_id
                    and r.get('url') == OFFICIAL[product_id]]
        if (url.scheme != 'https' or url.netloc != 'hb.afl.rakuten.co.jp' or url.fragment
                or not re.fullmatch(r'/ichiba/[0-9a-f.]+/', url.path)
                or query != {'pc': [target], 'link_type': ['text']}
                or ref.get('model') != model or ref.get('jan') != jan or ref.get('finalUrl') != target
                or checked.utcoffset() is None or len(official) != 1
                or article.get('content', '').count('](' + href + ')') != 1):
            raise ValueError('spring_inline_offer_binding')
        result[href] = (model, jan, target)
    return result


def exact_listing(response, identity):
    from catalog import _Page, _decode_html
    model, jan, target = identity
    final = urlsplit(response.get('url', ''))
    tracking = parse_qs(final.query, keep_blank_values=True)
    allowed = {'scid': ['af_pc_etc'], 'sc2id': ['af_101_0_0']}
    if (response.get('status') != 200 or final._replace(query='').geturl() != target
            or any(allowed.get(k) != v for k, v in tracking.items())
            or not response.get('headers', {}).get('content-type', '').lower().startswith('text/html')):
        return False
    page = _Page(_decode_html(response['body'], response['headers']['content-type']))
    brand = 'コールマン' if model == '2000038141' else 'ライダーズバイクインテント'
    return brand in page.title and model in page.title and jan in response['body'].decode('ascii', errors='ignore')
