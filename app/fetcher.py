"""The only module that talks to the network. Everything else receives a fetcher
object, which lets the tests swap in a fake website without any real HTTP."""
import time
from dataclasses import dataclass, field

import requests

from app import config


@dataclass
class FetchResult:
    url: str                 # what we asked for
    final_url: str           # where we ended up after redirects
    status: int              # HTTP status; 0 means the request itself failed
    headers: dict = field(default_factory=dict)   # keys lower-cased
    text: str = ""
    elapsed_ms: int = 0
    error: str | None = None

    @property
    def is_html(self) -> bool:
        return "text/html" in self.headers.get("content-type", "").lower()


class HttpFetcher:
    def __init__(self, timeout: float = config.REQUEST_TIMEOUT_S, user_agent: str = config.USER_AGENT):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent

    def get(self, url: str) -> FetchResult:
        start = time.monotonic()
        try:
            with self.session.get(url, timeout=self.timeout, allow_redirects=True, stream=True) as r:
                body = r.raw.read(config.MAX_BODY_BYTES, decode_content=True) or b""
                encoding = r.encoding or r.apparent_encoding or "utf-8"
                return FetchResult(
                    url=url,
                    final_url=r.url,
                    status=r.status_code,
                    headers={k.lower(): v for k, v in r.headers.items()},
                    text=body.decode(encoding, errors="replace"),
                    elapsed_ms=int((time.monotonic() - start) * 1000),
                )
        except requests.RequestException as exc:
            return FetchResult(url=url, final_url=url, status=0, error=type(exc).__name__,
                               elapsed_ms=int((time.monotonic() - start) * 1000))

    def head(self, url: str) -> FetchResult:
        """Status-only check for links. Some servers reject HEAD (405/403/501)
        even though the page works, so we retry those with GET."""
        try:
            r = self.session.head(url, timeout=self.timeout, allow_redirects=True)
            if r.status_code in (403, 405, 501):
                return self.get(url)
            return FetchResult(url=url, final_url=r.url, status=r.status_code,
                               headers={k.lower(): v for k, v in r.headers.items()})
        except requests.RequestException as exc:
            return FetchResult(url=url, final_url=url, status=0, error=type(exc).__name__)
