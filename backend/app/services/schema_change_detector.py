import logging
from typing import List, Dict, Tuple
from app.schemas.schema_document import SchemaDocument

logger = logging.getLogger("copilot.services.change_detector")

class SchemaChangeDetector:
    """Detects incremental changes in the schema to avoid full reindexing."""
    
    @staticmethod
    def detect_changes(
        current_docs: List[SchemaDocument], 
        new_docs: List[SchemaDocument]
    ) -> Tuple[List[SchemaDocument], List[str]]:
        """Returns docs to index and table names to delete."""
        logger.info("Detecting schema changes")
        
        current_map = {d.table_name: d.hash_fingerprint for d in current_docs}
        
        to_index = []
        for doc in new_docs:
            if doc.table_name not in current_map or current_map[doc.table_name] != doc.hash_fingerprint:
                to_index.append(doc)
                
        new_names = {d.table_name for d in new_docs}
        to_delete = [name for name in current_map.keys() if name not in new_names]
        
        logger.info(f"Found {len(to_index)} updates and {len(to_delete)} deletions.")
        return to_index, to_delete
