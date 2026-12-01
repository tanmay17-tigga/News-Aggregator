from typing import Literal, Optional
from pydantic import BaseModel


class Source(BaseModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    url: Optional[str] = None


class Article(BaseModel):
    id: str
    title: str
    description: str = ""
    content: str = ""
    contentTruncated: bool = False
    url: str
    image: Optional[str] = None
    author: Optional[str] = None
    publishedAt: str
    category: str
    source: Source
    provider: Literal["newsapi", "gnews", "demo"]


class ProviderRef(BaseModel):
    key: str
    name: str
    homepage: Optional[str] = None


class Warning(BaseModel):
    provider: str
    message: str


class FeedPage(BaseModel):
    category: str
    page: int
    pageSize: int
    hasMore: bool
    mode: Literal["live", "demo"]
    providers: list[ProviderRef]
    warnings: list[Warning]
    articles: list[Article]
    cached: bool = False


class SummarizeRequest(BaseModel):
    id: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    content: Optional[str] = None
    sourceName: Optional[str] = None
    publishedAt: Optional[str] = None


class SummarizeResponse(BaseModel):
    id: Optional[str] = None
    bullets: list[str]
    model: str
    tokensIn: int
    tokensOut: int
    cached: bool
    latencyMs: int


class LibraryArticleIn(BaseModel):
    article: dict
