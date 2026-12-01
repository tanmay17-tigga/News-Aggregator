import os
from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() == "true"


PORT = int(os.getenv("PORT", "4000"))
MONGODB_URI = os.getenv("MONGODB_URI", "")
REQUIRE_MONGO = _bool("REQUIRE_MONGO", False)
NEWSAPI_KEY = os.getenv("NEWSAPI_KEY", "")
NEWSAPI_COUNTRY = os.getenv("NEWSAPI_COUNTRY", "us")
GNEWS_API_KEY = os.getenv("GNEWS_API_KEY", "")
USE_DEMO_FALLBACK = _bool("USE_DEMO_FALLBACK", True)

PAGE_SIZE = 12
CACHE_TTL_SECONDS = 10 * 60
HISTORY_LIMIT = 200
BOOKMARK_LIMIT = 500

CATEGORIES = {
    "tech": {"label": "Tech", "newsapi": "technology", "gnews": "technology"},
    "finance": {"label": "Finance", "newsapi": "business", "gnews": "business"},
    "global": {"label": "Global", "newsapi": "general", "gnews": "world"},
    "sports": {"label": "Sports", "newsapi": "sports", "gnews": "sports"},
}
