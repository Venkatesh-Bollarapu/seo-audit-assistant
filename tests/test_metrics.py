"""Crawler + metric tests against a fake site (no network)."""
from app.audit import run_audit
from app.crawler import crawl
from app.metrics import ai_crawler_access, broken_links, compute_all, overall_score, structured_data, title_and_meta
from tests.fake_site import HTML, FakeFetcher, page

ROOT = "https://shop.example/"
ROBOTS_OK = (200, "User-agent: *\nAllow: /\nSitemap: https://shop.example/sitemap.xml", {"content-type": "text/plain"})
SITEMAP = (200, "<urlset/>", {"content-type": "application/xml"})


def test_valid_site_all_metrics_pass():
    jsonld = '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization"}</script>'
    site = {
        ROOT: (200, page(links=["/about"], canonical=ROOT, extra_head=jsonld), HTML),
        "https://shop.example/about": (200, page(canonical="/about", extra_head=jsonld), HTML),
        "https://shop.example/robots.txt": ROBOTS_OK,
        "https://shop.example/sitemap.xml": SITEMAP,
    }
    result = crawl(ROOT, FakeFetcher(site))
    metrics = compute_all(result)
    assert len(result.pages) == 2
    assert all(m["status"] == "pass" for m in metrics), [(m["id"], m["summary"]) for m in metrics]
    assert overall_score(metrics)["score"] == 100


def test_title_and_meta_boundaries_are_inclusive():
    # Exactly 30 and 60 characters pass; 29 and 61 fail. Same idea for 70/160 on meta.
    pages = {
        ROOT: page(title="x" * 30, meta="m" * 70, links=["/b", "/c", "/d"]),
        "https://shop.example/b": page(title="x" * 60, meta="m" * 160),
        "https://shop.example/c": page(title="x" * 29, meta="m" * 69),
        "https://shop.example/d": page(title="x" * 61, meta="m" * 161),
    }
    site = {u: (200, body, HTML) for u, body in pages.items()}
    rows = {r["url"]: r for r in title_and_meta(crawl(ROOT, FakeFetcher(site)))["details"]["pages"]}
    assert rows[ROOT]["title_pass"] and rows[ROOT]["meta_pass"]
    assert rows["https://shop.example/b"]["title_pass"] and rows["https://shop.example/b"]["meta_pass"]
    assert not rows["https://shop.example/c"]["title_pass"] and not rows["https://shop.example/c"]["meta_pass"]
    assert not rows["https://shop.example/d"]["title_pass"] and not rows["https://shop.example/d"]["meta_pass"]


def test_missing_title_and_meta_fail_with_zero_length():
    site = {ROOT: (200, page(title=None, meta=None), HTML)}
    row = title_and_meta(crawl(ROOT, FakeFetcher(site)))["details"]["pages"][0]
    assert row["title_present"] is False and row["title_length"] == 0 and row["title_pass"] is False
    assert row["meta_present"] is False and row["meta_pass"] is False


def test_title_whitespace_is_collapsed_before_measuring():
    # Edge case: a title split over lines in the HTML. Google shows it as one line.
    messy = "  Pricing   plans\n\n   for   small   marketing teams  "
    site = {ROOT: (200, page(title=messy), HTML)}
    row = title_and_meta(crawl(ROOT, FakeFetcher(site)))["details"]["pages"][0]
    assert row["title"] == "Pricing plans for small marketing teams"
    assert row["title_length"] == 39


def test_broken_links_reported_with_source_page():
    site = {
        ROOT: (200, page(links=["/ok", "/gone", "/error", "mailto:a@b.c", "#top", "https://other.example/x"]), HTML),
        "https://shop.example/ok": (200, page(links=["/gone"]), HTML),
        "https://shop.example/error": (500, "oops", HTML),
    }
    m = broken_links(crawl(ROOT, FakeFetcher(site)))
    broken = {b["url"]: b for b in m["details"]["broken"]}
    assert set(broken) == {"https://shop.example/gone", "https://shop.example/error"}
    assert broken["https://shop.example/gone"]["status"] == 404
    assert broken["https://shop.example/gone"]["found_on"] == [ROOT, "https://shop.example/ok"]
    assert m["status"] == "fail" and m["score"] == 70
    # mailto:, #fragment and external links are never checked
    assert "https://other.example/x" not in broken


def test_redirect_from_http_and_www_is_followed_and_not_broken():
    site = {"https://shop.example/": (200, page(links=["http://www.shop.example/about"]), HTML),
            "https://shop.example/about": (200, page(), HTML)}
    redirects = {"http://shop.example/": "https://shop.example/",
                 "http://www.shop.example/about": "https://shop.example/about"}
    result = crawl("http://shop.example", FakeFetcher(site, redirects))
    assert result.start_url == "https://shop.example/"
    assert broken_links(result)["details"]["broken"] == []


def test_crawl_respects_robots_and_max_pages():
    links = ["/private/secret"] + [f"/p{i}" for i in range(10)]
    site = {ROOT: (200, page(links=links), HTML),
            "https://shop.example/robots.txt": (200, "User-agent: *\nDisallow: /private/", {})}
    for i in range(10):
        site[f"https://shop.example/p{i}"] = (200, page(), HTML)
    fetcher = FakeFetcher(site)
    result = crawl(ROOT, fetcher, max_pages=3)
    assert len(result.pages) == 3
    # A disallowed URL is never requested at all, not even by the link checker.
    assert "https://shop.example/private/secret" not in fetcher.requested
    assert {"url": "https://shop.example/private/secret", "reason": "blocked by robots.txt"} in result.skipped


def test_invalid_json_ld_is_counted_not_crashing():
    bad = '<script type="application/ld+json">{"@type": "Product", </script>'
    site = {ROOT: (200, page(extra_head=bad), HTML)}
    m = structured_data(crawl(ROOT, FakeFetcher(site)))
    assert m["details"]["pages"][0]["invalid_blocks"] == 1
    assert m["score"] == 0 and m["status"] == "fail"


def test_blocking_training_bot_is_not_penalised_but_search_bot_is():
    robots = "User-agent: GPTBot\nDisallow: /\n\nUser-agent: PerplexityBot\nDisallow: /\n\nUser-agent: *\nAllow: /"
    site = {ROOT: (200, page(), HTML), "https://shop.example/robots.txt": (200, robots, {})}
    m = ai_crawler_access(crawl(ROOT, FakeFetcher(site)))
    assert m["score"] == 75          # 3 of 4 search bots allowed; GPTBot ignored for the score
    assert [b["bot"] for b in m["details"]["search_bots"] if not b["allowed"]] == ["PerplexityBot"]
    gpt = next(b for b in m["details"]["training_bots_not_scored"] if b["bot"] == "GPTBot")
    assert gpt["allowed"] is False


def test_run_audit_without_llm_returns_json_shape():
    site = {ROOT: (200, page(), HTML)}
    report = run_audit(ROOT, fetcher=FakeFetcher(site), use_llm=False)
    assert report["pages_crawled"] == 1
    assert [m["id"] for m in report["metrics"]] == [
        "title_meta", "broken_links", "indexability", "structured_data", "ai_crawler_access"]
    assert 0 <= report["overall"]["score"] <= 100
