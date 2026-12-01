import httpx

from .. import config
from ..normalize import from_gnews
from .base import Provider, ProviderResult


class GNewsProvider(Provider):
    key = "gnews"
    name = "GNews"
    homepage = "https://gnews.io"
    per_page_cap = 10

    def enabled(self) -> bool:
        return bool(config.GNEWS_API_KEY)

    async def fetch(self, client: httpx.AsyncClient, category: str, page: int, page_size: int) -> ProviderResult:
        res = await client.get(
            "https://gnews.io/api/v4/top-headlines",
            params={
                "category": config.CATEGORIES[category]["gnews"],
                "lang": "en",
                "max": min(page_size, self.per_page_cap),
                "page": page,
                "apikey": config.GNEWS_API_KEY,
            },
        )
        try:
            data = res.json()
        except ValueError:
            data = {}
        if res.status_code != 200 or data.get("errors"):
            errors = data.get("errors")
            msg = "; ".join(errors.values() if isinstance(errors, dict) else errors) if errors else ""
            raise RuntimeError(msg or f"GNews responded {res.status_code}")
        articles = [from_gnews(a, category) for a in data.get("articles", []) if a.get("url") and a.get("title")]
        return ProviderResult(articles=articles, total=data.get("totalArticles", 0))
