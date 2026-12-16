"""Weekly production accounting. Never approve, publish or request a model here."""
from datetime import timedelta
import json

from regular_backfill import load_selection, pending, regular


def regular_due(root, period, count):
    selection = load_selection(root, period)
    if selection is not None:
        return count < len(selection)
    attempt = root / 'production-attempts' / (period + '.json')
    if attempt.is_file() and json.loads(attempt.read_text()).get('status') == 'selection_hold':
        return False
    return count < 3


def available(root, period, jobs):
    if not period or sum(map(pending, jobs)) >= 3:
        return False
    themes = load_selection(root, period)
    if themes is None:
        return False
    current = [j for j in jobs if regular(j) and j['week'] == period]
    if ({j['theme']['slug'] for j in current} != {t['slug'] for t in themes}
            or any(j['stage'] == 'candidate' for j in current)):
        return False
    return len(current) + sum(j.get('weeklyRevision') == period for j in jobs) < 3


def revision_period(runtime, now, jobs):
    schedule = runtime.ledger.production_schedule
    if schedule.is_due(now):
        period = schedule.period_key(now)
        if available(runtime.root, period, jobs):
            return period
    return None


def reserve(ledger, job, period, now):
    # Run only after the usual per-product source and purchase checks.
    with ledger._tx() as db:
        current = ledger._get(db, job['id'])
        jobs = [json.loads(row[0]) for row in db.execute('SELECT data FROM jobs')]
        if (current != job or current.get('kind') != 'article_revision'
                or current['stage'] != 'candidate' or 'weeklyRevision' in current
                or not ledger.production_schedule.is_due(now)
                or ledger.production_schedule.period_key(now) != period
                or not available(ledger.root, period, jobs)):
            raise ValueError('weekly_revision_slot_unavailable')
        current['weeklyRevision'] = period
        ledger._put(db, current, 'weekly_revision_reserved')
        job.update(current)


def record_draft(ledger, job, period):
    with ledger._tx() as db:
        current = ledger._get(db, job['id'])
        if 'weeklyDraft' not in current:
            current['weeklyDraft'] = period
            ledger._put(db, current, 'weekly_draft_generated')
            job.update(current)


def summary(root, jobs, now):
    # Monday reports refer to the most recent Friday, not the analytics Monday.
    period = (now.date() - timedelta(days=(now.weekday() - 4) % 7)).isoformat()
    try:
        themes = load_selection(root, period)
    except (OSError, ValueError, TypeError, AttributeError):
        return f'制作週 {period} 選定記録の照合が必要'
    if themes is None:
        return f'制作週 {period} 選定未確定'
    fresh = [j for j in jobs if regular(j) and j['week'] == period]
    revisions = [j for j in jobs if j.get('weeklyRevision') == period]
    new, revised = [sum(j.get('weeklyDraft') == period for j in group)
                    for group in (fresh, revisions)]
    count = new + revised
    text = f'制作週 {period} 初稿作成済み 新規{new}本＋改稿{revised}本（目標3本）'
    if count < 3:
        if (new < len(themes) or revised < len(revisions)
                or sum(map(pending, jobs)) >= 3
                or any(j.get('kind') == 'article_revision' and j['stage'] == 'candidate'
                       for j in jobs)):
            return text + f'\n{count} 本で実施（制作枠・進行状況・保留理由を確認）'
        return text + f'\n候補不足のため {count} 本で実施'
    return text
