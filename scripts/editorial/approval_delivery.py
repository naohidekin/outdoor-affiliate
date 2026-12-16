"""One bounded Slack card renewal per article/X approval revision."""
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import sqlite3

JST = timezone(timedelta(hours=9))
EXPIRED_UNAPPROVED = 'approval_expired_unapproved'


def _time(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError('approval expiry must include a timezone')
    return stamp.astimezone(JST)


def plan_approval_delivery(db, job, kind, now):
    """Return the status and applicable request, using the complete revision history."""
    target = job if kind == 'article' else job.get('social') or {}
    revision = target.get('revision')
    if not revision:
        return 'initial', None
    requests = [
        json.loads(row[0]) for row in db.execute(
            'SELECT data FROM requests WHERE job_id=? AND kind=? ORDER BY rowid DESC',
            (job['id'], kind))
    ]
    requests = [req for req in requests if req.get('manifest_hash') == revision]
    active = next((req for req in requests if req['status'] in ('created', 'delivered')), None)
    if active and active['status'] == 'created':
        end = _time(active.get('resendBefore') or active['expires_at'])
        if now >= end:
            return EXPIRED_UNAPPROVED, None
        return 'created', active
    if active and now < _time(active['expires_at']):
        return 'already_delivered', active
    sent = [req for req in requests if req.get('card_ts') or req['status'] == 'delivered']
    if not sent:
        return 'initial', None
    origin = sent[-1]
    # "翌日まで" is inclusive through the day after expiry in JST.
    deadline = datetime.combine(
        _time(origin['expires_at']).date() + timedelta(days=2), time.min, JST)
    if (len(sent) > 1 or any(req.get('resendOf') for req in requests)
            or now >= deadline):
        return EXPIRED_UNAPPROVED, None
    if now < _time(origin['expires_at']):
        return 'already_delivered', origin
    return 'resend', {'resendOf': origin['request_id'], 'resendBefore': deadline.isoformat()}


def weekly_expired_approval_section(root, jobs, now):
    ledger = Path(root) / 'ledger.sqlite3'
    if not ledger.is_file():
        return ''
    by_stage = {'review': ('article', '記事'), 'social_review': ('social', 'X')}
    rows = []
    with sqlite3.connect(ledger.resolve().as_uri() + '?mode=ro', uri=True) as db:
        for job in jobs:
            kind_and_label = by_stage.get(job.get('stage'))
            if kind_and_label is None:
                continue
            kind, label = kind_and_label
            social = job.get('social') or {}
            if kind == 'social' and (social.get('proposal') or {}).get('deliveryMode') == 'manual':
                continue
            status, _ = plan_approval_delivery(db, job, kind, now)
            if status == EXPIRED_UNAPPROVED:
                title = ((job.get('bundle') or {}).get('article') or {}).get('title') or '記事名を確認中'
                rows.append(f'・{label}｜{" ".join(title.split())[:120]}')
    if not rows:
        return ''
    return '\n\n【期限切れ・未承認】\n' + '\n'.join(rows)
