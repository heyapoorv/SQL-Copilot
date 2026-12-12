from pydantic import BaseModel
from typing import List, Dict, Any

class IndexingStatus(BaseModel):
    status: str
    tables_indexed: int
    tables_updated: int
    tables_skipped: int
    total_documents: int
    schema_version: str
    duration_seconds: float
    errors: List[str] = []
