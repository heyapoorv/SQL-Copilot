import json
import logging
from typing import Any, Dict, List
import redis.asyncio as redis
from sqlalchemy import select
from app.core.config import settings
from app.gateway.gateway import gateway
from app.tools.postgres import AsyncSessionLocal

logger = logging.getLogger("copilot.agents.memory")


class MemoryAgent:
    """Tenant-scoped Redis + PostgreSQL-backed conversational memory agent with in-memory fallback."""

    _local_memory: Dict[str, List[Dict[str, Any]]] = {}

    def __init__(self):
        try:
            self.redis = redis.from_url(settings.REDIS_URL, socket_connect_timeout=1.0, socket_timeout=1.0)
        except Exception:
            self.redis = None

    @staticmethod
    def _memory_key(session_id: str, tenant_id: str = "default") -> str:
        return f"chat:{tenant_id}:{session_id}"

    async def load_context(self, session_id: str, tenant_id: str = "default") -> List[Dict[str, Any]]:
        key = self._memory_key(session_id, tenant_id)
        logger.info(f"Loading memory for session {session_id} (tenant={tenant_id})")
        if self.redis is not None:
            try:
                data = await self.redis.get(key)
                if data:
                    return json.loads(data)
            except Exception as e:
                logger.debug(f"Redis load_context failed: {e}")

        # Fallback to PostgreSQL query_history
        try:
            from app.models.entities import QueryHistoryRecord

            async with AsyncSessionLocal() as session:
                rows = (
                    await session.execute(
                        select(QueryHistoryRecord)
                        .where(
                            QueryHistoryRecord.tenant_id == tenant_id,
                            QueryHistoryRecord.session_id == session_id,
                        )
                        .order_by(QueryHistoryRecord.created_at.asc())
                    )
                ).scalars().all()
                if rows:
                    return [
                        {
                            "question": r.question,
                            "answer": r.assistant_message or "",
                            "sql": r.generated_sql or "",
                            "intent": r.intent or "",
                            "created_at": r.created_at.isoformat() if r.created_at else None,
                        }
                        for r in rows
                    ]
        except Exception as e:
            logger.debug(f"DB load_context fallback unavailable: {e}")

        return list(self._local_memory.get(key, []))

    async def get_all_sessions(self, tenant_id: str = "default") -> List[Dict[str, Any]]:
        logger.info(f"Fetching all chat sessions (tenant={tenant_id})")
        sessions_map: Dict[str, Dict[str, Any]] = {}

        # 1. Load durable sessions from PostgreSQL query_history
        try:
            from app.models.entities import QueryHistoryRecord

            async with AsyncSessionLocal() as session:
                rows = (
                    await session.execute(
                        select(QueryHistoryRecord)
                        .where(QueryHistoryRecord.tenant_id == tenant_id)
                        .order_by(QueryHistoryRecord.created_at.asc())
                    )
                ).scalars().all()
                grouped: Dict[str, List[QueryHistoryRecord]] = {}
                for r in rows:
                    grouped.setdefault(r.session_id, []).append(r)

                for sid, items in grouped.items():
                    sessions_map[sid] = {
                        "session_id": sid,
                        "turn_count": len(items),
                        "first_query": items[0].question,
                        "last_query": items[-1].question,
                        "last_sql": items[-1].generated_sql or "",
                        "updated_at": items[-1].created_at.isoformat() if items[-1].created_at else None,
                    }
        except Exception as e:
            logger.debug(f"DB get_all_sessions unavailable: {e}")

        # 2. Merge Redis sessions via non-blocking SCAN
        prefix = f"chat:{tenant_id}:"
        if self.redis is not None:
            try:
                async for key in self.redis.scan_iter(match=f"{prefix}*"):
                    raw_key = key.decode("utf-8") if isinstance(key, bytes) else key
                    session_id = raw_key[len(prefix) :]
                    if session_id in sessions_map:
                        continue
                    data = await self.redis.get(key)
                    if data:
                        history = json.loads(data)
                        if history:
                            sessions_map[session_id] = {
                                "session_id": session_id,
                                "turn_count": len(history),
                                "first_query": history[0].get("question", ""),
                                "last_query": history[-1].get("question", ""),
                                "last_sql": history[-1].get("sql", ""),
                            }
            except Exception as e:
                logger.debug(f"Redis get_all_sessions failed: {e}")

        # 3. Merge local memory fallback
        for raw_key, history in self._local_memory.items():
            if not raw_key.startswith(prefix) or not history:
                continue
            sid = raw_key[len(prefix) :]
            if sid not in sessions_map:
                sessions_map[sid] = {
                    "session_id": sid,
                    "turn_count": len(history),
                    "first_query": history[0].get("question", ""),
                    "last_query": history[-1].get("question", ""),
                    "last_sql": history[-1].get("sql", ""),
                }

        return list(sessions_map.values())

    async def save_context(self, session_id: str, new_exchange: Dict[str, Any], tenant_id: str = "default"):
        key = self._memory_key(session_id, tenant_id)
        logger.info(f"Saving memory for session {session_id} (tenant={tenant_id})")
        context = await self.load_context(session_id, tenant_id=tenant_id)
        context.append(new_exchange)
        self._local_memory[key] = context

        if self.redis is not None:
            try:
                await self.redis.setex(key, 86400, json.dumps(context))
            except Exception as e:
                logger.debug(f"Redis save_context failed: {e}")

    async def delete_context(self, session_id: str, tenant_id: str = "default"):
        key = self._memory_key(session_id, tenant_id)
        self._local_memory.pop(key, None)
        if self.redis is not None:
            try:
                await self.redis.delete(key)
            except Exception:
                pass

    async def reconstruct_query(self, current_question: str, history: List[Dict[str, Any]]) -> str:
        """Rewrites ambiguous follow-ups into standalone queries using recent conversation context."""
        if not history:
            return current_question

        follow_up_markers = ("it", "them", "those", "that", "same", "now", "filter", "sort", "only", "also", "instead")
        words = current_question.lower().split()
        needs_rewrite = len(words) <= 6 or any(m in words for m in follow_up_markers)
        if not needs_rewrite:
            return current_question

        recent_turns = history[-3:]
        history_text = "\n".join(
            f"- Q: {t.get('question', '')} | SQL: {t.get('sql', '')}" for t in recent_turns
        )
        prompt = (
            "Rewrite the follow-up database question into a clear, self-contained question "
            "using the recent conversation context. Return ONLY the rewritten question string.\n\n"
            f"Recent turns:\n{history_text}\n\n"
            f"Follow-up question: {current_question}"
        )
        try:
            res = await gateway.generate(prompt, temperature=0.0)
            rewritten = (res.get("text") or "").strip().strip('"')
            return rewritten or current_question
        except Exception as e:
            logger.debug(f"Follow-up rewrite fallback: {e}")
            last_turn = history[-1]
            return f"{last_turn.get('question', '')} — {current_question}"
