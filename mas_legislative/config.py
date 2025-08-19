import os
from dotenv import load_dotenv

# Load environment variables (container-friendly)
# Use ENV_FILE if provided, else default to project .env
load_dotenv(os.getenv("ENV_FILE", ".env"))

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

# OpenAI models (centrally controlled)
PLANNER_MODEL = os.getenv("PLANNER_MODEL", "o3")
AGENT_MODEL = os.getenv("AGENT_MODEL", "o3")  # use reasoning model by default

# Reasoning/generation controls
AGENT_TEMPERATURE = float(os.getenv("AGENT_TEMPERATURE", "0.0"))
O3_REASONING_TEMPERATURE = float(os.getenv("O3_REASONING_TEMPERATURE", "1.0"))
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "medium")  # hint for reasoning models
REASONING_FORCE = int(os.getenv("REASONING_FORCE", "0"))  # 1 = always run O3 reasoning passes

# Dual-evidence settings
EVIDENCE_WINDOW_TOKENS = int(os.getenv("EVIDENCE_WINDOW_TOKENS", "40"))
EVIDENCE_FUZZY_THRESHOLD = float(os.getenv("EVIDENCE_FUZZY_THRESHOLD", "0.72"))
EVIDENCE_FUZZY_THRESHOLD_RN = float(os.getenv("EVIDENCE_FUZZY_THRESHOLD_RN", "0.62"))
REQUIRE_PINPOINT_IN_QUERY = int(os.getenv("REQUIRE_PINPOINT_IN_QUERY", "1"))
STRICT_DUAL_EVIDENCE = int(os.getenv("STRICT_DUAL_EVIDENCE", "1"))

# Canonical link policy
REQUIRE_CANONICAL = int(os.getenv("REQUIRE_CANONICAL", "1"))
CANONICAL_STRICT = int(os.getenv("CANONICAL_STRICT", "1"))
REQUIRE_ECLI_RN = int(os.getenv("REQUIRE_ECLI_RN", "1"))

# Retrieval
TOP_K = 12
CONFIDENCE_LOW = 0.6
CONFIDENCE_WARN = 0.75

# Scoring / Evaluation modes
# Supported: "LCGS" (default), "HDR_AUDIT" (Handbuch der Rechtsförmlichkeit Audit)
SCORING_MODE = os.getenv("SCORING_MODE", "LCGS").upper()

# HDR (Handbuch der Rechtsförmlichkeit) thresholds and toggles
# These are active when SCORING_MODE == "HDR_AUDIT"
HDR_FULL_CITATION_TARGET = float(os.getenv("HDR_FULL_CITATION_TARGET", "0.9"))
HDR_DYNAMIC_REF_MAX = float(os.getenv("HDR_DYNAMIC_REF_MAX", "0.2"))
HDR_CLARITY_TAU = float(os.getenv("HDR_CLARITY_TAU", "0.6"))
HDR_SCOPE_REQUIRED = int(os.getenv("HDR_SCOPE_REQUIRED", "1"))
HDR_ART19_REQUIRED = int(os.getenv("HDR_ART19_REQUIRED", "1"))

# Chunking
MAX_CHUNK_TOKENS = 800
CHUNK_OVERLAP = 50

# Output paths (container-friendly default; override via OUTPUT_DIR)
OUTPUT_DIR = os.getenv(
    "OUTPUT_DIR",
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "reports")),
)
OUTPUT_REPORT = os.path.join(OUTPUT_DIR, "report.md")

# Web search domain policy (configurable)
def _parse_domain_list(env_key: str, default_list: list[str]) -> list[str]:
    value = os.getenv(env_key, "")
    if not value:
        return default_list
    parts = [p.strip() for p in value.split(",") if p.strip()]
    return parts or default_list

# Base whitelist for German legal sources (use either plain domains or "site:domain" tokens)
WEB_SEARCH_DOMAIN_WHITELIST: list[str] = _parse_domain_list(
    "WEB_SEARCH_WHITELIST",
    [
        "site:gesetze-im-internet.de",
        "site:bgbl.de",
        "site:juris.de",
        "site:beck-online.de",
        "site:dejure.org",
        "site:bundestag.de",
        "site:gesetze-bayern.de",
        "site:landesrecht-bw.de",
        "site:justiz.de",
    ],
)

# EU sources (kept separate for de_only modes in deep research)
WEB_SEARCH_EU_DOMAIN_WHITELIST: list[str] = _parse_domain_list(
    "WEB_SEARCH_EU_WHITELIST",
    [
        "site:eur-lex.europa.eu",
        "site:curia.europa.eu",
    ],
)
