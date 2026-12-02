"""All tunable limits in one place, so they are easy to find and change."""
import os

from dotenv import load_dotenv

load_dotenv()   # reads .env if present; real environment variables still win

USER_AGENT = "SEOAuditBot/1.0 (+student project; polite crawler)"
# Token we look for in robots.txt groups. Kept separate from the full UA string.
ROBOTS_AGENT = "SEOAuditBot"

REQUEST_TIMEOUT_S = 10          # per HTTP request
MAX_BODY_BYTES = 2_000_000      # stop reading a page after 2 MB
DEFAULT_MAX_PAGES = 20          # pages to crawl if the caller does not say
HARD_MAX_PAGES = 50             # the API never crawls more than this
MAX_LINKS_TO_CHECK = 150        # internal links checked for 4xx/5xx
CRAWL_TIME_BUDGET_S = 90        # whole crawl + link check must finish in this time

# Pass rules from the brief (inclusive ranges, counted in characters).
TITLE_MIN, TITLE_MAX = 30, 60
META_MIN, META_MAX = 70, 160

# Weights for the overall score. They add up to 100.
METRIC_WEIGHTS = {
    "title_meta": 25,
    "broken_links": 25,
    "indexability": 20,
    "structured_data": 15,
    "ai_crawler_access": 15,
}

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").lower()   # "groq" or "gemini"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
LLM_TIMEOUT_S = 30
