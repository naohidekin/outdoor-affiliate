"""Plan one seven-day GSC observation per verified public revision from in-memory evidence."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
import re
from typing import AbstractSet, Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

from ledger import fingerprint
from publication_selection import latest_published_jobs


PACIFIC = ZoneInfo("America/Los_Angeles")
MAX_DUE = 3
ARTICLE_URL = re.compile(r"https://camp-gear-lab\.com/articles/[a-z0-9-]+")


class SettlementProvenance(Enum):
    PROVIDER_REPORTED = "provider_reported"
    FINAL_DAILY_ROWS_REQUIRED = "final_daily_rows_required"
    FALLBACK = "fallback"


@dataclass(frozen=True)
class Settlement:
    """Pacific watermark whose provenance the caller independently verified."""

    settled_through: date
    provenance: SettlementProvenance


@dataclass(frozen=True)
class ObservationTarget:
    job_id: str
    revision: str
    url: str
    audit_key: str
    start_date: date
    end_date: date


@dataclass(frozen=True)
class Decision:
    job_id: Optional[str]
    revision: Optional[str]
    reason: str


@dataclass(frozen=True)
class ObservationPlan:
    due: tuple[ObservationTarget, ...]
    decisions: tuple[Decision, ...]


def _audit_wait(job, audit_key, audits_by_key):
    if audit_key not in audits_by_key:
        return "waiting_postpublication_audit"
    audit = audits_by_key[audit_key]
    if (not isinstance(audit, dict)
            or audit.get("schemaVersion") != 1
            or audit.get("auditKey") != audit_key
            or audit.get("id") != job["id"]
            or audit.get("revision") != job["revision"]
            or audit.get("publication") != job["publication"]
            or not isinstance(audit.get("attempts"), list)):
        return "postpublication_audit_evidence_invalid"
    attempts = audit["attempts"]
    latest = attempts[-1] if attempts else {}
    result = latest.get("result") if isinstance(latest, dict) else None
    if (audit.get("status") != "success" or not isinstance(result, dict)
            or latest.get("status") != "success" or result.get("passed") is not True):
        return "waiting_postpublication_audit"
    return None


def _settlement_wait(settlement, today, end_date):
    if today <= end_date:
        return "waiting_full_pacific_window"
    if settlement is None:
        return "waiting_provider_settlement"
    if settlement.provenance not in (SettlementProvenance.PROVIDER_REPORTED,
                                     SettlementProvenance.FINAL_DAILY_ROWS_REQUIRED):
        return "waiting_provider_reported_settlement"
    if type(settlement.settled_through) is not date or settlement.settled_through >= today:
        return "provider_settlement_invalid"
    if settlement.settled_through < end_date:
        return "waiting_window_settlement"
    return None


def plan_early_gsc_observations(
    jobs: Iterable[dict],
    *,
    audits_by_key: Mapping[str, dict],
    receipted_targets: AbstractSet[tuple[str, str]],
    settlement: Optional[Settlement],
    now: datetime,
) -> ObservationPlan:
    """Use a ledger snapshot, exact audit receipts and successful (job ID, revision) receipts.

    Consider the latest verified publication for each URL before applying any eligibility
    checks. The caller supplies the clock and attests the watermark's origin. A completed
    Pacific window remains eligible until receipted or superseded. The oldest due
    publications take priority so deferred work can drain across calls.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("observation_now_requires_timezone")
    today = now.astimezone(PACIFIC).date()
    decisions = []

    def record_invalid(error, versions):
        decisions.extend(Decision(job.get("id"), job.get("revision"),
                                  "publication_version_order_invalid") for job in versions)

    current = latest_published_jobs(jobs, on_invalid=record_invalid)
    if not current and not decisions:
        decisions.append(Decision(None, None, "no_verified_publication"))

    candidates = []
    for job in current:
        publication = job["publication"]
        job_id, revision = job.get("id"), job.get("revision")
        if not job_id or not revision or not ARTICLE_URL.fullmatch(publication["url"]):
            decisions.append(Decision(job_id, revision, "verified_publication_invalid"))
            continue
        if (job_id, revision) in receipted_targets:
            decisions.append(Decision(job_id, revision, "already_receipted"))
            continue
        stamp = datetime.fromisoformat(publication["at"].replace("Z", "+00:00"))
        day = stamp.astimezone(PACIFIC).date()
        start_date, end_date = day + timedelta(days=1), day + timedelta(days=7)
        audit_key = fingerprint({"id": job_id, "revision": revision, "publication": publication})
        wait = _audit_wait(job, audit_key, audits_by_key) or _settlement_wait(
            settlement, today, end_date)
        if wait:
            decisions.append(Decision(job_id, revision, wait))
            continue
        target = ObservationTarget(job_id, revision, publication["url"],
                                   audit_key, start_date, end_date)
        candidates.append((stamp, target))

    candidates.sort(key=lambda item: (item[0], item[1].job_id))
    due = tuple(target for _, target in candidates[:MAX_DUE])
    decisions.extend(Decision(target.job_id, target.revision, "deferred_capacity")
                     for _, target in candidates[MAX_DUE:])
    return ObservationPlan(due, tuple(decisions))
