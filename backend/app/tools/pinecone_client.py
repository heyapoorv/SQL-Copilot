import asyncio
import logging
import math
from typing import Any, Dict, List, Optional
from app.core.config import settings

logger = logging.getLogger("copilot.tools.pinecone")


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class PineconeClient:
    """Client for Pinecone Serverless operations with local in-memory vector fallback."""

    _local_store: Dict[str, Dict[str, Dict[str, Any]]] = {}

    def __init__(self):
        self.index_name = settings.PINECONE_INDEX
        self.api_key = settings.PINECONE_API_KEY
        self.dimension = getattr(settings, "EMBEDDING_DIMENSION", 1024)
        self._index = None

    def _get_index(self):
        if self._index is not None:
            return self._index
        if not self.api_key or not self.index_name:
            return None
        try:
            from pinecone import Pinecone

            pc = Pinecone(api_key=self.api_key)
            self._index = pc.Index(self.index_name)
            return self._index
        except Exception as e:
            logger.warning(f"Pinecone unavailable, using local vector store fallback: {e}")
            return None

    async def upsert_batch(self, namespace: str, vectors: List[Dict[str, Any]]):
        if not vectors:
            return
        logger.info(f"Upserting {len(vectors)} vectors to namespace '{namespace}'")
        ns_store = self._local_store.setdefault(namespace, {})
        for v in vectors:
            ns_store[v["id"]] = v

        index = self._get_index()
        if index is not None:
            try:
                await asyncio.to_thread(index.upsert, vectors=vectors, namespace=namespace)
            except Exception as e:
                logger.warning(f"Pinecone upsert failed (kept in local fallback): {e}")

    async def delete_ids(self, namespace: str, ids: List[str]):
        if not ids:
            return
        ns_store = self._local_store.get(namespace, {})
        for vid in ids:
            ns_store.pop(vid, None)
        index = self._get_index()
        if index is not None:
            try:
                await asyncio.to_thread(index.delete, ids=ids, namespace=namespace)
            except Exception as e:
                logger.warning(f"Pinecone delete failed: {e}")

    async def query(
        self,
        namespace: str,
        query_vector: List[float],
        top_k: int = 5,
        filter: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        index = self._get_index()
        if index is not None:
            try:
                res = await asyncio.to_thread(
                    index.query,
                    namespace=namespace,
                    vector=query_vector,
                    top_k=top_k,
                    include_metadata=True,
                    filter=filter,
                )
                matches = getattr(res, "matches", None) or res.get("matches", [])
                if matches:
                    return [
                        {
                            "id": m["id"] if isinstance(m, dict) else m.id,
                            "score": m["score"] if isinstance(m, dict) else m.score,
                            "metadata": (m["metadata"] if isinstance(m, dict) else m.metadata) or {},
                        }
                        for m in matches
                    ]
            except Exception as e:
                logger.warning(f"Pinecone query failed, using local fallback: {e}")

        # Local cosine-similarity fallback
        ns_store = self._local_store.get(namespace, {})
        scored = []
        for vid, item in ns_store.items():
            score = _cosine_similarity(query_vector, item.get("values", []))
            scored.append({"id": vid, "score": score, "metadata": item.get("metadata", {})})
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]
