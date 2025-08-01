from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from typing import List, Dict
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import *
from utils.logger import logger
import openai
import tiktoken
from collections import Counter

# Create OpenAI client
client_openai = openai.OpenAI(api_key=OPENAI_API_KEY)

client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

enc = tiktoken.get_encoding("cl100k_base")

def embed_text(text:str) -> List[float]:
    resp = client_openai.embeddings.create(model=EMBEDDING_MODEL, input=text)
    return resp.data[0].embedding

def sparse_vector(text:str) -> Dict[str, float]:
    tokens = [t.lower() for t in text.split() if t.isalpha()]
    counts = Counter(tokens)
    # Map token -> weight (simple term frequency)
    return {token: float(count) for token, count in counts.items()}

def hybrid_search(query:str, top_k:int=TOP_K) -> List[Dict]:
    # Log retrieval start
    logger.log_agent_start("RETRIEVAL", "hybrid_search", {
        "query": query[:200],
        "top_k": top_k,
        "collection": QDRANT_COLLECTION
    })
    
    logger.log_agent_progress("RETRIEVAL", "Generating dense embeddings")
    dense_vec = embed_text(query)
    
    logger.log_agent_progress("RETRIEVAL", "Generating sparse vectors")
    sparse_vec = sparse_vector(query)
    
    search_type = "hybrid"
    performance_metrics = {}
    
    # Try proper hybrid search using bundesgesetze collection schema
    try:
        logger.log_agent_reasoning("RETRIEVAL", 
            "Attempting hybrid search with dense + sparse vectors using bundesgesetze collection schema",
            {
                "dense_vector_size": len(dense_vec) if dense_vec else 0,
                "sparse_vector_tokens": len(sparse_vec) if sparse_vec else 0,
                "collection_schema": {
                    "dense_vector_name": "'' (unnamed)",
                    "sparse_vector_name": "lexical"
                }
            }
        )
        
        from qdrant_client.models import SparseVector, Prefetch, FusionQuery, Fusion
        
        # Convert string tokens to indices (hash-based mapping for consistency)
        token_to_index = {token: abs(hash(token)) % 50000 for token in sparse_vec.keys()}
        sparse_indices = list(token_to_index.values())
        sparse_values = [sparse_vec[token] for token in sparse_vec.keys()]
        
        # Create sparse vector in Qdrant format
        qdrant_sparse = {"indices": sparse_indices, "values": sparse_values}
        
        logger.log_agent_progress("RETRIEVAL", "Executing hybrid search with prefetch",
            f"Dense prefetch: {top_k * 2}, Sparse prefetch: {top_k * 2}")
        
        # Use prefetch for proper hybrid search matching bundesgesetze schema
        prefetch = [
            Prefetch(
                query=qdrant_sparse,  # Sparse vector as dict
                using="lexical",      # Using "lexical" sparse vector name from bundesgesetze
                limit=top_k * 2,
            ),
            Prefetch(
                query=dense_vec,
                using="",             # Using unnamed default dense vector from bundesgesetze
                limit=top_k * 2,
            ),
        ]
        
        result = client.query_points(
            collection_name=QDRANT_COLLECTION,
            prefetch=prefetch,
            query=FusionQuery(fusion=Fusion.RRF),
            limit=top_k,
            with_payload=True,
        )
        hits = result.points
        
        performance_metrics = {
            "search_type": "hybrid_successful",
            "results_found": len(hits),
            "dense_prefetch_limit": top_k * 2,
            "sparse_prefetch_limit": top_k * 2,
            "fusion_method": "RRF"
        }
        
    except Exception as e:
        logger.log_error("RETRIEVAL", e, {
            "attempted_search_type": "hybrid",
            "fallback_action": "dense_only_search"
        })
        
        logger.log_agent_progress("RETRIEVAL", "Falling back to dense-only search")
        search_type = "dense_only"
        
        # Fallback to dense-only search
        hits = client.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=dense_vec,
            limit=top_k,
            with_payload=True,
        )
        
        performance_metrics = {
            "search_type": "dense_fallback",
            "results_found": len(hits),
            "error_reason": str(e)
        }
    # Process results
    results = []
    for h in hits:
        payload = h.payload or {}
        results.append({
            "id": h.id,
            "score": h.score,
            "content": payload.get("content"),
            "law_title": payload.get("parent_law", {}).get("law_title") if payload.get("parent_law") else None,
            "metadata": payload.get("metadata", {}),
            "parent_law": payload.get("parent_law")
        })
    
    # Log detailed retrieval results
    logger.log_retrieval_results(query, results, search_type)
    
    # Log completion with performance metrics
    logger.log_agent_output("RETRIEVAL", "hybrid_search", {
        "results_count": len(results),
        "top_results": [
            {
                "score": r["score"],
                "law_title": r["law_title"],
                "content_preview": r["content"][:100] + "..." if r["content"] and len(r["content"]) > 100 else r["content"]
            } for r in results[:3]
        ]
    }, performance_metrics)
    
    return results
