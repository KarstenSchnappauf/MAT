import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv("/Users/karsten/MAT/.env")

# OpenAI API Key
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY not found in environment variables. Please check /Users/karsten/MAT/.env")

# Qdrant
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = "bundesgesetze"

# Embeddings
EMBEDDING_MODEL = "text-embedding-3-large"

# OpenAI models
PLANNER_MODEL = "o3"
AGENT_MODEL = "gpt-4o"

# Retrieval
TOP_K = 8
CONFIDENCE_LOW = 0.6
CONFIDENCE_WARN = 0.75

# Chunking
MAX_CHUNK_TOKENS = 800
CHUNK_OVERLAP = 50

OUTPUT_REPORT = "report.md"
