import base64
from collections import OrderedDict
import json
import logging
from typing import Any, AsyncIterator, Sequence
import redis.asyncio as redis
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import settings

logger = logging.getLogger("copilot.graph.checkpointer")


class RedisCheckpointSaver(InMemorySaver):
    """Redis-backed LangGraph checkpointer with bounded in-memory fallback."""

    def __init__(self, ttl_seconds: int = 86400 * 7, max_local_threads: int = 256):
        super().__init__()
        self.ttl_seconds = ttl_seconds
        self.max_local_threads = max_local_threads
        self._thread_lru: OrderedDict[str, None] = OrderedDict()
        try:
            self._redis = redis.from_url(settings.REDIS_URL, socket_connect_timeout=1.0, socket_timeout=1.0)
        except Exception:
            self._redis = None

    @staticmethod
    def _redis_key(thread_id: str) -> str:
        return f"lg_checkpoint:{thread_id}"

    def _touch_local_lru(self, thread_id: str) -> None:
        self._thread_lru[thread_id] = None
        self._thread_lru.move_to_end(thread_id)
        while len(self._thread_lru) > self.max_local_threads:
            oldest, _ = self._thread_lru.popitem(last=False)
            super().delete_thread(oldest)

    def _serialize_thread(self, thread_id: str) -> str:
        ns_map = self.storage.get(thread_id, {})
        serialized_storage = {}
        for ns, cp_map in ns_map.items():
            serialized_storage[ns] = {
                cp_id: {
                    "checkpoint": [cp_type, base64.b64encode(cp_bytes).decode("ascii")],
                    "metadata": [m_type, base64.b64encode(m_bytes).decode("ascii")],
                    "parent_id": parent_id,
                }
                for cp_id, ((cp_type, cp_bytes), (m_type, m_bytes), parent_id) in cp_map.items()
            }

        serialized_writes = {}
        for (tid, ns, cp_id), w_map in self.writes.items():
            if tid != thread_id:
                continue
            key_str = json.dumps([ns, cp_id])
            serialized_writes[key_str] = [
                {
                    "task_id": task_id,
                    "idx": idx,
                    "channel": ch,
                    "val": [v_type, base64.b64encode(v_bytes).decode("ascii")],
                    "task_path": t_path,
                }
                for (task_id, idx), (_, ch, (v_type, v_bytes), t_path) in w_map.items()
            ]

        serialized_blobs = {}
        for (tid, ns, ch, ver), (b_type, b_bytes) in self.blobs.items():
            if tid != thread_id:
                continue
            key_str = json.dumps([ns, ch, ver])
            serialized_blobs[key_str] = [b_type, base64.b64encode(b_bytes).decode("ascii")]

        return json.dumps(
            {
                "storage": serialized_storage,
                "writes": serialized_writes,
                "blobs": serialized_blobs,
            }
        )

    def _hydrate_thread(self, thread_id: str, raw_json: str) -> None:
        data = json.loads(raw_json)
        super().delete_thread(thread_id)
        for ns, cp_map in (data.get("storage") or {}).items():
            for cp_id, entry in cp_map.items():
                cp_t, cp_b = entry["checkpoint"]
                m_t, m_b = entry["metadata"]
                self.storage[thread_id][ns][cp_id] = (
                    (cp_t, base64.b64decode(cp_b)),
                    (m_t, base64.b64decode(m_b)),
                    entry.get("parent_id"),
                )
        for key_str, items in (data.get("writes") or {}).items():
            ns, cp_id = json.loads(key_str)
            outer_key = (thread_id, ns, cp_id)
            self.writes[outer_key] = {}
            for item in items:
                v_t, v_b = item["val"]
                self.writes[outer_key][(item["task_id"], int(item["idx"]))] = (
                    item["task_id"],
                    item["channel"],
                    (v_t, base64.b64decode(v_b)),
                    item.get("task_path", ""),
                )
        for key_str, (b_t, b_b) in (data.get("blobs") or {}).items():
            ns, ch, ver = json.loads(key_str)
            self.blobs[(thread_id, ns, ch, ver)] = (b_t, base64.b64decode(b_b))

    async def _sync_from_redis(self, thread_id: str) -> None:
        if self._redis is None or thread_id in self.storage:
            return
        try:
            raw = await self._redis.get(self._redis_key(thread_id))
            if raw:
                text_val = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                self._hydrate_thread(thread_id, text_val)
                self._touch_local_lru(thread_id)
        except Exception as exc:
            logger.debug(f"Redis checkpoint load skipped: {exc}")

    async def _sync_to_redis(self, thread_id: str) -> None:
        self._touch_local_lru(thread_id)
        if self._redis is None:
            return
        try:
            payload = self._serialize_thread(thread_id)
            await self._redis.setex(self._redis_key(thread_id), self.ttl_seconds, payload)
        except Exception as exc:
            logger.debug(f"Redis checkpoint save skipped: {exc}")

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id = config["configurable"]["thread_id"]
        await self._sync_from_redis(thread_id)
        return self.get_tuple(config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        if config and config.get("configurable", {}).get("thread_id"):
            await self._sync_from_redis(config["configurable"]["thread_id"])
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        updated = self.put(config, checkpoint, metadata, new_versions)
        await self._sync_to_redis(config["configurable"]["thread_id"])
        return updated

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.put_writes(config, writes, task_id, task_path)
        await self._sync_to_redis(config["configurable"]["thread_id"])

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)
        self._thread_lru.pop(thread_id, None)
        if self._redis is not None:
            try:
                await self._redis.delete(self._redis_key(thread_id))
            except Exception as exc:
                logger.debug(f"Redis checkpoint delete skipped: {exc}")
