import asyncio
import time
from collections import OrderedDict
from datetime import datetime

import httpx

from . import config
from .models import Article, FeedPage, ProviderRef, Warning
from .normalize import title_key
from .providers.base import Provider, ProviderResult
from .providers.demo import DemoProvider
from .providers.gnews import GNewsProvider
from .providers.newsapi import NewsApiProvider

LIVE_PROVIDERS: list[Provider] = [NewsApiProvider(), GNewsProvider()]
DEMO = DemoProvider()
INDEX_LIMIT = 5000

_page_cache: dict[str, tuple[float, FeedPage]] = {}
_article_index: "OrderedDict[str, Article]" = OrderedDict()


class UnknownCategory(ValueError):
    pass


def live_providers() -> list[Provider]:
    return [p for p in LIVE_PROVIDERS if p.enabled()]


def provider_info() -> dict:
    live = live_providers()
    return {
        "live": [{"key": p.key, "name": p.name, "homepage": p.homepage} for p in live],
        "demoFallback": config.USE_DEMO_FALLBACK,
        "mode": "live" if live else "demo",
    }


def get_article(article_id: str) -> Article | None:
    return _article_index.get(article_id)


def _index(articles: list[Article]) -> None:
    for a in articles:
        _article_index.pop(a.id, None)
        _article_index[a.id] = a
    while len(_article_index) > INDEX_LIMIT:
        _article_index.popitem(last=False)


def _dedupe(articles: list[Article]) -> list[Article]:
    seen_ids: set[str] = set()
    seen_titles: set[str] = set()
    out = []
    for a in articles:
        tk = title_key(a.title)
        if a.id in seen_ids or (tk and tk in seen_titles):
            continue
        seen_ids.add(a.id)
        seen_titles.add(tk)
        out.append(a)
    return out


def _ts(a: Article) -> float:
    try:
        return datetime.fromisoformat(a.publishedAt.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


async def _run(client: httpx.AsyncClient, providers: list[Provider], category: str, page: int, page_size: int):
    results = await asyncio.gather(*(p.fetch(client, category, page, page_size) for p in providers), return_exceptions=True)
    articles: list[Article] = []
    warnings: list[Warning] = []
    has_more = False
    for p, r in zip(providers, results):
        if isinstance(r, ProviderResult):
            articles.extend(r.articles)
            per_page = min(page_size, p.per_page_cap or page_size)
            if r.articles and page * per_page < r.total:
                has_more = True
        else:
            message = str(r) or r.__class__.__name__
            if isinstance(r, httpx.TimeoutException):
                message = "Request timed out"
            warnings.append(Warning(provider=p.name, message=message))
    return articles, warnings, has_more


async def get_feed(client: httpx.AsyncClient, category: str, page: int, mode: str | None) -> FeedPage:
    if category not in config.CATEGORIES:
        raise UnknownCategory("Unknown category")
    page_size = config.PAGE_SIZE
    live = live_providers()
    want_demo = mode == "demo" or not live
    cache_key = f"{'demo' if want_demo else 'live'}:{category}:{page}"
    hit = _page_cache.get(cache_key)
    if hit and time.time() - hit[0] < config.CACHE_TTL_SECONDS:
        return hit[1].model_copy(update={"cached": True})

    feed_mode = "demo" if want_demo else "live"
    if want_demo:
        articles, warnings, has_more = await _run(client, [DEMO], category, page, page_size)
    else:
        articles, warnings, has_more = await _run(client, live, category, page, page_size)
        if not articles and warnings and page == 1 and config.USE_DEMO_FALLBACK:
            live_warnings = warnings
            articles, _, has_more = await _run(client, [DEMO], category, page, page_size)
            warnings = live_warnings
            feed_mode = "demo"

    articles = sorted(_dedupe(articles), key=_ts, reverse=True)
    _index(articles)

    providers = (
        [ProviderRef(key=DEMO.key, name=DEMO.name)]
        if feed_mode == "demo"
        else [ProviderRef(key=p.key, name=p.name, homepage=p.homepage) for p in live]
    )
    result = FeedPage(
        category=category,
        page=page,
        pageSize=page_size,
        hasMore=has_more,
        mode=feed_mode,
        providers=providers,
        warnings=warnings,
        articles=articles,
    )
    if articles:
        _page_cache[cache_key] = (time.time(), result)
    return result
