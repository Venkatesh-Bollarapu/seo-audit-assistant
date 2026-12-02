"""URL helpers: normalising links, deciding what is 'internal', and validating user input."""
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit

SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:", "sms:", "ftp:")


class InvalidURLError(ValueError):
    """Raised when the URL a user gives us cannot or should not be audited."""


def normalize(url: str) -> str:
    """Make two spellings of the same page compare equal.

    - lower-case scheme and host
    - drop the #fragment (same page, different scroll position)
    - drop default ports (:80 / :443)
    - empty path becomes "/"
    The query string is kept: ?page=2 can be a different page.
    """
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"
    path = parts.path or "/"
    return urlunsplit((scheme, host, path, parts.query, ""))


def resolve_link(page_url: str, href: str) -> str | None:
    """Turn an href found on page_url into an absolute, normalised URL.
    Returns None for links we never follow (mailto:, tel:, '#top', etc.)."""
    href = (href or "").strip()
    if not href or href.startswith("#") or href.lower().startswith(SKIP_SCHEMES):
        return None
    absolute = urljoin(page_url, href)
    if urlsplit(absolute).scheme not in ("http", "https"):
        return None
    return normalize(absolute)


def site_key(host: str) -> str:
    """'www.example.com' and 'example.com' are treated as the same site."""
    host = (host or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_internal(url: str, site_host: str) -> bool:
    """Internal = same host as the site, ignoring a leading 'www.'.
    Other subdomains (blog.example.com, docs.example.com) count as external.
    Compares host AND port (netloc), because site_host comes from netloc too."""
    return site_key(urlsplit(normalize(url)).netloc) == site_key(site_host)


def _resolve(host: str) -> list[str]:
    """DNS lookup. Separate function so tests can replace it."""
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def validate_target_url(raw: str) -> str:
    """Check a user-supplied URL before we crawl it. Returns the normalised URL.

    A bare domain like 'example.com' gets https:// added, because that is what a
    marketer is likely to type. We refuse addresses that point inside our own
    network (localhost, 10.x, 192.168.x ...) so the API cannot be used to probe
    internal machines (SSRF).
    """
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidURLError("URL is empty.")
    raw = raw.strip()
    if len(raw) > 2048:
        raise InvalidURLError("URL is too long (max 2048 characters).")
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https"):
        raise InvalidURLError(f"Only http and https URLs are supported, got '{parts.scheme}'.")
    host = parts.hostname
    if not host or "." not in host:
        raise InvalidURLError("URL must contain a public domain name, e.g. https://example.com.")
    try:
        addresses = _resolve(host)
    except (socket.gaierror, UnicodeError):
        raise InvalidURLError(f"Domain '{host}' could not be resolved. Check the spelling.")
    for addr in addresses:
        ip = ipaddress.ip_address(addr)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise InvalidURLError("URLs that point to private or local network addresses are not allowed.")
    return normalize(raw)
