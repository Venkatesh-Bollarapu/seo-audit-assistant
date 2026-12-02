"""Turns the computed findings into a short, prioritised action list.

Rules this module follows:
  * The LLM only WRITES the advice. It receives finished metrics and is never asked
    to compute, estimate or change a number.
  * Its answer is checked before we show it: unknown metric ids are dropped, and any
    action that quotes a number that is not in the findings is dropped (it was invented).
  * If no API key is set, or the call fails, we fall back to rule-based actions and
    say so in the response ("source": "rules"), so the user always knows which one they got.
"""
import json
import re
import time

import httpx

from app import config

SYSTEM_PROMPT = """You are an SEO advisor for a marketing team (not developers).
You receive the results of an automated SEO audit as JSON. Write at most 5 actions the
team can complete THIS WEEK, most important first.

Rules:
- Use only the findings given. Do not invent pages, numbers or problems.
- Do not compute or change any score. If you mention a number, copy it exactly from the findings.
- Skip metrics whose status is "pass".
- Each action is one concrete instruction a marketer can give to the web team, in plain English.
- "metric" must be one of the metric ids in the findings.

Reply with JSON only, in this shape:
{"actions": [{"priority": "high|medium|low", "metric": "<metric id>",
              "action": "<what to do>", "why": "<business reason, one sentence>"}]}"""


def build_findings(url: str, overall: dict, metrics: list[dict]) -> dict:
    """A compact version of the audit for the prompt: summaries plus a few examples,
    not every page (keeps the prompt small and focused)."""
    out = {"website": url, "overall_score": overall["score"], "metrics": []}
    for m in metrics:
        item = {"id": m["id"], "name": m["name"], "status": m["status"], "score": m["score"],
                "summary": m["summary"], "examples": []}
        d = m["details"]
        if m["id"] == "title_meta":
            for r in d["pages"]:
                if not (r["title_pass"] and r["meta_pass"]):
                    item["examples"].append({"url": r["url"], "title_length": r["title_length"],
                                             "meta_length": r["meta_length"]})
        elif m["id"] == "broken_links":
            item["examples"] = [{"url": b["url"], "status": b["status"], "found_on": b["found_on"][:2]}
                                for b in d["broken"]]
        elif m["id"] == "indexability":
            item["examples"] = [{"url": r["url"], "problems": r["problems"]} for r in d["pages"] if r["problems"]]
        elif m["id"] == "structured_data":
            item["examples"] = [r["url"] for r in d["pages"] if not r["types"]]
        elif m["id"] == "ai_crawler_access":
            item["examples"] = [r["bot"] for r in d["search_bots"] if not r["allowed"]]
        item["examples"] = item["examples"][:5]
        out["metrics"].append(item)
    return out


NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def _allowed_numbers(findings: dict) -> set[str]:
    nums = set(NUMBER_RE.findall(json.dumps(findings)))
    # The pass-rule limits are fair to quote ("keep titles under 60 characters").
    nums |= {str(n) for n in (config.TITLE_MIN, config.TITLE_MAX, config.META_MIN, config.META_MAX)}
    return nums


def validate_actions(raw: dict, findings: dict) -> tuple[list[dict], list[str]]:
    """Keep only well-formed actions whose numbers all appear in the findings."""
    valid_ids = {m["id"] for m in findings["metrics"]}
    allowed = _allowed_numbers(findings)
    kept, dropped = [], []
    for a in (raw.get("actions") or [])[:5]:
        if not isinstance(a, dict) or a.get("metric") not in valid_ids or not a.get("action"):
            dropped.append(f"malformed or unknown metric: {str(a)[:80]}")
            continue
        text = f"{a.get('action', '')} {a.get('why', '')}"
        invented = [n for n in NUMBER_RE.findall(text) if n not in allowed]
        if invented:
            dropped.append(f"action quoted numbers not in the audit {invented}: {a['action'][:80]}")
            continue
        priority = a.get("priority") if a.get("priority") in ("high", "medium", "low") else "medium"
        kept.append({"priority": priority, "metric": a["metric"],
                     "action": str(a["action"]).strip(), "why": str(a.get("why", "")).strip()})
    return kept, dropped


def rule_based_actions(metrics: list[dict]) -> list[dict]:
    """Fallback when no LLM is available. Ordered by points lost in the overall score."""
    templates = {
        "title_meta": ("Rewrite the titles (30-60 characters) and meta descriptions (70-160 characters) "
                       "on the pages listed in the report.",
                       "Titles and descriptions are the text people see in Google before deciding to click."),
        "broken_links": ("Fix or remove the broken internal links listed in the report.",
                         "Broken links waste visitors' clicks and the crawl budget search engines give the site."),
        "indexability": ("Add a canonical tag to each page, remove unintended noindex tags, and publish an XML sitemap.",
                         "Pages that are not indexed cannot rank at all."),
        "structured_data": ("Add schema.org JSON-LD (Organization on the home page, Product/SoftwareApplication "
                            "on product pages, FAQPage on FAQs).",
                            "Structured data helps Google and AI answer engines understand and cite the page."),
        "ai_crawler_access": ("Allow the blocked search/AI-answer crawlers in robots.txt.",
                              "A blocked crawler means the site cannot be shown or cited by that search engine."),
    }
    failing = [m for m in metrics if m["status"] != "pass"]
    failing.sort(key=lambda m: config.METRIC_WEIGHTS[m["id"]] * (100 - m["score"]), reverse=True)
    actions = []
    for i, m in enumerate(failing[:5]):
        action, why = templates[m["id"]]
        actions.append({"priority": "high" if i < 2 else "medium", "metric": m["id"], "action": action, "why": why})
    return actions


def _post_with_retry(url: str, **kwargs) -> httpx.Response:
    """One retry for rate limits (429) and server errors, which free tiers return often."""
    for attempt in range(2):
        resp = httpx.post(url, timeout=config.LLM_TIMEOUT_S, **kwargs)
        if resp.status_code in (429, 500, 502, 503) and attempt == 0:
            time.sleep(2)
            continue
        resp.raise_for_status()
        return resp
    return resp


def _call_groq(findings: dict) -> dict:
    resp = _post_with_retry(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
        json={"model": config.GROQ_MODEL, "temperature": 0.2,
              "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                           {"role": "user", "content": json.dumps(findings)}]},
    )
    return json.loads(resp.json()["choices"][0]["message"]["content"])


def _call_gemini(findings: dict) -> dict:
    resp = _post_with_retry(
        f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent",
        params={"key": config.GEMINI_API_KEY},
        json={"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
              "contents": [{"role": "user", "parts": [{"text": json.dumps(findings)}]}],
              "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}},
    )
    return json.loads(resp.json()["candidates"][0]["content"]["parts"][0]["text"])


def generate_actions(url: str, overall: dict, metrics: list[dict]) -> dict:
    findings = build_findings(url, overall, metrics)
    provider = config.LLM_PROVIDER
    call = {"groq": (_call_groq, config.GROQ_API_KEY), "gemini": (_call_gemini, config.GEMINI_API_KEY)}.get(provider)
    if call is None or not call[1]:
        return {"source": "rules", "note": f"No API key for LLM provider '{provider}'; using rule-based actions.",
                "actions": rule_based_actions(metrics), "dropped": []}
    try:
        raw = call[0](findings)
    except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError) as exc:
        return {"source": "rules", "note": f"LLM call failed ({type(exc).__name__}); using rule-based actions.",
                "actions": rule_based_actions(metrics), "dropped": []}
    actions, dropped = validate_actions(raw, findings)
    if not actions:
        return {"source": "rules", "note": "LLM answer had no usable actions; using rule-based actions.",
                "actions": rule_based_actions(metrics), "dropped": dropped}
    return {"source": f"llm:{provider}", "note": None, "actions": actions, "dropped": dropped}
