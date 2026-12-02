import pytest

from app import url_utils
from app.robots import RobotsTxt
from app.url_utils import InvalidURLError, is_internal, normalize, resolve_link, validate_target_url


# ---------- robots.txt ----------
def test_longest_match_wins_not_first_match():
    # A first-match parser (older urllib.robotparser) would block /blog here.
    r = RobotsTxt("User-agent: *\nDisallow: /\nAllow: /blog")
    assert r.can_fetch("AnyBot", "/blog/post-1") is True
    assert r.can_fetch("AnyBot", "/pricing") is False


def test_specific_group_overrides_star_group():
    r = RobotsTxt("User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nAllow: /")
    assert r.can_fetch("Googlebot", "/") is True
    assert r.can_fetch("PerplexityBot", "/") is False


def test_wildcards_and_empty_disallow():
    r = RobotsTxt("User-agent: *\nDisallow: /*.pdf$\nDisallow:")
    assert r.can_fetch("x", "/files/report.pdf") is False
    assert r.can_fetch("x", "/files/report.pdf?v=2") is True
    assert r.can_fetch("x", "/") is True


def test_grouped_user_agents_share_rules():
    r = RobotsTxt("User-agent: GPTBot\nUser-agent: CCBot\nDisallow: /")
    assert not r.can_fetch("GPTBot", "/") and not r.can_fetch("CCBot", "/")
    assert r.can_fetch("Bingbot", "/")


# ---------- URL helpers ----------
def test_normalize_and_resolve():
    assert normalize("HTTPS://Example.com:443") == "https://example.com/"
    assert normalize("https://example.com/a#section") == "https://example.com/a"
    assert resolve_link("https://example.com/docs/", "../pricing?x=1#top") == "https://example.com/pricing?x=1"
    for skipped in ("mailto:a@b.c", "tel:123", "javascript:void(0)", "#top", ""):
        assert resolve_link("https://example.com/", skipped) is None


def test_www_is_same_site_but_other_subdomains_are_not():
    assert is_internal("https://www.example.com/x", "example.com")
    assert not is_internal("https://blog.example.com/x", "example.com")


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr(url_utils, "_resolve", lambda host: ["93.184.216.34"])


def test_validate_adds_https_to_bare_domain(public_dns):
    assert validate_target_url("  example.com ") == "https://example.com/"


@pytest.mark.parametrize("bad", ["", "   ", "ftp://example.com", "https://", "http://localhost", "notaurl"])
def test_validate_rejects_bad_input(bad, public_dns):
    with pytest.raises(InvalidURLError):
        validate_target_url(bad)


def test_validate_blocks_private_network(monkeypatch):
    monkeypatch.setattr(url_utils, "_resolve", lambda host: ["192.168.1.10"])
    with pytest.raises(InvalidURLError, match="private"):
        validate_target_url("https://router.example")
