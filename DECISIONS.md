# Decisions

## Unclear or missing in the brief, and how I resolved it

| Brief says | Problem | What I did |
|---|---|---|
| "crawls the site" | No page limit. A big site has thousands of pages; the API would never answer. | Breadth-first from the home page, 20 pages by default, `max_pages` up to 50. The report says how many pages were covered. |
| "top 5 SEO metrics" | Per page or for the whole site? | Each metric has a site-level score and status, plus per-page details where they make sense. |
| Title 30-60, meta 70-160 | Inclusive? Characters or pixels? What about whitespace and missing tags? | Inclusive, characters, whitespace collapsed first (Google shows a multi-line title as one line). Missing tag = fail with length 0. |
| "internal link" | Is `www.` the same site? Subdomains? | `www.example.com` = `example.com`. `blog.example.com` = external, because it is often a separate platform. |
| "returns HTTP 4xx or 5xx" | Redirects? Timeouts? | Status is taken after following redirects, so a 301 to a working page is fine. Timeouts are listed as "unreachable", not broken: the rule only names 4xx/5xx. |
| "overall SEO score" | No formula given. | Weighted average of the five metric scores (weights in README). The two mandatory metrics get the most weight because the brief treats them as the core. |
| "use an LLM" + "values must come from the crawler" | How to make sure the LLM does not change numbers? | The LLM only gets finished results and writes text. Its answer is validated in code, and any action quoting a number not in the audit is dropped. |
| "any database" | Nothing in the brief needs storing. | No database. One fewer moving part to set up and explain. Would add SQLite if audit history were needed. |
| "enter a website URL" | Should anything be accepted? | `example.com` gets `https://` added. Non-http(s), local and private network addresses are refused (otherwise the API could be used to scan the server's own network). |

## Assumptions

- The user is a marketer, not a developer, so actions are plain English and ordered by how many score points they would recover.
- The person running the audit is allowed to audit the site; the crawler still obeys robots.txt, sends a clear User-Agent and caps pages and time.
- If robots.txt returns 4xx there are no rules (RFC 9309). If it returns 5xx I record a warning and continue, because a person asked for this audit, like opening the site in a browser.
- Server-rendered HTML is enough. JavaScript-only sites are a known limit.
- Blocking AI **training** bots (GPTBot, Google-Extended) is a legitimate business choice and is not penalised. Blocking **search/answer** bots (OAI-SearchBot, PerplexityBot) is, because it removes the site from those answers.
- A 403 that persists after a GET retry is reported as broken, since it is a 4xx. On sites with bot protection this can be a false positive; the status code is shown so the user can judge.

## Three choices I would most want to revisit

1. **Score weights and the "−15 per broken link" rule.** They are reasonable but not evidence-based. I would compare against a few real sites and what a marketer considers "bad".
2. **No JavaScript rendering.** Many modern product sites render in the browser. A headless browser (Playwright) for pages that come back nearly empty would fix this, at the cost of speed and setup.
3. **The number check on LLM output.** It catches invented counts but is a heuristic: it allows any number that appears anywhere in the findings, and cannot catch a wrong claim without a number. A stricter design would have the LLM pick from pre-written action templates.
