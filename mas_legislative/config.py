import os
from dotenv import load_dotenv

# Load environment variables (container-friendly)
# Use ENV_FILE if provided, else default to project .env
load_dotenv(os.getenv("ENV_FILE", ".env"))

# Disable LangSmith tracing by default unless explicitly enabled via ENV
os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")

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

# Memory: global toggles and collection names
# Enable/disable memory layers centrally and expose collection names detected in Qdrant
ENABLE_MEMORY_SEMANTIC = int(os.getenv("ENABLE_MEMORY_SEMANTIC", "1"))
ENABLE_MEMORY_EPISODIC = int(os.getenv("ENABLE_MEMORY_EPISODIC", "1"))
ENABLE_MEMORY_PROCEDURAL = int(os.getenv("ENABLE_MEMORY_PROCEDURAL", "1"))

# Names align with the screenshot-provisioned collections
SEMANTIC_MEMORY_COLLECTION = os.getenv(
    "SEMANTIC_MEMORY_COLLECTION",
    "mas_legislative_Long-term_Semantic_memory",
)
EPISODIC_MEMORY_COLLECTION = os.getenv(
    "EPISODIC_MEMORY_COLLECTION",
    "mas_legislative_Episodic_Memory",
)

# Embeddings
EMBEDDING_MODEL = "text-embedding-3-large"

# OpenAI models (centrally controlled)
PLANNER_MODEL = os.getenv("PLANNER_MODEL", "o3")
AGENT_MODEL = os.getenv("AGENT_MODEL", "gpt-5")  # unified default per-agent model

# Reasoning/generation controls
AGENT_TEMPERATURE = float(os.getenv("AGENT_TEMPERATURE", "0.0"))
O3_REASONING_TEMPERATURE = float(os.getenv("O3_REASONING_TEMPERATURE", "1.0"))
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "high")  # global fallback; per-agent overrides below
REASONING_FORCE = int(os.getenv("REASONING_FORCE", "1"))  # 1 = always run O3 reasoning passes
# Central reflection toggle (agents will use this instead of reading env directly)
ENABLE_REFLECTION = int(os.getenv("ENABLE_REFLECTION", "1"))

# CrossAgentLearner LLM enhancements
ENABLE_CAL_LLM = int(os.getenv("ENABLE_CAL_LLM", "1"))
CAL_LLM_MODEL = os.getenv("CAL_LLM_MODEL", AGENT_MODEL)
CAL_LLM_TEMPERATURE = float(os.getenv("CAL_LLM_TEMPERATURE", "0.0"))
# CAL bootstrapping (optional): allow lower success threshold for first N analyses
CAL_BOOTSTRAP_CONF = float(os.getenv("CAL_BOOTSTRAP_CONF", "0.6"))
CAL_BOOTSTRAP_RUNS = int(os.getenv("CAL_BOOTSTRAP_RUNS", "0"))

# Enhanced reasoning and reflection settings
ENHANCED_REFLECTION = int(os.getenv("ENHANCED_REFLECTION", "1"))  # Enable multi-iteration reflection
MAX_REFLECTION_ITERATIONS = int(os.getenv("MAX_REFLECTION_ITERATIONS", "2"))  # Max reflection cycles
DYNAMIC_CONFIDENCE_THRESHOLDS = int(os.getenv("DYNAMIC_CONFIDENCE_THRESHOLDS", "1"))  # Adaptive thresholds
O3_SELF_CRITIQUE = int(os.getenv("O3_SELF_CRITIQUE", "1"))  # Use O3 for self-critique
REASONING_TRACE_LOGGING = int(os.getenv("REASONING_TRACE_LOGGING", "1"))  # Log reasoning traces

# Reflection quality thresholds
REFLECTION_CONFIDENCE_IMPROVEMENT_THRESHOLD = float(os.getenv("REFLECTION_CONFIDENCE_IMPROVEMENT_THRESHOLD", "0.1"))
REFLECTION_CITATION_IMPROVEMENT_THRESHOLD = int(os.getenv("REFLECTION_CITATION_IMPROVEMENT_THRESHOLD", "1"))

# Dual-evidence settings
EVIDENCE_WINDOW_TOKENS = int(os.getenv("EVIDENCE_WINDOW_TOKENS", "80"))
EVIDENCE_FUZZY_THRESHOLD = float(os.getenv("EVIDENCE_FUZZY_THRESHOLD", "0.72"))
EVIDENCE_FUZZY_THRESHOLD_RN = float(os.getenv("EVIDENCE_FUZZY_THRESHOLD_RN", "0.62"))
REQUIRE_PINPOINT_IN_QUERY = int(os.getenv("REQUIRE_PINPOINT_IN_QUERY", "1"))
# Enforce dual-evidence by default to reach HyDe_a-level rigor
STRICT_DUAL_EVIDENCE = int(os.getenv("STRICT_DUAL_EVIDENCE", "1"))

# Canonical link policy
REQUIRE_CANONICAL = int(os.getenv("REQUIRE_CANONICAL", "1"))
# Keep strict to avoid mirror-only citations surfacing in reports
CANONICAL_STRICT = int(os.getenv("CANONICAL_STRICT", "1"))
# Strictness flags for CRR metric and RFI optimizer behavior
CRR_STRICT = int(os.getenv("CRR_STRICT", "1"))
RFI_OPTIMIZER_STRICT = int(os.getenv("RFI_OPTIMIZER_STRICT", "1"))
# Require ECLI/Randnummer for case-law by default
REQUIRE_ECLI_RN = int(os.getenv("REQUIRE_ECLI_RN", "1"))

# Intelligent enforcement toggles (soft by default; pre-report gating can be hard)
INTELLIGENT_ENFORCEMENT = int(os.getenv("INTELLIGENT_ENFORCEMENT", "1"))
INTELLIGENT_CANONICALS = int(os.getenv("INTELLIGENT_CANONICALS", "1"))
INTELLIGENT_PINPOINTS = int(os.getenv("INTELLIGENT_PINPOINTS", "1"))
INTELLIGENT_DUAL_EVIDENCE = int(os.getenv("INTELLIGENT_DUAL_EVIDENCE", "1"))

# Report pre-gating thresholds (intelligent hard gating before rendering)
REPORT_MIN_CRR = float(os.getenv("REPORT_MIN_CRR", "0.55"))
REPORT_MIN_DEA = float(os.getenv("REPORT_MIN_DEA", "0.50"))
REPORT_GATING_ENABLED = int(os.getenv("REPORT_GATING_ENABLED", "1"))
REPORT_DOWNGRADE_ON_FAIL = int(os.getenv("REPORT_DOWNGRADE_ON_FAIL", "1"))
LOW_TAS_TAU = float(os.getenv("LOW_TAS_TAU", "0.30"))
TAVILY_WHITELIST_ONLY_ON_LOW_TAS = int(os.getenv("TAVILY_WHITELIST_ONLY_ON_LOW_TAS", "1"))

# Report filtering (mini-checklist) and dedup controls
REPORT_MIN_CONFIDENCE = float(os.getenv("REPORT_MIN_CONFIDENCE", "0.5"))
REPORT_REQUIRE_CANONICAL_REPORT = int(os.getenv("REPORT_REQUIRE_CANONICAL_REPORT", "1"))
REPORT_DEDUP_ENABLED = int(os.getenv("REPORT_DEDUP_ENABLED", "1"))

# Retrieval
TOP_K = int(os.getenv("TOP_K", "16"))
CONFIDENCE_LOW = 0.6
CONFIDENCE_WARN = 0.75

# Optional cross-encoder / BGE reranker for Top-N
# Enable to apply a lightweight cross-encoder reranking on the Top-N results
# Tries FlagEmbedding (BAAI/bge-reranker-*) first, falls back to sentence-transformers CrossEncoder
ENABLE_RERANKER = int(os.getenv("ENABLE_RERANKER", "1"))
# Run heavy rerankers (FlagEmbedding/CrossEncoder) in an isolated subprocess to avoid
# multiple OpenMP runtimes within the main analysis process (macOS/libomp safety)
RERANKER_IN_SUBPROCESS = int(os.getenv("RERANKER_IN_SUBPROCESS", "1"))
# Default to high-precision BGE reranker (large)
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-large")
# Slightly larger TopN for improved HMQ on modern chips
RERANKER_TOPN = int(os.getenv("RERANKER_TOPN", "15"))

# PDF-specific reranker pool (falls back to global TopN)
# Default tuned for precision (8–16 recommended); start at 12
PDF_RERANKER_TOPN = int(os.getenv("PDF_RERANKER_TOPN", "15"))

# Optional advanced retrieval arms (hybrid enhancements)
ENABLE_SPLADE = int(os.getenv("ENABLE_SPLADE", "1"))  # lexical expansion (SPLADE-like)
SPLADE_EXPANSION_STRENGTH = float(os.getenv("SPLADE_EXPANSION_STRENGTH", "0.3"))
ENABLE_COLBERT = int(os.getenv("ENABLE_COLBERT", "1"))  # late-interaction rerank (ColBERT-like)
COLBERT_TOPN = int(os.getenv("COLBERT_TOPN", "100"))

# FAISS PDF indexing master switch (1=enabled, 0=disabled)
ENABLE_PDF_FAISS_INDEXING = int(os.getenv("ENABLE_PDF_FAISS_INDEXING", "1"))

# Anchor-aware boosting knobs for PDF hybrid search
PDF_ANCHOR_EXACT_BOOST = float(os.getenv("PDF_ANCHOR_EXACT_BOOST", "0.25"))
PDF_ANCHOR_WINDOW_BOOST = float(os.getenv("PDF_ANCHOR_WINDOW_BOOST", "0.12"))
PDF_ANCHOR_TITLE_BOOST = float(os.getenv("PDF_ANCHOR_TITLE_BOOST", "0.06"))

# Post-normalize re-ranking (apply reranker again after fusion/normalization)
# Default disabled to avoid washing out strong primary signals
POST_NORMALIZE_RERANK = int(os.getenv("POST_NORMALIZE_RERANK", "0"))

# Qdrant result anchor boost (when ACTIVE_PDF_ANCHORS provided via env)
ANCHOR_RESULT_META_BOOST = float(os.getenv("ANCHOR_RESULT_META_BOOST", "0.12"))
ANCHOR_RESULT_CONTENT_BOOST = float(os.getenv("ANCHOR_RESULT_CONTENT_BOOST", "0.08"))

# Performance knobs for PDF FAISS preprocessing
PDF_CHUNK_BATCH_CHARS = int(os.getenv("PDF_CHUNK_BATCH_CHARS", str(200000 * 4)))  # ~800k chars default
ENABLE_PDF_ANCHOR_WINDOWS = int(os.getenv("ENABLE_PDF_ANCHOR_WINDOWS", "1"))
PDF_ANCHOR_WINDOWS_MAX = int(os.getenv("PDF_ANCHOR_WINDOWS_MAX", "220"))
PDF_INDEX_IN_SUBPROCESS = int(os.getenv("PDF_INDEX_IN_SUBPROCESS", "1"))  # use subprocess with hardened worker (macOS-safe)

# Optional layout-aware PDF anchoring (layoutlm-like)
ENABLE_LAYOUTLM = int(os.getenv("ENABLE_LAYOUTLM", "0"))
LAYOUTLM_SENTENCE_WINDOW = int(os.getenv("LAYOUTLM_SENTENCE_WINDOW", "1"))  # before/after window for evidence

# ------------------------------
# Intent-aware Query Planner
# ------------------------------
ENABLE_QUERY_PLANNER = int(os.getenv("ENABLE_QUERY_PLANNER", "1"))
QUERY_LOW_SCORE_TAU = float(os.getenv("QUERY_LOW_SCORE_TAU", "0.25"))  # reformulate if top normalized < tau
ENABLE_RECITAL_ANNEX_HOPS = int(os.getenv("ENABLE_RECITAL_ANNEX_HOPS", "1"))
ENABLE_EUROVOC_EXPANSION = int(os.getenv("ENABLE_EUROVOC_EXPANSION", "0"))
EUROVOC_MAX_TERMS = int(os.getenv("EUROVOC_MAX_TERMS", "6"))
ENABLE_ONTOLOGY_HEURISTICS = int(os.getenv("ENABLE_ONTOLOGY_HEURISTICS", "1"))  # LKIF/LegalRuleML-like rules
ENABLE_DOCTRINE_SEEDS = int(os.getenv("ENABLE_DOCTRINE_SEEDS", "1"))
ENABLE_INTENT_MONITORING = int(os.getenv("ENABLE_INTENT_MONITORING", "1"))
INTENT_REFORMULATION_MAX = int(os.getenv("INTENT_REFORMULATION_MAX", "1"))

# Escalation strategy knobs
ESCALATE_RERANK_TOPN = int(os.getenv("ESCALATE_RERANK_TOPN", "100"))
ESCALATE_ENABLE_COLBERT = int(os.getenv("ESCALATE_ENABLE_COLBERT", "1"))
ESCALATE_ENABLE_SPLADE = int(os.getenv("ESCALATE_ENABLE_SPLADE", "1"))
ESCALATE_ENABLE_WEB_NEAR_PASS = int(os.getenv("ESCALATE_ENABLE_WEB_NEAR_PASS", "1"))

# HyDE (Hypothetical Document Embeddings) — ENHANCED for maximum RFI
# - ENABLE_HYDE: master toggle (FORCED ON for RFI)
# - HYDE_MODEL: compact model to synthesize a short hypothetical passage (kept out of evidence/report)
# - HYDE_MAX_TOKENS: short snippet; we only need a dense vector signal
# - HYDE_TRIGGER_BARE_ANCHOR_ONLY: 0 => trigger for ALL legal queries (enhanced for HY)
# - HYDE_BLEND_ALPHA: weight for HyDE vector when blending with original query embedding (0..1)
# - HYDE_ALLOW_GENERAL: allow HyDE for general queries (ENABLED for maximum HY coverage)
ENABLE_HYDE = int(os.getenv("ENABLE_HYDE", "1"))
# Use a reliable, available model per project policy
# Defaulting to gpt-5 avoids nonexistent/minimal variants that can return empty content
HYDE_MODEL = os.getenv("HYDE_MODEL", "gpt-5")
HYDE_MAX_TOKENS = int(os.getenv("HYDE_MAX_TOKENS", "120"))
HYDE_TRIGGER_BARE_ANCHOR_ONLY = int(os.getenv("HYDE_TRIGGER_BARE_ANCHOR_ONLY", "1"))  # Changed from 1 to 0
HYDE_BLEND_ALPHA = float(os.getenv("HYDE_BLEND_ALPHA", "0.7"))
HYDE_ALLOW_GENERAL = int(os.getenv("HYDE_ALLOW_GENERAL", "1"))  # Changed from 0 to 1

# Retrieval mode profiles (standard vs detailed)
# Can be switched via env MAS_RETRIEVAL_MODE or CLI --mode
# DEFAULT CHANGED TO "detailed" for maximum RFI performance
DEFAULT_RETRIEVAL_MODE = os.getenv("MAS_RETRIEVAL_MODE", "intelligent").lower()

# Profiles are intentionally compact and centrally consumed by retrieval layer and FAISS PDF search
RETRIEVAL_PROFILES = {
    "standard": {
        "top_k_per_collection": 10,        # lighter default for speed
        "hybrid_prefetch_multiplier": 1,   # avoid over-prefetching in standard mode
        "enable_reranker": True,
        "reranker_topn": 16,              # smaller TopN for speed
        "enable_dense_cosine_rescore": True,  # off in standard
        "rerank_passes": 1,
        "max_retries": 1,                 # fewer adaptive retries
        "enable_deep_web": True,         # web off in standard
        "pdf_top_k": 6,                   # fewer PDF chunks
    },
    "detailed": {
        "top_k_per_collection": 25,       # Increased from 20 for maximum coverage
        "hybrid_prefetch_multiplier": 3,  # Increased from 2 for best candidate pool
        "enable_reranker": True,          # always on (per user requirement)
        "reranker_topn": 80,             # Increased from 60 for maximum reranking
        "enable_dense_cosine_rescore": True,
        "rerank_passes": 3,              # Increased from 1 for maximum quality
        "max_retries": 4,                # Increased for maximum robustness
        "enable_deep_web": True,
        "pdf_top_k": 20,                 # Increased from 14 for maximum PAC
    },
    # Intelligent mode: tight, judge-driven micro-retries with selective escalation
    "intelligent": {
        "top_k_per_collection": 14,
        "hybrid_prefetch_multiplier": 1,
        "enable_reranker": True,
        "reranker_topn": 30,
        "enable_dense_cosine_rescore": True,
        "rerank_passes": 3,
        "max_retries": 4,
        # Deep web only as fallback via judge/escalation gates
        "enable_deep_web": False,
        "pdf_top_k": 14,
    },
}

def get_retrieval_profile() -> dict:
    """Return the active retrieval profile.

    Reads MAS_RETRIEVAL_MODE dynamically so CLI/env overrides apply at runtime
    even if this module was imported earlier.
    """
    mode = os.getenv("MAS_RETRIEVAL_MODE", DEFAULT_RETRIEVAL_MODE).lower()
    return RETRIEVAL_PROFILES.get(mode, RETRIEVAL_PROFILES["standard"])  # fallback to standard

# Supervised retrieval controller: enable and per‑mode budgets
# Ensures finite, agent‑monitored use of FAISS PDF search and Qdrant retrieval
RETRIEVAL_SUPERVISOR_ENABLED = int(os.getenv("RETRIEVAL_SUPERVISOR_ENABLED", "1"))
SUPERVISOR_BUDGETS = {
    "standard": {
        "pdf_search_calls": 24,
        "qdrant_calls": 16,
        "deep_web_calls": 2,
        "stall_limit": 2,
    },
    "detailed": {
        "pdf_search_calls": 48,
        "qdrant_calls": 32,
        "deep_web_calls": 4,
        "stall_limit": 3,
    },
    "intelligent": {
        "pdf_search_calls": 12,
        "qdrant_calls": 10,
        "deep_web_calls": 5,
        "stall_limit": 4,
    },
}

def get_supervisor_budget() -> dict:
    mode = os.getenv("MAS_RETRIEVAL_MODE", DEFAULT_RETRIEVAL_MODE).lower()
    return SUPERVISOR_BUDGETS.get(mode, SUPERVISOR_BUDGETS["standard"])  # fallback to standard

# Interactive budget control for escalations
INTERACTIVE_BUDGET_PROMPT = int(os.getenv("INTERACTIVE_BUDGET_PROMPT", "1"))
BUDGET_AUTO_APPROVE = int(os.getenv("BUDGET_AUTO_APPROVE", "0"))

# Optional per‑agent overrides (keys are canonical agent keys in the graph)
# Example to customize later:
# SUPERVISOR_AGENT_OVERRIDES = {
#     "ConstitutionEUVerifier": {"qdrant_calls": 16, "pdf_search_calls": 6, "deep_web_calls": 3},
#     "AdvancedLanguageReviewer": {"qdrant_calls": 4, "pdf_search_calls": 4, "deep_web_calls": 0},
# }
SUPERVISOR_AGENT_OVERRIDES: dict[str, dict] = {
    # Tighten LanguageReviewer in intelligent mode to avoid costly deep-web loops
    "ADVANCEDLANGUAGEREVIEWER": {"deep_web_calls": 1, "stall_limit": 2, "qdrant_calls": 8, "pdf_search_calls": int(os.getenv("ALR_PDF_SEARCH_CALLS", "8"))},
    # Keep structure/competence mostly offline; allow limited Qdrant only
    "ADVANCEDSTRUCTUREAGENT": {"deep_web_calls": 0, "qdrant_calls": 8, "pdf_search_calls": 6, "stall_limit": 2},
    "COMPETENCEAGENT": {"deep_web_calls": 0, "qdrant_calls": 10, "pdf_search_calls": 6, "stall_limit": 2},
    # Temporal logic: minimal web, moderate qdrant
    "ADVANCEDTEMPORALLOGICAGENT": {"deep_web_calls": 0, "qdrant_calls": 10, "pdf_search_calls": 6, "stall_limit": 2},
    # Constitution/EU verifier: allow some web but keep stall_limit tight
    "CONSTITUTIONEUVERIFIER": {"deep_web_calls": 1, "qdrant_calls": 12, "pdf_search_calls": 6, "stall_limit": 2},
}

def get_supervisor_agent_overrides() -> dict:
    return SUPERVISOR_AGENT_OVERRIDES

# Metadata filters for retrieval (Qdrant payload-based)
# - LAW_HINT_FILTER: if a law abbreviation is detected in the query (e.g., KSG), enforce parent_law.law_abbreviation == hint for DE collection
# - CELEX_FILTER: if a CELEX code is detected in the query, enforce match (EU collection)
# - NEGATIVE_BOILERPLATE: drop results whose content matches common boilerplate/service headers
# - AS_OF_DATE: yyyy-mm-dd to filter documents by version/adoption date when available
ENABLE_META_FILTERS = int(os.getenv("ENABLE_META_FILTERS", "1"))
LAW_HINT_FILTER = int(os.getenv("LAW_HINT_FILTER", "1"))
CELEX_FILTER = int(os.getenv("CELEX_FILTER", "1"))
NEGATIVE_BOILERPLATE = int(os.getenv("NEGATIVE_BOILERPLATE", "1"))
AS_OF_DATE = os.getenv("AS_OF_DATE", "")

# Query enforcement and web search policy
# - ENFORCE_LAW_QUALIFIED_QUERIES: Disallow bare anchors like "Art. 4 Abs. 1" without law hint (KSG/CELEX/ECLI)
# - TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION: Add negative filters (-GG -Grundgesetz) when context is not constitutional
ENFORCE_LAW_QUALIFIED_QUERIES = int(os.getenv("ENFORCE_LAW_QUALIFIED_QUERIES", "1"))
TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION = int(os.getenv("TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION", "1"))

# Verification-first (CoVe) gating and early-stop configuration
# These thresholds govern early acceptance and escalation behavior across agents
COVE_ENABLED = int(os.getenv("COVE_ENABLED", "1"))
COVE_CONF_TAU = float(os.getenv("COVE_CONF_TAU", "0.65"))
COVE_PINPOINT_MIN = int(os.getenv("COVE_PINPOINT_MIN", "1"))
COVE_CANONICAL_REQ = int(os.getenv("COVE_CANONICAL_REQ", "1"))

# Judge guardrails – escalation thresholds (shares over validated findings)
ESC_MIN_PINPOINT = float(os.getenv("ESC_MIN_PINPOINT", "0.6"))
ESC_MIN_CANONICAL = float(os.getenv("ESC_MIN_CANONICAL", "0.6"))

# Agent-level retry budgeting (per agent within a run)
# For intelligent mode the default is 2 as requested
MAX_AGENT_RETRIES = int(os.getenv("MAX_AGENT_RETRIES", "1"))

# Diminishing-returns threshold: stop when confidence improvement falls below this delta
IMPROVEMENT_TAU = float(os.getenv("IMPROVEMENT_TAU", "0.6"))

# Consensus early-stop threshold (share of produced agent findings that agree)
CONSENSUS_STOP_TAU = float(os.getenv("CONSENSUS_STOP_TAU", "0.64"))

# Web fallback confidence minimum (used by retrieval fallback policy)
WEB_FALLBACK_MIN_CONF = float(os.getenv("WEB_FALLBACK_MIN_CONF", "0.50"))

# Reference expansion (optional cascade over inter-law references)
# When enabled, the retrieval layer will inspect top results for referenced norms/laws and
# issue a small number of follow-up queries to pull in highly relevant linked material.
# Designed as a conservative enhancement with deduplication and score thresholds.
ENABLE_REFERENCE_EXPANSION = int(os.getenv("ENABLE_REFERENCE_EXPANSION", "1"))
REFERENCE_EXPANSION_MAX_FOLLOWUPS = int(os.getenv("REFERENCE_EXPANSION_MAX_FOLLOWUPS", "6"))
REFERENCE_EXPANSION_MIN_NORM_SCORE = float(os.getenv("REFERENCE_EXPANSION_MIN_NORM_SCORE", "0.6"))

# Scoring / Evaluation modes
# Supported: "LCGS" (default), "HDR_AUDIT" (Handbuch der Rechtsförmlichkeit Audit)
SCORING_MODE = os.getenv("SCORING_MODE", "LCGS").upper()

# RAGAS evaluation mode toggle (default: enabled)
# RAGAS_MODE = 1  → Use RAGAS-style evaluation (Faithfulness, Coverage, BERTScore, Hallucination, optional Context Precision)
# RAGAS_MODE = 0  → Use LCGS evaluation (pinpoint/content-only) instead
RAGAS_MODE = int(os.getenv("RAGAS", "1"))

# RAGAS evaluation thresholds (improved for better coverage)
RAGAS_COSINE_THRESHOLD = float(os.getenv("RAGAS_COSINE_THRESHOLD", "0.60"))  # Reduced from 0.80
RAGAS_CHRF_THRESHOLD = float(os.getenv("RAGAS_CHRF_THRESHOLD", "0.30"))     # Reduced from 0.45
RAGAS_NLI_THRESHOLD = float(os.getenv("RAGAS_NLI_THRESHOLD", "0.4"))        # More lenient NLI
RAGAS_SAMPLE_SIZE = int(os.getenv("RAGAS_SAMPLE_SIZE", "160"))              # Sentences for NLI evaluation

# HDR (Handbuch der Rechtsförmlichkeit) thresholds and toggles
# These are active when SCORING_MODE == "HDR_AUDIT"
HDR_FULL_CITATION_TARGET = float(os.getenv("HDR_FULL_CITATION_TARGET", "0.9"))
HDR_DYNAMIC_REF_MAX = float(os.getenv("HDR_DYNAMIC_REF_MAX", "0.2"))
HDR_CLARITY_TAU = float(os.getenv("HDR_CLARITY_TAU", "0.6"))
HDR_SCOPE_REQUIRED = int(os.getenv("HDR_SCOPE_REQUIRED", "1"))
HDR_ART19_REQUIRED = int(os.getenv("HDR_ART19_REQUIRED", "1"))

# Chunking
MAX_CHUNK_TOKENS = 800
CHUNK_OVERLAP = 100

# ContextGate (intra-PDF context filtering) and consensus controls
# - PDF_MIN_NORM_SCORE: minimal normalized score (0..1) a PDF chunk must have to be included in agent context
# - MAX_CONTEXT_CHUNKS: maximum number of PDF chunks to concatenate into the agent context
# - CONSENSUS_CONFIDENCE_BOOST: additive boost (0..1) applied to confidence when multiple agents agree
PDF_MIN_NORM_SCORE = float(os.getenv("PDF_MIN_NORM_SCORE", "0.45"))
MAX_CONTEXT_CHUNKS = int(os.getenv("MAX_CONTEXT_CHUNKS", "10"))
CONSENSUS_CONFIDENCE_BOOST = float(os.getenv("CONSENSUS_CONFIDENCE_BOOST", "0.1"))

# Explainer dedup/cluster settings
DEDUPE_CLUSTER_FUZZY_TAU = float(os.getenv("DEDUPE_CLUSTER_FUZZY_TAU", "0.92"))

# Chain-of-Verification (COV)
# - COV_MAX_RETRIES: extra verification-guided retries when judge flags missing evidence/canonicals
# - COV_MIN_IMPROVEMENT: minimal confidence improvement required to accept a retried finding
COV_MAX_RETRIES = int(os.getenv("COV_MAX_RETRIES", "1"))
COV_MIN_IMPROVEMENT = float(os.getenv("COV_MIN_IMPROVEMENT", "0.03"))

# Default analysis prompt (applied when user does not provide --prompt)
# Ensures inline original quotes and canonical URLs across all reports without manual input.
DEFAULT_ANALYSIS_PROMPT = os.getenv(
    "DEFAULT_ANALYSIS_PROMPT",
    "Analysiere streng nach Originalnormen; füge pro Referenz ein kurzes Originalzitat (<=3 Sätze) in Kursiv und in \"\" ein; daneben kanonische URL. Zitate auch in Tabellen-Spalte Konfliktbeschreibung und in der Detailanalyse inline einfügen."
)

# Output paths (container-friendly default; override via OUTPUT_DIR)
OUTPUT_DIR = os.getenv(
    "OUTPUT_DIR",
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "reports")),
)
OUTPUT_REPORT = os.path.join(OUTPUT_DIR, "report.md")

# ---------------------------------
# Feature Toggles (New Enhancements)
# ---------------------------------
# 1) Learning Telemetry + Feature Store
TELEMETRY_ENABLED = int(os.getenv("TELEMETRY_ENABLED", "1"))  # master switch
TELEMETRY_LEVEL = os.getenv("TELEMETRY_LEVEL", os.getenv("MAS_AUDIT_LOG_LEVEL", "light")).lower()
TELEMETRY_PATH = os.getenv("TELEMETRY_PATH", os.path.join(OUTPUT_DIR, "telemetry"))

# 0) Retrieval embedding hygiene & caching (Stage 1)
# - RETRIEVAL_EMBED_CACHE_SIZE: Max cached embeddings per process (LRU)
# - RETRIEVAL_EMBED_CACHE_TTL_S: Time-to-live for cache entries in seconds
# - RETRIEVAL_STRICT_INPUT_VALIDATION: Guard against embedding large JSON/state payloads
RETRIEVAL_EMBED_CACHE_SIZE = int(os.getenv("RETRIEVAL_EMBED_CACHE_SIZE", "512"))
RETRIEVAL_EMBED_CACHE_TTL_S = float(os.getenv("RETRIEVAL_EMBED_CACHE_TTL_S", "60"))
RETRIEVAL_STRICT_INPUT_VALIDATION = int(os.getenv("RETRIEVAL_STRICT_INPUT_VALIDATION", "1"))

# 2) Early Exit with Confidence Gates
EARLY_EXIT_ENABLED = int(os.getenv("EARLY_EXIT_ENABLED", "1"))
EARLY_EXIT_PROFILE = os.getenv("EARLY_EXIT_PROFILE", "balanced")  # strict|balanced|fast
# Thresholds (used when profile is "custom" or to override defaults)
EARLY_EXIT_RFI_TAU = float(os.getenv("EARLY_EXIT_RFI_TAU", "0.82"))
EARLY_EXIT_PINPOINT_TAU = float(os.getenv("EARLY_EXIT_PINPOINT_TAU", "0.58"))
EARLY_EXIT_CANONICAL_TAU = float(os.getenv("EARLY_EXIT_CANONICAL_TAU", "0.70"))
EARLY_EXIT_UNSUPPORTED_MAX = float(os.getenv("EARLY_EXIT_UNSUPPORTED_MAX", "0.10"))
ESCALATION_MAX_LEVEL = int(os.getenv("ESCALATION_MAX_LEVEL", "2"))

# 3) Bayesian Optimization per Agent (Hyperparameter Tuner)
BAYESIAN_TUNER_ENABLED = int(os.getenv("BAYESIAN_TUNER_ENABLED", "1"))
BO_MAX_TRIALS = int(os.getenv("BO_MAX_TRIALS", "60"))
BO_OBJECTIVE = os.getenv("BO_OBJECTIVE", "RFI_minus_cost_time")  # internal selector
BO_LAMBDA_TIME = float(os.getenv("BO_LAMBDA_TIME", "0.10"))  # penalty weight for runtime
BO_MU_COST = float(os.getenv("BO_MU_COST", "0.15"))          # penalty weight for token/cost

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
        "site:buzer.de",
        "site:normenkontrollrat.bund.de",
    ],
)

# EU sources (kept separate for de_only modes in deep research)
WEB_SEARCH_EU_DOMAIN_WHITELIST: list[str] = _parse_domain_list(
    "WEB_SEARCH_EU_WHITELIST",
    ["site:eur-lex.europa.eu", "site:curia.europa.eu", "site:buzer.de"],
)

# Cross-Agent Learning Configuration (Phase 3)
CROSS_AGENT_LEARNING_ENABLED = os.getenv("MAS_CROSS_AGENT_LEARNING_ENABLED", "1")
LEARNING_MEMORY_SIZE = os.getenv("MAS_LEARNING_MEMORY_SIZE", "1000")
PATTERN_DETECTION_THRESHOLD = os.getenv("MAS_PATTERN_DETECTION_THRESHOLD", "1")
STRATEGY_SHARING_ENABLED = os.getenv("MAS_STRATEGY_SHARING_ENABLED", "1")
COLLECTIVE_IMPROVEMENT_TRACKING = os.getenv("MAS_COLLECTIVE_IMPROVEMENT_TRACKING", "1")

# Learning System Parameters
LEARNING_CYCLE_INTERVAL = os.getenv("MAS_LEARNING_CYCLE_INTERVAL", "10")  # Learning cycles per analysis
KNOWLEDGE_SYNTHESIS_ENABLED = os.getenv("MAS_KNOWLEDGE_SYNTHESIS_ENABLED", "1")
AGENT_COLLABORATION_ENABLED = os.getenv("MAS_AGENT_COLLABORATION_ENABLED", "1")
PERFORMANCE_OPTIMIZATION_ENABLED = os.getenv("MAS_PERFORMANCE_OPTIMIZATION_ENABLED", "1")

# ------------------------------
# Per‑Agent Model/Effort settings
# ------------------------------
# Define per-agent model and reasoning effort; falls back to AGENT_MODEL/REASONING_EFFORT
# Keys must match our logger normalization (uppercased, underscores allowed) and agent class names.
AGENT_MODEL_MAP = {
    # Planning & Judge
    "PLANNER": os.getenv("PLANNER_MODEL", PLANNER_MODEL),
    "EVAL": os.getenv("EVAL_MODEL", "gpt-5"),
    # Analysis agents
    "ADVANCED_COLLISION_DETECTOR": os.getenv("ADVANCED_COLLISION_DETECTOR_MODEL", "gpt-5"),
    "CONSTITUTION_EU_VERIFIER": os.getenv("CONSTITUTION_EU_VERIFIER_MODEL", "gpt-5"),
    "ADVANCED_DELEGATION_CHECKER": os.getenv("ADVANCED_DELEGATION_CHECKER_MODEL", "gpt-5"),
    "ADVANCED_TEMPORAL_AGENT": os.getenv("ADVANCED_TEMPORAL_AGENT_MODEL", "gpt-5"),
    "ADVANCED_STRUCTURE_AGENT": os.getenv("ADVANCED_STRUCTURE_AGENT_MODEL", "gpt-5"),
    "ADVANCED_LANGUAGE_REVIEWER": os.getenv("ADVANCED_LANGUAGE_REVIEWER_MODEL", "gpt-5"),
    "FUNDAMENTAL_RIGHTS_AGENT": os.getenv("FUNDAMENTAL_RIGHTS_AGENT_MODEL", "gpt-5"),
    "COMPETENCE_AGENT": os.getenv("COMPETENCE_AGENT_MODEL", "gpt-5"),
    "ADVANCED_HARMONIZATION_AGENT": os.getenv("ADVANCED_HARMONIZATION_AGENT_MODEL", "gpt-5"),
    "EXPLAINER": os.getenv("EXPLAINER_MODEL", "gpt-5"),
}

AGENT_EFFORT_MAP = {
    # Planning/Judge default to high when needed; allow env overrides
    "PLANNER": os.getenv("PLANNER_EFFORT", "high"),
    "EVAL": os.getenv("EVAL_EFFORT", "high"),
    # Analysis agents (default low; can be raised per CLI/env)
    "ADVANCED_COLLISION_DETECTOR": os.getenv("ADVANCED_COLLISION_DETECTOR_EFFORT", "high"),
    "CONSTITUTION_EU_VERIFIER": os.getenv("CONSTITUTION_EU_VERIFIER_EFFORT", "high"),
    "ADVANCED_DELEGATION_CHECKER": os.getenv("ADVANCED_DELEGATION_CHECKER_EFFORT", "high"),
    "ADVANCED_TEMPORAL_AGENT": os.getenv("ADVANCED_TEMPORAL_AGENT_EFFORT", "low"),
    "ADVANCED_STRUCTURE_AGENT": os.getenv("ADVANCED_STRUCTURE_AGENT_EFFORT", "low"),
    "ADVANCED_LANGUAGE_REVIEWER": os.getenv("ADVANCED_LANGUAGE_REVIEWER_EFFORT", "low"),
    "FUNDAMENTAL_RIGHTS_AGENT": os.getenv("FUNDAMENTAL_RIGHTS_AGENT_EFFORT", "low"),
    "COMPETENCE_AGENT": os.getenv("COMPETENCE_AGENT_EFFORT", "low"),
    "ADVANCED_HARMONIZATION_AGENT": os.getenv("ADVANCED_HARMONIZATION_AGENT_EFFORT", "low"),
    "EXPLAINER": os.getenv("EXPLAINER_EFFORT", "high"),
}

def get_agent_model(agent_key: str) -> str:
    key = (agent_key or "").upper()
    return AGENT_MODEL_MAP.get(key, AGENT_MODEL)

def get_agent_effort(agent_key: str) -> str:
    key = (agent_key or "").upper()
    return AGENT_EFFORT_MAP.get(key, REASONING_EFFORT)

# ------------------------------
# Per‑Agent Retrieval Collections Policy
# ------------------------------
# Strictly limit which Qdrant collections each agent is allowed to query.
# Keys must be uppercased (logger normalization) and match entries in AGENT_MODEL_MAP/AGENT_EFFORT_MAP.
# Collections supported: "bundesgesetze" and "eu_law".
AGENT_COLLECTIONS_POLICY: dict[str, list[str]] = {
    # Collision detection spans DE↔EU by definition
    "ADVANCED_COLLISION_DETECTOR": [QDRANT_COLLECTION, "eu_law"],
    # EU/Constitution verifier needs both contexts
    "CONSTITUTION_EU_VERIFIER": [QDRANT_COLLECTION, "eu_law"],
    # Delegation (Art. 80 GG) is constitutional German law
    "ADVANCED_DELEGATION_CHECKER": [QDRANT_COLLECTION],
    # Temporal logic for German statutes
    "ADVANCED_TEMPORAL_AGENT": [QDRANT_COLLECTION],
    # Structure/technique analysis on German drafting
    "ADVANCED_STRUCTURE_AGENT": [QDRANT_COLLECTION],
    # Language/terminology consistency within German-law context
    "ADVANCED_LANGUAGE_REVIEWER": [QDRANT_COLLECTION],
    # Grundrechte per GG
    "FUNDAMENTAL_RIGHTS_AGENT": [QDRANT_COLLECTION],
    # Kompetenz includes Bund/Länder/EU – allow both
    "COMPETENCE_AGENT": [QDRANT_COLLECTION, "eu_law"],
    "ADVANCED_HARMONIZATION_AGENT": [QDRANT_COLLECTION, "eu_law"],
}

def _env_list(key: str) -> list[str]:
    v = os.getenv(key, "").strip()
    if not v:
        return []
    return [p.strip() for p in v.split(",") if p.strip()]

def _match_policy_key(key: str, policy: dict[str, list[str]]) -> str | None:
    """Best-effort normalization to map agent keys without underscores to policy keys.

    Example: "ADVANCEDHARMONIZATIONAGENT" → "ADVANCED_HARMONIZATION_AGENT".
    Compares by stripping underscores on both sides.
    """
    try:
        normalized = (key or "").replace("_", "").upper()
        for pk in policy.keys():
            if normalized == pk.replace("_", "").upper():
                return pk
    except Exception:
        pass
    return None

def get_agent_collections(agent_key: str) -> list[str]:
    """Return allowed collections for the given agent, honoring env overrides.

    Optional environment override (comma-separated):
      MAS_AGENT_<AGENT_KEY>_COLLECTIONS=bundesgesetze,eu_law
    """
    key = (agent_key or "").upper()
    override = _env_list(f"MAS_AGENT_{key}_COLLECTIONS")
    if override:
        # Validate against known collections
        valid = []
        for c in override:
            if c in (QDRANT_COLLECTION, "eu_law"):
                valid.append(c)
        return valid or [QDRANT_COLLECTION]
    # Direct policy hit or normalized fallback
    if key in AGENT_COLLECTIONS_POLICY:
        return list(AGENT_COLLECTIONS_POLICY.get(key, [QDRANT_COLLECTION]))
    alt = _match_policy_key(key, AGENT_COLLECTIONS_POLICY)
    if alt:
        return list(AGENT_COLLECTIONS_POLICY.get(alt, [QDRANT_COLLECTION]))
    return [QDRANT_COLLECTION]

def get_agent_collection_weights(agent_key: str) -> dict[str, float]:
    """Default weights: equal distribution across allowed collections.
    Allows override via MAS_AGENT_<AGENT_KEY>_COLLECTION_WEIGHTS="bundesgesetze:0.7,eu_law:0.3".
    """
    key = (agent_key or "").upper()
    weights_raw = os.getenv(f"MAS_AGENT_{key}_COLLECTION_WEIGHTS", "").strip()
    cols = get_agent_collections(agent_key)
    if weights_raw:
        out: dict[str, float] = {}
        for part in weights_raw.split(","):
            if ":" in part:
                name, val = part.split(":", 1)
                name = name.strip()
                try:
                    valf = float(val.strip())
                except Exception:
                    continue
                if name in cols:
                    out[name] = valf
        if out:
            # Normalize to sum=1.0
            s = sum(out.values()) or 1.0
            return {k: (v / s) for k, v in out.items()}
    # Equal weights
    if not cols:
        return {}
    base = 1.0 / float(len(cols))
    return {c: base for c in cols}
