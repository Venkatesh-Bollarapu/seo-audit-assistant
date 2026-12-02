"""The LLM may only write advice. These tests check the guard rails around its answer."""
from app import config, llm

FINDINGS = {
    "website": "https://shop.example/", "overall_score": 62,
    "metrics": [
        {"id": "broken_links", "status": "fail", "score": 70, "summary": "2 broken of 14 internal links checked.",
         "examples": []},
        {"id": "title_meta", "status": "warn", "score": 75, "summary": "4 pages: 1 with a missing/badly sized title",
         "examples": []},
    ],
}


def test_invented_numbers_and_unknown_metrics_are_dropped():
    raw = {"actions": [
        {"priority": "high", "metric": "broken_links", "action": "Fix the 2 broken links.", "why": "Users hit errors."},
        {"priority": "high", "metric": "broken_links", "action": "Fix the 9 broken links.", "why": "Invented count."},
        {"priority": "low", "metric": "page_speed", "action": "Make it faster.", "why": "Not a metric we measured."},
        {"priority": "urgent", "metric": "title_meta", "action": "Keep titles under 60 characters.", "why": "CTR."},
    ]}
    kept, dropped = llm.validate_actions(raw, FINDINGS)
    assert [a["action"] for a in kept] == ["Fix the 2 broken links.", "Keep titles under 60 characters."]
    assert kept[1]["priority"] == "medium"        # unknown priority normalised
    assert len(dropped) == 2


def test_no_api_key_falls_back_to_rules(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    metrics = [{"id": "broken_links", "name": "Broken", "status": "fail", "score": 70, "summary": "", "details":
                {"broken": [], "unreachable": [], "checked": 0, "not_checked_due_to_limit": 0}}]
    out = llm.generate_actions("https://shop.example/", {"score": 70}, metrics)
    assert out["source"] == "rules"
    assert out["actions"][0]["metric"] == "broken_links"


def test_llm_answer_with_only_bad_actions_falls_back(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_call_groq", lambda findings: {"actions": [{"metric": "nonsense", "action": "x"}]})
    metrics = [{"id": "title_meta", "name": "T", "status": "warn", "score": 75, "summary": "",
                "details": {"pages": [], "duplicate_titles": {}}}]
    out = llm.generate_actions("https://shop.example/", {"score": 75}, metrics)
    assert out["source"] == "rules" and out["dropped"]
