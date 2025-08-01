#!/usr/bin/env python3
"""
Fix bundesgesetze collection to match aws_hybrid configuration
"""

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, SparseVectorParams, CollectionInfo, OptimizersConfigDiff
)

# Configuration
QDRANT_HOST = "localhost"
QDRANT_PORT = 6333
COLLECTION_NAME = "bundesgesetze"

def fix_collection():
    """Recreate bundesgesetze collection with correct configuration"""
    client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
    
    # Check if collection exists and delete it
    collections = client.get_collections()
    collection_names = [col.name for col in collections.collections]
    
    if COLLECTION_NAME in collection_names:
        print(f"Collection '{COLLECTION_NAME}' exists, deleting...")
        client.delete_collection(COLLECTION_NAME)
    
    # Create collection with the same config as aws_hybrid
    print(f"Creating collection '{COLLECTION_NAME}' with aws_hybrid configuration...")
    
    # Create collection with both dense and sparse vectors in one call
    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(
            size=3072, 
            distance=Distance.COSINE
        ),
        sparse_vectors_config={
            "lexical": SparseVectorParams()
        },
        optimizers_config=OptimizersConfigDiff(
            memmap_threshold=10000
        )
    )
    
    print(f"✅ Created collection '{COLLECTION_NAME}' with:")
    print(f"   - Dense vectors: 3072 dimensions (Cosine)")
    print(f"   - Sparse vectors: lexical")
    
    # Verify collection
    collection_info = client.get_collection(COLLECTION_NAME)
    print(f"   - Points: {collection_info.points_count}")
    print(f"   - Config: {collection_info.config.params.vectors}")
    print(f"   - Sparse config: {collection_info.config.params.sparse_vectors}")

if __name__ == "__main__":
    fix_collection() 