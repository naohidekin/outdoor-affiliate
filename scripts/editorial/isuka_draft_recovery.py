"""Reuse one completed ISUKA draft after an unverified spec was discussed."""
import copy
import json

from ledger import fingerprint, require, timestamp

JOB_ID = 'revision-efb5123b7c8ae92f39f1f72e'
STAGE_KEY = 'stage_journal:v1:e85de40ef5ee1319552855fd409d081f4b2cbbc09b7eed5fe5e3f17d52f6896e'
OUTPUT_HASH = '06788327149e200723c25abb646136f49777350c968187d6f7115b3b58042cd2'
REASON = 'ISUKA unresolved fill-power claim'
TITLE_REASON = 'article_structure_or_affiliate_failed'
REFERENCE_REASON = 'render_preview_failed'
NITE_URL = 'https://www.nite.go.jp/jiko/chuikanki/mailmagazin/2025fy/vol493_260127.html'
POLISH_KEY = 'stage_journal:v1:fa1f02edd7baa133651d77972d1a6911372916d4fde6a0f21ad03a793ab356c8'
POLISH_HASH = 'e66e64214b9b8df7b54ec9072842f054868c3d5660ff535a42c185001217f989'
OLD_TITLE = '冬キャンプの寝袋おすすめ3選｜NANGA・モンベルの温度表示と選び方'
NEW_TITLE = '冬キャンプの寝袋の選び方｜イスカ エアドライト670と車・徒歩での違い'


def eligible(job):
    from isuka_semantic_recovery import eligible as semantic_eligible
    if semantic_eligible(job):
        return True
    return (job.get('id') == JOB_ID and job.get('kind') == 'article_revision'
            and 'isukaUpdate' in job['revisionContext'] and job['stage'] == 'error'
            and (job.get('error') or {}).get('reason') in (REASON, TITLE_REASON, REFERENCE_REASON)
            and all(job.get(key) is None for key in ('bundle', 'approval', 'publication')))


def recovery_path(root, job):
    from isuka_semantic_recovery import eligible as semantic_eligible, needs_citation_review
    if needs_citation_review(job):
        return root / 'isuka-citation-recovery' / (JOB_ID + '.json')
    if semantic_eligible(job):
        return root / 'isuka-semantic-recovery' / (JOB_ID + '.json')
    folder = {REASON: 'isuka-draft-recovery', TITLE_REASON: 'isuka-title-recovery',
              REFERENCE_REASON: 'isuka-reference-recovery'}[job['error']['reason']]
    if needs_reference_metadata_recovery(job):
        folder = 'isuka-reference-metadata-recovery'
    return root / folder / (JOB_ID + '.json')


def needs_reference_metadata_recovery(job):
    error = job.get('error') or {}
    return (error.get('reason') == TITLE_REASON
            and error.get('at') == '2026-12-06T00:13:25.297322+09:00')


def _require_prior_failure(runtime, folder, reason):
    marker = runtime.root / folder / (JOB_ID + '.json')
    status = json.loads(marker.read_text())
    require(status.get('status') == 'blocked' and status.get('reason') == reason,
            'ISUKA original failure receipt changed')


def _read_paid(runtime, job, stage, inputs, key, expected_hash):
    journal = runtime.stage_journal
    require(eligible(job) and journal.key(job['id'], stage, inputs) == key,
            'ISUKA saved model inputs changed')
    records = journal.status(job_id=JOB_ID, stage=stage)['records']
    require(len(records) == 1 and records[0]['stageKey'] == key
            and records[0]['status'] == 'succeeded'
            and records[0]['attempts'] == 1 and records[0]['responseReceiptCount'] == 1,
            'ISUKA saved model receipt changed')

    def forbid_new_call():
        raise ValueError('ISUKA saved model output missing at readback')

    saved = journal.run(job['id'], stage, inputs, forbid_new_call)
    require(fingerprint(saved) == expected_hash, 'ISUKA saved model output changed')
    return saved


def cached_draft(runtime, job, inputs):
    _require_prior_failure(runtime, 'revision-production-attempts', REASON)
    return _read_paid(runtime, job, 'draft', inputs, STAGE_KEY, OUTPUT_HASH)


def cached_polish(runtime, job, inputs):
    _require_prior_failure(runtime, 'isuka-draft-recovery', TITLE_REASON)
    from isuka_semantic_recovery import eligible as semantic_eligible
    if needs_nite_reference(job):
        _require_prior_failure(runtime, 'isuka-title-recovery', REFERENCE_REASON)
    if needs_reference_metadata_recovery(job) or semantic_eligible(job):
        _require_prior_failure(runtime, 'isuka-reference-recovery', TITLE_REASON)
    return _read_paid(runtime, job, 'polish', inputs, POLISH_KEY, POLISH_HASH)


def needs_title_correction(job):
    return (job.get('error') or {}).get('reason') == TITLE_REASON or needs_nite_reference(job)


def correct_title(article):
    require(article.get('title') == OLD_TITLE, 'ISUKA old title changed')
    article['title'] = NEW_TITLE


def needs_nite_reference(job):
    from isuka_semantic_recovery import eligible as semantic_eligible
    return ((job.get('error') or {}).get('reason') == REFERENCE_REASON
            or needs_reference_metadata_recovery(job) or semantic_eligible(job))


def bind_nite_reference(bundle, gathered, request, *, full=False):
    from catalog import _Page, _decode_html
    from isuka_revision_source import HEADERS, _compact
    content = bundle['article']['content']
    require(content.count('](' + NITE_URL + ')') == 1, 'ISUKA exact NITE body link missing')
    require(not any(ref.get('url') == NITE_URL for ref in bundle['references']),
            'ISUKA NITE reference already bound')
    result = request(NITE_URL, HEADERS)
    content_type = result['headers'].get('content-type', '')
    require(result['url'] == NITE_URL and content_type.startswith('text/html'),
            'ISUKA NITE primary source unavailable')
    page = _compact(_Page(_decode_html(result['body'], content_type)).text)
    excerpts = ['就寝中はスイッチを切って眠りましょう。']
    if full:
        excerpts.extend([
            '電気毛布は就寝前にあたためたあと、就寝時には適度な低い目盛りに下げるなどして調節しましょう。',
            '本体を折り曲げた状態またはしわの寄った状態で使用すると、ヒーター線を傷つけ故障する原因となります。',
            '電源コードを無理に曲げたり、引っ張ったりしない。',
        ])
    require(all(_compact(excerpt) in page for excerpt in excerpts)
            and '電気マット、電気毛布、電気あんかの事故' in page,
            'ISUKA NITE guidance changed')
    reference = {
        'kind': 'government-safety-guidance',
        'url': NITE_URL,
        'title': '製品評価技術基盤機構（NITE） 電気マット、電気毛布、電気あんかの事故',
        'text': '\n'.join(excerpts),
        'checkedAt': timestamp().isoformat(),
    }
    for record in (bundle, gathered):
        record['references'].append(copy.deepcopy(reference))


def correct(saved):
    require(fingerprint(saved) == OUTPUT_HASH, 'ISUKA saved draft bytes changed')
    draft = copy.deepcopy(saved)
    article = draft['article']
    paragraphs = article['content'].split('\n\n')
    mentions = [i for i, text in enumerate(paragraphs) if 'フィルパワー' in text]
    require(len(mentions) == 1 and paragraphs[mentions[0]].startswith(
        'メーカー公式に記載されている仕様で確認できたのは、'), 'ISUKA source paragraph changed')
    del paragraphs[mentions[0]]
    faqs = [faq for faq in article['faqs'] if faq['question'] != 'フィルパワーはどれくらいですか？']
    require(len(faqs) == len(article['faqs']) - 1 and 3 <= len(faqs) <= 5,
            'ISUKA source FAQ changed')
    article.update(content='\n\n'.join(paragraphs), faqs=faqs)
    return draft
