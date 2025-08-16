from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from typing import List, Dict
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mas_legislative.config import *
from mas_legislative.utils.logger import logger
from mas_legislative.utils.text_sanitizer import sanitize_query
from mas_legislative.agents.base import RetrievalItem, EvidenceSpan
from dotenv import load_dotenv
load_dotenv(os.getenv("ENV_FILE", ".env"))
import openai
import tiktoken
from collections import Counter
from typing import Union, Dict, Any, List
import numpy as np
import requests

# Create OpenAI client
client_openai = openai.OpenAI(api_key=OPENAI_API_KEY)

client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

# EU Law collection name
EU_LAW_COLLECTION = "eu_law"

enc = tiktoken.get_encoding("cl100k_base")

def embed_text(text:str) -> List[float]:
    resp = client_openai.embeddings.create(model=EMBEDDING_MODEL, input=text)
    return resp.data[0].embedding

def sparse_vector(text:str) -> Dict[str, float]:
    tokens = [t.lower() for t in text.split() if t.isalpha()]
    counts = Counter(tokens)
    # Map token -> weight (simple term frequency)
    return {token: float(count) for token, count in counts.items()}

def dual_collection_search(query: str, collections: List[str] = None, top_k: int = TOP_K, collection_weights: Dict[str, float] = None) -> List[Dict]:
    """
    Advanced dual collection search with intelligent result fusion
    
    Args:
        query: Search query
        collections: List of collections to search (default: ["bundesgesetze"])
        top_k: Number of results per collection
        collection_weights: Weights for each collection (default: equal weighting)
    
    Returns:
        List of search results with collection metadata
    """
    if collections is None:
        collections = [QDRANT_COLLECTION]  # Default to bundesgesetze only
    
    if collection_weights is None:
        collection_weights = {col: 1.0 for col in collections}
    
    clean_q = sanitize_query(query)
    logger.log_agent_start("RETRIEVAL", "dual_collection_search", {
        "query": clean_q[:200],
        "collections": collections,
        "top_k_per_collection": top_k,
        "collection_weights": collection_weights
    })
    
    all_results = []
    collection_performances = {}
    
    for collection in collections:
        try:
            logger.log_agent_progress("RETRIEVAL", f"Searching collection: {collection}")
            
            # Get results from this collection
            collection_results = _search_single_collection(clean_q, collection, top_k)
            
            # Add collection metadata and apply weighting
            weight = collection_weights.get(collection, 1.0)
            for result in collection_results:
                result['source_collection'] = collection
                result['original_score'] = result['score']
                result['weighted_score'] = result['score'] * weight
                result['collection_weight'] = weight
            
            all_results.extend(collection_results)
            collection_performances[collection] = {
                "results_found": len(collection_results),
                "avg_score": sum(r['original_score'] for r in collection_results) / len(collection_results) if collection_results else 0,
                "weight_applied": weight
            }
            
        except Exception as e:
            logger.log_error("RETRIEVAL", e, {
                "collection": collection,
                "query": query[:100],
                "fallback_action": "skip_collection"
            })
            collection_performances[collection] = {
                "error": str(e),
                "results_found": 0
            }
    
    # Sort by weighted score and take top results
    all_results.sort(key=lambda x: x['weighted_score'], reverse=True)
    final_results = all_results[:top_k]
    
    # Log comprehensive results
    logger.log_agent_output("RETRIEVAL", "dual_collection_search", {
        "total_results": len(final_results),
        "collections_searched": len(collections),
        "collection_performances": collection_performances,
        "top_results": [
            {
                "score": r["weighted_score"],
                "original_score": r["original_score"],
                "collection": r["source_collection"],
                "content_preview": r["content"][:100] + "..." if r.get("content") and len(r["content"]) > 100 else r.get("content")
            } for r in final_results[:3]
        ]
    }, {
        "search_type": "dual_collection",
        "collections_successful": len([k for k, v in collection_performances.items() if "error" not in v]),
        "total_weighted_results": len(all_results)
    })
    
    return final_results


def to_retrieval_items(results: List[Dict]) -> List[RetrievalItem]:
    """Convert raw dual_collection_search results to normalized RetrievalItem list.

    Expected input keys per result: id, score, content, metadata, parent_law, collection_type.
    """
    items: List[RetrievalItem] = []
    for i, r in enumerate(results):
        doc_id = str(r.get("id", ""))
        collection = r.get("collection_type") or r.get("source_collection") or "bundesgesetze"
        item = RetrievalItem(
            doc_id=doc_id,
            collection=collection,
            score=float(r.get("weighted_score", r.get("score", 0.0)) or 0.0),
            rank=i + 1,
            content=r.get("content"),
            metadata=r.get("metadata", {}),
            evidence_spans=[],
        )
        items.append(item)
    return items

def _search_single_collection(query: str, collection_name: str, top_k: int) -> List[Dict]:
    """Search a single collection with hybrid search"""
    logger.log_agent_progress("RETRIEVAL", f"Generating embeddings for {collection_name}")
    dense_vec = embed_text(query)
    sparse_vec = sparse_vector(query)
    
    search_type = "hybrid"
    performance_metrics = {}
    
    try:
        logger.log_agent_reasoning("RETRIEVAL", 
            f"Attempting hybrid search on {collection_name} collection",
            {
                "dense_vector_size": len(dense_vec) if dense_vec else 0,
                "sparse_vector_tokens": len(sparse_vec) if sparse_vec else 0,
                "collection": collection_name
            }
        )
        
        from qdrant_client.models import SparseVector, Prefetch, FusionQuery, Fusion
        
        # Convert string tokens to indices (ensure uniqueness)
        token_to_index = {}
        used_indices = set()
        for token in sparse_vec.keys():
            index = abs(hash(token)) % 50000
            # Handle hash collisions by incrementing
            while index in used_indices:
                index = (index + 1) % 50000
            token_to_index[token] = index
            used_indices.add(index)
        
        sparse_indices = list(token_to_index.values())
        sparse_values = [sparse_vec[token] for token in sparse_vec.keys()]
        
        # Create sparse vector in Qdrant format
        qdrant_sparse = {"indices": sparse_indices, "values": sparse_values}
        
        # Use prefetch for hybrid search
        prefetch = [
            Prefetch(
                query=qdrant_sparse,
                using="lexical",
                limit=top_k * 2,
            ),
            Prefetch(
                query=dense_vec,
                using="",
                limit=top_k * 2,
            ),
        ]
        
        result = client.query_points(
            collection_name=collection_name,
            prefetch=prefetch,
            query=FusionQuery(fusion=Fusion.RRF),
            limit=top_k,
            with_payload=True,
        )
        hits = result.points
        
        performance_metrics = {
            "search_type": "hybrid_successful",
            "results_found": len(hits),
            "collection": collection_name
        }
        
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {
            "collection": collection_name,
            "attempted_search_type": "hybrid",
            "fallback_action": "dense_only_search"
        })
        
        # Fallback to dense-only search
        search_type = "dense_only"
        hits = client.search(
            collection_name=collection_name,
            query_vector=dense_vec,
            limit=top_k,
            with_payload=True,
        )
        
        performance_metrics = {
            "search_type": "dense_fallback",
            "results_found": len(hits),
            "collection": collection_name,
            "error_reason": str(e)
        }
    
    # Process results with collection-specific metadata handling
    results = []
    for h in hits:
        payload = h.payload or {}
        
        # Handle different collection schemas
        if collection_name == EU_LAW_COLLECTION:
            # EU Law specific metadata
            law_info = payload.get("parent_law", {})
            results.append({
                "id": h.id,
                "score": h.score,
                "content": payload.get("content"),
                "law_title": law_info.get("law_title") or payload.get("law_names", {}).get("subject_title"),
                "regulation_number": law_info.get("regulation_number"),
                "document_type": law_info.get("document_type"),
                "oj_reference": law_info.get("oj_reference"),
                "adoption_date": law_info.get("adoption_date"),
                "metadata": payload.get("metadata", {}),
                "parent_law": law_info,
                "collection_type": "eu_law"
            })
        else:
            # Bundesgesetze specific metadata
            results.append({
                "id": h.id,
                "score": h.score,
                "content": payload.get("content"),
                "law_title": payload.get("parent_law", {}).get("law_title") if payload.get("parent_law") else None,
                "metadata": payload.get("metadata", {}),
                "parent_law": payload.get("parent_law"),
                "collection_type": "bundesgesetze"
            })
    
    return results

def hybrid_search(query:str, top_k:int=TOP_K) -> List[Dict]:
    """
    Legacy hybrid search function - maintained for backward compatibility
    Searches only the bundesgesetze collection
    """
    clean_q = sanitize_query(query)
    return dual_collection_search(clean_q, [QDRANT_COLLECTION], top_k)

def smart_collection_search(query: str, collections: List[str], top_k: int = TOP_K, 
                           confidence_threshold: float = 0.7) -> Dict[str, Any]:
    """
    Intelligent collection search with confidence assessment
    
    Args:
        query: Search query
        collections: Collections to search  
        top_k: Results per collection
        confidence_threshold: Minimum confidence for results
    
    Returns:
        Dict with results and confidence metrics
    """
    clean_q = sanitize_query(query)
    logger.log_agent_start("RETRIEVAL", "smart_collection_search", {
        "query": clean_q[:200],
        "collections": collections,
        "confidence_threshold": confidence_threshold
    })
    
    # Bias eu_law weight for EU/Verfassung keywords
    weights = None
    ql = clean_q.lower()
    if any(k in ql for k in ["eu", "european", "richtlinie", "verordnung", "grundrecht", "verfassung", "aeuv", "grch"]):
        weights = {c: (0.7 if c == EU_LAW_COLLECTION else 0.3) for c in collections}

    # Search all collections
    all_results = dual_collection_search(clean_q, collections, top_k, collection_weights=weights)
    
    # Assess confidence based on score distribution and collection diversity
    confidence_metrics = _assess_search_confidence(all_results, collections)
    
    # Filter results by confidence if needed
    high_confidence_results = [
        r for r in all_results 
        if r.get('weighted_score', 0) >= confidence_threshold
    ]
    
    search_assessment = {
        "results": all_results,
        "high_confidence_results": high_confidence_results,
        "confidence_metrics": confidence_metrics,
        "needs_additional_search": confidence_metrics.get("overall_confidence", 0) < confidence_threshold,
        "recommended_additional_collections": _recommend_additional_collections(clean_q, confidence_metrics, collections)
    }
    
    logger.log_agent_output("RETRIEVAL", "smart_collection_search", {
        "total_results": len(all_results),
        "high_confidence_results": len(high_confidence_results),
        "overall_confidence": confidence_metrics.get("overall_confidence", 0),
        "needs_additional_search": search_assessment["needs_additional_search"],
        "recommended_collections": search_assessment["recommended_additional_collections"]
    }, confidence_metrics)
    
    return search_assessment

def _assess_search_confidence(results: List[Dict], collections: List[str]) -> Dict[str, Any]:
    """Assess confidence of search results"""
    if not results:
        return {
            "overall_confidence": 0.0,
            "score_distribution": "no_results",
            "collection_coverage": 0.0,
            "top_score": 0.0
        }
    
    scores = [r.get('weighted_score', 0) for r in results]
    top_score = max(scores) if scores else 0
    avg_score = sum(scores) / len(scores) if scores else 0
    
    # Collection diversity
    collections_with_results = set(r.get('source_collection') for r in results)
    collection_coverage = len(collections_with_results) / len(collections) if collections else 0
    
    # Score distribution assessment
    score_std = np.std(scores) if len(scores) > 1 else 0
    score_distribution = "uniform" if score_std < 0.1 else "varied"
    
    # Overall confidence calculation
    confidence_factors = [
        top_score * 0.4,  # Top result quality
        avg_score * 0.3,  # Average quality
        collection_coverage * 0.2,  # Collection diversity
        min(len(results) / 10, 1.0) * 0.1  # Result quantity (capped)
    ]
    
    overall_confidence = sum(confidence_factors)
    
    return {
        "overall_confidence": overall_confidence,
        "top_score": top_score,
        "avg_score": avg_score,
        "score_distribution": score_distribution,
        "collection_coverage": collection_coverage,
        "collections_with_results": list(collections_with_results),
        "result_count": len(results)
    }

def _recommend_additional_collections(query: str, confidence_metrics: Dict, current_collections: List[str]) -> List[str]:
    """Recommend additional collections based on query and current confidence"""
    recommendations = []
    
    # EU-related keywords
    eu_keywords = [
        "regulation", "directive", "commission", "council", "parliament", 
        "european", "eu", "treaty", "article", "annex", "oj", "official journal"
    ]
    
    # German law keywords  
    de_keywords = [
        "grundgesetz", "gg", "bundesgesetzbuch", "bgb", "strafgesetzbuch", "stgb",
        "verfassung", "artikel", "absatz", "paragraph", "bundestag", "bundesrat"
    ]
    
    query_lower = query.lower()
    
    # Check if we need EU law collection
    if EU_LAW_COLLECTION not in current_collections:
        if any(keyword in query_lower for keyword in eu_keywords):
            recommendations.append(EU_LAW_COLLECTION)
    
    # Check if we need bundesgesetze collection
    if QDRANT_COLLECTION not in current_collections:
        if any(keyword in query_lower for keyword in de_keywords):
            recommendations.append(QDRANT_COLLECTION)
    
    # If confidence is very low, recommend all available collections
    if confidence_metrics.get("overall_confidence", 0) < 0.3:
        all_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        recommendations.extend([c for c in all_collections if c not in current_collections])
    
    return list(set(recommendations))  # Remove duplicates


# =====================
# Robust retrieval loop
# =====================
def _generate_query_variants(query: str) -> List[str]:
    """Create improved query variants for retries (legal qualifiers, citations, synonyms)."""
    q = query.strip()
    variants = [q]
    # Add German legal qualifiers
    variants.append(f"Deutschland Recht Gesetz {q}")
    # Add EU focus
    variants.append(f"EU Recht Richtlinie Verordnung {q}")
    # NIS2 hard‑truth topic seeds (anchors)
    try:
        from mas_legislative.tools.hard_truths import match_topics, required_anchors_for_topic
        topics = match_topics(q)
        for tid in topics:
            eu_req, nat_req = required_anchors_for_topic(tid)
            if eu_req:
                variants.append("NIS2 " + " ".join(list(dict.fromkeys(eu_req[:6]))))
            if nat_req:
                variants.append("BSIG-E " + " ".join(list(dict.fromkeys(nat_req[:6]))))
    except Exception:
        pass
    # Extract simple citations and emphasize
    try:
        import re
        cites = re.findall(r"(Art\.?\s*\d+\s*[A-Za-z]*\s*(GG|AEUV|TFEU)|§\s*\d+[a-zA-Z\-]*)", q, re.IGNORECASE)
        if cites:
            cite_tokens = " ".join(sorted({c[0] for c in cites}))
            variants.append(f"{cite_tokens} {q}")
    except Exception:
        pass
    # Deduplicate while preserving order
    seen = set()
    uniq = []
    for v in variants:
        if v not in seen:
            uniq.append(v)
            seen.add(v)
    return uniq


def robust_smart_collection_search(
    query: str,
    collections: List[str],
    top_k: int = TOP_K,
    confidence_threshold: float = 0.7,
    max_retries: int = 2,
    enable_deep_web: bool = True,
) -> Dict[str, Any]:
    """
    Retry-aware retrieval with query variants, adaptive weights/top_k, and optional deep web fallback.

    Returns dict with keys: results, confidence_metrics, attempts, used_web, web_results, query_used.
    """
    logger.log_agent_start("RETRIEVAL", "robust_smart_collection_search", {
        "collections": collections,
        "top_k": top_k,
        "confidence_threshold": confidence_threshold,
        "max_retries": max_retries,
    })

    attempts: List[Dict[str, Any]] = []
    best: Dict[str, Any] = {"results": [], "confidence_metrics": {"overall_confidence": 0.0}}

    # Initial attempt using existing smart search
    initial = smart_collection_search(query, collections, top_k, confidence_threshold)
    attempts.append({"query": query, "confidence": initial["confidence_metrics"].get("overall_confidence", 0.0), "results": len(initial.get("results", []))})
    best = initial
    if initial["confidence_metrics"].get("overall_confidence", 0.0) >= confidence_threshold:
        initial.update({"attempts": attempts, "used_web": False, "web_results": [], "query_used": query})
        return initial

    # Retry with improved query variants and increased top_k
    variants = _generate_query_variants(query)
    cur_top_k = max(top_k, 8)
    used_weights = None
    for i, variant in enumerate(variants[1:max_retries+1], start=1):
        # Bias EU weight if EU cues present
        ql = variant.lower()
        if any(k in ql for k in ["eu", "european", "richtlinie", "verordnung", "grundrecht", "verfassung", "aeuv", "grch"]):
            used_weights = {c: (0.7 if c == EU_LAW_COLLECTION else 0.3) for c in collections}
        else:
            used_weights = None

        cur_top_k = min(cur_top_k + 4, 24)
        results = dual_collection_search(variant, collections, cur_top_k, collection_weights=used_weights)
        cm = _assess_search_confidence(results, collections)
        attempt = {"query": variant, "confidence": cm.get("overall_confidence", 0.0), "results": len(results), "top_k": cur_top_k}
        attempts.append(attempt)

        # Keep the best seen result
        if cm.get("overall_confidence", 0.0) > best["confidence_metrics"].get("overall_confidence", 0.0):
            best = {
                "results": results,
                "high_confidence_results": [r for r in results if r.get("weighted_score", r.get("score", 0)) >= confidence_threshold],
                "confidence_metrics": cm,
                "needs_additional_search": cm.get("overall_confidence", 0.0) < confidence_threshold,
                "recommended_additional_collections": _recommend_additional_collections(variant, cm, collections),
            }

        if cm.get("overall_confidence", 0.0) >= confidence_threshold:
            best.update({"attempts": attempts, "used_web": False, "web_results": [], "query_used": variant})
            return best

    # Deep web fallback
    web_results: List[Dict[str, Any]] = []
    if enable_deep_web:
        try:
            from mas_legislative.tools.tavily_search import TavilyLegalSearch
            tav = TavilyLegalSearch()
            if tav.available:
                # Use the best variant for web search
                best_query = attempts[-1]["query"] if attempts else query
                web_pack = tav.search_specific_legal_topic(best_query, context="EU/DE Gesetzgebung Rechtsentwicklung")
                web_results = web_pack.get("results", []) if isinstance(web_pack, dict) else []
        except Exception as e:
            logger.log_error("RETRIEVAL", e, {"action": "deep_web_fallback"})

    best.update({
        "attempts": attempts,
        "used_web": bool(web_results),
        "web_results": web_results,
        "query_used": attempts[-1]["query"] if attempts else query,
    })

    logger.log_agent_output("RETRIEVAL", "robust_smart_collection_search", {
        "final_confidence": best["confidence_metrics"].get("overall_confidence", 0.0),
        "attempt_count": len(attempts),
        "used_web": bool(web_results),
        "results": len(best.get("results", [])),
    }, {"attempts": attempts})

    return best


def deep_web_research(query: str, max_results: int = 6) -> List[Dict[str, Any]]:
    """Dedicated deep web research: Tavily advanced search with legal domains.
    Supervisor-style retries: vary topics/operators/domains on 0 results.
    Returns list of {title, url, snippet}.
    """
    try:
        # Use convenience function to avoid calling the instance directly
        from mas_legislative.tools.tavily_search import search_legal_topic
    except Exception:
        return []

    def _pack(res: Dict[str, Any]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for r in (res.get("results") or []):
            if isinstance(r, dict):
                out.append({
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "snippet": (r.get("content", "") or "")[:280]
                })
        return out

    # Strategy pools
    domain_groups = [
        ["bverfg.de", "eur-lex.europa.eu"],
        ["curia.europa.eu", "juris.de"],
        ["gesetze-im-internet.de", "bundestag.de"],
    ]
    topic_variants = [
        query,
        f"{query} verfassungsrechtliche Bewertung",
        f"{query} Rechtsprechung",
        f"{query} Kommentar Auslegung",
    ]

    results: List[Dict[str, Any]] = []
    for topics in topic_variants:
        # progressively widen operators/domains
        for domains in domain_groups:
            if len(results) >= max_results:
                break
            topic_with_sites = f"{topics} site:" + " OR site:".join(domains)
            try:
                res = search_legal_topic(topic_with_sites, context="Deep web legal research")
                packed = _pack(res)
                results.extend([x for x in packed if x])
            except Exception:
                continue
        if len(results) >= max_results:
            break

    # If still too few results, perform one broad query without site restriction
    if len(results) < max_results:
        try:
            broad_res = search_legal_topic(query, context="Deep web legal research (broad)")
            results.extend(_pack(broad_res))
        except Exception:
            pass

    return results[:max_results]

# Additional utility functions for collection management
def get_available_collections() -> List[str]:
    """Get list of available collections"""
    try:
        response = requests.get(f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections")
        if response.status_code == 200:
            collections_data = response.json()
            return [col["name"] for col in collections_data.get("result", {}).get("collections", [])]
        else:
            logger.log_error("RETRIEVAL", Exception(f"Failed to get collections: {response.status_code}"), {})
            return [QDRANT_COLLECTION]  # Fallback to default
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {"action": "get_available_collections"})
        return [QDRANT_COLLECTION]  # Fallback to default

def validate_collection_access(collections: List[str]) -> Dict[str, bool]:
    """Validate access to specified collections"""
    available_collections = get_available_collections()
    return {col: col in available_collections for col in collections}
