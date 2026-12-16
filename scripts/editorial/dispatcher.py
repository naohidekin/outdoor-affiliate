"""Pure deterministic planning for the existing editorial runtime."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import sqlite3

from ledger import fingerprint, timestamp, valid_astra_review, valid_review
from catalog_corrections import publication_dependency_hash
from reporting import read_snapshot


@dataclass(frozen=True)
class ExecutionPolicy:
    mode: str
    suspended: bool
    auto_ai_exceptions: bool = False


def _correction_publish_probe_allowed(runtime, job, jobs, now):
    if runtime.config.get('catalogCorrectionsPublicationEnabled') is not True:
        return False
    path = runtime.root / 'catalog-correction-readiness' / (job['revision'] + '.json')
    prior = read_snapshot(path)
    result = prior.get('result') if isinstance(prior, dict) else None
    if (not prior or prior.get('revision') != job.get('revision')
            or prior.get('dependencyHash') != publication_dependency_hash(job, jobs)
            or not isinstance(result, dict) or result.get('ready') is not False
            or result.get('reason') not in (
                'affected_article_correction_required',
                'correction_readiness_unavailable')):
        return True
    try:
        age = timestamp(now) - timestamp(prior.get('checkedAt'))
    except (TypeError, ValueError):
        return True
    return not timedelta(0) <= age < timedelta(minutes=30)


def _current_independent_review_rejected(runtime, job):
    """Recognize only an intact, succeeded negative receipt for this revision."""
    with sqlite3.connect(runtime.ledger.db_path) as db:
        rows = db.execute(
            "SELECT value FROM meta WHERE key LIKE 'stage_journal:v1:%'").fetchall()
    for raw, in rows:
        try:
            record = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        output = record.get('output')
        try:
            output_hash_valid = (isinstance(output, dict)
                                 and record.get('outputHash') == fingerprint(output))
        except (TypeError, ValueError):
            continue
        if (record.get('jobId') != job.get('id')
                or record.get('stage') != 'independent_review'
                or record.get('status') != 'succeeded'
                or not output_hash_valid
                or output.get('kind') != 'independent_article_review_v1'
                or output.get('fingerprint') != job.get('revision')
                or output.get('passed') is not False
                or not isinstance(output.get('issues'), list)
                or not output['issues']):
            continue
        return True
    return False


def social_feature_enabled(config, feature):
    if feature not in ('socialGenerationEnabled', 'socialReviewEnabled'):
        raise ValueError('invalid social feature')
    if feature not in config:
        return execution_policy(config) is None
    if type(config[feature]) is not bool:
        raise ValueError('invalid social feature flag')
    return config[feature]


def buffer_social_start(config):
    value = config.get('bufferSocialStartPeriod')
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError('invalid bufferSocialStartPeriod') from None
    if parsed.weekday() != 4:
        raise ValueError('invalid bufferSocialStartPeriod')
    return value


def buffer_social_eligible(job, config, now=None):
    start = buffer_social_start(config)
    if job.get('kind') == 'article_revision':
        from revision_social_opt_in import authorized
        return start is not None and authorized(job)
    if job.get('kind') == 'supplemental_article':
        current = now or datetime.now(timezone(timedelta(hours=9)))
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError('aware buffer eligibility time required')
        return (start is not None and job.get('socialEligiblePeriod') == start
                and current.astimezone(timezone(timedelta(hours=9))).date() >= date.fromisoformat(start))
    return (start is not None and isinstance(job.get('week'), str) and job['week'] >= start)


def buffer_social_outstanding(jobs):
    stages = {'social_review', 'social_held', 'social_approved', 'social_scheduled'}
    return sum(job.get('stage') in stages
               and ((job.get('social') or {}).get('proposal') or {}).get('deliveryMode') == 'buffer_x'
               and not (job.get('social') or {}).get('publication') for job in jobs)


def prioritize_buffer_social_generation(actions, jobs, config):
    """Use only real free queue slots, with the two finite revision grants first."""
    if buffer_social_start(config) is None:
        return actions
    available = max(0, 3 - buffer_social_outstanding(jobs))
    from revision_social_opt_in import TARGETS, authorized
    by_id = {job.get('id'): job for job in jobs}
    order = {job_id: index for index, job_id in enumerate(TARGETS)}
    return sorted(actions, key=lambda action: (
        0 if authorized(by_id.get(action.get('jobId'), {})) else 1,
        order.get(action.get('jobId'), len(order)), action.get('jobId', '')))[:available]


def execution_policy(config):
    """Return the opt-in policy, rejecting every malformed policy fail-closed."""
    if 'executionPolicy' not in config:
        return None
    value = config['executionPolicy']
    try:
        if not isinstance(value, dict) or set(value) - {'mode', 'suspended', 'exceptions'}:
            raise ValueError()
        if value.get('mode') != 'deterministic' or type(value.get('suspended')) is not bool:
            raise ValueError()
        exceptions = value.get('exceptions', {})
        if (not isinstance(exceptions, dict) or set(exceptions) - {'autoAI'}
                or type(exceptions.get('autoAI', False)) is not bool):
            raise ValueError()
        if exceptions.get('autoAI', False) is True:
            raise ValueError()
        return ExecutionPolicy('deterministic', value['suspended'], exceptions.get('autoAI', False))
    except (KeyError, TypeError, ValueError):
        raise ValueError('invalid executionPolicy') from None


class DeterministicDispatcher:
    """Describe one bounded progression step without performing an effect."""

    UNRESOLVED_MANAGER = {'evaluating', 'executing', 'requires_reconciliation'}

    def __init__(self, runtime):
        self.runtime = runtime

    def _state(self):
        effects = {}
        manager = []
        with sqlite3.connect(self.runtime.ledger.db_path) as db:
            for job_id, status in db.execute(
                    "SELECT job_id,status FROM effects WHERE status IN ('in_flight','unknown')"):
                effects.setdefault(job_id, []).append(status)
            for job_id, raw in db.execute("SELECT job_id,data FROM effects WHERE status='failed'"):
                try:
                    prewrite = json.loads(raw).get('reason') == 'publication_prewrite_failed'
                except (TypeError, ValueError):
                    prewrite = True
                if prewrite:
                    effects.setdefault(job_id, []).append('prewrite_failed')
            for key, raw in db.execute(
                    "SELECT key,value FROM meta WHERE key LIKE 'editorial_manager:%'"):
                try:
                    value = json.loads(raw)
                except (TypeError, ValueError):
                    value = {'status': 'requires_reconciliation'}
                if value.get('status') in self.UNRESOLVED_MANAGER:
                    action = value.get('action') if isinstance(value.get('action'), dict) else {}
                    manager.append(action.get('job_id', action.get('jobId')))
        return effects, manager

    def _delivery_needed(self, job_id, kind, now):
        status, request = self.runtime.ledger.approval_delivery(job_id, kind, now)
        if status == 'approval_expired_unapproved':
            return False, status
        if status == 'already_delivered':
            return False, None
        if status == 'created':
            marker = self.runtime.root / 'deliveries' / (request['request_id'] + '.json')
            if marker.exists():
                return False, 'delivery_requires_reconciliation'
        return True, None

    def _buffer_journal(self, job):
        revision = (job.get('social') or {}).get('revision')
        if revision is None:
            return None
        try:
            return self.runtime._read_buffer_journal(revision)
        except ValueError:
            return {'phase': 'requires_reconciliation', 'pending': True}

    def plan(self, now):
        policy = execution_policy(self.runtime.config)
        if policy is None or policy.mode != 'deterministic':
            raise ValueError('deterministic executionPolicy required')
        base = {'mode': 'deterministic', 'status': 'ready', 'actions': [], 'blocked': [],
                'exceptionAI': policy.auto_ai_exceptions}
        if policy.suspended:
            return dict(base, status='suspended')

        jobs = self.runtime.ledger.list_jobs()
        effects, manager = self._state()
        if manager:
            ids = sorted({job_id for job_id in manager if job_id})
            base['blocked'] = ([{'jobId': job_id,
                                 'reason': 'manager_execution_requires_reconciliation'} for job_id in ids]
                               if ids else [{'jobId': None,
                                             'reason': 'manager_execution_requires_reconciliation'}])
            return base

        ready = []
        for job in jobs:
            if job['id'] in effects:
                base['blocked'].append({'jobId': job['id'],
                                        'reason': 'effect_requires_reconciliation'})
            else:
                ready.append(job)

        article_waiting = False
        for job in [item for item in ready if item['stage'] != 'candidate']:
            stage = job['stage']
            if stage == 'review':
                try:
                    valid_review(job.get('review'), job.get('revision'), job.get('bundle'))
                    if job.get('kind') == 'article_revision' or 'catalogCorrectionContext' in job:
                        try:
                            valid_astra_review(job.get('astraReview'), job.get('revision'))
                        except ValueError:
                            if self.runtime.config.get('independentReviewEnabled') is True:
                                if _current_independent_review_rejected(self.runtime, job):
                                    base['blocked'].append({
                                        'jobId': job['id'],
                                        'reason': 'independent_review_requires_correction',
                                    })
                                    continue
                                needed, blocked = self._delivery_needed(job['id'], 'article', now)
                                if blocked:
                                    base['blocked'].append({'jobId': job['id'], 'reason': blocked})
                                elif needed:
                                    base['actions'].append({'kind': 'deliver', 'jobId': job['id'],
                                                            'deliveryKind': 'article'})
                            article_waiting = True
                            continue
                except ValueError:
                    article_waiting = True
                    continue
                needed, blocked = self._delivery_needed(job['id'], 'article', now)
                if blocked:
                    base['blocked'].append({'jobId': job['id'], 'reason': blocked})
                elif needed:
                    base['actions'].append({'kind': 'deliver', 'jobId': job['id'],
                                            'deliveryKind': 'article'})
                else:
                    article_waiting = True
            elif stage == 'approved' and self.runtime.config.get('publicationEnabled') is True:
                if job.get('kind') == 'article_revision' or 'catalogCorrectionContext' in job:
                    try:
                        valid_astra_review(job.get('astraReview'), job.get('revision'))
                    except ValueError:
                        base['blocked'].append({
                            'jobId': job['id'],
                            'reason': 'independent_article_review_required',
                        })
                        continue
                if ('catalogCorrectionContext' in job
                        and not _correction_publish_probe_allowed(
                            self.runtime, job, jobs, now)):
                    continue
                base['actions'].append({'kind': 'publish', 'jobId': job['id']})
            elif stage == 'approved':
                article_waiting = True
            elif (stage == 'published' and not job.get('social')
                  and (job.get('kind') != 'article_revision'
                       or job.get('revisionSocialOptIn') is not None)
                  and social_feature_enabled(self.runtime.config, 'socialGenerationEnabled')):
                start = buffer_social_start(self.runtime.config)
                if start is None:
                    if job.get('kind') != 'article_revision':
                        base['actions'].append({'kind': 'make_social', 'jobId': job['id']})
                elif (buffer_social_eligible(job, self.runtime.config, now)
                      and buffer_social_outstanding(jobs) < 3
                      and self.runtime._social_audit_success(job)):
                    try:
                        if job.get('kind') == 'article_revision':
                            self.runtime._revision_social_ready(job)
                    except ValueError:
                        base['blocked'].append({'jobId': job['id'],
                                                'reason': 'revision_social_opt_in_invalid'})
                    else:
                        base['actions'].append({'kind': 'make_social', 'jobId': job['id']})
            elif (stage == 'social_review'
                  and social_feature_enabled(self.runtime.config, 'socialReviewEnabled')):
                start = buffer_social_start(self.runtime.config)
                proposal = ((job.get('social') or {}).get('proposal') or {})
                if (start is not None and (proposal.get('deliveryMode') != 'buffer_x'
                                           or not buffer_social_eligible(job, self.runtime.config, now))):
                    continue
                needed, blocked = self._delivery_needed(job['id'], 'social', now)
                if blocked:
                    base['blocked'].append({'jobId': job['id'], 'reason': blocked})
                elif needed:
                    base['actions'].append({'kind': 'deliver', 'jobId': job['id'],
                                            'deliveryKind': 'social'})
            elif (stage == 'social_approved'
                  and ((job.get('social') or {}).get('proposal') or {}).get('deliveryMode') == 'auto_x'
                  and self.runtime.config.get('socialPostingEnabled') is True):
                base['actions'].append({'kind': 'publish_social', 'jobId': job['id']})
            elif (stage == 'social_approved'
                  and ((job.get('social') or {}).get('proposal') or {}).get('deliveryMode') == 'buffer_x'
                  and self.runtime.config.get('bufferPostingEnabled') is True):
                journal = self._buffer_journal(job)
                if journal and journal.get('phase') == 'deferred' and not journal.get('pending'):
                    from buffer_publisher import deferred_result
                    try:
                        waiting = deferred_result(journal, now)
                    except ValueError:
                        base['blocked'].append({'jobId': job['id'],
                                                'reason': 'buffer_defer_marker_invalid'})
                        continue
                    if waiting:
                        if waiting.get('nextEligibleAt') is None:
                            base['blocked'].append({'jobId': job['id'], 'reason': waiting['reason']})
                        continue
                if journal and (journal.get('pending')
                                or journal.get('phase') not in ('deferred', 'scheduled', 'verified')):
                    reconciled = False
                    if not journal.get('pending') and journal.get('phase') == 'dedup':
                        try:
                            from buffer_preflight_reconciliation import readiness
                            state = readiness(self.runtime, job, self.runtime.clock())
                            reconciled = isinstance(state, dict) and type(state.get('ready')) is bool
                        except (KeyError, OSError, TypeError, ValueError):
                            pass
                    admission_enabled = False
                    if reconciled and state['ready'] is False:
                        try:
                            from buffer_admission_client import BufferAdmissionClient
                            from buffer_dispatcher_source_rebind import source_rebind_enabled
                            admission_enabled = (BufferAdmissionClient.enabled() is True
                                                 and source_rebind_enabled())
                        except (OSError, RuntimeError, TypeError, ValueError):
                            pass
                    if reconciled and state['ready'] is True:
                        base['actions'].append({'kind': 'publish_buffer_social', 'jobId': job['id']})
                    elif reconciled and admission_enabled:
                        base['actions'].append({'kind': 'register_buffer_admission',
                                                'jobId': job['id']})
                    elif reconciled:
                        base.setdefault('waiting', []).append({
                            'jobId': job['id'],
                            'reason': state.get('reason', 'buffer_dependency_wait')})
                    else:
                        base['blocked'].append({'jobId': job['id'],
                                                'reason': 'buffer_publication_requires_reconciliation'})
                else:
                    base['actions'].append({'kind': 'publish_buffer_social', 'jobId': job['id']})
            elif (stage == 'social_scheduled'
                  and ((job.get('social') or {}).get('proposal') or {}).get('deliveryMode') == 'buffer_x'
                  and self.runtime.config.get('bufferPostingEnabled') is True):
                schedule = (job.get('social') or {}).get('bufferSchedule') or {}
                journal = self._buffer_journal(job)
                if (journal is None or journal.get('pending') is not None
                        or journal.get('phase') not in ('scheduled', 'verified')):
                    base['blocked'].append({'jobId': job['id'],
                                            'reason': 'buffer_publication_requires_reconciliation'})
                    continue
                if journal.get('phase') == 'verified':
                    base['actions'].append({'kind': 'publish_buffer_social', 'jobId': job['id']})
                    continue
                if schedule.get('nextCheckAt') is None or schedule.get('duePolls', 0) >= 3:
                    base['blocked'].append({'jobId': job['id'],
                                            'reason': 'buffer_publication_requires_reconciliation'})
                    continue
                try:
                    due = datetime.fromisoformat(schedule['nextCheckAt'].replace('Z', '+00:00'))
                except (AttributeError, KeyError, TypeError, ValueError):
                    base['blocked'].append({'jobId': job['id'],
                                            'reason': 'buffer_schedule_requires_reconciliation'})
                else:
                    if due.tzinfo is None or due.utcoffset() is None:
                        base['blocked'].append({'jobId': job['id'],
                                                'reason': 'buffer_schedule_requires_reconciliation'})
                    elif now >= due:
                        base['actions'].append({'kind': 'publish_buffer_social', 'jobId': job['id']})
            elif stage == 'social_posted':
                revision = (job.get('social') or {}).get('revision')
                marker = self.runtime.root / 'social-posted-notices' / (str(revision) + '.json')
                try:
                    notice = json.loads(marker.read_text())
                except (OSError, ValueError):
                    notice = None
                if isinstance(notice, dict) and notice.get('status') == 'verified':
                    continue
                if marker.exists():
                    base['blocked'].append({'jobId': job['id'],
                                            'reason': 'social_notice_requires_reconciliation'})
                else:
                    base['actions'].append({'kind': 'notify_social', 'jobId': job['id']})

        # Social generation is a model stage, not a publication/delivery effect.
        social_actions = [action for action in base['actions'] if action['kind'] == 'make_social']
        social_actions = prioritize_buffer_social_generation(
            social_actions, jobs, self.runtime.config)
        base['actions'] = [action for action in base['actions'] if action['kind'] != 'make_social']
        # Admission hints are local metadata, not a publication side effect, and
        # must not starve an otherwise due production stage.
        metadata_kinds = {'register_buffer_admission'}
        if any(action['kind'] not in metadata_kinds for action in base['actions']):
            return base

        from isuka_draft_recovery import eligible, recovery_path
        recovery = next((job for job in ready if eligible(job)
                         and not recovery_path(self.runtime.root, job).exists()), None)
        if recovery and self.runtime.config.get('generationEnabled') is True:
            base['actions'].append({'kind': 'produce_revision', 'jobId': recovery['id']})
            return base
        candidates = [job for job in ready if job['stage'] == 'candidate']
        revisions = [job for job in candidates if job.get('kind') == 'article_revision']
        from weekly_mix import regular_due, revision_period
        schedule = self.runtime.ledger.production_schedule
        if (revisions and self.runtime.config.get('generationEnabled') is True
                and (schedule.initial is None or revision_period(self.runtime, now, jobs))):
            job = min(revisions, key=lambda item: item['priority'])
            base['actions'].append({'kind': 'produce_revision', 'jobId': job['id']})
            return base
        articles = [job for job in candidates if job.get('kind') not in
                    ('article_revision', 'supplemental_article')]
        if articles and self.runtime.config.get('generationEnabled') is True:
            base['actions'].append({'kind': 'produce', 'jobId': articles[0]['id']})
            return base
        supplemental = [job for job in candidates
                        if job.get('kind') == 'supplemental_article']
        if supplemental and self.runtime.config.get('generationEnabled') is True:
            base['actions'].append({'kind': 'produce_supplemental',
                                    'jobId': supplemental[0]['id']})
            return base
        from regular_backfill import pending as is_pending
        pending = [job for job in jobs if is_pending(job)]
        # Owner waiting may fill the separately authorized batch, but cannot take
        # a slot from an incomplete regular production period.
        if article_waiting:
            regular_incomplete = False
            if (self.runtime.config.get('generationEnabled') is True
                    and self.runtime.ledger.production_schedule.is_due(now)):
                period = self.runtime.ledger.production_schedule.period_key(now)
                period_count = sum(job.get('kind') not in
                                   ('article_revision','supplemental_article')
                                   and job.get('week') == period for job in jobs)
                regular_incomplete = regular_due(self.runtime.root, period, period_count)
            if (regular_incomplete and len(pending) < 3
                    and self.runtime.config.get('publicationEnabled') is True):
                base['actions'].append({'kind': 'produce', 'jobId': None})
                return base
            if (not regular_incomplete and self.runtime.config.get('generationEnabled') is True
                    and len(pending) < 3 and self.runtime.supplemental_due(now)):
                base['actions'].append({'kind':'produce_supplemental','jobId':None})
                return base
            base['actions'].extend(social_actions)
            return base
        if (self.runtime.config.get('generationEnabled') is True
                and self.runtime.ledger.production_schedule.is_due(now)):
            period = self.runtime.ledger.production_schedule.period_key(now)
            period_count = sum(job.get('kind') not in ('article_revision', 'supplemental_article')
                               and job['week'] == period
                               for job in jobs)
            if len(pending) < 3 and regular_due(self.runtime.root, period, period_count):
                base['actions'].append({'kind': 'produce', 'jobId': None})
                return base
        if (self.runtime.config.get('generationEnabled') is True and len(pending) < 3
                and self.runtime.supplemental_due(now)):
            base['actions'].append({'kind': 'produce_supplemental', 'jobId': None})
            return base
        base['actions'].extend(social_actions)
        return base
