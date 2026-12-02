"""Turns raw crawl data into the five metrics and the overall score.

Every metric returns the same shape so the API, UI and LLM can treat them alike:
    {id, name, status: pass|warn|fail, score: 0-100, summary, details, rule}
All numbers here come from the crawler. The LLM never touches this module.
"""
from urllib.parse import urlsplit

from app import config
from app.crawler import CrawlResult
from app.url_utils import is_internal


def _status(score: float, all_pass: bool) -> str:
    if all_pass:
        return "pass"
    return "warn" if score >= 70 else "fail"


# ---------- 1. Title and meta description (mandatory) ----------
def title_and_meta(crawl: CrawlResult) -> dict:
    rows, page_scores = [], []
    titles_seen: dict[str, list[str]] = {}
    for p in crawl.pages:
        t_len = len(p.title) if p.title else 0
        m_len = len(p.meta_description) if p.meta_description else 0
        t_ok = bool(p.title) and config.TITLE_MIN <= t_len <= config.TITLE_MAX
        m_ok = bool(p.meta_description) and config.META_MIN <= m_len <= config.META_MAX
        rows.append({
            "url": p.url,
            "title": p.title, "title_present": bool(p.title), "title_length": t_len, "title_pass": t_ok,
            "meta_description": p.meta_description, "meta_present": bool(p.meta_description),
            "meta_length": m_len, "meta_pass": m_ok,
        })
        page_scores.append((t_ok + m_ok) / 2)
        if p.title:
            titles_seen.setdefault(p.title, []).append(p.url)

    score = round(100 * sum(page_scores) / len(page_scores)) if page_scores else 0
    t_fail = sum(not r["title_pass"] for r in rows)
    m_fail = sum(not r["meta_pass"] for r in rows)
    duplicates = {t: urls for t, urls in titles_seen.items() if len(urls) > 1}
    return {
        "id": "title_meta",
        "name": "Title and meta description",
        "rule": f"Title {config.TITLE_MIN}-{config.TITLE_MAX} chars; meta description {config.META_MIN}-{config.META_MAX} chars.",
        "score": score,
        "status": _status(score, t_fail == 0 and m_fail == 0),
        "summary": f"{len(rows)} pages: {t_fail} with a missing/badly sized title, {m_fail} with a missing/badly sized meta description.",
        "details": {"pages": rows, "duplicate_titles": duplicates},
    }


# ---------- 2. Broken internal links (mandatory) ----------
def broken_links(crawl: CrawlResult) -> dict:
    broken, unreachable = [], []
    for link, status in crawl.link_status.items():
        found_on = sorted(crawl.link_sources.get(link, []))
        if not found_on:
            continue                    # e.g. the start page itself, not linked from anywhere
        if 400 <= status <= 599:
            broken.append({"url": link, "status": status, "found_on": found_on})
        elif status == 0:
            unreachable.append({"url": link, "found_on": found_on})
    checked = sum(1 for l in crawl.link_status if crawl.link_sources.get(l))
    # Each broken link costs 15 points: 1 broken = 85, 7 or more = 0.
    score = max(0, 100 - 15 * len(broken))
    summary = f"{len(broken)} broken of {checked} internal links checked."
    if unreachable:
        summary += f" {len(unreachable)} did not respond (timeout/connection error, not counted as broken)."
    return {
        "id": "broken_links",
        "name": "Broken internal links",
        "rule": "Zero internal links returning HTTP 4xx or 5xx.",
        "score": score,
        "status": "pass" if not broken else "fail",
        "summary": summary,
        "details": {"broken": sorted(broken, key=lambda b: b["url"]), "unreachable": unreachable,
                    "checked": checked, "not_checked_due_to_limit": crawl.links_not_checked},
    }


# ---------- 3. Indexability (my choice) ----------
def indexability(crawl: CrawlResult) -> dict:
    """Can Google put these pages in its index, and is it told which URL is the 'real' one?"""
    rows, ok_count = [], 0
    for p in crawl.pages:
        problems = []
        if p.noindex:
            problems.append("noindex")
        if not p.canonical:
            problems.append("no canonical tag")
        elif urlsplit(p.canonical).netloc and not is_internal(p.canonical, crawl.site_host):
            problems.append("canonical points to another site")
        if not problems:
            ok_count += 1
        rows.append({"url": p.url, "noindex": p.noindex, "canonical": p.canonical, "problems": problems})
    page_part = (ok_count / len(rows)) if rows else 0
    score = round(90 * page_part + (10 if crawl.sitemap_found else 0))
    noindexed = sum(r["noindex"] for r in rows)
    no_canon = sum("no canonical tag" in r["problems"] for r in rows)
    return {
        "id": "indexability",
        "name": "Indexability (noindex, canonical, sitemap)",
        "rule": "Every page indexable with a canonical URL, and an XML sitemap exists.",
        "score": score,
        "status": _status(score, ok_count == len(rows) and crawl.sitemap_found),
        "summary": f"{ok_count}/{len(rows)} pages indexable with a canonical; {noindexed} noindex, "
                   f"{no_canon} without canonical; sitemap {'found' if crawl.sitemap_found else 'NOT found'}.",
        "details": {"pages": rows, "sitemap_found": crawl.sitemap_found},
    }


# ---------- 4. Structured data (my choice) ----------
def structured_data(crawl: CrawlResult) -> dict:
    """schema.org JSON-LD tells search engines and AI answer engines what the page IS
    (a product, an organisation, an FAQ) instead of making them guess from the text."""
    rows, with_data = [], 0
    all_types: dict[str, int] = {}
    for p in crawl.pages:
        has = bool(p.json_ld_types)
        with_data += has
        for t in set(p.json_ld_types):
            all_types[t] = all_types.get(t, 0) + 1
        rows.append({"url": p.url, "types": sorted(set(p.json_ld_types)), "invalid_blocks": p.json_ld_invalid})
    score = round(100 * with_data / len(rows)) if rows else 0
    invalid = sum(r["invalid_blocks"] for r in rows)
    summary = f"{with_data}/{len(rows)} pages have valid JSON-LD structured data."
    if invalid:
        summary += f" {invalid} JSON-LD blocks could not be parsed."
    return {
        "id": "structured_data",
        "name": "Structured data (schema.org JSON-LD)",
        "rule": "Every page has at least one valid JSON-LD block.",
        "score": score,
        "status": _status(score, with_data == len(rows) and rows != [] and invalid == 0),
        "summary": summary,
        "details": {"pages": rows, "types_found": dict(sorted(all_types.items(), key=lambda kv: -kv[1]))},
    }


# ---------- 5. AI & search crawler access (my choice) ----------
# Bots that decide whether the site can APPEAR in search / AI answers. Scored.
SEARCH_BOTS = {
    "Googlebot": "Google Search and AI Overviews",
    "Bingbot": "Bing, and ChatGPT search results that use Bing",
    "OAI-SearchBot": "ChatGPT search",
    "PerplexityBot": "Perplexity answers",
}
# Bots that collect data to TRAIN models. Blocking them is a legitimate business choice
# and does not stop the site appearing in answers, so they are reported but not scored.
TRAINING_BOTS = {
    "GPTBot": "OpenAI model training",
    "Google-Extended": "Gemini model training",
    "ClaudeBot": "Anthropic model training",
    "CCBot": "Common Crawl dataset",
}


def ai_crawler_access(crawl: CrawlResult) -> dict:
    home_path = urlsplit(crawl.start_url).path or "/"
    scored = [{"bot": b, "used_for": u, "allowed": crawl.robots.can_fetch(b, home_path)} for b, u in SEARCH_BOTS.items()]
    info = [{"bot": b, "used_for": u, "allowed": crawl.robots.can_fetch(b, home_path)} for b, u in TRAINING_BOTS.items()]
    allowed = sum(r["allowed"] for r in scored)
    score = round(100 * allowed / len(scored))
    blocked = [r["bot"] for r in scored if not r["allowed"]]
    return {
        "id": "ai_crawler_access",
        "name": "Search & AI crawler access (robots.txt)",
        "rule": "Search and AI-answer crawlers may read the home page. Training crawlers are reported only.",
        "score": score,
        "status": "pass" if not blocked else "fail",
        "summary": (f"{allowed}/{len(scored)} search/answer bots allowed"
                    + (f"; blocked: {', '.join(blocked)}." if blocked else ".")
                    + f" robots.txt HTTP status {crawl.robots_status}."),
        "details": {"search_bots": scored, "training_bots_not_scored": info, "robots_status": crawl.robots_status},
    }


# ---------- Overall ----------
def compute_all(crawl: CrawlResult) -> list[dict]:
    return [title_and_meta(crawl), broken_links(crawl), indexability(crawl),
            structured_data(crawl), ai_crawler_access(crawl)]


def overall_score(metrics: list[dict]) -> dict:
    total = sum(config.METRIC_WEIGHTS[m["id"]] * m["score"] for m in metrics) / sum(config.METRIC_WEIGHTS.values())
    score = round(total)
    grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else "D" if score >= 40 else "F"
    return {"score": score, "grade": grade, "weights": config.METRIC_WEIGHTS}
