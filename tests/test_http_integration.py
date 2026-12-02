"""End-to-end through the REAL HttpFetcher against a tiny local web server.
The other tests use a fake fetcher; this one proves the real network code works
(redirect handling, HEAD requests, status codes, non-HTML files)."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.crawler import crawl
from app.fetcher import HttpFetcher
from app.metrics import broken_links

PAGES = {
    "/": '<html><head><title>Home</title></head><body>'
         '<a href="/about">About</a><a href="/old">Old</a><a href="/missing">Missing</a>'
         '<a href="/brochure.pdf">PDF</a></body></html>',
    "/about": "<html><head><title>About</title></head><body>About us</body></html>",
}


class Handler(BaseHTTPRequestHandler):
    def _send(self, with_body: bool):
        if self.path == "/old":
            self.send_response(301)
            self.send_header("Location", "/about")
            self.end_headers()
            return
        if self.path == "/brochure.pdf":
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.end_headers()
            if with_body:
                self.wfile.write(b"%PDF-1.4")
            return
        if self.path == "/robots.txt" or self.path not in PAGES:
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            return
        body = PAGES[self.path].encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if with_body:
            self.wfile.write(body)

    def do_GET(self):
        self._send(True)

    def do_HEAD(self):
        self._send(False)

    def log_message(self, *args):   # keep test output quiet
        pass


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_real_http_crawl(server):
    result = crawl(server + "/", HttpFetcher(timeout=5))
    urls = sorted(p.url for p in result.pages)
    assert urls == [server + "/", server + "/about"]
    # /old redirects to /about: not broken. /missing is 404: broken. The PDF is skipped, not broken.
    broken = broken_links(result)["details"]["broken"]
    assert [(b["url"], b["status"]) for b in broken] == [(server + "/missing", 404)]
    assert {"url": server + "/brochure.pdf", "reason": "not an HTML page"} in result.skipped
    assert result.robots_status == 404 and result.robots.allow_all
