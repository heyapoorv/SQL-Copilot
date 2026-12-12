import asyncio
import datetime
import decimal
import json
import logging
import time
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse
from bson import ObjectId
from pymongo import MongoClient, ReadPreference

from app.connectors.base import BaseConnector
from app.core.security import sanitize_connection_error

logger = logging.getLogger("copilot.connectors.mongo")

SAFE_MONGO_STAGES: Set[str] = {
    "$match",
    "$group",
    "$project",
    "$sort",
    "$limit",
    "$skip",
    "$unwind",
    "$lookup",
    "$count",
    "$facet",
    "$addFields",
    "$set",
    "$unset",
    "$sortByCount",
}
SAFE_MONGO_WRITE_OPS: Set[str] = {
    "insertOne",
    "insertMany",
    "updateOne",
    "updateMany",
    "deleteOne",
    "deleteMany",
}
BLOCKED_MONGO_OPERATORS: Set[str] = {
    "$out",
    "$merge",
    "$where",
    "$function",
    "$accumulator",
}


def _mongo_serialize(val: Any) -> Any:
    if isinstance(val, ObjectId):
        return str(val)
    if isinstance(val, decimal.Decimal):
        return float(val)
    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
        return val.isoformat()
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    if isinstance(val, (list, dict)):
        return json.dumps(val, default=str)
    return val


def _encode_backup_doc(obj: Any) -> Any:
    if isinstance(obj, ObjectId):
        return {"__bson_oid__": str(obj)}
    if isinstance(obj, datetime.datetime):
        return {"__bson_dt__": obj.isoformat()}
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _encode_backup_doc(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_encode_backup_doc(v) for v in obj]
    return obj


def _decode_backup_doc(obj: Any) -> Any:
    if isinstance(obj, dict):
        if list(obj.keys()) == ["__bson_oid__"]:
            return ObjectId(obj["__bson_oid__"])
        if list(obj.keys()) == ["__bson_dt__"]:
            return datetime.datetime.fromisoformat(obj["__bson_dt__"])
        return {k: _decode_backup_doc(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode_backup_doc(v) for v in obj]
    return obj


def _flatten_doc(doc: Dict[str, Any], prefix: str = "", max_depth: int = 2) -> Dict[str, Any]:
    flat: Dict[str, Any] = {}
    for k, v in doc.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict) and max_depth > 0 and v:
            flat.update(_flatten_doc(v, prefix=key, max_depth=max_depth - 1))
        else:
            flat[key] = _mongo_serialize(v)
    return flat


def _inspect_value_type(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, int):
        return "integer"
    if isinstance(val, float):
        return "number"
    if isinstance(val, ObjectId):
        return "objectId"
    if isinstance(val, datetime.datetime):
        return "datetime"
    if isinstance(val, list):
        return "array"
    if isinstance(val, dict):
        return "object"
    return "string"


def _scan_mongo_operators(node: Any, errors: List[str]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            if k in BLOCKED_MONGO_OPERATORS:
                errors.append(f"Disallowed MongoDB operator '{k}'.")
            if k == "$lookup" and isinstance(v, dict) and isinstance(v.get("pipeline"), list):
                _validate_pipeline_stages(v["pipeline"], errors)
            elif k == "$facet" and isinstance(v, dict):
                for sub_pipe in v.values():
                    if isinstance(sub_pipe, list):
                        _validate_pipeline_stages(sub_pipe, errors)
            else:
                _scan_mongo_operators(v, errors)
    elif isinstance(node, list):
        for item in node:
            _scan_mongo_operators(item, errors)


def _validate_pipeline_stages(pipeline: List[Any], errors: List[str]) -> None:
    for stage in pipeline:
        if not isinstance(stage, dict) or len(stage) != 1:
            errors.append("Each MongoDB pipeline stage must be a single-key JSON object.")
            return
        stage_name = next(iter(stage.keys()))
        if stage_name in BLOCKED_MONGO_OPERATORS or stage_name not in SAFE_MONGO_STAGES:
            errors.append(f"Disallowed MongoDB aggregation stage '{stage_name}'.")
            return
        _scan_mongo_operators(stage[stage_name], errors)


class MongoConnector(BaseConnector):
    """Connector for MongoDB supporting read-only aggregations and HITL CRUD writes + rollback."""

    dialect: str = "mongodb"

    def __init__(self, connection_url: str):
        self.connection_url = connection_url
        parsed = urlparse(connection_url)
        db_name = parsed.path.lstrip("/").split("?")[0]
        self.db_name = db_name or "test"

    def _client(self, timeout_ms: int = 5000, read_only: bool = True) -> MongoClient:
        kwargs: Dict[str, Any] = {
            "serverSelectionTimeoutMS": timeout_ms,
            "connectTimeoutMS": timeout_ms,
        }
        if read_only:
            kwargs["read_preference"] = ReadPreference.SECONDARY_PREFERRED
        return MongoClient(self.connection_url, **kwargs)

    async def test_connection(self) -> Dict[str, Any]:
        def _test():
            client = self._client(timeout_ms=4000)
            try:
                client.admin.command("ping")
                return {"ok": True, "dialect": "mongodb"}
            finally:
                client.close()

        try:
            return await asyncio.to_thread(_test)
        except Exception as exc:
            return {"ok": False, "error": sanitize_connection_error(exc)}

    async def inspect_schema(
        self,
        schema: Optional[str] = None,
        include_samples: bool = True,
    ) -> Dict[str, Any]:
        def _inspect():
            client = self._client()
            try:
                db = client[schema or self.db_name]
                coll_names = [
                    c for c in db.list_collection_names() if not c.startswith("system.")
                ][:40]
                metadata: Dict[str, Any] = {}

                for cname in coll_names:
                    docs = list(db[cname].aggregate([{"$sample": {"size": 50}}]))
                    field_types: Dict[str, Set[str]] = {}
                    field_samples: Dict[str, List[str]] = {}

                    for doc in docs:
                        flat = _flatten_doc(doc, max_depth=2)
                        for f_name, f_val in flat.items():
                            orig = doc.get(f_name) if "." not in f_name else f_val
                            t_label = _inspect_value_type(orig)
                            field_types.setdefault(f_name, set()).add(t_label)
                            if (
                                include_samples
                                and f_val is not None
                                and t_label in ("string", "integer", "boolean")
                            ):
                                s_list = field_samples.setdefault(f_name, [])
                                s_str = str(f_val)[:60]
                                if s_str not in s_list and len(s_list) < 5:
                                    s_list.append(s_str)

                    columns = []
                    for fname, types in sorted(field_types.items()):
                        entry: Dict[str, Any] = {
                            "name": fname,
                            "type": "|".join(sorted(types)),
                        }
                        if fname in field_samples:
                            entry["samples"] = field_samples[fname]
                        columns.append(entry)

                    metadata[cname] = {
                        "name": cname,
                        "schema": db.name,
                        "columns": columns,
                        "primary_keys": ["_id"] if "_id" in field_types else [],
                        "foreign_keys": [],
                    }
                return metadata
            finally:
                client.close()

        return await asyncio.to_thread(_inspect)

    def validate(
        self,
        query: str,
        valid_schema: Optional[Dict[str, List[str]]] = None,
        strict_mode: bool = True,
        allow_writes: bool = False,
    ) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "valid": True,
            "status": "SAFE",
            "errors": [],
            "warnings": [],
            "tables_used": [],
            "columns_used": [],
            "query_type": "AGGREGATE",
            "dialect": "mongodb",
            "requires_confirmation": False,
            "missing_where": False,
            "target_table": None,
        }
        try:
            spec = json.loads(query)
        except Exception as exc:
            result["valid"] = False
            result["status"] = "UNSAFE"
            result["errors"].append(f"MongoDB query must be valid JSON MQL spec: {exc}")
            return result

        if not isinstance(spec, dict):
            result["valid"] = False
            result["status"] = "UNSAFE"
            result["errors"].append("MongoDB query must be a JSON object with 'collection'.")
            return result

        collection = spec.get("collection")
        if not isinstance(collection, str) or not collection.strip():
            result["valid"] = False
            result["status"] = "UNSAFE"
            result["errors"].append("Missing 'collection' name in MongoDB query.")
            return result

        result["tables_used"] = [collection]
        result["target_table"] = collection

        if valid_schema and strict_mode and collection not in valid_schema:
            result["valid"] = False
            result["status"] = "UNSAFE"
            result["errors"].append(f"Collection '{collection}' does not exist.")
            return result

        op = spec.get("operation")
        if op:
            if not allow_writes:
                result["valid"] = False
                result["status"] = "UNSAFE"
                result["errors"].append(f"Write operation '{op}' is disallowed in read-only mode.")
                return result
            if op not in SAFE_MONGO_WRITE_OPS:
                result["valid"] = False
                result["status"] = "UNSAFE"
                result["errors"].append(f"Disallowed MongoDB write operation '{op}'.")
                return result

            errors: List[str] = []
            _scan_mongo_operators(spec, errors)
            if errors:
                result["valid"] = False
                result["status"] = "UNSAFE"
                result["errors"].extend(errors)
                return result

            result["requires_confirmation"] = True
            if op.startswith("insert"):
                result["query_type"] = "MONGO_INSERT"
                if op == "insertOne" and not isinstance(spec.get("document"), dict):
                    result["valid"] = False
                    result["status"] = "UNSAFE"
                    result["errors"].append("'insertOne' requires a 'document' JSON object.")
                if op == "insertMany" and not isinstance(spec.get("documents"), list):
                    result["valid"] = False
                    result["status"] = "UNSAFE"
                    result["errors"].append("'insertMany' requires a 'documents' JSON array.")
            elif op.startswith("update"):
                result["query_type"] = "MONGO_UPDATE"
                flt = spec.get("filter")
                upd = spec.get("update")
                if not isinstance(flt, dict) or not isinstance(upd, dict):
                    result["valid"] = False
                    result["status"] = "UNSAFE"
                    result["errors"].append(f"'{op}' requires 'filter' and 'update' JSON objects.")
                elif op == "updateMany" and not flt:
                    result["missing_where"] = True
                    result["warnings"].append("Empty filter on updateMany will modify ALL documents.")
            elif op.startswith("delete"):
                result["query_type"] = "MONGO_DELETE"
                flt = spec.get("filter")
                if not isinstance(flt, dict):
                    result["valid"] = False
                    result["status"] = "UNSAFE"
                    result["errors"].append(f"'{op}' requires a 'filter' JSON object.")
                elif op == "deleteMany" and not flt:
                    result["missing_where"] = True
                    result["warnings"].append("Empty filter on deleteMany will delete ALL documents.")
            return result

        # Aggregation pipeline validation
        pipeline = spec.get("pipeline", [])
        if not isinstance(pipeline, list):
            result["valid"] = False
            result["status"] = "UNSAFE"
            result["errors"].append("'pipeline' must be a JSON array of aggregation stages.")
            return result

        errors = []
        _validate_pipeline_stages(pipeline, errors)
        if errors:
            result["valid"] = False
            result["status"] = "UNSAFE"
            result["errors"].extend(errors)

        if not any(isinstance(s, dict) and "$limit" in s for s in pipeline):
            result["warnings"].append("Missing $limit stage; default row cap will be applied.")
        return result

    async def execute(
        self,
        query: str,
        timeout: int = 15,
        max_rows: int = 100,
    ) -> Dict[str, Any]:
        check = self.validate(query, valid_schema=None, strict_mode=False, allow_writes=False)
        if not check["valid"]:
            raise ValueError("; ".join(check["errors"]))

        spec = json.loads(query)
        collection = spec["collection"]
        pipeline = list(spec.get("pipeline") or [])
        if not any(isinstance(s, dict) and "$limit" in s for s in pipeline):
            pipeline.append({"$limit": max_rows})

        def _exec():
            start = time.time()
            client = self._client(timeout_ms=timeout * 1000, read_only=True)
            try:
                db = client[self.db_name]
                docs = list(db[collection].aggregate(pipeline, maxTimeMS=timeout * 1000))[:max_rows]
                flat_rows = [_flatten_doc(d) for d in docs]
                col_set: List[str] = []
                seen = set()
                for row in flat_rows:
                    for k in row.keys():
                        if k not in seen:
                            seen.add(k)
                            col_set.append(k)
                normalized_rows = [{c: row.get(c) for c in col_set} for row in flat_rows]
                duration = time.time() - start
                return {
                    "columns": col_set,
                    "rows": normalized_rows,
                    "metadata": {
                        "execution_time_seconds": round(duration, 4),
                        "row_count": len(normalized_rows),
                        "truncated": len(normalized_rows) >= max_rows,
                        "limit_applied": max_rows,
                    },
                }
            finally:
                client.close()

        return await asyncio.to_thread(_exec)

    async def preview_write(self, query: str, timeout: int = 15) -> Dict[str, Any]:
        spec = json.loads(query)
        op = spec.get("operation", "")
        collection = spec.get("collection", "")
        flt = spec.get("filter") if isinstance(spec.get("filter"), dict) else {}

        if op == "insertOne":
            est = 1
        elif op == "insertMany":
            est = len(spec.get("documents") or [])
        else:
            def _count():
                client = self._client(timeout_ms=min(timeout, 5) * 1000, read_only=True)
                try:
                    cnt = client[self.db_name][collection].count_documents(flt, maxTimeMS=4000)
                    return 1 if op.endswith("One") and cnt > 0 else cnt
                finally:
                    client.close()

            try:
                est = await asyncio.to_thread(_count)
            except Exception:
                est = None

        q_type = (
            "MONGO_INSERT"
            if op.startswith("insert")
            else "MONGO_UPDATE"
            if op.startswith("update")
            else "MONGO_DELETE"
        )
        return {
            "estimated_rows": est,
            "target_table": collection,
            "operation_type": q_type,
            "missing_where": op in ("updateMany", "deleteMany") and not flt,
        }

    async def execute_write(
        self,
        query: str,
        timeout: int = 15,
        capture_backup: bool = True,
    ) -> Dict[str, Any]:
        check = self.validate(query, valid_schema=None, strict_mode=False, allow_writes=True)
        if not check["valid"]:
            raise ValueError("; ".join(check["errors"]) or "Unsafe MongoDB write rejected.")

        spec = json.loads(query)
        collection = spec["collection"]
        op = spec["operation"]

        def _exec_write():
            start = time.time()
            client = self._client(timeout_ms=timeout * 1000, read_only=False)
            backup_rows: List[Dict[str, Any]] = []
            try:
                coll = client[self.db_name][collection]
                if op == "insertOne":
                    res = coll.insert_one(dict(spec["document"]))
                    affected = 1
                    backup_rows = [{"_id": _encode_backup_doc(res.inserted_id)}]
                    op_type = "MONGO_INSERT"
                elif op == "insertMany":
                    docs = [dict(d) for d in spec["documents"]]
                    res = coll.insert_many(docs)
                    affected = len(res.inserted_ids)
                    backup_rows = [{"_id": _encode_backup_doc(oid)} for oid in res.inserted_ids]
                    op_type = "MONGO_INSERT"
                elif op in ("updateOne", "updateMany"):
                    flt = spec["filter"]
                    if capture_backup:
                        lim = 1 if op == "updateOne" else 500
                        backup_rows = [_encode_backup_doc(d) for d in coll.find(flt).limit(lim)]
                    res = (
                        coll.update_one(flt, spec["update"])
                        if op == "updateOne"
                        else coll.update_many(flt, spec["update"])
                    )
                    affected = int(res.modified_count)
                    op_type = "MONGO_UPDATE"
                elif op in ("deleteOne", "deleteMany"):
                    flt = spec["filter"]
                    if capture_backup:
                        lim = 1 if op == "deleteOne" else 500
                        backup_rows = [_encode_backup_doc(d) for d in coll.find(flt).limit(lim)]
                    res = (
                        coll.delete_one(flt)
                        if op == "deleteOne"
                        else coll.delete_many(flt)
                    )
                    affected = int(res.deleted_count)
                    op_type = "MONGO_DELETE"
                else:
                    raise ValueError(f"Unsupported MongoDB operation '{op}'.")

                return {
                    "affected_rows": affected,
                    "operation_type": op_type,
                    "target_table": collection,
                    "primary_keys": ["_id"],
                    "backup_rows": backup_rows,
                    "execution_time_seconds": round(time.time() - start, 4),
                }
            finally:
                client.close()

        return await asyncio.to_thread(_exec_write)

    async def rollback_write(
        self,
        operation_type: str,
        target_table: str,
        backup_rows: List[Dict[str, Any]],
        primary_keys: List[str],
        timeout: int = 15,
    ) -> Dict[str, Any]:
        if not backup_rows or not target_table:
            raise ValueError("No backup snapshot available to roll back.")

        def _rb():
            client = self._client(timeout_ms=timeout * 1000, read_only=False)
            restored = 0
            try:
                coll = client[self.db_name][target_table]
                decoded = [_decode_backup_doc(d) for d in backup_rows]
                if operation_type == "MONGO_DELETE":
                    res = coll.insert_many(decoded)
                    restored = len(res.inserted_ids)
                elif operation_type == "MONGO_UPDATE":
                    for doc in decoded:
                        res = coll.replace_one({"_id": doc["_id"]}, doc, upsert=True)
                        restored += int(res.modified_count or res.upserted_id is not None)
                elif operation_type == "MONGO_INSERT":
                    oids = [d["_id"] for d in decoded if "_id" in d]
                    res = coll.delete_many({"_id": {"$in": oids}})
                    restored = int(res.deleted_count)
                else:
                    raise ValueError(f"Unsupported MongoDB rollback type '{operation_type}'.")
                return {"restored_rows": restored}
            finally:
                client.close()

        return await asyncio.to_thread(_rb)

    async def get_sample_data(
        self,
        table_name: str,
        limit: int = 50,
        schema_name: Optional[str] = None,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        spec = json.dumps({"collection": table_name, "pipeline": [{"$limit": int(limit)}]})
        return await self.execute(spec, timeout=timeout, max_rows=limit)
