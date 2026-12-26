"""WebSocket hub: fans each message out to every fan of a match.

Design notes
* `publish()` serialises a message ONCE, then drops it into a bounded per-client queue
  (non-blocking). Each client has its own writer task, so one slow phone never delays the rest.
* A client whose queue overflows is disconnected; it reconnects with `?since=<last seq>` and the
  server replays what it missed from the database, so nothing is lost.
* With REDIS_URL set, every instance publishes to Redis and delivers what it hears back, so
  fans connected to different instances all see every message (G1).
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict

log = logging.getLogger("hub")
QUEUE_SIZE = 512


class Client:
    __slots__ = ("queue", "last_seq", "dropped")

    def __init__(self) -> None:
        self.queue: asyncio.Queue[tuple[int | None, str]] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self.last_seq = 0
        self.dropped = False


class Hub:
    def __init__(self) -> None:
        self.rooms: dict[str, set[Client]] = defaultdict(set)
        self.redis = None
        self._listener: asyncio.Task | None = None

    # ---- membership ----------------------------------------------------------
    def join(self, match_id: str) -> Client:
        c = Client()
        self.rooms[match_id].add(c)
        return c

    def leave(self, match_id: str, c: Client) -> None:
        self.rooms[match_id].discard(c)

    def count(self, match_id: str | None = None) -> int:
        return sum(len(r) for r in self.rooms.values()) if match_id is None else len(self.rooms[match_id])

    # ---- publishing ----------------------------------------------------------
    async def publish(self, match_id: str, message: dict) -> None:
        if self.redis is not None:
            try:
                await self.redis.publish(f"kb:{match_id}", json.dumps(message))
                return
            except Exception:  # Redis down: still serve the fans on this instance
                log.exception("redis publish failed; delivering locally")
        self.deliver(match_id, message)

    def deliver(self, match_id: str, message: dict) -> None:
        seq = message.get("seq") if message.get("type") == "ball" else None
        data = json.dumps(message, separators=(",", ":"))
        for c in list(self.rooms.get(match_id, ())):
            try:
                c.queue.put_nowait((seq, data))
            except asyncio.QueueFull:
                c.dropped = True  # the socket handler closes it; the client replays on reconnect

    # ---- Redis fan-out between instances -------------------------------------
    async def start_redis(self, url: str) -> None:
        import redis.asyncio as aioredis
        self.redis = aioredis.from_url(url, decode_responses=True)
        pubsub = self.redis.pubsub()
        await pubsub.psubscribe("kb:*")
        self._listener = asyncio.create_task(self._listen(pubsub))

    async def _listen(self, pubsub) -> None:
        async for item in pubsub.listen():
            if item.get("type") != "pmessage":
                continue
            try:
                self.deliver(item["channel"].split(":", 1)[1], json.loads(item["data"]))
            except Exception:
                log.exception("bad redis message")

    async def stop(self) -> None:
        if self._listener:
            self._listener.cancel()
        if self.redis is not None:
            await self.redis.aclose()


hub = Hub()
