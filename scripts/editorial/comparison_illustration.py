"""Owned comparison diagrams for the two requested articles."""
import re
from urllib.parse import urlsplit

from ledger import fingerprint, require

VERSION = 'owned-comparison-v1'
SCOPE = {
    'amenity-dome-2-3-sleep-layout': ('tent-sp-amenity-dome-2', 'tent-sp-amenity-dome-3'),
    'montbell-alpine-vs-light-alpine-down-parka': ('apparel-montbell-1101708', 'apparel-montbell-1101606'),
}
STEPS = {
    'amenity-dome-2-3-sleep-layout': (
        '寝具2枚の幅は60＋60＝120cm（例）', '床の狭い位置とマットの長さも測る',
        '出入口と荷物の余白は別に取る',
    ),
    'montbell-alpine-vs-light-alpine-down-parka': (
        '1101708　メーカー公表の平均重量 455g', '1101606　メーカー公表の平均重量 354g',
        '平均重量差は101g。収納寸法と合わせて確認',
    ),
}


def requested(theme):
    if 'comparisonIllustration' not in theme:
        return False
    require(theme['comparisonIllustration'] == VERSION and theme.get('slug') in SCOPE
            and theme.get('productIds') == list(SCOPE[theme['slug']]), 'comparison diagram scope invalid')
    return True


def references_binding(references):
    unique = {}
    for ref in references:
        if ref.get('kind') not in ('manufacturer', 'manufacturer-spec', 'manufacturer-notice'):
            continue
        projection = {key: value for key, value in ref.items() if key != 'checkedAt'}
        key = 'public:' + fingerprint(projection)[:20]
        unique[key] = projection
    require(unique, 'comparison diagram references missing')
    return list(unique), fingerprint(list(unique.values()))


def approved_links(products):
    result = []
    for product in products:
        stores = {key: product.get(field) for key, field in (('rakuten', 'affiliateUrl'), ('amazon', 'amazonUrl'))}
        require(all(isinstance(url, str) and urlsplit(url).scheme == 'https' for url in stores.values()),
                'comparison diagram requires both stores')
        result.append(dict(id=product['id'], **stores))
    return result


def validate_source(gathered, env):
    from catalog import _affiliate_route
    expected = approved_links(gathered['products'])
    rows = gathered.get('evidence', {}).get('products', [])
    require(len(rows) == len(expected), 'comparison diagram product source missing')
    for links, row in zip(expected, rows):
        require(row.get('productId') == links['id'] and row.get('facts') is True,
                'comparison diagram exact primary product facts required')
        for channel in ('rakuten', 'amazon'):
            confirmations = [entry for entry in row.get('destinations', [])
                             if entry.get('channel') == channel]
            require(len(confirmations) == 1 and confirmations[0].get('verified') is True
                    and confirmations[0].get('url') == links[channel]
                    and _affiliate_route(channel, links[channel], env),
                    'comparison diagram verified merchant route required')


def marker(article):
    return (article.get('generationMeta') or {}).get('comparisonIllustration')


def validate_bundle(bundle):
    article = bundle['article']
    value = marker(article)
    slug, ids = article.get('slug'), article.get('productIds')
    require(slug in SCOPE and ids == list(SCOPE[slug]), 'comparison diagram article scope invalid')
    images, products = bundle['images'], bundle['products']
    require([p['id'] for p in products] == ids and len(images) == 1, 'comparison diagram exact product and image scope required')
    body = article.get('content', '')
    require(isinstance(body, str) and re.search(r'!\[|<\s*(?:img|picture|source)\b', body, re.I) is None,
            'comparison diagram must be the only article image')
    image = images[0]
    sha = image.get('sha256', '')
    expected = dict(version=VERSION, slug=slug, productIds=ids, diagramSha256=sha, links=approved_links(products))
    require(value == expected, 'comparison diagram approval links changed')
    require(image.get('role') == 'eyecatch' and image.get('ownership') == 'owned_editorial_illustration'
            and image.get('depictsRealProduct') is False and image.get('verified') is True
            and re.fullmatch(r'[a-f0-9]{64}', sha) and image.get('id') == 'illustration:' + sha[:20]
            and image.get('url') == article.get('eyecatch') == image.get('finalUrl')
            and image.get('contentType') == 'image/png' and image.get('width') == 1200
            and image.get('height') == 630 and type(image.get('size')) is int and 0 < image['size'] <= 2 * 1024 * 1024,
            'comparison diagram image proof invalid')
    ids, source_sha = references_binding(bundle['references'])
    evidence = image.get('rendererEvidence') or {}
    require(evidence.get('version') == 'editorial-illustration-v1' and evidence.get('passed') is True
            and evidence.get('evidencePassed') is True and evidence.get('networkRequests') == 0
            and evidence.get('sourceIds') == image.get('referenceIds') == ids
            and evidence.get('sourceReceiptSha256') == source_sha
            and evidence.get('pngSha256') == sha and evidence.get('bytes') == image['size']
            and evidence.get('contentHash') == image.get('compositionSha256')
            and isinstance(evidence.get('contentHash'), str)
            and re.fullmatch(r'[a-f0-9]{64}', evidence['contentHash']),
            'comparison diagram renderer binding invalid')
    return image


def build(renderer, theme, references):
    require(requested(theme), 'comparison diagram theme required')
    ids, source_sha = references_binding(references)
    card_theme = dict(theme, outline=list(STEPS[theme['slug']]))
    return renderer.build_editorial_illustration(card_theme, [{'id': key} for key in ids], source_sha)


def bind(bundle, image):
    article = bundle['article']
    article['eyecatch'] = image['url']
    meta = article.setdefault('generationMeta', {})
    require(isinstance(meta, dict) and 'socialCard' not in meta, 'comparison diagram metadata conflict')
    meta['comparisonIllustration'] = dict(version=VERSION, slug=article['slug'],
        productIds=article['productIds'], diagramSha256=image['sha256'], links=approved_links(bundle['products']))
    bundle['images'] = [image]
    validate_bundle(bundle)
