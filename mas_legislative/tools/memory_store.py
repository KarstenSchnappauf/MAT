import os
import json
import hashlib
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from qdrant_client import models as grpc

# Reuse project facilities
from mas_legislative.config import (
    QDRANT_HOST,
    QDRANT_PORT,
    ENABLE_MEMORY_SEMANTIC,
    ENABLE_MEMORY_EPISODIC,
    ENABLE_MEMORY_PROCEDURAL,
    SEMANTIC_MEMORY_COLLECTION,
    EPISODIC_MEMORY_COLLECTION,
)
from mas_legislative.utils.logger import logger


def _sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    from datetime import datetime
    return datetime.now().isoformat()


def _safe_json(obj: Any) -> Any:
    try:
        json.dumps(obj)
        return obj
    except Exception:
        try:
            return json.loads(json.dumps(obj, default=str))
        except Exception:
            return str(obj)


def _uuid5(text: str) -> str:
    """Return a deterministic UUID5 for a given text.

    Qdrant point IDs must be unsigned integers or UUIDs. We previously used
    SHA1 hex strings which are rejected by Qdrant HTTP API. Using UUID5 keeps
    determinism while conforming to the accepted ID schema.
    """
    try:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, text))
    except Exception:
        # Fallback to random UUID to avoid write failure; still valid for Qdrant
        return str(uuid.uuid4())


@dataclass
class _VectorNames:
    dense: Optional[str]
    sparse: Optional[str]


class _QdrantVectorsHelper:
    """Resolve vector names per collection and build vector payloads."""

    def __init__(self, client: QdrantClient) -> None:
        self.client = client
        self._cache: Dict[str, _VectorNames] = {}

    def vector_names(self, collection: str) -> _VectorNames:
        if collection in self._cache:
            return self._cache[collection]
        try:
            info = self.client.get_collection(collection)
            # Heuristic: extract vector names from config.params.vectors
            dense_name: Optional[str] = None
            sparse_name: Optional[str] = None
            cfg = getattr(getattr(info, "config", None), "params", None)
            vectors_cfg = getattr(cfg, "vectors", None)

            def _pick_names(keys: List[Any]) -> Tuple[Optional[str], Optional[str]]:
                dn: Optional[str] = None
                sn: Optional[str] = None
                # Prefer explicit conventional names if present
                if "dense_1" in keys:
                    dn = "dense_1"
                if "sparse_1" in keys:
                    sn = "sparse_1"
                for name in keys:
                    if name is None:
                        continue
                    n = str(name)
                    # Identify sparse vectors
                    if sn is None and (n.lower().startswith("sparse") or n.lower() == "lexical"):
                        sn = n
                    # Identify dense vectors (non-sparse)
                    if dn is None and not (n.lower().startswith("sparse") or n.lower() == "lexical"):
                        dn = n
                return dn, sn

            keys: List[Any] = []
            if isinstance(vectors_cfg, dict):
                keys = list(vectors_cfg.keys())
            elif hasattr(vectors_cfg, "vectors") and isinstance(getattr(vectors_cfg, "vectors"), dict):
                keys = list(getattr(vectors_cfg, "vectors").keys())

            if keys:
                dn, sn = _pick_names(keys)
                dense_name = dn
                sparse_name = sn

            # As a final fallback, assume common names used by our collections
            # Memory collections use explicit numbered names
            cname = (collection or "").lower()
            if dense_name is None:
                if "episodic" in cname:
                    dense_name = "dense_2"
                elif "semantic" in cname:
                    dense_name = "dense_1"
                else:
                    dense_name = ""
            if sparse_name is None:
                if "episodic" in cname:
                    sparse_name = "sparse_2"
                elif "semantic" in cname:
                    sparse_name = "sparse_1"
                else:
                    # default for legacy collections
                    sparse_name = "lexical"
            self._cache[collection] = _VectorNames(dense=dense_name, sparse=sparse_name)
            return self._cache[collection]
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "get_collection_vectors", "collection": collection})
            # Fallback to conventional names
            vn = _VectorNames(dense="", sparse="lexical")
            self._cache[collection] = vn
            return vn

    def build_vectors(self, collection: str, text: str) -> Dict[str, Any]:
        names = self.vector_names(collection)
        # Lazy import to avoid circular dependency with retrieval module
        from mas_legislative.tools import retrieval as retr
        dense = retr.embed_text(text)
        sp = retr.sparse_vector(text)
        vectors: Dict[str, Any] = {}
        if names.dense is None or names.dense == "":
            # unnamed dense vector slot
            vectors[""] = dense
        else:
            vectors[names.dense] = dense
        if sp and names.sparse:
            # Qdrant expects SparseVector indices/values — we convert via models.SparseVector
            # The project uses a stable hashing to indices in retrieval; reuse same mapping
            # We must reconstruct indices/values pair to match any existing sparse configuration
            try:
                # create indices/values deterministically from token hash to allow search later
                index_to_weight: Dict[int, float] = {}
                for token, weight in sorted(sp.items(), key=lambda kv: kv[1], reverse=True)[:256]:
                    idx = abs(hash((names.sparse, token))) % 1_000_000
                    index_to_weight[idx] = float(index_to_weight.get(idx, 0.0) + float(weight))
                indices = sorted(index_to_weight.keys())
                values = [float(index_to_weight[i]) for i in indices]
                vectors[names.sparse] = rest.SparseVector(indices=indices, values=values)
            except Exception:
                pass
        return vectors


class SemanticMemory:
    def __init__(self, client: QdrantClient, helper: _QdrantVectorsHelper, collection: str) -> None:
        self.client = client
        self.helper = helper
        self.collection = collection

    def upsert(self, *, mtype: str, key: str, value: str = "", tags: Optional[List[str]] = None,
               agent: str = "", score_hint: Optional[float] = None, extra: Optional[Dict[str, Any]] = None) -> str:
        if not ENABLE_MEMORY_SEMANTIC:
            return ""
        tags = tags or []
        extra = extra or {}
        # Ensure value is JSON-safe in payload while keeping short text for vector fields
        safe_value = _safe_json(value)
        # Build compact text used for vectors (do not embed huge JSON blobs)
        if isinstance(safe_value, (dict, list)):
            # Derive a short signature from keys/types to seed vectors deterministically
            try:
                if isinstance(safe_value, dict):
                    sig = ",".join(sorted(list(safe_value.keys())[:12]))
                else:
                    sig = f"len={len(safe_value)},type={type(safe_value[0]).__name__ if safe_value else 'empty'}"
            except Exception:
                sig = "obj"
            text = f"{mtype} | {key} | {sig} | {' '.join(tags)}"
        else:
            text = f"{mtype} | {key} | {str(safe_value)[:240]} | {' '.join(tags)}"
        vectors = self.helper.build_vectors(self.collection, text)
        pid = _uuid5(f"{mtype}|{key}|{value}|{','.join(sorted(tags))}")
        payload = {
            "type": mtype,
            "key": key,
            "value": safe_value,
            "tags": tags,
            "agent": agent,
            "score_hint": score_hint,
            "created_at": _now_iso(),
            **_safe_json(extra),
        }
        try:
            self.client.upsert(
                collection_name=self.collection,
                points=[rest.PointStruct(id=pid, vector=vectors, payload=payload)],
                wait=True,
            )
            logger.log_agent_progress("MEMORY", "semantic_upsert", f"{mtype}:{key}")
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "semantic_upsert", "collection": self.collection})
        return pid

    def search(self, query: str, *, limit: int = 10, mtype: Optional[str] = None, filter_tags: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        if not ENABLE_MEMORY_SEMANTIC:
            return []
        try:
            names = self.helper.vector_names(self.collection)
            vectors = self.helper.build_vectors(self.collection, query)
            prefetch: List[Any] = []
            if names.sparse and names.sparse in vectors:
                sv = vectors[names.sparse]
                # Convert REST SparseVector to gRPC SparseVector for query_points
                if isinstance(sv, rest.SparseVector):
                    sv = grpc.SparseVector(indices=list(sv.indices or []), values=list(sv.values or []))
                prefetch.append(grpc.Prefetch(query=sv, using=names.sparse, limit=limit * 2))
            # Dense
            dense_name = names.dense or ""
            dense_vec = vectors.get(dense_name, None) or vectors.get("", None)
            if dense_vec is not None:
                prefetch.append(grpc.Prefetch(query=dense_vec, using=(dense_name or ""), limit=limit * 2))

            qfilter: Optional[rest.Filter] = None
            must: List[Any] = []
            if mtype:
                must.append(rest.FieldCondition(key="type", match=rest.MatchValue(value=mtype)))
            if filter_tags:
                must.append(rest.FieldCondition(key="tags", match=rest.MatchAny(any=filter_tags)))
            if must:
                qfilter = rest.Filter(must=must)

            if prefetch:
                res = self.client.query_points(
                    collection_name=self.collection,
                    prefetch=prefetch,
                    query=grpc.FusionQuery(fusion=grpc.Fusion.RRF),
                    with_payload=True,
                    limit=limit,
                    query_filter=qfilter,
                )
                points = res.points
            else:
                # Dense-only via query_points with explicit vector name
                if dense_vec is None:
                    return []
                res = self.client.query_points(
                    collection_name=self.collection,
                    prefetch=[grpc.Prefetch(query=dense_vec, using=(dense_name or ""), limit=limit)],
                    query=grpc.FusionQuery(fusion=grpc.Fusion.RRF),
                    with_payload=True,
                    limit=limit,
                    query_filter=qfilter,
                )
                points = res.points
            out = []
            for p in points:
                out.append({
                    "id": str(getattr(p, "id", "")),
                    "score": float(getattr(p, "score", 0.0) or 0.0),
                    "payload": getattr(p, "payload", {}) or {},
                })
            return out
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "semantic_search", "collection": self.collection})
            return []


class EpisodicMemory:
    def __init__(self, client: QdrantClient, helper: _QdrantVectorsHelper, collection: str) -> None:
        self.client = client
        self.helper = helper
        self.collection = collection
        self.audit_path = os.path.expanduser("~/.mas/episodic_audit.jsonl")
        os.makedirs(os.path.dirname(self.audit_path), exist_ok=True)

    def _episode_text(self, record: Dict[str, Any], rfi: Dict[str, Any]) -> str:
        issue = ((record.get("finding", {}) or {}).get("issue") or "").strip()
        cits = (record.get("finding", {}) or {}).get("citations", []) or []
        cits_text = ", ".join([str(c) for c in cits][:6])
        sev = (record.get("finding", {}) or {}).get("severity", "")
        return f"{issue} | {sev} | {cits_text} | RFI={rfi.get('RFI', 0.0):.3f}"

    def upsert(self, *, record: Dict[str, Any], rfi_metrics: Dict[str, Any]) -> str:
        if not ENABLE_MEMORY_EPISODIC:
            return ""
        try:
            text = self._episode_text(record, rfi_metrics)
            pid = _uuid5(text + (record.get("meta", {}).get("index_version", "") or ""))
            vectors = self.helper.build_vectors(self.collection, text)
            payload = {
                "type": "episode",
                "rfi": _safe_json(rfi_metrics),
                "record_meta": _safe_json(record.get("meta", {})),
                "created_at": _now_iso(),
            }
            self.client.upsert(
                collection_name=self.collection,
                points=[rest.PointStruct(id=pid, vector=vectors, payload=payload)],
                wait=True,
            )
            # Append lightweight JSONL for auditability
            try:
                with open(self.audit_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": pid, "text": text, "rfi": payload["rfi"], "ts": payload["created_at"]}, ensure_ascii=False) + "\n")
            except Exception:
                pass
            logger.log_agent_progress("MEMORY", "episode_upsert", f"{pid}")
            return pid
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "episode_upsert"})
            return ""

    def search(self, query: str, *, limit: int = 8) -> List[Dict[str, Any]]:
        if not ENABLE_MEMORY_EPISODIC:
            return []
        try:
            names = self.helper.vector_names(self.collection)
            vectors = self.helper.build_vectors(self.collection, query)
            prefetch: List[Any] = []
            if names.sparse and names.sparse in vectors:
                sv = vectors[names.sparse]
                if isinstance(sv, rest.SparseVector):
                    sv = grpc.SparseVector(indices=list(sv.indices or []), values=list(sv.values or []))
                prefetch.append(grpc.Prefetch(query=sv, using=names.sparse, limit=limit * 2))
            dense_name = names.dense or ""
            dense_vec = vectors.get(dense_name, None) or vectors.get("", None)
            if dense_vec is not None:
                prefetch.append(grpc.Prefetch(query=dense_vec, using=(dense_name or ""), limit=limit * 2))
            if prefetch:
                res = self.client.query_points(
                    collection_name=self.collection,
                    prefetch=prefetch,
                    query=grpc.FusionQuery(fusion=grpc.Fusion.RRF),
                    with_payload=True,
                    limit=limit,
                )
                points = res.points
            else:
                if dense_vec is None:
                    return []
                res = self.client.query_points(
                    collection_name=self.collection,
                    prefetch=[grpc.Prefetch(query=dense_vec, using=(dense_name or ""), limit=limit)],
                    query=grpc.FusionQuery(fusion=grpc.Fusion.RRF),
                    with_payload=True,
                    limit=limit,
                )
                points = res.points
            return [
                {"id": str(getattr(p, "id", "")), "score": float(getattr(p, "score", 0.0) or 0.0), "payload": getattr(p, "payload", {}) or {}}
                for p in points
            ]
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "episode_search"})
            return []


class ProceduralMemory:
    def __init__(self, path: Optional[str] = None) -> None:
        default_path = os.path.expanduser("~/.mas/procedural_memory.json")
        self.path = path or os.getenv("MAS_PROCEDURAL_MEMORY_PATH", default_path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.exists(self.path):
            try:
                with open(self.path, "w", encoding="utf-8") as f:
                    json.dump({}, f)
            except Exception:
                pass

    def _load(self) -> Dict[str, Any]:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save(self, data: Dict[str, Any]) -> None:
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def get(self, key: str, default: Any = None) -> Any:
        return self._load().get(key, default)

    def set(self, key: str, value: Any) -> None:
        d = self._load()
        d[key] = value
        self._save(d)

    def get_prefix(self, prefix: str) -> Dict[str, Any]:
        d = self._load()
        return {k: v for k, v in d.items() if k.startswith(prefix)}


class MemoryStore:
    """Unified memory access for agents and graph.

    - Semantic: Qdrant collection with dense + sparse vectors
    - Episodic: Qdrant collection + JSONL audit
    - Procedural: FS-based lightweight KV
    """

    def __init__(self) -> None:
        # Try to connect to Qdrant, but gracefully degrade if not available
        self.client = None
        self.helper = None
        self._qdrant_available = False
        
        try:
            self.client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, timeout=5.0)
            # Test connection
            self.client.get_collections()
            self.helper = _QdrantVectorsHelper(self.client)
            self._qdrant_available = True
            logger.info("✅ Qdrant connection established")
        except Exception as e:
            logger.warning(f"⚠️ Qdrant not available ({e}), running in DEGRADED MODE (no semantic memory)")
            logger.warning("   → Start Docker and Qdrant for full functionality")
            # Set dummy client to None - methods will check _qdrant_available
            self.client = None
            self.helper = None

        # Skip collection resolution if Qdrant is not available
        if not self._qdrant_available:
            self.semantic_collection = None
            self.episodic_collection = None
            # Create no-op memory interfaces that won't crash
            self.semantic = None
            self.episodic = None  
            self.procedural = ProceduralMemory()  # File-based, always works
            return
        
        # Resolve collection names robustly (handle different hyphen characters)
        def _normalize_hyphens(s: str) -> str:
            if not isinstance(s, str):
                return str(s)
            # Map common unicode hyphens/dashes to ASCII '-'
            return s.replace("\u2011", "-").replace("\u2010", "-").replace("\u2013", "-").replace("\u2014", "-")

        def _resolve_existing_collection(name: str) -> str:
            try:
                self.client.get_collection(name)
                return name
            except Exception:
                try:
                    cols = self.client.get_collections().collections  # type: ignore[attr-defined]
                except Exception:
                    cols = []
                # Exact match after hyphen normalization
                want = _normalize_hyphens(name)
                for c in cols or []:
                    try:
                        cand = getattr(c, "name", "")
                        if _normalize_hyphens(cand) == want:
                            return cand
                    except Exception:
                        continue
                # Heuristic: prefix match on mas_legislative_Long* and Episodic*
                for c in cols or []:
                    cand = getattr(c, "name", "") or ""
                    if cand.lower().startswith("mas_legislative_long") and "semantic_memory" in cand.lower():
                        if "semantic" in name.lower():
                            return cand
                    if cand.lower().startswith("mas_legislative_episodic_memory") and "episodic" in name.lower():
                        return cand
                # Fallback to original
                return name

        resolved_semantic = _resolve_existing_collection(SEMANTIC_MEMORY_COLLECTION)
        resolved_episodic = _resolve_existing_collection(EPISODIC_MEMORY_COLLECTION)

        if resolved_semantic != SEMANTIC_MEMORY_COLLECTION:
            logger.log_agent_progress("MEMORY", "SEMANTIC_COLLECTION_RESOLVED", {"requested": SEMANTIC_MEMORY_COLLECTION, "using": resolved_semantic})
        if resolved_episodic != EPISODIC_MEMORY_COLLECTION:
            logger.log_agent_progress("MEMORY", "EPISODIC_COLLECTION_RESOLVED", {"requested": EPISODIC_MEMORY_COLLECTION, "using": resolved_episodic})

        self.semantic = SemanticMemory(self.client, self.helper, resolved_semantic)
        self.episodic = EpisodicMemory(self.client, self.helper, resolved_episodic)
        self.procedural = ProceduralMemory()
        # Infrastructure health check (Qdrant)
        try:
            info = self.client.get_collections()  # type: ignore[attr-defined]
            try:
                from mas_legislative.utils.logger import logger as _lg
                _lg.log_agent_progress("MEMORY", "QDRANT_HEALTH", {
                    "collections": len(getattr(info, "collections", []) or [])
                })
            except Exception:
                pass
        except Exception as e:
            try:
                from mas_legislative.utils.logger import logger as _lg
                _lg.log_error("MEMORY", e, {"action": "qdrant_health_check"})
            except Exception:
                pass

    # Convenience APIs tailored to our system
    def suggest_hints(self, text: str, *, limit: int = 8) -> Dict[str, Any]:
        """Return compact hints for prompts based on semantic memory.

        Emits keys:
        - canonical_sources: List[{token, canonical_uri}]
        - known_collisions: List[{left, right, principle}]
        - glossary_terms: List[str]
        - retrieval_priors: Dict[str, Any]
        """
        hints: Dict[str, Any] = {"canonical_sources": [], "known_collisions": [], "glossary_terms": [], "retrieval_priors": {}}
        if not ENABLE_MEMORY_SEMANTIC or not self._qdrant_available or not self.semantic:
            return hints
        try:
            # canonical citations
            for row in self.semantic.search(text, limit=limit, mtype="canonical_citation"):
                p = row.get("payload", {})
                token = p.get("key") or p.get("value")
                canon = (p.get("canonical_uri") or p.get("value") or "").strip()
                if token and canon:
                    hints["canonical_sources"].append({"token": token, "canonical_uri": canon})
            # collisions
            for row in self.semantic.search(text, limit=limit, mtype="known_collision_pair"):
                p = row.get("payload", {})
                left = p.get("left") or p.get("key")
                right = p.get("right") or p.get("value")
                principle = p.get("principle") or p.get("tags", [None])[0]
                if left and right:
                    hints["known_collisions"].append({"left": left, "right": right, "principle": principle})
            # glossary
            for row in self.semantic.search(text, limit=limit, mtype="term_glossary_entry"):
                p = row.get("payload", {})
                term = p.get("key") or p.get("value")
                if term:
                    hints["glossary_terms"].append(str(term))
            # retrieval priors
            for row in self.semantic.search(text, limit=4, mtype="retrieval_prior"):
                p = row.get("payload", {})
                qtype = (p.get("key") or "general").lower()
                val = p.get("value") or p.get("weights") or {}
                hints["retrieval_priors"][qtype] = val
            # Lightweight telemetry for memory hit
            try:
                from mas_legislative.utils.logger import logger as _lg
                hit = any([
                    bool(hints.get("canonical_sources")),
                    bool(hints.get("known_collisions")),
                    bool(hints.get("glossary_terms")),
                    bool(hints.get("retrieval_priors")),
                ])
                _lg.log_agent_progress("MEMORY", "suggest_hints", {
                    "hit": bool(hit),
                    "tokens": len(hints.get("glossary_terms", []) or []),
                    "canon": len(hints.get("canonical_sources", []) or []),
                    "collisions": len(hints.get("known_collisions", []) or []),
                    "priors": 1 if hints.get("retrieval_priors") else 0,
                })
            except Exception:
                pass
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "suggest_hints"})
        return hints

    def save_episode_from_record(self, record: Dict[str, Any], rfi_metrics: Dict[str, Any]) -> None:
        try:
            pid = self.episodic.upsert(record=record, rfi_metrics=rfi_metrics)
            try:
                from mas_legislative.utils.logger import logger as _lg
                _lg.log_agent_progress("MEMORY", "episode_write", {"ok": bool(pid)})
            except Exception:
                pass
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "save_episode"})

    def save_semantic_from_finding(self, finding: Dict[str, Any], *, agent: str = "") -> None:
        if not ENABLE_MEMORY_SEMANTIC:
            return
        try:
            # 1) canonical citations
            for c in (finding.get("citations") or []):
                if not c:
                    continue
                self.semantic.upsert(mtype="canonical_citation", key=str(c), value=finding.get("issue", ""), agent=agent)
            # 2) known collisions
            cd = finding.get("collision_data") or {}
            if isinstance(cd, dict):
                lefts = (cd.get("affected_norms") or [])[:1]
                rights = []
                # Try to derive a counterpart from citations or external refs
                rights = (finding.get("citations") or [])[:1]
                principle = (cd.get("applicable_principles") or [None])[0]
                if lefts and rights:
                    key = f"{lefts[0]}__{rights[0]}"
                    self.semantic.upsert(
                        mtype="known_collision_pair",
                        key=key,
                        value=finding.get("issue", ""),
                        tags=[str(principle) if principle else ""],
                        agent=agent,
                        extra={"left": lefts[0], "right": rights[0], "principle": principle},
                    )
            # 3) glossary terms (if provided)
            defs = finding.get("definitions") or {}
            for term in list(defs.keys())[:6]:
                self.semantic.upsert(mtype="term_glossary_entry", key=str(term), value=finding.get("issue", ""), agent=agent)
            try:
                from mas_legislative.utils.logger import logger as _lg
                _lg.log_agent_progress("MEMORY", "semantic_write", {
                    "citations": len(finding.get("citations") or []),
                    "defs": len((finding.get("definitions") or {}).keys()),
                })
            except Exception:
                pass
        except Exception as e:
            logger.log_error("MEMORY", e, {"action": "save_semantic_from_finding"})


# Singleton accessor (cheap)
_MEMORY_SINGLETON: Optional[MemoryStore] = None


def get_memory() -> MemoryStore:
    global _MEMORY_SINGLETON
    if _MEMORY_SINGLETON is None:
        _MEMORY_SINGLETON = MemoryStore()
    return _MEMORY_SINGLETON
