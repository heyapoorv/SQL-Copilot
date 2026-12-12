from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from datetime import datetime

class SchemaDocument(BaseModel):
    table_name: str
    schema_name: str = "public"
    database_name: str
    description: str
    columns: List[Dict[str, str]]
    primary_key: List[str]
    foreign_keys: List[Dict[str, str]]
    relationships: List[str]
    indexes: List[str]
    semantic_summary: str
    hash_fingerprint: str
    indexed_at: datetime = Field(default_factory=datetime.utcnow)
