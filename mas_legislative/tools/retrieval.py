from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from typing import List, Dict
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import *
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
    dense_vec = embed_text(query)
    sparse_vec = sparse_vector(query)
    
    # Try proper hybrid search using bundesgesetze collection schema
    try:
        from qdrant_client.models import SparseVector, Prefetch, FusionQuery, Fusion
        
        # Convert string tokens to indices (hash-based mapping for consistency)
        token_to_index = {token: abs(hash(token)) % 50000 for token in sparse_vec.keys()}
        sparse_indices = list(token_to_index.values())
        sparse_values = [sparse_vec[token] for token in sparse_vec.keys()]
        
        # Create sparse vector in Qdrant format
        qdrant_sparse = {"indices": sparse_indices, "values": sparse_values}
        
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
        print(f"✅ Hybrid search successful: {len(hits)} results found")
        
    except Exception as e:
        print(f"Hybrid search failed, falling back to dense search: {e}")
        # Fallback to dense-only search
        hits = client.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=dense_vec,
            limit=top_k,
            with_payload=True,
        )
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
    return results
