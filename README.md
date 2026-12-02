# SEO Audit Assistant

Enter a website URL. The app crawls the site, measures five SEO metrics, gives an
overall score out of 100, and uses an LLM to write a short action list a marketer
can work through this week.

The five metrics:

| # | Metric | Why it is here |
|---|---|---|
| 1 | Title and meta description | Mandatory. What people see in the search result before they click. |
| 2 | Broken internal links | Mandatory. Dead ends for visitors and for search crawlers. |
| 3 | Indexability (noindex, canonical, sitemap) | A page that cannot be indexed cannot rank, however good it is. |
| 4 | Structured data (schema.org JSON-LD) | Tells Google and AI answer engines what the page is (product, organisation, FAQ). |
| 5 | Search & AI crawler access (robots.txt) | If ChatGPT search or Perplexity is blocked, the site cannot be cited in their answers. |

How each one is measured and what counts as good or bad: see [Metrics](#metrics) below.

## Setup

Requires Python 3.10 or newer.

```bash
git clone <this repo>
cd seo-audit-assistant
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then add a free Groq or Gemini key (optional)
```

Without an API key everything still works; the action list is then rule-based and the
response says `"source": "rules"` so it is never mistaken for LLM output.

## Run

**Web page + API**

```bash
uvicorn app.api:app --reload
```

Open http://127.0.0.1:8000, enter a URL, press Audit. Interactive API docs: http://127.0.0.1:8000/docs

**API call**

```bash
curl -X POST http://127.0.0.1:8000/api/audit \
     -H "Content-Type: application/json" \
     -d '{"url": "https://example.com", "max_pages": 20}'
```

| Case | HTTP status | `error.code` |
|---|---|---|
| Missing/wrong-type field, `max_pages` outside 1-50, bad JSON | 422 | `invalid_request` |
| Not http/https, no domain, cannot resolve, private/local address | 400 | `invalid_url` |
| Site does not respond | 502 | `site_unreachable` |
| Site responds but no HTML page could be audited | 422 | `nothing_to_audit` |

All errors look like `{"error": {"code": "...", "message": "..."}}`.

**CLI**

```bash
python cli.py example.com --pages 20          # readable summary
python cli.py example.com --json              # full JSON
python cli.py example.com --no-llm            # skip the action list
```

**Generate the report for RESULTS.md**

```bash
python scripts/make_results.py https://example.com --pages 25
# writes reports/<host>.json and reports/<host>.md
```

## Tests

```bash
pytest -v
```

39 tests, no internet needed:

- `test_metrics.py`: crawler + metrics against a fake in-memory website (valid site, title/meta
  boundaries at 29/30/60/61 and 69/70/160/161, missing tags, broken links with source pages,
  redirects, robots.txt and page limit, invalid JSON-LD, training vs search bots).
- `test_robots_and_urls.py`: robots.txt rules (longest match, wildcards, groups) and URL
  validation (bare domains, bad schemes, private IPs).
- `test_api.py`: valid request, six kinds of invalid request, malformed JSON, unreachable site.
- `test_llm.py`: the LLM guard rails (invented numbers dropped, unknown metrics dropped, fallback).
- `test_http_integration.py`: the real HTTP code against a local web server (redirect, 404, PDF).

## Architecture

```
            ┌────────────┐   ┌──────────┐
 browser ──▶│  api.py    │   │  cli.py  │
            └─────┬──────┘   └────┬─────┘
                  └──── audit.py ─┘          run one audit end to end
                          │
     ┌────────────────────┼──────────────────────┐
     ▼                    ▼                      ▼
 crawler.py          metrics.py               llm.py
 (raw facts)    (pass/fail + scores)    (advice text only)
     │
 fetcher.py  robots.py  url_utils.py
 (only module   (RFC 9309   (normalise, internal?,
  doing HTTP)    parser)     input validation / SSRF)
```

- **fetcher.py** is the only place that touches the network. The crawler receives a fetcher
  object, so the tests swap in a fake website and run in under a second.
- **crawler.py** fetches the home page (following redirects to find the real host), reads
  robots.txt, checks for a sitemap, crawls breadth-first up to `max_pages`, then sends a HEAD
  request to every internal link it found but did not crawl.
- **metrics.py** turns those facts into five metrics with the same shape
  (`id, name, rule, score, status, summary, details`) and a weighted overall score.
- **llm.py** sends a compact summary of the finished metrics to the LLM and asks for at most
  five actions as JSON. The answer is validated: unknown metric ids and any action quoting a
  number that is not in the audit are dropped. **Scores never come from the LLM.**
- No database: an audit is computed on request and returned. Nothing needs to be stored for
  the brief, so a database would only be one more thing to set up (see DECISIONS.md).

Limits (in `app/config.py`): 20 pages by default, 50 maximum, 150 link checks, 10 s per
request, 90 s per audit.

## Metrics

| Metric | How it is measured | Good / bad | Score 0-100 | Weight |
|---|---|---|---|---|
| Title and meta description | Per page: first `<title>` and `<meta name="description">`, whitespace collapsed, length in characters | Pass: title 30-60, meta 70-160 (inclusive). Missing = fail | Average over pages of (title ok + meta ok) / 2 | 25 |
| Broken internal links | Every same-site link on crawled pages; status after redirects | Pass: zero links with 4xx/5xx. Timeouts are listed separately, not counted | 100 − 15 per broken link (min 0) | 25 |
| Indexability | Per page: `noindex` in meta robots or `X-Robots-Tag`; canonical present and on this site. Site: sitemap in robots.txt or at /sitemap.xml | Pass: every page indexable with a canonical, and a sitemap exists | 90 × share of good pages + 10 if sitemap | 20 |
| Structured data | `<script type="application/ld+json">` parsed; `@type`s collected incl. `@graph` | Pass: every page has at least one valid block; unparseable JSON counts against | Share of pages with valid JSON-LD | 15 |
| Search & AI crawler access | robots.txt rules for Googlebot, Bingbot, OAI-SearchBot, PerplexityBot on the home page | Pass: all four allowed. GPTBot, Google-Extended, ClaudeBot, CCBot (training) reported, not scored | Share of the four allowed | 15 |

Grades: A ≥ 90, B ≥ 75, C ≥ 60, D ≥ 40, F below.

## What does not work / known limits

- Pages built only by JavaScript (content added in the browser) look empty: the crawler reads
  the HTML the server sends, like most SEO crawlers' first pass, but it does not run JavaScript.
- Sites behind bot protection (Cloudflare challenges) may return 403 to the crawler. These show
  up as broken links or as `nothing_to_audit`; the message says which status was returned.
- Length is counted in characters, not pixels. Google actually truncates by pixel width.
- The crawl covers the first `max_pages` pages breadth-first, not the whole site.
