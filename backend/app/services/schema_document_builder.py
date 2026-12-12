from typing import Dict, Any
import hashlib
from app.schemas.schema_document import SchemaDocument


class SchemaDocumentBuilder:
    """Converts raw DB metadata into semantic documents using deterministic templates."""

    @staticmethod
    def build(table_metadata: Dict[str, Any], db_name: str = "default") -> SchemaDocument:
        table_name = table_metadata["name"]
        cols = table_metadata.get("columns", [])
        pks = table_metadata.get("primary_keys", [])
        fks = table_metadata.get("foreign_keys", [])

        col_lines = []
        normalized_cols = []
        for c in cols:
            samples = c.get("samples")
            sample_suffix = f" [samples: {', '.join(str(s) for s in samples[:5])}]" if samples else ""
            col_lines.append(f"- {c['name']} ({c['type']}){sample_suffix}")
            normalized_cols.append({"name": str(c["name"]), "type": str(c["type"])})

        col_str = "\n".join(col_lines)
        fk_str = "\n".join([f"- {fk['column']} -> {fk['target']}" for fk in fks])

        summary = (
            f"Table: {table_name}\n"
            f"Columns:\n{col_str}\n"
            f"Relationships:\n{fk_str if fks else 'None'}\n"
        )

        fingerprint = hashlib.md5(summary.encode()).hexdigest()

        return SchemaDocument(
            table_name=table_name,
            schema_name=table_metadata.get("schema", "public"),
            database_name=db_name,
            description=f"Schema data for {table_name}",
            columns=normalized_cols,
            primary_key=pks,
            foreign_keys=fks,
            relationships=[],
            indexes=[],
            semantic_summary=summary,
            hash_fingerprint=fingerprint,
        )
