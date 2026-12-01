import asyncio
import math
import random
import re
import time
from collections import Counter, OrderedDict
from datetime import datetime

from .normalize import clean_text

STOPWORDS = set(
    "a an and are as at be been being but by can could did do does for from had has have he her his how i if in into is it its "
    "just more most not of on or our out over said says she so some such than that the their them then there these they this to "
    "too under up very was we were what when where which while who will with would you your after before about also new one two "
    "may per since still across within".split()
)

MODEL_NAME = "clearfeed-sim-summarizer-1"
_cache: "OrderedDict[str, dict]" = OrderedDict()

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“'‘])")
_CLAUSE_SPLIT = re.compile(r";\s+|,\s+(?:while|but|and|as)\s+")
_CUT_END = re.compile(r"\s*(…|\.\.\.)$")


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in _SENT_SPLIT.split(text) if len(s.split()) >= 5]


def _tokens(s: str) -> list[str]:
    return [w for w in re.sub(r"[^a-z0-9\s]", " ", s.lower()).split() if len(w) > 2 and w not in STOPWORDS]


def _similar(a: str, b: str) -> float:
    A, B = set(_tokens(a)), set(_tokens(b))
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def _tighten(s: str, max_words: int = 32) -> str:
    out = re.sub(r"^(and|but|so|also|meanwhile|however),?\s+", "", s, flags=re.I)
    out = out[:1].upper() + out[1:]
    words = out.split()
    if len(words) > max_words:
        out = " ".join(words[:max_words]).rstrip(",;:") + "…"
    return out


def _fmt_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return f"{d.day} {d.strftime('%b %Y')}"


def summarize_text(title: str = "", description: str = "", content: str = "", source_name: str = "", published_at: str = "") -> list[str]:
    body = " ".join(x for x in (clean_text(description), clean_text(content)) if x)

    unique: list[str] = []
    for s in _sentences(body):
        if not any(_similar(u, s) > 0.8 for u in unique):
            unique.append(s)
    sentences = unique

    if len(sentences) < 3:
        expanded: list[str] = []
        for s in sentences:
            parts = [p for p in _CLAUSE_SPLIT.split(s) if len(p.split()) >= 5]
            if len(parts) > 1:
                expanded.extend(p if p[-1] in ".!?" else p + "." for p in parts)
            else:
                expanded.append(s)
        sentences = expanded

    freq = Counter(_tokens(f"{title} {title} {body}"))
    max_f = max(freq.values(), default=1)
    title_words = set(_tokens(title))

    scored = []
    for i, s in enumerate(sentences):
        ws = _tokens(s)
        base = sum(freq[w] / max_f for w in ws) / max(4, len(ws))
        title_boost = sum(1 for w in ws if w in title_words) * 0.08
        position_boost = 0.25 if i == 0 else 0.1 if i == 1 else 0.0
        number_boost = 0.05 if re.search(r"\d", s) else 0.0
        cut_penalty = 0.5 if _CUT_END.search(s) or not re.search(r"[.!?\"”']$", s) else 0.0
        scored.append((base + title_boost + position_boost + number_boost - cut_penalty, i, s))

    chosen: list[tuple[float, int, str]] = []
    for item in sorted(scored, key=lambda x: x[0], reverse=True):
        if len(chosen) == 3:
            break
        if any(_similar(c[2], item[2]) > 0.6 for c in chosen):
            continue
        chosen.append(item)

    bullets = [_tighten(_CUT_END.sub("…", s)) for _, _, s in sorted(chosen, key=lambda x: x[1])]

    if len(bullets) < 3 and title and not any(_similar(b, title) > 0.6 for b in bullets):
        bullets.insert(0, _tighten(f"{title}."))
    if len(bullets) < 3 and source_name:
        when = _fmt_date(published_at)
        bullets.append(f"Reported by {source_name}{f' on {when}' if when else ''}.")
    if len(bullets) < 3:
        bullets.append("The provider shared only a short preview; open the original source for full details.")
    return bullets[:3]


async def simulate_ai_summary(title: str, description: str, content: str, source_name: str, published_at: str, cache_key: str | None = None) -> dict:
    started = time.perf_counter()
    if cache_key and cache_key in _cache:
        return {**_cache[cache_key], "cached": True, "latencyMs": int((time.perf_counter() - started) * 1000)}

    text_size = len(f"{description} {content}")
    await asyncio.sleep((700 + min(900, text_size / 4) + random.random() * 400) / 1000)
    bullets = summarize_text(title, description, content, source_name, published_at)
    result = {
        "bullets": bullets,
        "model": MODEL_NAME,
        "tokensIn": math.ceil(text_size / 4),
        "tokensOut": math.ceil(len(" ".join(bullets)) / 4),
    }
    if cache_key:
        _cache[cache_key] = result
        while len(_cache) > 2000:
            _cache.popitem(last=False)
    return {**result, "cached": False, "latencyMs": int((time.perf_counter() - started) * 1000)}
