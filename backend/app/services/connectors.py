# \backend\app\services\connectors.py

# backend/app/services/connectors.py
"""Job discovery connectors.

Only permitted, public sources are used:
  * Himalayas public jobs API
  * Greenhouse / Lever public job-board APIs (company career pages)
  * RSS/Atom feeds you configure
  * Manual imports (LinkedIn jobs and posts are *manual only* - no scraping)
"""
import logging
import time
from datetime import datetime, timezone
from typing import Any

import feedparser
import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings, split_csv
from app.models import Job, JobStatus
from app.services.text_utils import canonical_url

log = logging.getLogger(__name__)
RawJob = dict[str, Any]

HIMALAYAS_URL = "https://himalayas.app/jobs/api"


def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": get_settings().http_user_agent},
        timeout=30,
        follow_redirects=True,
    )


def fetch_himalayas(max_jobs: int | None = None) -> list[RawJob]:
    max_jobs = max_jobs or get_settings().himalayas_max_jobs
    page, offset, out = 20, 0, []
    with _client() as c:
        while len(out) < max_jobs:
            r = c.get(HIMALAYAS_URL, params={"limit": page, "offset": offset})
            r.raise_for_status()
            jobs = r.json().get("jobs", [])
            if not jobs:
                break
            out.extend(_himalayas_to_raw(j) for j in jobs)
            offset += len(jobs)
            if len(jobs) < page:
                break
            time.sleep(1)  # be polite
    return out[:max_jobs]


def _himalayas_to_raw(j: dict) -> RawJob:
    restr = [r for r in (j.get("locationRestrictions") or []) if isinstance(r, str)]
    pub = j.get("pubDate")
    posted = datetime.fromtimestamp(pub, tz=timezone.utc) if isinstance(pub, (int, float)) else None
    guid = j.get("guid")
    apply_link = j.get("applicationLink")
    return {
        "source": "himalayas",
        "external_id": str(guid or apply_link or ""),
        "title": j.get("title") or "",
        "company": j.get("companyName") or "",
        "location": ", ".join(restr) if restr else "Worldwide",
        "remote": True,
        "description": j.get("description") or j.get("excerpt") or "",
        "url": guid if isinstance(guid, str) and guid.startswith("http") else apply_link,
        "apply_url": apply_link,
        "posted_at": posted,
        "location_restrictions": restr,
        "raw": j,
    }


def fetch_greenhouse(board: str) -> list[RawJob]:
    with _client() as c:
        r = c.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
        r.raise_for_status()
        jobs = r.json().get("jobs", [])
    out = []
    for j in jobs:
        loc = (j.get("location") or {}).get("name", "")
        out.append({
            "source": f"greenhouse:{board}",
            "external_id": str(j.get("id")),
            "title": j.get("title") or "",
            "company": j.get("company_name") or board.replace("-", " ").title(),
            "location": loc,
            "remote": True if "remote" in loc.lower() else None,
            "description": j.get("content") or "",
            "url": j.get("absolute_url"),
            "apply_url": j.get("absolute_url"),
            "posted_at": None,
            "location_restrictions": [],
            "raw": j,
        })
    return out


def fetch_lever(company: str) -> list[RawJob]:
    with _client() as c:
        r = c.get(f"https://api.lever.co/v0/postings/{company}", params={"mode": "json"})
        r.raise_for_status()
        jobs = r.json()
    out = []
    for j in jobs:
        cats = j.get("categories") or {}
        loc = cats.get("location") or ""
        created = j.get("createdAt")
        out.append({
            "source": f"lever:{company}",
            "external_id": str(j.get("id")),
            "title": j.get("text") or "",
            "company": company.replace("-", " ").title(),
            "location": loc,
            "remote": True if (j.get("workplaceType") == "remote" or "remote" in loc.lower()) else None,
            "description": j.get("descriptionPlain") or j.get("description") or "",
            "url": j.get("hostedUrl"),
            "apply_url": j.get("applyUrl") or j.get("hostedUrl"),
            "posted_at": datetime.fromtimestamp(created / 1000, tz=timezone.utc) if created else None,
            "location_restrictions": [],
            "raw": j,
        })
    return out


def fetch_rss(url: str) -> list[RawJob]:
    with _client() as c:
        r = c.get(url)
        r.raise_for_status()
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries:
        out.append({
            "source": "rss",
            "external_id": e.get("id") or e.get("link"),
            "title": e.get("title", ""),
            "company": (feed.feed.get("title") or "").strip(),
            "location": "",
            "remote": None,
            "description": e.get("summary", ""),
            "url": e.get("link"),
            "apply_url": e.get("link"),
            "posted_at": None,
            "location_restrictions": [],
            "raw": {"id": e.get("id"), "link": e.get("link"), "title": e.get("title")},
        })
    return out


def manual_source_for(url: str | None) -> str:
    u = (url or "").lower()
    if "linkedin.com" in u:
        return "linkedin_post_manual" if ("/posts/" in u or "feed/update" in u) else "linkedin_manual"
    return "manual"


def ingest_jobs(db: Session, raw_jobs: list[RawJob]) -> dict[str, int]:
    """Store raw jobs (WF-01 output). Normalisation/dedupe happens in WF-02."""
    created = skipped = invalid = 0
    for item in raw_jobs:
        title = (item.get("title") or "").strip()
        if not title:
            invalid += 1
            continue
        ext = item.get("external_id") or canonical_url(item.get("url")) or None
        if ext:
            exists = db.scalar(select(Job.id).where(Job.source == item["source"], Job.external_id == str(ext)))
            if exists:
                skipped += 1
                continue
        try:
            with db.begin_nested():
                db.add(Job(
                    source=item["source"],
                    external_id=str(ext) if ext else None,
                    title=title[:300],
                    company=(item.get("company") or "")[:300],
                    location=(item.get("location") or "")[:300],
                    remote=item.get("remote"),
                    description=item.get("description") or "",
                    url=item.get("url"),
                    apply_url=item.get("apply_url") or item.get("url"),
                    posted_at=item.get("posted_at"),
                    location_restrictions=item.get("location_restrictions") or [],
                    raw_payload=item.get("raw"),
                    status=JobStatus.RAW,
                ))
                db.flush()
            created += 1
        except IntegrityError:
            skipped += 1
    db.commit()
    return {"received": len(raw_jobs), "created": created, "skipped_existing": skipped, "invalid": invalid}


def run_discovery(db: Session, sources: list[str] | None = None) -> dict[str, Any]:
    s = get_settings()
    plan: list[tuple[str, Any]] = []
    wanted = set(sources) if sources else {"himalayas", "greenhouse", "lever", "rss"}
    if "himalayas" in wanted:
        plan.append(("himalayas", fetch_himalayas))
    if "greenhouse" in wanted:
        plan += [(f"greenhouse:{b}", lambda b=b: fetch_greenhouse(b)) for b in split_csv(s.greenhouse_boards)]
    if "lever" in wanted:
        plan += [(f"lever:{c}", lambda c=c: fetch_lever(c)) for c in split_csv(s.lever_companies)]
    if "rss" in wanted:
        plan += [(f"rss:{u}", lambda u=u: fetch_rss(u)) for u in split_csv(s.rss_feeds)]

    report: dict[str, Any] = {}
    sources_failed = 0
    for name, fn in plan:
        try:
            result = ingest_jobs(db, fn())
            report[name] = {**result, "error": None}
        except Exception as exc:  # one broken source must not stop the others
            db.rollback()
            log.warning("Discovery failed for %s: %s", name, exc)
            report[name] = {"error": str(exc)}
            sources_failed += 1
    report["sources_total"] = len(plan)
    report["sources_failed"] = sources_failed
    return report
