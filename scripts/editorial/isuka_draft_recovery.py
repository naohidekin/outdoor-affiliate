"""Reuse one completed ISUKA draft after an unverified spec was discussed."""
import copy
import json

from ledger import fingerprint, require

JOB_ID = 'revision-efb5123b7c8ae92f39f1f72e'
STAGE_KEY = 'stage_journal:v1:e85de40ef5ee1319552855fd409d081f4b2cbbc09b7eed5fe5e3f17d52f6896e'
OUTPUT_HASH = '06788327149e200723c25abb646136f49777350c968187d6f7115b3b58042cd2'
REASON = 'ISUKA unresolved fill-power claim'


def eligible(job):
    return (job.get('id') == JOB_ID and job.get('kind') == 'article_revision'
            and 'isukaUpdate' in job['revisionContext'] and job['stage'] == 'error'
            and (job.get('error') or {}).get('reason') == REASON
            and all(job.get(key) is None for key in ('bundle', 'approval', 'publication')))


def require_cache(runtime, job, computed_key):
    require(eligible(job) and computed_key == STAGE_KEY, 'ISUKA saved draft inputs changed')
    marker = runtime.root / 'revision-production-attempts' / (JOB_ID + '.json')
    status = json.loads(marker.read_text())
    require(status.get('status') == 'blocked' and status.get('reason') == REASON,
            'ISUKA original failure receipt changed')
    records = runtime.stage_journal.status(job_id=JOB_ID)['records']
    require(len(records) == 1 and records[0]['stageKey'] == STAGE_KEY
            and records[0]['status'] == 'succeeded'
            and records[0]['attempts'] == 1 and records[0]['responseReceiptCount'] == 1,
            'ISUKA saved draft receipt changed')


def cached_draft(runtime, job, inputs):
    journal = runtime.stage_journal
    require_cache(runtime, job, journal.key(job['id'], 'draft', inputs))

    def forbid_new_call():
        raise ValueError('ISUKA saved draft missing at readback')

    return journal.run(job['id'], 'draft', inputs, forbid_new_call)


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
