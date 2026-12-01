import httpx

from .. import config
from ..normalize import from_newsapi
from .base import Provider, ProviderResult


class NewsApiProvider(Provider):
    key = "newsapi"
    name = "NewsAPI.org"
    homepage = "https://newsapi.org"

    def enabled(self) -> bool:
        return bool(config.NEWSAPI_KEY)

    async def fetch(self, client: httpx.AsyncClient, category: str, page: int, page_size: int) -> ProviderResult:
        res = await client.get(
            "https://newsapi.org/v2/top-headlines",
            params={
                "category": config.CATEGORIES[category]["newsapi"],
                "country": config.NEWSAPI_COUNTRY,
                "page": page,
                "pageSize": page_size,
            },
            headers={"X-Api-Key": config.NEWSAPI_KEY},
        )
        try:
            data = res.json()
        except ValueError:
            data = {}
        if res.status_code != 200 or data.get("status") != "ok":
            raise RuntimeError(data.get("message") or f"NewsAPI responded {res.status_code}")
        articles = [
            from_newsapi(a, category)
            for a in data.get("articles", [])
            if a.get("url") and a.get("title") and a.get("title") != "[Removed]"
        ]
        return ProviderResult(articles=articles, total=data.get("totalResults", 0))
