"""Command-line version: python cli.py https://example.com [--pages 20] [--json] [--no-llm]"""
import argparse
import json
import sys

from app.audit import NothingToAuditError, run_audit
from app.url_utils import InvalidURLError, validate_target_url


def print_report(r: dict) -> None:
    print(f"\nSEO audit for {r['url']}  ({r['pages_crawled']} pages, {r['audited_at']})")
    print(f"Overall score: {r['overall']['score']}/100  grade {r['overall']['grade']}\n")
    for m in r["metrics"]:
        print(f"[{m['status'].upper():4}] {m['score']:3}/100  {m['name']}")
        print(f"              {m['summary']}")
    plan = r.get("action_plan")
    if plan:
        print(f"\nActions for this week (source: {plan['source']})")
        if plan["note"]:
            print(f"  note: {plan['note']}")
        for i, a in enumerate(plan["actions"], 1):
            print(f"  {i}. [{a['priority']}] {a['action']}\n     why: {a['why']}")
    for w in r["crawl"]["warnings"]:
        print(f"warning: {w}")


def main() -> int:
    p = argparse.ArgumentParser(description="Crawl a website and report its top SEO metrics.")
    p.add_argument("url")
    p.add_argument("--pages", type=int, default=20, help="max pages to crawl (1-50)")
    p.add_argument("--json", action="store_true", help="print the raw JSON instead of a summary")
    p.add_argument("--no-llm", action="store_true", help="skip the LLM action list")
    args = p.parse_args()
    if not 1 <= args.pages <= 50:
        print("error: --pages must be between 1 and 50", file=sys.stderr)
        return 2
    try:
        url = validate_target_url(args.url)
        report = run_audit(url, max_pages=args.pages, use_llm=not args.no_llm)
    except (InvalidURLError, ConnectionError, NothingToAuditError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print_report(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
