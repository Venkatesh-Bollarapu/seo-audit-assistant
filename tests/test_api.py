"""API tests: valid request, invalid requests, and error shapes."""
import pytest
from fastapi.testclient import TestClient

from app import api, url_utils
from app.audit import NothingToAuditError

client = TestClient(api.app)


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    monkeypatch.setattr(url_utils, "_resolve", lambda host: ["93.184.216.34"])


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_audit_valid_request(monkeypatch):
    calls = {}

    def fake_run_audit(url, max_pages):
        calls["args"] = (url, max_pages)
        return {"url": url, "overall": {"score": 80}, "metrics": []}

    monkeypatch.setattr(api, "run_audit", fake_run_audit)
    r = client.post("/api/audit", json={"url": "example.com", "max_pages": 5})
    assert r.status_code == 200
    assert calls["args"] == ("https://example.com/", 5)


@pytest.mark.parametrize("body, status, code", [
    ({}, 422, "invalid_request"),                                        # url missing
    ({"url": 123}, 422, "invalid_request"),                              # wrong type
    ({"url": "https://example.com", "max_pages": 0}, 422, "invalid_request"),
    ({"url": "https://example.com", "max_pages": 500}, 422, "invalid_request"),
    ({"url": "ftp://example.com"}, 400, "invalid_url"),
    ({"url": "   "}, 400, "invalid_url"),
])
def test_audit_invalid_requests(body, status, code):
    r = client.post("/api/audit", json=body)
    assert r.status_code == status
    assert r.json()["error"]["code"] == code
    assert r.json()["error"]["message"]


def test_audit_malformed_json():
    r = client.post("/api/audit", content="{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_unreachable_site_returns_502(monkeypatch):
    def boom(url, max_pages):
        raise ConnectionError("Could not reach https://example.com/ (ConnectTimeout).")
    monkeypatch.setattr(api, "run_audit", boom)
    r = client.post("/api/audit", json={"url": "https://example.com"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "site_unreachable"


def test_site_with_no_html_returns_422(monkeypatch):
    def nothing(url, max_pages):
        raise NothingToAuditError("No pages could be audited.")
    monkeypatch.setattr(api, "run_audit", nothing)
    r = client.post("/api/audit", json={"url": "https://example.com"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "nothing_to_audit"
