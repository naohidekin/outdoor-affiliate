"""Collect one bounded batch of early GSC observations from the daily runner."""
from dataclasses import asdict
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import subprocess

from daily_metrics import read_fresh_daily_metrics
from early_gsc_observation import PACIFIC, Settlement, SettlementProvenance, plan_early_gsc_observations
from ledger import JST, fingerprint
from publication_selection import latest_published_jobs
from reporting import _atomic, read_snapshot


SETTLEMENT_SOURCE = {
    'GSC metadata': SettlementProvenance.PROVIDER_REPORTED,
    'conservative PT today minus 3; metadata unavailable':
        SettlementProvenance.FINAL_DAILY_ROWS_REQUIRED,
}


class Receipts:
    def __init__(self, root, *, audited=False, provenance=None):
        self.root = root
        self.audited = audited
        self.provenance = provenance

    def __contains__(self, key):
        path = self._path(key)
        if self.audited:
            return path.is_file()
        return self.stop_reason(key) is not None

    def stop_reason(self, key):
        path = self._path(key)
        if not path.is_file():
            return None
        value = read_snapshot(path)
        if not value or value.get('status') == 'in_flight':
            return 'requires_reconciliation'
        status, attempt = value.get('status'), value.get('attempt')
        if status == 'unavailable':
            return None if type(attempt) is int and 1 <= attempt < 3 else 'attempts_exhausted'
        if status == 'coverage_unconfirmed':
            if (self.provenance is SettlementProvenance.PROVIDER_REPORTED
                    and value.get('settlementProvenance') == SettlementProvenance.FINAL_DAILY_ROWS_REQUIRED.value
                    and type(attempt) is int and 1 <= attempt < 3):
                return None
            return 'coverage_unconfirmed'
        return status if status in ('observed', 'no_row') else 'requires_reconciliation'

    def __getitem__(self, key):
        return read_snapshot(self._path(key))

    def _path(self, key):
        name = key if self.audited else '-'.join(key)
        if not isinstance(name, str) or not name or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in name):
            raise ValueError('early_gsc_receipt_key_invalid')
        return self.root / (name + '.json')


def _query(config, env, targets, settled, now):
    child_env = {key: value for key, value in os.environ.items() if key in ('PATH', 'HOME', 'TMPDIR')}
    child_env.update({key: env[key] for key in ('INDEXING_CREDENTIALS', 'GOOGLE_CREDENTIALS') if key in env})
    request = {
        'seoRepo': config['seoRepo'],
        'targets': targets,
        'settlement': {
            'source': 'GSC metadata' if settled.provenance is SettlementProvenance.PROVIDER_REPORTED
                      else settled.provenance.value,
            'settledThrough': settled.settled_through.isoformat(),
        },
        'pacificToday': now.astimezone(PACIFIC).date().isoformat(),
    }
    result = subprocess.run([config.get('node', 'node'),
        str(Path(__file__).with_name('early-gsc-query.mjs'))], input=json.dumps(request),
        capture_output=True, text=True, env=child_env, timeout=60)
    if result.returncode or len(result.stdout) > 4096:
        raise ValueError('early_gsc_read_unavailable')
    return json.loads(result.stdout)


def collect_early_gsc(config, env, jobs, root, now, *, query=_query):
    if config.get('earlyGscObservationEnabled') is not True or config.get('dailyMetricsEnabled') is not True:
        return {'status': 'disabled'}
    day = now.astimezone(JST).date().isoformat()
    root = Path(root)
    directory = root / 'early-gsc'
    marker = directory / 'days' / (day + '.json')
    if marker.exists():
        prior = read_snapshot(marker) or {}
        return {'status': 'requires_reconciliation'} if prior.get('status') in (None, 'in_flight') else prior
    try:
        current = read_fresh_daily_metrics(config, now)['current']
    except (ValueError, OSError, KeyError):
        return {'status': 'waiting_daily_metrics'}
    provenance = SETTLEMENT_SOURCE.get(current.get('settledSource'))
    if provenance is None:
        return {'status': 'waiting_provider_reported_settlement'}

    settled = date.fromisoformat(current['settledThrough'])
    settlement = Settlement(settled, provenance)
    receipts = Receipts(directory / 'observations', provenance=provenance)
    plan = plan_early_gsc_observations(jobs,
        audits_by_key=Receipts(root / 'post-publication-audits', audited=True),
        receipted_targets=receipts,
        settlement=settlement, now=now)
    if not plan.due:
        decisions = [asdict(decision) for decision in plan.decisions[:20]]
        for decision in decisions:
            if decision['reason'] == 'already_receipted':
                decision['reason'] = receipts.stop_reason((decision['job_id'], decision['revision']))
        return {'status': 'no_due_windows',
                'decisions': decisions}

    # A durable daily claim bounds retries, including after an interrupted tick.
    marker.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return {'status': 'requires_reconciliation'}
    with os.fdopen(fd, 'w') as out:
        json.dump({'status': 'in_flight', 'day': day}, out)
        out.flush()
        os.fsync(out.fileno())
    dir_fd = os.open(marker.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
    targets = [{'url': target.url, 'startDate': target.start_date.isoformat(),
                'endDate': target.end_date.isoformat()} for target in plan.due]
    bindings = []
    for target in plan.due:
        key = (target.job_id, target.revision)
        previous = receipts[key] or {}
        binding = {'jobId': target.job_id, 'revision': target.revision,
                   'auditKey': target.audit_key, 'recordedAt': now.isoformat(),
                   'settledThrough': settled.isoformat(), 'settlementProvenance': provenance.value,
                   'causalAttribution': False, 'attempt': previous.get('attempt', 0) + 1}
        path = receipts._path(key)
        _atomic(path, dict(binding, status='in_flight'))
        bindings.append((path, binding))
    try:
        values = query(config, env, targets, settlement, now)
        if not isinstance(values, list) or len(values) != len(targets):
            raise ValueError('early_gsc_result_shape_invalid')
        observations = [_validate_result(scope, value, provenance) for scope, value in zip(targets, values)]
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        observations = [dict(scope, status='unavailable') for scope in targets]

    for (path, binding), observation in zip(bindings, observations):
        _atomic(path, {**observation, **binding})
    summary = {'status': 'measured' if all(row['status'] == 'observed' for row in observations)
               else 'batch_has_unconfirmed_results', 'day': day, 'observations': observations}
    _atomic(marker, summary)
    return summary


def _validate_result(scope, value, provenance):
    if not isinstance(value, dict) or any(value.get(key) != item for key, item in scope.items()):
        raise ValueError('early_gsc_result_scope_invalid')
    status = value.get('status')
    if status in ('no_row', 'unavailable', 'coverage_unconfirmed'):
        return dict(scope, status=status)
    clicks, impressions = value.get('clicks'), value.get('impressions')
    if status != 'observed' or type(clicks) is not int or type(impressions) is not int or not 0 <= clicks <= impressions:
        raise ValueError('early_gsc_result_metrics_invalid')
    observation = dict(scope, status=status, clicks=clicks, impressions=impressions)
    if provenance is SettlementProvenance.FINAL_DAILY_ROWS_REQUIRED:
        if value.get('finalDates') != 7:
            raise ValueError('early_gsc_result_coverage_unverified')
        observation['finalDates'] = 7
    return observation


def early_gsc_planning_evidence(jobs, root, now):
    receipts = Receipts(Path(root) / 'early-gsc' / 'observations')
    audits = Receipts(Path(root) / 'post-publication-audits', audited=True)
    latest = latest_published_jobs(jobs, on_invalid=lambda *_: None)
    candidates = []
    for job in latest:
        key = (job['id'], job['revision'])
        value = receipts[key]
        if not value or value.get('status') != 'observed':
            continue
        try:
            recorded = datetime.fromisoformat(value['recordedAt'])
            if not now - timedelta(days=28) <= recorded <= now:
                continue
            settled = date.fromisoformat(value['settledThrough'])
            provenance = SettlementProvenance(value['settlementProvenance'])
            if provenance is SettlementProvenance.FINAL_DAILY_ROWS_REQUIRED and (
                    recorded.astimezone(PACIFIC).date() - settled).days < 3:
                continue
            decision = plan_early_gsc_observations([job], audits_by_key=audits,
                receipted_targets=set(), now=recorded,
                settlement=Settlement(settled, provenance))
            if len(decision.due) != 1:
                continue
            target = decision.due[0]
            if (value['auditKey'], value['jobId'], value['revision'], value['causalAttribution']) != (
                    target.audit_key, *key, False):
                continue
            scope = {'url': target.url, 'startDate': target.start_date.isoformat(),
                     'endDate': target.end_date.isoformat()}
            observation = _validate_result(scope, value, provenance)
        except (KeyError, TypeError, ValueError):
            continue
        candidates.append((target.end_date, dict(observation, jobId=key[0], revision=key[1],
            settlementProvenance=provenance.value, receiptSha256=fingerprint(value))))
    candidates.sort(key=lambda item: (item[0], item[1]['jobId']), reverse=True)
    evidence = {'rows': [row for _, row in candidates[:3]], 'dateBasis': str(PACIFIC),
                'country': 'JPN', 'searchType': 'web', 'causalAttribution': False,
                'meaning': 'Final seven-day search exposure only. No before/after comparison.'}
    return dict(evidence, projectionSha256=fingerprint(evidence))
