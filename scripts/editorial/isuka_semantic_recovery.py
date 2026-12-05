"""Correct the one winter guide that independent review flagged."""
import copy

from catalog import _Page, _decode_html
from isuka_revision_source import AMAZON, HEADERS
from purchase_evidence import require_prewrite_purchase_evidence
from revisions import validate_context
from ledger import fingerprint, require, timestamp

JOB = 'revision-efb5123b7c8ae92f39f1f72e'
REVISION = '08089706154e134a357a1a6eb90c51204a9c6a17c5ec61724ffa1ab716843060'
REVIEW_HASH = 'a2de5a27e180c449d949ebaaeb233993f4109f2320f34d9f8c020651b1cf8e66'

CITATION_REVISION = 'a3df3ce0efd6df3395f13a3008319714cc885671dbea63b98cc63bacb00e1407'
CITATION_REVIEW_KEY = 'stage_journal:v1:b7bd0a9fa704ce81bd5b6ed36ac3691de5d4c2ebce72532fb81f0ef90bed9c90'
CITATION_REVIEW_HASH = '90e6381b38e5e8f73180563cd3dc610427c59eab79411ebb2c9f9fbcb0145c89'
CORRECTED_POLISH_KEY = 'stage_journal:v1:f14d5a43f1dc36159070222b9ff70ca2d368e6e2d6f4f3fec0198afc60b9a0aa'
CORRECTED_POLISH_HASH = 'a95b81955b09a1edac6b651959bed2a2c389bb650f36ba346445b0b3056813f6'

CONCLUSION = (
    '予定地・時期の夜間気温とメーカーが示す温度条件を比べ、適合性を確かめてから、'
    '車移動なら荷室と就寝場所、徒歩ならザック内寸に合わせて寸法を確認する。'
    '本記事はイスカ670の冬季適合や快適温度を判定しない。'
)
OLD_HEADING = '冬の寝袋は「何℃」より先に、運び方で絞る'
NEW_HEADING = '冬の使用条件を確認してから、運び方で絞る'

PARAGRAPHS = (
    ('冬の寝袋選びで迷う一番の分かれ道は、',
     '冬の寝袋を探すときは、行き先と時期を決め、夜間の気温に合う温度条件をメーカー資料で確かめるのが出発点です。'
     'そこを確認できた候補について、運ぶ場所と寝る場所の二つに分けて寸法を見ます。'),
    ('> **結論**:', '> **結論** ' + CONCLUSION),
    ('温度表示から入りたくなる気持ちは',
     '車に積めるか、テントで広げられるかは、保温性とは別に見る項目です。'
     '候補の温度条件が分からない場合は、荷室やザックに入るという理由だけで購入を決めず、メーカーに確認します。'),
    ('車で区画サイトまで横付けできるなら、',
     '車で区画サイトまで横付けできる場合は、寝袋だけでなく、積み込むコンテナやテントにも場所を割きます。'
     '一方、徒歩やバイク、駐車場からサイトまで距離がある場合は、ザックの容量や積載スペースを確認します。'
     '温度条件を満たす候補が複数あれば、手持ちの道具と一緒に運べる寸法で絞れます。'),
    ('温度表示そのものには注意が必要です。',
     '今回はイスカ670の快適温度や特定の冬季環境への適合を確認していません。'
     'ここで照合しているのは寸法と羽毛量です。温度条件と保温力の比較は、メーカーから根拠を確認したうえで判断してください。'),
    ('この記事で具体的な製品として扱うのは、',
     '寸法の確認例にはイスカ エアドライト670 タンの通常サイズを使います。'
     '楽天の掲載品番は151614、Amazonのページ表記はAD670です。販売ページの製品名、色、全長、'
     '収納サイズを照合しています。購入前は選択中の色とサイズを販売ページで確認してください。'),
    ('収納サイズのφ20×34cmという数字は、',
     '収納サイズφ20×34cmは、収納時の直径20cm・長さ34cmという目安です。'
     '徒歩ならザック本体の容量表示だけで判断せず、口の幅と、ほかの道具を入れた状態で残る空間を測ってください。'),
    ('車でサイトに横付けできる人にとって、',
     '車でサイトに横付けできる場合も、荷室の空きは積み方で変わります。'
     '収納サイズφ20×34cmを目安に、ほかの大型ギアを積んだ後に取り出せる位置があるかを確かめてください。'),
    ('この場合に優先したいのは、',
     '肩幅80cm・全長213cmは寝袋の外寸の目安です。テントに置けるかを考えるときは、'
     'インナーのどちら向きに置くか、マットやコットを併用すると側面に当たらないかを実寸で確認します。'
     '本体の全長から、対応身長や足元の余裕は分かりません。体への合い方はメーカーに確認するか、試着できる店舗で確認してください。'
     '家族分を並べるなら、人数分の寝袋を置いた後に出入口の動線も確保できるか見ておきます。'),
    ('最後に、買う前に自分で確認してほしいポイントを整理します。',
     '購入前は、予定地・時期に合う温度条件をメーカー資料で確認し、'
     '次に持ち運ぶ状態で収納サイズを確認します。車ならほかの荷物を積んだ後の荷室、'
     '徒歩ならザックの開口部と内寸を見ます。最後に寝袋外寸を、マットやコットを置いたあとの就寝場所の実寸と比べます。'
     'イスカ670を候補に残すかどうかも、この順で確認してください。'),
    ('運び方を先に決める。',
     '出発前に照合しておくのは、予定地に合う温度条件、持ち運べる収納寸法、'
     'そして寝床に置ける外寸です。温度条件が確認できない場合は、まずメーカーや販売店に確認してください。'),
)


def eligible(job):
    return (job.get('id') == JOB and job.get('stage') == 'review'
            and job.get('revision') in (REVISION, CITATION_REVISION) and job.get('bundle') is not None
            and not any(job.get(k) for k in ('approval', 'publication', 'astraReview')))


def require_failed_review(runtime, job):
    require(eligible(job) and fingerprint(job['bundle']) == REVISION, 'ISUKA review version changed')
    records = runtime.stage_journal.status(job_id=JOB, stage='independent_review')['records']
    require(len(records) == 1 and records[0].get('status') == 'succeeded'
            and records[0].get('attempts') == 1, 'ISUKA original independent review changed')
    with runtime.ledger._tx() as db:
        record = runtime.stage_journal._load(db, records[0]['stageKey'])
        output = runtime.stage_journal._existing(record, records[0]['stageKey'])
    require(fingerprint(output) == REVIEW_HASH and output.get('passed') is False,
            'ISUKA original review issues changed')


def correct_article(bundle, confirmed):
    article = bundle['article']
    require(article['content'] == confirmed['article']['content']
            and article['faqs'] == confirmed['article']['faqs'], 'ISUKA pre-correction prose changed')
    paragraphs = article['content'].split('\n\n')
    for prefix, replacement in PARAGRAPHS:
        matched = [i for i, paragraph in enumerate(paragraphs) if paragraph.startswith(prefix)]
        require(len(matched) == 1, 'ISUKA correction paragraph changed')
        paragraphs[matched[0]] = replacement
    require(paragraphs.count('## ' + OLD_HEADING) == 1, 'ISUKA correction heading changed')
    paragraphs[paragraphs.index('## ' + OLD_HEADING)] = '## ' + NEW_HEADING
    article['content'] = '\n\n'.join(paragraphs)
    article['excerpt'] = ('冬の使用条件を確かめたあと、車・徒歩で違う収納の確認方法を整理。'
                          'イスカ エアドライト670 タンの公表寸法を使い、ザックと就寝スペースをどう測るか解説します。')
    article['metaDescription'] = ('冬キャンプの寝袋を選ぶときに確認する温度条件と、車・徒歩で異なる収納寸法の見方を解説。'
                                   'イスカ エアドライト670 タンの公表寸法を基に、ザックと就寝スペースの確認手順を整理します。')
    answers = {
        'この寝袋は何℃まで対応していますか？':
            '今回照合した資料から快適温度や特定の冬季環境への適合は判定できません。予定地・時期の夜間気温とメーカーの温度条件を確認してください。この記事で照合した数値は寸法と羽毛量です。',
        '車移動と徒歩で選び方はどう変わりますか？':
            '予定地に合う温度条件を先に確認します。そのうえで車なら他の道具を積んだ後の荷室、徒歩ならザックの開口部と内寸を測り、収納寸法と比べてください。',
    }
    require(set(answers) <= {faq['question'] for faq in article['faqs']}, 'ISUKA correction FAQ changed')
    for faq in article['faqs']:
        if faq['question'] in answers:
            faq['answer'] = answers[faq['question']]
    brief = bundle['brief']
    brief['headings'] = [NEW_HEADING if heading == OLD_HEADING else heading for heading in brief['headings']]
    brief['purpose'] = '冬の寝袋を選ぶ前の温度条件・運搬・就寝場所の確認を、照合済みの寸法で説明する。'
    brief['conclusion'] = CONCLUSION
    brief['facts'] = ['イスカ エアドライト670 タン、肩幅80cm、全長213cm、収納サイズφ20×34cm、羽毛量670g。',
                      '温度適合、対応身長、有効内寸、製品重量はこの記事の判断材料にしない。']
    brief['numbers'] = ['収納サイズφ20×34cm', '最大長80×213cm', '羽毛量670g', '楽天掲載品番151614']
    brief['cta'] = '予定地に合う温度条件と、手持ちの装備との寸法の適合を確認する。'
    brief['length'] = '本文3000〜5000字'


def bind_amazon_reference(bundle, gathered, request):
    response = request(AMAZON, HEADERS)
    require(response['url'].rstrip('/') == AMAZON, 'ISUKA Amazon source changed')
    html = _decode_html(response['body'], response['headers']['content-type'])
    page = _Page(html)
    units = {unit['text'] for unit in page.units}
    require('エアドライト670 タン 80(肩幅)×213(全長)cm' in page.title
            and 'φ20×34cm' in page.title and {'品番・型番 AD670', 'ASIN B08HXHNL96'} <= units,
            'ISUKA Amazon variant is unverified')
    reference = {
        'url': AMAZON, 'kind': 'purchase', 'productId': 'sb-isuka-151614',
        'text': ('AmazonのASIN B08HXHNL96・型番表記AD670。販売ページの製品名エアドライト670、'
                 '色タン、肩幅80cm・全長213cm、収納サイズφ20×34cmをメーカー仕様と照合。'
                 '楽天掲載の品番151614はAmazonページでは確認できない。'),
        'checkedAt': timestamp().isoformat(),
    }
    for record in (bundle, gathered):
        record['references'].append(copy.deepcopy(reference))


def needs_citation_review(job):
    return eligible(job) and job['revision'] == CITATION_REVISION


def _read_exact(runtime, key, stage, expected_hash):
    with runtime.ledger._tx() as db:
        record = runtime.stage_journal._load(db, key)
        require(record and record.get('jobId') == JOB and record.get('stage') == stage
                and record.get('attempts') == 1 and record.get('responseReceiptCount') == 1,
                'ISUKA saved review receipt changed')
        output = runtime.stage_journal._existing(record, key)
    require(fingerprint(output) == expected_hash, 'ISUKA saved review bytes changed')
    return output


def recheck_citations(runtime, job):
    from isuka_draft_recovery import bind_nite_reference, NITE_URL
    from revisions import validate_revision_bundle

    require(needs_citation_review(job) and fingerprint(job['bundle']) == CITATION_REVISION,
            'ISUKA citation-only revision changed')
    review = _read_exact(runtime, CITATION_REVIEW_KEY, 'independent_review', CITATION_REVIEW_HASH)
    require(review.get('passed') is False and len(review['issues']) == 1
            and review['issues'][0]['code'] == 'insufficient_evidence',
            'ISUKA citation-only review failure changed')
    checked = _read_exact(runtime, CORRECTED_POLISH_KEY, 'polish', CORRECTED_POLISH_HASH)
    polished = checked['polished']
    bundle = copy.deepcopy(job['bundle'])
    require(polished['content'] == bundle['article']['content'], 'ISUKA polished text changed')
    bundle.pop('inheritedPresentationContext', None)
    binding = validate_context(job['revisionContext'])
    context = runtime._wise_context(runtime._context())
    base = binding['baseArticle']
    live = next((row for row in context.get('revisionArticles', []) if row['id'] == base['id']), None)
    require(live and fingerprint(live) == binding['baseHash'], 'ISUKA live baseline changed')
    runtime._require_revision_product_baseline(binding, context['products'])
    runtime._require_isuka_origin_and_routes(binding)
    gathered = runtime.catalog.gather_revision(job['theme'], context, binding)
    require(gathered['products'] == bundle['products'], 'ISUKA fresh product evidence changed')
    proofs = runtime._isuka_images(binding, gathered)
    require(proofs == bundle['images'], 'ISUKA fresh image evidence changed')
    require_prewrite_purchase_evidence(gathered, runtime.clock())
    old = [ref for ref in bundle['references'] if ref['url'] not in (NITE_URL, AMAZON)]
    normalize = runtime._source_dependencies
    require(normalize({'references': old})['references']
            == normalize(gathered)['references'], 'ISUKA catalog evidence changed')
    bundle['references'] = copy.deepcopy(gathered['references'])
    bind_nite_reference(bundle, gathered, runtime.catalog.request, full=True)
    bind_amazon_reference(bundle, gathered, runtime.catalog.request)
    validate_revision_bundle(job, bundle, require_presentation=False)
    source = copy.deepcopy(bundle)
    return runtime._finish_article_review(job, context, gathered, bundle, source,
                                          checked['preservation'], polished, normalize(gathered))
