"""Optional Redis-backed hot-query TTL cache & sliding-window rate limiter.

Gracefully degrades to in-memory asyncio-safe structures when Redis is not running.
"""

import json
import time
from collections import defaultdict, deque
from typing import Any


class CacheAndRateLimiter:
    def __init__(self, redis_url: str, rate_limit_per_minute: int = 60):
        self.redis_url = redis_url
        self.rate_limit_per_minute = max(1, int(rate_limit_per_minute))
        self._redis = None
        self._mem_cache: dict[str, tuple[float, str]] = {}
        self._mem_windows: dict[str, deque[float]] = defaultdict(deque)

    async def connect(self) -> str:
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(self.redis_url, decode_responses=True, socket_connect_timeout=1.0)
            await client.ping()
            self._redis = client
            return "redis"
        except Exception:
            self._redis = None
            return "memory"

    async def close(self) -> None:
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
            self._redis = None

    async def allow_request(self, client_key: str) -> bool:
        now = time.time()
        window_sec = 60.0

        if self._redis is not None:
            try:
                rk = f"equipops:rl:{client_key}"
                pipe = self._redis.pipeline()
                pipe.zremrangebyscore(rk, 0, now - window_sec)
                pipe.zadd(rk, {f"{now:.6f}": now})
                pipe.zcard(rk)
                pipe.expire(rk, int(window_sec) + 5)
                results = await pipe.execute()
                return int(results[2]) <= self.rate_limit_per_minute
            except Exception:
                pass

        dq = self._mem_windows[client_key]
        cutoff = now - window_sec
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= self.rate_limit_per_minute:
            return False
        dq.append(now)
        return True

    async def get_json(self, key: str) -> Any | None:
        if self._redis is not None:
            try:
                raw = await self._redis.get(f"equipops:cache:{key}")
                return json.loads(raw) if raw is not None else None
            except Exception:
                pass

        entry = self._mem_cache.get(key)
        if entry is None:
            return None
        expires_at, raw = entry
        if time.time() > expires_at:
            self._mem_cache.pop(key, None)
            return None
        return json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl_seconds: int = 30) -> None:
        raw = json.dumps(value, ensure_ascii=False, default=str)
        if self._redis is not None:
            try:
                await self._redis.setex(f"equipops:cache:{key}", ttl_seconds, raw)
                return
            except Exception:
                pass
        self._mem_cache[key] = (time.time() + ttl_seconds, raw)
