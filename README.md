# Clearfeed — News Aggregator (Python / FastAPI)

A calm, distraction-free news reader. The backend is **FastAPI**. It pulls headlines from NewsAPI and/or GNews, converts them into one common article model, and serves a frontend with infinite scroll, reading mode, bookmarks, history, sources, dark theme and a simulated AI "Summarize" button.

## Run it

Open a terminal **inside this folder** (the one with `requirements.txt`).

**Windows**
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.main
```

**Mac / Linux**
```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m app.main
```

Open http://localhost:4000 for the app and http://localhost:4000/docs for the auto-generated API docs.

For auto-reload while coding: `uvicorn app.main:app --reload --port 4000`

- **No API key?** It runs on a built-in demo dataset (fictional outlets), so every feature works right away.
- **Live news:** copy `.env.example` to `.env` and add `NEWSAPI_KEY` and/or `GNEWS_API_KEY`.
- **MongoDB:** run `docker compose up -d` (or use MongoDB Atlas) and set `MONGODB_URI`. Without it, history and bookmarks are kept in memory and reset on restart.

Needs Python 3.10 or newer.

## Environment

| Variable | Purpose |
|---|---|
| `NEWSAPI_KEY` | Key from newsapi.org |
| `GNEWS_API_KEY` | Key from gnews.io |
| `NEWSAPI_COUNTRY` | Country for NewsAPI top headlines (default `us`, e.g. `in`) |
| `MONGODB_URI` | e.g. `mongodb://127.0.0.1:27017/clearfeed` |
| `USE_DEMO_FALLBACK` | Use demo stories if live providers fail (default `true`) |
| `REQUIRE_MONGO` | Refuse to start without MongoDB (default `false`) |
| `PORT` | Default `4000` |

## Project layout

```
app/
  main.py          FastAPI app, routes, static files
  config.py        env settings + category mapping per API
  models.py        Pydantic models (unified Article, FeedPage, ...)
  normalize.py     NewsAPI + GNews -> unified Article
  aggregator.py    parallel fetch, merge, dedupe, sort, cache, demo fallback
  summarizer.py    simulated AI summary (3 bullets)
  store.py         MongoDB (PyMongo async) + in-memory fallback
  providers/       newsapi.py, gnews.py, demo.py
public/            frontend (HTML/CSS/JS)
```

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/articles?category=tech&page=1` | Unified feed page |
| GET | `/api/meta` | Categories and active providers |
| POST | `/api/summarize` | `{ "id": "..." }` → `{ bullets[3], model, latencyMs }` |
| GET | `/api/library` | Header `X-User-Id` → `{ history, bookmarks }` |
| POST | `/api/library/history` | `{ "article": {...} }` |
| DELETE | `/api/library/history` | Clear history |
| DELETE | `/api/library/history/{id}` | Remove one |
| POST | `/api/library/bookmarks` | `{ "article": {...} }` |
| DELETE | `/api/library/bookmarks/{id}` | Remove bookmark |
| GET | `/api/health` | Store type and provider mode |

## Notes

- NewsAPI's free plan returns only ~200 characters of text, caps results at 100 per query, and only works from localhost. The reader links to the full article and the summarizer handles short text.
- Users are anonymous: the browser makes a random id and sends it as `X-User-Id`. Add real auth before going public.
