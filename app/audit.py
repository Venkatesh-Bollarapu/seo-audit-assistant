"""Runs one audit end to end: crawl -> metrics -> score -> action list."""
from datetime import datetime, timezone

from app import config
from app.crawler import crawl
from app.fetcher import HttpFetcher
from app.llm import generate_actions
from app.metrics import compute_all, overall_score


class NothingToAuditError(Exception):
    """The site answered, but we could not audit a single HTML page."""


def run_audit(url: str, max_pages: int = config.DEFAULT_MAX_PAGES, fetcher=None, use_llm: bool = True) -> dict:
    fetcher = fetcher or HttpFetcher()
    result = crawl(url, fetcher, max_pages=max_pages)
    if not result.pages:
        reasons = "; ".join(f"{s['url']}: {s['reason']}" for s in result.skipped[:3]) or "no HTML pages found"
        raise NothingToAuditError(f"No pages could be audited ({reasons}).")

    metrics = compute_all(result)
    overall = overall_score(metrics)
    actions = generate_actions(result.start_url, overall, metrics) if use_llm else None
    return {
        "url": result.start_url,
        "audited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pages_crawled": len(result.pages),
        "max_pages": max_pages,
        "overall": overall,
        "metrics": metrics,
        "action_plan": actions,
        "crawl": {"skipped": result.skipped, "warnings": result.warnings},
    }
