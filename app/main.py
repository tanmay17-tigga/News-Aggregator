import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .aggregator import UnknownCategory, get_article, get_feed, provider_info
from .models import FeedPage, LibraryArticleIn, SummarizeRequest, SummarizeResponse
from .store import LibraryStore, init_store
from .summarizer import simulate_ai_summary

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("clearfeed")

PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"
USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    store, mongo_client = await init_store()
    app.state.store = store
    app.state.http = httpx.AsyncClient(timeout=8.0, headers={"User-Agent": "clearfeed/1.0"}, follow_redirects=True)
    info = provider_info()
    names = ", ".join(p["name"] for p in info["live"])
    log.info("Clearfeed running at http://localhost:%s", config.PORT)
    log.info("News mode: %s%s", info["mode"], f" ({names})" if names else " — add NEWSAPI_KEY or GNEWS_API_KEY for live news")
    log.info("Library store: %s", store.kind)
    yield
    await app.state.http.aclose()
    if mongo_client is not None:
        await mongo_client.close()


app = FastAPI(title="Clearfeed News Aggregator", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse({"error": "Invalid request"}, status_code=400)


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse({"error": "Something went wrong"}, status_code=500)


def get_store(request: Request) -> LibraryStore:
    return request.app.state.store


def user_id(x_user_id: Optional[str] = Header(default=None)) -> str:
    if not x_user_id or not USER_ID_RE.match(x_user_id):
        raise HTTPException(400, "Missing or invalid X-User-Id header")
    return x_user_id


def _s(v, max_len: int) -> Optional[str]:
    return v[:max_len] if isinstance(v, str) and v else None


def _http_url(v) -> Optional[str]:
    if not isinstance(v, str):
        return None
    try:
        u = urlparse(v)
    except ValueError:
        return None
    return v[:2000] if u.scheme in ("http", "https") and u.netloc else None


def to_snapshot(a: dict) -> dict:
    article_id = _s(a.get("id") or a.get("articleId"), 64)
    url = _http_url(a.get("url"))
    if not article_id or not url:
        raise HTTPException(400, "Article needs a valid id and url")
    src = a.get("source") if isinstance(a.get("source"), dict) else {}
    published = None
    if isinstance(a.get("publishedAt"), str):
        try:
            published = datetime.fromisoformat(a["publishedAt"].replace("Z", "+00:00"))
        except ValueError:
            published = None
    snap = {
        "articleId": article_id,
        "title": _s(a.get("title"), 400) or "Untitled",
        "description": _s(a.get("description"), 1000),
        "url": url,
        "image": _http_url(a.get("image")),
        "author": _s(a.get("author"), 200),
        "category": _s(a.get("category"), 30),
        "provider": _s(a.get("provider"), 30),
        "source": {k: v for k, v in {"name": _s(src.get("name"), 120), "domain": _s(src.get("domain"), 200), "url": _http_url(src.get("url"))}.items() if v},
        "publishedAt": published,
        "at": datetime.now(timezone.utc),
    }
    return {k: v for k, v in snap.items() if v is not None}


async def library_response(store: LibraryStore, uid: str) -> dict:
    return {"store": store.kind, **(await store.get_library(uid))}


@app.get("/api/health")
async def health(store: LibraryStore = Depends(get_store)):
    return {"ok": True, "store": store.kind, "providers": provider_info()}


@app.get("/api/meta")
async def meta():
    return {
        "categories": [{"key": k, "label": v["label"]} for k, v in config.CATEGORIES.items()],
        "providers": provider_info(),
    }


@app.get("/api/articles", response_model=FeedPage)
async def articles(
    request: Request,
    category: str = "tech",
    page: int = Query(1, ge=1, le=50),
    mode: Optional[str] = None,
):
    try:
        return await get_feed(request.app.state.http, category.lower(), page, "demo" if mode == "demo" else None)
    except UnknownCategory as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/summarize", response_model=SummarizeResponse)
async def summarize(body: SummarizeRequest):
    known = get_article(body.id) if body.id else None
    if known:
        title, description, content = known.title, known.description, known.content
        source_name, published_at = known.source.name or "", known.publishedAt
    else:
        title = (body.title or "")[:400]
        description = (body.description or "")[:4000]
        content = (body.content or "")[:20000]
        source_name = (body.sourceName or "")[:120]
        published_at = (body.publishedAt or "")[:40]
    if not (title or description or content):
        raise HTTPException(400, "Provide an article id or some text to summarize")
    result = await simulate_ai_summary(title, description, content, source_name, published_at, cache_key=known.id if known else None)
    return {"id": known.id if known else body.id, **result}


@app.get("/api/library")
async def get_library(uid: str = Depends(user_id), store: LibraryStore = Depends(get_store)):
    return await library_response(store, uid)


@app.post("/api/library/history")
async def add_history(body: LibraryArticleIn, uid: str = Depends(user_id), store: LibraryStore = Depends(get_store)):
    await store.add_history(uid, to_snapshot(body.article))
    return await library_response(store, uid)


@app.delete("/api/library/history")
async def clear_history(uid: str = Depends(user_id), store: LibraryStore = Depends(get_store)):
    await store.clear_history(uid)
    return await library_response(store, uid)


@app.delete("/api/library/history/{article_id}")
async def remove_history(article_id: str, uid: str = Depends(user_id), store: LibraryStore = Depends(get_store)):
    await store.remove_history(uid, article_id[:64])
    return await library_response(store, uid)


@app.post("/api/library/bookmarks")
async def add_bookmark(body: LibraryArticleIn, uid: str = Depends(user_id), store: LibraryStore = Depends(get_store)):
    await store.add_bookmark(uid, to_snapshot(body.article))
    return await library_response(store, uid)


@app.delete("/api/library/bookmarks/{article_id}")
async def remove_bookmark(article_id: str, uid: str = Depends(user_id), store: LibraryStore = Depends(get_store)):
    await store.remove_bookmark(uid, article_id[:64])
    return await library_response(store, uid)


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def api_not_found(rest: str):
    raise HTTPException(404, "Not found")


app.mount("/", StaticFiles(directory=PUBLIC_DIR, html=True), name="public")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=config.PORT)
