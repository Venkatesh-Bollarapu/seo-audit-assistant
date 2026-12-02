"""A pretend website for tests: a dict of URL -> (status, body, headers). No network."""
from app.fetcher import FetchResult

HTML = {"content-type": "text/html; charset=utf-8"}


def page(title="A good page title that is long enough ok",
         meta="A meta description that is long enough to pass the seventy character minimum rule.",
         links=(), canonical=None, extra_head="", body=""):
    t = f"<title>{title}</title>" if title is not None else ""
    m = f'<meta name="description" content="{meta}">' if meta is not None else ""
    c = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    a = "".join(f'<a href="{l}">link</a>' for l in links)
    return f"<html><head>{t}{m}{c}{extra_head}</head><body><h1>Hi</h1>{a}{body}</body></html>"


class FakeFetcher:
    def __init__(self, site: dict, redirects: dict | None = None):
        self.site = site                  # url -> (status, body, headers)
        self.redirects = redirects or {}  # url -> url
        self.requested: list[str] = []

    def _lookup(self, url):
        self.requested.append(url)
        final = url
        for _ in range(5):
            if final in self.redirects:
                final = self.redirects[final]
        status, body, headers = self.site.get(final, (404, "<html><title>Not found</title></html>", HTML))
        return FetchResult(url=url, final_url=final, status=status, headers=headers, text=body)

    def get(self, url):
        return self._lookup(url)

    def head(self, url):
        r = self._lookup(url)
        r.text = ""
        return r
