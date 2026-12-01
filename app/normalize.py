import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from .models import Article, Source


def make_id(url: str) -> str:
    return hashlib.sha1(str(url).encode()).hexdigest()[:16]


def host_of(url: str | None) -> str:
    try:
        host = urlparse(url or "").hostname or ""
    except ValueError:
        return ""
    return re.sub(r"^www\.", "", host)


_TRUNC_RE = re.compile(r"\s*(?:\.\.\.\s*)?\[\+?\d+\s*chars\]\s*$", re.I)


def clean_text(s: str | None) -> str:
    t = _TRUNC_RE.sub("", str(s or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    return re.sub(r"[ \t]+", " ", t).strip()


def is_truncated(content: str | None) -> bool:
    return not content or bool(_TRUNC_RE.search(content))


def iso_date(value: str | None) -> str:
    if value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError:
            pass
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _strip_source_suffix(title: str, source_name: str | None) -> str:
    t = clean_text(title)
    suffix = f" - {source_name}" if source_name else None
    return t[: -len(suffix)].strip() if suffix and t.endswith(suffix) else t


def from_newsapi(a: dict, category: str) -> Article:
    domain = host_of(a.get("url"))
    name = (a.get("source") or {}).get("name") or domain
    return Article(
        id=make_id(a["url"]),
        title=_strip_source_suffix(a.get("title", ""), name),
        description=clean_text(a.get("description")),
        content=clean_text(a.get("content")),
        contentTruncated=is_truncated(a.get("content")),
        url=a["url"],
        image=a.get("urlToImage") or None,
        author=clean_text(a.get("author")) or None,
        publishedAt=iso_date(a.get("publishedAt")),
        category=category,
        source=Source(name=name, domain=domain, url=f"https://{domain}" if domain else None),
        provider="newsapi",
    )


def from_gnews(a: dict, category: str) -> Article:
    src = a.get("source") or {}
    domain = host_of(src.get("url") or a.get("url"))
    return Article(
        id=make_id(a["url"]),
        title=clean_text(a.get("title")),
        description=clean_text(a.get("description")),
        content=clean_text(a.get("content")),
        contentTruncated=is_truncated(a.get("content")),
        url=a["url"],
        image=a.get("image") or None,
        author=None,
        publishedAt=iso_date(a.get("publishedAt")),
        category=category,
        source=Source(name=src.get("name") or domain, domain=domain, url=src.get("url") or (f"https://{domain}" if domain else None)),
        provider="gnews",
    )


def title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).strip()[:80]
