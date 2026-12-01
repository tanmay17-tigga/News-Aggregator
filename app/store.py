import logging
from datetime import datetime, timezone
from typing import Protocol

from pymongo import AsyncMongoClient, ASCENDING

from . import config

log = logging.getLogger("clearfeed.store")


class LibraryStore(Protocol):
    kind: str

    async def get_library(self, user_id: str) -> dict: ...
    async def add_history(self, user_id: str, snap: dict) -> None: ...
    async def remove_history(self, user_id: str, article_id: str) -> None: ...
    async def clear_history(self, user_id: str) -> None: ...
    async def add_bookmark(self, user_id: str, snap: dict) -> None: ...
    async def remove_bookmark(self, user_id: str, article_id: str) -> None: ...


def _iso(v):
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.isoformat().replace("+00:00", "Z")
    return v


def _out(snap: dict) -> dict:
    return {k: _iso(v) for k, v in snap.items()}


class MemoryStore:
    kind = "memory"

    def __init__(self) -> None:
        self._users: dict[str, dict[str, list[dict]]] = {}

    def _lib(self, user_id: str) -> dict[str, list[dict]]:
        return self._users.setdefault(user_id, {"history": [], "bookmarks": []})

    @staticmethod
    def _add(items: list[dict], snap: dict, limit: int) -> list[dict]:
        return ([snap] + [s for s in items if s["articleId"] != snap["articleId"]])[:limit]

    async def get_library(self, user_id: str) -> dict:
        lib = self._lib(user_id)
        return {"history": [_out(s) for s in lib["history"]], "bookmarks": [_out(s) for s in lib["bookmarks"]]}

    async def add_history(self, user_id: str, snap: dict) -> None:
        lib = self._lib(user_id)
        lib["history"] = self._add(lib["history"], snap, config.HISTORY_LIMIT)

    async def remove_history(self, user_id: str, article_id: str) -> None:
        lib = self._lib(user_id)
        lib["history"] = [s for s in lib["history"] if s["articleId"] != article_id]

    async def clear_history(self, user_id: str) -> None:
        self._lib(user_id)["history"] = []

    async def add_bookmark(self, user_id: str, snap: dict) -> None:
        lib = self._lib(user_id)
        lib["bookmarks"] = self._add(lib["bookmarks"], snap, config.BOOKMARK_LIMIT)

    async def remove_bookmark(self, user_id: str, article_id: str) -> None:
        lib = self._lib(user_id)
        lib["bookmarks"] = [s for s in lib["bookmarks"] if s["articleId"] != article_id]


class MongoStore:
    kind = "mongodb"

    def __init__(self, client: AsyncMongoClient) -> None:
        self.client = client
        self.col = client.get_default_database("clearfeed")["user_libraries"]

    async def setup(self) -> None:
        await self.client.admin.command("ping")
        await self.col.create_index([("userId", ASCENDING)], unique=True)

    async def _add(self, field: str, limit: int, user_id: str, snap: dict) -> None:
        now = datetime.now(timezone.utc)
        await self.col.update_one(
            {"userId": user_id},
            {"$pull": {field: {"articleId": snap["articleId"]}}, "$setOnInsert": {"createdAt": now}, "$set": {"updatedAt": now}},
            upsert=True,
        )
        await self.col.update_one({"userId": user_id}, {"$push": {field: {"$each": [snap], "$position": 0, "$slice": limit}}})

    async def _pull(self, field: str, user_id: str, article_id: str) -> None:
        await self.col.update_one(
            {"userId": user_id},
            {"$pull": {field: {"articleId": article_id}}, "$set": {"updatedAt": datetime.now(timezone.utc)}},
        )

    async def get_library(self, user_id: str) -> dict:
        doc = await self.col.find_one({"userId": user_id}, {"_id": 0, "history": 1, "bookmarks": 1}) or {}
        return {"history": [_out(s) for s in doc.get("history", [])], "bookmarks": [_out(s) for s in doc.get("bookmarks", [])]}

    async def add_history(self, user_id: str, snap: dict) -> None:
        await self._add("history", config.HISTORY_LIMIT, user_id, snap)

    async def remove_history(self, user_id: str, article_id: str) -> None:
        await self._pull("history", user_id, article_id)

    async def clear_history(self, user_id: str) -> None:
        await self.col.update_one({"userId": user_id}, {"$set": {"history": [], "updatedAt": datetime.now(timezone.utc)}})

    async def add_bookmark(self, user_id: str, snap: dict) -> None:
        await self._add("bookmarks", config.BOOKMARK_LIMIT, user_id, snap)

    async def remove_bookmark(self, user_id: str, article_id: str) -> None:
        await self._pull("bookmarks", user_id, article_id)


async def init_store() -> tuple[LibraryStore, AsyncMongoClient | None]:
    if not config.MONGODB_URI:
        if config.REQUIRE_MONGO:
            raise RuntimeError("MONGODB_URI is not set and REQUIRE_MONGO=true")
        log.warning("MONGODB_URI not set — using in-memory store (data resets on restart)")
        return MemoryStore(), None
    client = AsyncMongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        store = MongoStore(client)
        await store.setup()
        log.warning("Connected to MongoDB")
        return store, client
    except Exception as exc:
        await client.close()
        if config.REQUIRE_MONGO:
            raise
        log.warning("MongoDB connection failed (%s) — using in-memory store", exc.__class__.__name__)
        return MemoryStore(), None
