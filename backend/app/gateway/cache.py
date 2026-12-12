from collections import OrderedDict
import hashlib
import json
import logging
import time
from typing import Any, Optional, Tuple
import redis.asyncio as redis
from app.core.config import settings

logger = logging.getLogger("copilot.gateway.cache")


class Cache:
    """Redis-backed LLM response cache with bounded TTL in-memory fallback."""

    def __init__(self, ttl_seconds: int = 3600, max_memory_entries: int = 512):
        self.ttl_seconds = ttl_seconds
        self.max_memory_entries = max_memory_entries
        self._memory_store: OrderedDict[str, Tuple[float, str]] = OrderedDict()
        self._redis_disabled = False
        try:
            self._redis = redis.from_url(settings.REDIS_URL, socket_connect_timeout=1.0, socket_timeout=1.0)
        except Exception:
            self._redis = None
            self._redis_disabled = True

    def _generate_key(self, prompt: str, model: str, temperature: float) -> str:
        raw_key = f"{prompt}:{model}:{temperature}"
        return f"llm_cache:{hashlib.sha256(raw_key.encode()).hexdigest()}"

    def _get_memory(self, key: str) -> Optional[Any]:
        entry = self._memory_store.get(key)
        if not entry:
            return None
        expires_at, payload = entry
        if time.monotonic() >= expires_at:
            self._memory_store.pop(key, None)
            return None
        self._memory_store.move_to_end(key)
        return json.loads(payload)

    def _set_memory(self, key: str, payload: str) -> None:
        self._memory_store[key] = (time.monotonic() + self.ttl_seconds, payload)
        self._memory_store.move_to_end(key)
        while len(self._memory_store) > self.max_memory_entries:
            self._memory_store.popitem(last=False)

    async def get(self, prompt: str, model: str, temperature: float) -> Optional[Any]:
        key = self._generate_key(prompt, model, temperature)
        if not self._redis_disabled and self._redis is not None:
            try:
                val = await self._redis.get(key)
                if val:
                    logger.info("Redis LLM Cache Hit")
                    return json.loads(val)
            except Exception as e:
                logger.debug(f"Redis cache get failed, falling back to bounded memory: {e}")

        mem_val = self._get_memory(key)
        if mem_val is not None:
            logger.info("Memory LLM Cache Hit")
            return mem_val
        return None

    async def set(self, prompt: str, model: str, temperature: float, response: Any):
        key = self._generate_key(prompt, model, temperature)
        payload = json.dumps(response)
        if not self._redis_disabled and self._redis is not None:
            try:
                await self._redis.setex(key, self.ttl_seconds, payload)
                return
            except Exception as e:
                logger.debug(f"Redis cache set failed, storing in bounded memory fallback: {e}")

        self._set_memory(key, payload)
