from dataclasses import dataclass, field
from typing import Optional

import httpx

from ..models import Article


@dataclass
class ProviderResult:
    articles: list[Article] = field(default_factory=list)
    total: int = 0


class Provider:
    key: str = ""
    name: str = ""
    homepage: Optional[str] = None
    per_page_cap: Optional[int] = None

    def enabled(self) -> bool:
        return True

    async def fetch(self, client: httpx.AsyncClient, category: str, page: int, page_size: int) -> ProviderResult:
        raise NotImplementedError
