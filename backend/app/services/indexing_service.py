import logging
import time
from typing import Any, Dict, List, Optional
from sqlalchemy import delete, select
from app.schemas.indexing_response import IndexingStatus
from app.schemas.schema_document import SchemaDocument
from app.services.schema_change_detector import SchemaChangeDetector
from app.services.schema_document_builder import SchemaDocumentBuilder
from app.tools.embedding_provider import EmbeddingProvider
from app.tools.pinecone_client import PineconeClient
from app.tools.postgres import AsyncSessionLocal
from app.tools.postgres_inspector import PostgresInspector

logger = logging.getLogger("copilot.services.indexer")


class IndexingService:
    def __init__(self):
        self.inspector = PostgresInspector()
        self.embedder = EmbeddingProvider()
        self.pinecone = PineconeClient()
        self.doc_builder = SchemaDocumentBuilder()
        self.change_detector = SchemaChangeDetector()

    @staticmethod
    def _namespace(connection_id: Optional[str] = None, tenant_id: str = "default") -> str:
        return f"tenant_{tenant_id}__conn_{connection_id or 'default'}"

    async def _load_snapshots(self, connection_id: str, tenant_id: str = "default") -> List[SchemaDocument]:
        try:
            from app.models.entities import SchemaSnapshot

            async with AsyncSessionLocal() as session:
                rows = (
                    await session.execute(
                        select(SchemaSnapshot).where(
                            SchemaSnapshot.tenant_id == tenant_id,
                            SchemaSnapshot.connection_id == connection_id,
                        )
                    )
                ).scalars().all()
                return [
                    SchemaDocument(
                        table_name=r.table_name,
                        schema_name=r.schema_name,
                        database_name=connection_id,
                        description=f"Schema data for {r.table_name}",
                        columns=r.columns_json or [],
                        primary_key=[],
                        foreign_keys=[],
                        relationships=[],
                        indexes=[],
                        semantic_summary=r.semantic_summary,
                        hash_fingerprint=r.hash_fingerprint,
                    )
                    for r in rows
                ]
        except Exception as e:
            logger.debug(f"Could not load snapshots from DB: {e}")
            return []

    async def _save_snapshots(
        self,
        connection_id: str,
        new_docs: List[SchemaDocument],
        docs_to_delete: List[str],
        tenant_id: str = "default",
    ):
        try:
            from app.models.entities import SchemaSnapshot

            async with AsyncSessionLocal() as session:
                async with session.begin():
                    if docs_to_delete:
                        await session.execute(
                            delete(SchemaSnapshot).where(
                                SchemaSnapshot.tenant_id == tenant_id,
                                SchemaSnapshot.connection_id == connection_id,
                                SchemaSnapshot.table_name.in_(docs_to_delete),
                            )
                        )
                    existing_rows = (
                        await session.execute(
                            select(SchemaSnapshot).where(
                                SchemaSnapshot.tenant_id == tenant_id,
                                SchemaSnapshot.connection_id == connection_id,
                            )
                        )
                    ).scalars().all()
                    existing_map = {r.table_name: r for r in existing_rows}

                    for doc in new_docs:
                        if doc.table_name in existing_map:
                            row = existing_map[doc.table_name]
                            row.hash_fingerprint = doc.hash_fingerprint
                            row.columns_json = doc.columns
                            row.semantic_summary = doc.semantic_summary
                            row.schema_name = doc.schema_name
                        else:
                            session.add(
                                SchemaSnapshot(
                                    tenant_id=tenant_id,
                                    connection_id=connection_id,
                                    table_name=doc.table_name,
                                    schema_name=doc.schema_name,
                                    hash_fingerprint=doc.hash_fingerprint,
                                    columns_json=doc.columns,
                                    semantic_summary=doc.semantic_summary,
                                )
                            )
        except Exception as e:
            logger.debug(f"Could not persist snapshots to DB: {e}")

    async def run_indexing_pipeline(
        self, connection_id: Optional[str] = None, tenant_id: str = "default"
    ) -> IndexingStatus:
        start_time = time.time()
        cid = connection_id or "default"
        namespace = self._namespace(cid, tenant_id=tenant_id)
        logger.info(f"Starting Schema Indexing Pipeline for connection '{cid}' (tenant='{tenant_id}')")

        try:
            raw_metadata = await self.inspector.inspect_schema(connection_id=cid, tenant_id=tenant_id)
            new_docs = [self.doc_builder.build(meta, db_name=cid) for meta in raw_metadata.values()]
            current_docs = await self._load_snapshots(cid, tenant_id=tenant_id)
            docs_to_index, docs_to_delete = self.change_detector.detect_changes(current_docs, new_docs)

            if docs_to_delete:
                await self.pinecone.delete_ids(namespace, docs_to_delete)

            if docs_to_index:
                texts = [doc.semantic_summary for doc in docs_to_index]
                embeddings = await self.embedder.embed_batch(texts)

                vectors = []
                for doc, emb in zip(docs_to_index, embeddings):
                    vectors.append(
                        {
                            "id": doc.table_name,
                            "values": emb,
                            "metadata": {
                                "table_name": doc.table_name,
                                "schema_name": doc.schema_name,
                                "database_name": doc.database_name,
                                "columns": [c["name"] for c in doc.columns],
                                "semantic_summary": doc.semantic_summary,
                                "schema_version": "v1",
                            },
                        }
                    )

                await self.pinecone.upsert_batch(namespace, vectors)

            await self._save_snapshots(cid, new_docs, docs_to_delete, tenant_id=tenant_id)

            duration = time.time() - start_time
            return IndexingStatus(
                status="success",
                tables_indexed=len(raw_metadata),
                tables_updated=len(docs_to_index),
                tables_skipped=max(0, len(raw_metadata) - len(docs_to_index)),
                total_documents=len(raw_metadata),
                schema_version="v1",
                duration_seconds=round(duration, 4),
            )

        except Exception as e:
            logger.exception("Indexing failed")
            return IndexingStatus(
                status="failed",
                tables_indexed=0,
                tables_updated=0,
                tables_skipped=0,
                total_documents=0,
                schema_version="error",
                duration_seconds=round(time.time() - start_time, 4),
                errors=[str(e)],
            )

    async def search_schema(
        self,
        query: str,
        connection_id: Optional[str] = None,
        top_k: int = 5,
        tenant_id: str = "default",
    ) -> List[Dict[str, Any]]:
        cid = connection_id or "default"
        namespace = self._namespace(cid, tenant_id=tenant_id)
        query_vector = await self.embedder.embed_text(query)
        results = await self.pinecone.query(namespace, query_vector, top_k=top_k)

        if results:
            return [
                {
                    "table": r["metadata"].get("table_name") or r.get("id"),
                    "schema": r["metadata"].get("schema_name", "public"),
                    "columns": r["metadata"].get("columns", []),
                    "score": round(float(r.get("score", 0.0)), 4),
                }
                for r in results
            ]

        # Fallback: inspect live schema and score lexically
        raw_metadata = await self.inspector.inspect_schema(connection_id=cid, tenant_id=tenant_id)
        q_terms = set(query.lower().split())
        ranked = []
        for table_name, meta in raw_metadata.items():
            cols = [c["name"] for c in meta.get("columns", [])]
            corpus = {table_name.lower(), *(c.lower() for c in cols)}
            overlap = len(q_terms & corpus)
            ranked.append(
                {
                    "table": table_name,
                    "schema": meta.get("schema", "public"),
                    "columns": cols,
                    "score": float(overlap),
                }
            )
        ranked.sort(key=lambda x: x["score"], reverse=True)
        return ranked[:top_k]
