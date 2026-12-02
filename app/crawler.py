"""Breadth-first crawl of one website, plus a status check of every internal link.

The crawler only collects raw facts (titles, links, status codes ...).
Judging those facts (pass / fail / score) happens in metrics.py.
"""
import json
import time
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app import config
from app.robots import RobotsTxt
from app.url_utils import is_internal, normalize, resolve_link


@dataclass
class PageData:
    url: str
    status: int
    response_ms: int = 0
    title: str | None = None
    meta_description: str | None = None
    h1_count: int = 0
    canonical: str | None = None
    noindex: bool = False
    json_ld_types: list[str] = field(default_factory=list)
    json_ld_invalid: int = 0
    internal_links: list[str] = field(default_factory=list)   # in page order, no duplicates


@dataclass
class CrawlResult:
    start_url: str
    site_host: str
    pages: list[PageData] = field(default_factory=list)
    link_sources: dict[str, set[str]] = field(default_factory=dict)  # link -> pages it was found on
    link_status: dict[str, int] = field(default_factory=dict)        # link -> HTTP status (0 = no response)
    robots: RobotsTxt = field(default_factory=lambda: RobotsTxt(allow_all=True))
    robots_status: int = 0
    sitemap_found: bool = False
    skipped: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    links_not_checked: int = 0


def _clean(text: str | None) -> str | None:
    """Collapse whitespace. A title split over several lines in the HTML is
    shown as one line by Google, so we measure it that way."""
    if text is None:
        return None
    return " ".join(text.split())


def _collect_types(node, out: list[str]) -> None:
    """Walk a JSON-LD object and collect every @type (they can be nested or in @graph)."""
    if isinstance(node, dict):
        t = node.get("@type")
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, list):
            out.extend(x for x in t if isinstance(x, str))
        for value in node.values():
            _collect_types(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_types(item, out)


def parse_page(url: str, status: int, html: str, headers: dict, response_ms: int = 0) -> PageData:
    soup = BeautifulSoup(html, "lxml")
    page = PageData(url=url, status=status, response_ms=response_ms)

    title_tag = soup.find("title")
    page.title = _clean(title_tag.get_text()) if title_tag else None

    meta = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "description"})
    page.meta_description = _clean(meta.get("content")) if meta and meta.get("content") is not None else None

    page.h1_count = len(soup.find_all("h1"))

    # bs4 calls this filter once per value of the multi-valued rel attribute,
    # so v is a single string like "canonical", not a list.
    canonical = soup.find("link", rel=lambda v: v is not None and v.lower() == "canonical")
    if canonical and canonical.get("href"):
        page.canonical = resolve_link(url, canonical["href"])

    robots_meta = " ".join(
        (m.get("content") or "").lower()
        for m in soup.find_all("meta", attrs={"name": lambda v: v and v.lower() in ("robots", "googlebot")})
    )
    page.noindex = "noindex" in robots_meta or "noindex" in headers.get("x-robots-tag", "").lower()

    for script in soup.find_all("script", type=lambda v: v and v.lower() == "application/ld+json"):
        try:
            _collect_types(json.loads(script.string or ""), page.json_ld_types)
        except (json.JSONDecodeError, TypeError):
            page.json_ld_invalid += 1

    for a in soup.find_all("a", href=True):
        link = resolve_link(url, a["href"])
        if link and link not in page.internal_links:
            page.internal_links.append(link)   # filtered to internal by the crawler
    return page


def _path_of(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + (f"?{parts.query}" if parts.query else "")


def crawl(start_url: str, fetcher, max_pages: int = config.DEFAULT_MAX_PAGES,
          time_budget_s: float = config.CRAWL_TIME_BUDGET_S) -> CrawlResult:
    deadline = time.monotonic() + time_budget_s
    start_url = normalize(start_url)

    # 1. Fetch the start page first: it may redirect (http -> https, example.com -> www.)
    #    and the host we land on is the site we audit.
    first = fetcher.get(start_url)
    if first.status == 0:
        raise ConnectionError(f"Could not reach {start_url} ({first.error}).")
    site_root = normalize(first.final_url)
    site_host = urlsplit(site_root).netloc
    result = CrawlResult(start_url=site_root, site_host=site_host)
    origin = f"{urlsplit(site_root).scheme}://{site_host}"

    # 2. robots.txt (RFC 9309: 4xx = no rules, allow all; 5xx/no answer = we note it and continue,
    #    because a person asked for this audit, like opening the site in a browser).
    robots_resp = fetcher.get(origin + "/robots.txt")
    result.robots_status = robots_resp.status
    if robots_resp.status == 200:
        result.robots = RobotsTxt(robots_resp.text)
    else:
        result.robots = RobotsTxt(allow_all=True)
        if robots_resp.status == 0 or robots_resp.status >= 500:
            result.warnings.append(f"robots.txt could not be read (status {robots_resp.status}).")

    # 3. Sitemap: declared in robots.txt, or at the usual place.
    sitemap_urls = result.robots.sitemaps or [origin + "/sitemap.xml"]
    for sm in sitemap_urls[:3]:
        r = fetcher.head(sm)
        if 200 <= r.status < 300:
            result.sitemap_found = True
            break

    # 4. Breadth-first crawl, closest pages to the home page first.
    queue = deque([site_root])
    seen = {site_root}
    prefetched = {site_root: first}
    while queue and len(result.pages) < max_pages:
        if time.monotonic() > deadline:
            result.warnings.append("Crawl stopped early: time budget reached.")
            break
        url = queue.popleft()
        if not result.robots.can_fetch(config.ROBOTS_AGENT, _path_of(url)):
            result.skipped.append({"url": url, "reason": "blocked by robots.txt"})
            continue
        resp = prefetched.pop(url, None) or fetcher.get(url)
        final = normalize(resp.final_url)
        result.link_status[url] = resp.status
        if resp.status == 0:
            result.skipped.append({"url": url, "reason": f"no response ({resp.error})"})
            continue
        if resp.status >= 400:
            # An error page is a broken link (reported by that metric), not a page to audit.
            result.skipped.append({"url": url, "reason": f"HTTP {resp.status}"})
            continue
        if not is_internal(final, site_host):
            result.skipped.append({"url": url, "reason": f"redirects off-site to {final}"})
            continue
        if not resp.is_html:
            result.skipped.append({"url": url, "reason": "not an HTML page"})
            continue
        if final != url and final in {p.url for p in result.pages}:
            continue                      # redirect to a page we already have
        page = parse_page(final, resp.status, resp.text, resp.headers, resp.elapsed_ms)
        page.internal_links = [l for l in page.internal_links if is_internal(l, site_host)]
        result.pages.append(page)
        for link in page.internal_links:
            result.link_sources.setdefault(link, set()).add(page.url)
            if link not in seen:
                seen.add(link)
                queue.append(link)

    # 5. Check the status of every internal link we found but did not crawl.
    # Links blocked by robots.txt are not requested, not even with HEAD.
    to_check = [l for l in result.link_sources
                if l not in result.link_status and result.robots.can_fetch(config.ROBOTS_AGENT, _path_of(l))]
    if len(to_check) > config.MAX_LINKS_TO_CHECK:
        result.links_not_checked = len(to_check) - config.MAX_LINKS_TO_CHECK
        to_check = to_check[: config.MAX_LINKS_TO_CHECK]
    for link in to_check:
        if time.monotonic() > deadline:
            result.links_not_checked += len(to_check) - to_check.index(link)
            result.warnings.append("Link check stopped early: time budget reached.")
            break
        result.link_status[link] = fetcher.head(link).status
    if result.links_not_checked:
        result.warnings.append(f"{result.links_not_checked} internal links were not checked (limit reached).")
    return result
