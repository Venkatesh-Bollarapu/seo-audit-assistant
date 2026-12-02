"""Runs a real audit and writes the report as Markdown, ready to paste into RESULTS.md.

    python scripts/make_results.py https://example.com --pages 25

Writes reports/<host>.json (raw API output) and reports/<host>.md (readable report).
"""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.audit import run_audit                     # noqa: E402
from app.url_utils import validate_target_url       # noqa: E402


def to_markdown(r: dict) -> str:
    lines = [f"## SEO report: {r['url']}", "",
             f"Audited {r['audited_at']} · {r['pages_crawled']} pages crawled (limit {r['max_pages']})", "",
             f"**Overall score: {r['overall']['score']}/100 (grade {r['overall']['grade']})**", "",
             "| Metric | Status | Score | Summary |", "|---|---|---|---|"]
    for m in r["metrics"]:
        lines.append(f"| {m['name']} | {m['status'].upper()} | {m['score']} | {m['summary']} |")

    tm = next(m for m in r["metrics"] if m["id"] == "title_meta")
    lines += ["", "### Titles and meta descriptions per page", "",
              "| Page | Title length | Title OK | Meta length | Meta OK |", "|---|---|---|---|---|"]
    for p in tm["details"]["pages"]:
        lines.append(f"| {p['url']} | {p['title_length']} | {'yes' if p['title_pass'] else 'NO'} "
                     f"| {p['meta_length']} | {'yes' if p['meta_pass'] else 'NO'} |")

    bl = next(m for m in r["metrics"] if m["id"] == "broken_links")
    lines += ["", "### Broken internal links", ""]
    if bl["details"]["broken"]:
        lines += ["| Link | Status | Found on |", "|---|---|---|"]
        for b in bl["details"]["broken"]:
            lines.append(f"| {b['url']} | {b['status']} | {'<br>'.join(b['found_on'])} |")
    else:
        lines.append("None found.")

    plan = r["action_plan"]
    lines += ["", f"### Action list for this week (written by: {plan['source']})", ""]
    lines += [f"{i}. **[{a['priority']}]** {a['action']} — _{a['why']}_" for i, a in enumerate(plan["actions"], 1)]
    if r["crawl"]["warnings"]:
        lines += ["", "Crawl warnings: " + "; ".join(r["crawl"]["warnings"])]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--pages", type=int, default=25)
    args = ap.parse_args()
    report = run_audit(validate_target_url(args.url), max_pages=args.pages)
    out = Path("reports")
    out.mkdir(exist_ok=True)
    host = urlsplit(report["url"]).netloc
    (out / f"{host}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / f"{host}.md").write_text(to_markdown(report), encoding="utf-8")
    print(f"Wrote reports/{host}.json and reports/{host}.md")


if __name__ == "__main__":
    main()
