"""HTTP API.

POST /api/audit   {"url": "...", "max_pages": 20}  -> audit JSON
GET  /api/health
GET  /            simple web page that calls the API
"""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app import config
from app.audit import NothingToAuditError, run_audit
from app.url_utils import InvalidURLError, validate_target_url

app = FastAPI(title="SEO Audit Assistant", version="1.0")
STATIC = Path(__file__).parent / "static"


class AuditRequest(BaseModel):
    url: str = Field(..., description="Website to audit, e.g. https://example.com")
    max_pages: int = Field(config.DEFAULT_MAX_PAGES, ge=1, le=config.HARD_MAX_PAGES)


def error(status: int, code: str, message: str) -> JSONResponse:
    """Every error has the same shape, so a client only needs to handle one format."""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(RequestValidationError)
async def on_validation_error(request: Request, exc: RequestValidationError):
    first = exc.errors()[0]
    field = ".".join(str(x) for x in first["loc"] if x != "body") or "body"
    return error(422, "invalid_request", f"{field}: {first['msg']}")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/audit")
def audit(req: AuditRequest):
    # Plain `def` (not async): FastAPI runs it in a worker thread, so a slow crawl
    # does not block other requests.
    try:
        url = validate_target_url(req.url)
    except InvalidURLError as exc:
        return error(400, "invalid_url", str(exc))
    try:
        return run_audit(url, max_pages=req.max_pages)
    except ConnectionError as exc:
        return error(502, "site_unreachable", str(exc))
    except NothingToAuditError as exc:
        return error(422, "nothing_to_audit", str(exc))


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
