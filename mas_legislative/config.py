import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv("/Users/karsten/MAT/.env")

# OpenAI API Key
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY not found in environment variables. Please check /Users/karsten/MAT/.env")

# Tavily API Key (optional - for enhanced web search capabilities)
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
# Note: If TAVILY_API_KEY is not set, web search features will be disabled gracefully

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

# Output paths
OUTPUT_DIR = "/Users/karsten/MAT/reports"
OUTPUT_REPORT = os.path.join(OUTPUT_DIR, "report.md")
