import json
import logging
from typing import Any, Dict, List, Optional
from app.tools.embedding_provider import EmbeddingProvider
from app.tools.pinecone_client import PineconeClient

logger = logging.getLogger("copilot.agents.retriever")


class RetrieverAgent:
    """Semantic schema retrieval agent enriched with full column and FK metadata."""

    def __init__(self):
        self.pinecone = PineconeClient()
        self.embedder = EmbeddingProvider()
        self.top_k = 5

    async def retrieve_schema(
        self,
        question: str,
        namespace: str = "conn_default",
        schema_context: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        full_schema: Dict[str, Any] = {}
        if schema_context:
            try:
                parsed = json.loads(schema_context)
                if isinstance(parsed, dict):
                    full_schema = parsed
            except Exception as e:
                logger.warning(f"Failed to parse schema_context in retriever: {e}")

        logger.info(f"Generating embedding for retrieval (namespace={namespace}).")
        query_vector = await self.embedder.embed_text(question)
        results = await self.pinecone.query(namespace, query_vector, top_k=self.top_k)

        extracted: List[Dict[str, Any]] = []
        for res in results:
            metadata = res.get("metadata", {})
            table_name = metadata.get("table_name") or res.get("id")
            if not table_name:
                continue
            table_meta = full_schema.get(table_name, {})
            extracted.append(
                {
                    "table": table_name,
                    "schema": metadata.get("schema_name") or table_meta.get("schema", "public"),
                    "columns": table_meta.get("columns") or metadata.get("columns", []),
                    "primary_keys": table_meta.get("primary_keys", []),
                    "foreign_keys": table_meta.get("foreign_keys", []),
                    "score": res.get("score", 0.0),
                }
            )

        # If vector store is empty, fall back to full inspected schema (never hardcoded mock tables)
        if not extracted and full_schema:
            q_terms = set(question.lower().split())
            for table_name, meta in full_schema.items():
                col_names = [
                    c["name"] if isinstance(c, dict) else str(c)
                    for c in meta.get("columns", [])
                ]
                overlap = len(q_terms & ({table_name.lower()} | {c.lower() for c in col_names}))
                extracted.append(
                    {
                        "table": table_name,
                        "schema": meta.get("schema", "public"),
                        "columns": meta.get("columns", []),
                        "primary_keys": meta.get("primary_keys", []),
                        "foreign_keys": meta.get("foreign_keys", []),
                        "score": float(overlap),
                    }
                )
            extracted.sort(key=lambda x: x["score"], reverse=True)
            extracted = extracted[: self.top_k]

        logger.info(f"Retrieved {len(extracted)} schema chunks.")
        return extracted
