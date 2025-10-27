# MAT - Multi-Agent Legislative Analysis System

## Technical Documentation

### Table of Contents

1. [System Overview](#system-overview)
2. [Architecture](#architecture)
3. [Core Technologies & Frameworks](#core-technologies--frameworks)
4. [Agents](#agents)
5. [Tools & Infrastructure](#tools--infrastructure)
6. [Workflow & Orchestration](#workflow--orchestration)
7. [Retrieval System](#retrieval-system)
8. [Memory System](#memory-system)
9. [Quality Metrics](#quality-metrics)
10. [Installation & Setup](#installation--setup)
11. [Usage](#usage)
12. [Configuration](#configuration)
13. [Output & Reports](#output--reports)

---

## System Overview

MAT (Multi-Agent Legislative Analysis System) is an advanced AI-powered system designed for comprehensive legal document analysis, with specialized focus on German federal law (Bundesgesetze) and EU law compliance verification. The system employs a sophisticated multi-agent architecture to perform collision detection, constitutional verification, and comprehensive legislative analysis.

### Key Capabilities

- **Multi-Agent Analysis**: Nine specialized agents working collaboratively for comprehensive legal review
- **Dual Collection Support**: Simultaneous analysis across German federal law (bundesgesetze) and EU law collections
- **Advanced Retrieval**: FAISS-based PDF search combined with Qdrant vector database retrieval
- **Web Enhancement**: Real-time legal research integration via Tavily Search
- **Collision Detection**: Vertical (EU-National), horizontal (intra-national), and cross-system conflict identification
- **Quality Assurance**: Comprehensive RFI (Retrieval Fitness Index) metrics for analysis quality

### Primary Use Cases

- **Legislative Draft Analysis**: Comprehensive review of new law proposals
- **EU Compliance Verification**: Identifying deviations from EU directives
- **Constitutional Compliance**: Verification against German Basic Law (Grundgesetz)
- **Collision Detection**: Identifying conflicts between legal norms
- **Competence Verification**: Federal/state/EU jurisdiction analysis

---

## Architecture

### System Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            MAT System Overview                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌──────────────┐     HTTP/JSON-RPC + SSE     ┌──────────────┐              │
│  │  Web UI      │◀───────────────────────────▶│  A2A Adapter  │              │
│  │ (Next.js)    │                             │  (FastAPI)    │              │
│  └──────────────┘                             └──────┬───────┘              │
│                                                    │ launches CLI           │
│                                                    ▼                        │
│  ┌──────────────┐      ┌──────────────┐      ┌────────────┐                 │
│  │   CLI Entry  │─────▶│  LangGraph   │─────▶│   Agents   │                 │
│  │  (main.py)   │      │  StateGraph  │      │ (special.) │                 │
│  └──────────────┘      └──────────────┘      └────────────┘                 │
│                                │                                             │
│                                ▼                                             │
│  ┌────────────────────────────────────────────────────────────────────────┐  │
│  │                   Retrieval & Research Layer                           │  │
│  ├────────────────────────────────────────────────────────────────────────┤  │
│  │  FAISS PDF  │  Qdrant Vector  │  Tavily Web  │  HyDE  │ Rerankers      │  │
│  └────────────────────────────────────────────────────────────────────────┘  │
│                                │                                             │
│                                ▼                                             │
│  ┌────────────────────────────────────────────────────────────────────────┐  │
│  │                          Memory System                                 │  │
│  ├────────────────────────────────────────────────────────────────────────┤  │
│  │ Semantic (Qdrant) │ Episodic (Qdrant) │ Procedural (Filesystem)       │  │
│  └────────────────────────────────────────────────────────────────────────┘  │
│                                │                                             │
│                                ▼                                             │
│  ┌────────────────────────────────────────────────────────────────────────┐  │
│  │                 Quality & Optimization Layer                            │  │
│  ├────────────────────────────────────────────────────────────────────────┤  │
│  │ RFI Metrics │ Evidence Gates │ Citation/Link Resolver │ Reranking      │  │
│  └────────────────────────────────────────────────────────────────────────┘  │
│                                                                             │
│  ┌────────────────────────────┐     ┌─────────────────────────────────────┐ │
│  │       Persistence/IO       │     │               Outputs              │ │
│  ├────────────────────────────┤     ├─────────────────────────────────────┤ │
│  │ History (SQLite)          │     │ reports/*.md, reports/*.pdf        │ │
│  │ Artifacts (reports/,      │     │ eval_results_RFI.csv               │ │
│  │ uploads/, feedback/)      │     │ telemetry/audit_*.jsonl            │ │
│  └────────────────────────────┘     └─────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Workflow Execution Diagram

To complement the layered overview, the following Mermaid flowchart outlines the end-to-end analysis pipeline, highlighting how each agent coordinates with the shared toolchain to deliver validated findings and reports. Visual schematics such as this are shown to improve collaborative understanding of complex software workflows (Storey & Šašinka, 2011).

```mermaid
flowchart TD
    start([CLI Entry<br/>main.py]) --> preprocess[[Preprocessing<br/>pdf_loader.py<br/>faiss_pdf_store.py<br/>memory_store.py]]
    preprocess --> planner[[AdvancedPlannerAgent<br/>planner_agent.py<br/>query_planner.py]]
    planner --> scratchpad[[Scratchpad & Budgets<br/>AgentScratchpad<br/>_RetrievalSupervisor]]

    scratchpad --> constitution[[ConstitutionEUVerifier<br/>retrieval.py<br/>tavily_search.py<br/>deep_verify.py]]
    scratchpad --> collision[[AdvancedCollisionDetector<br/>retrieval.py<br/>tavily_search.py<br/>deep_verify.py]]
    scratchpad --> harmonization[[AdvancedHarmonizationAgent<br/>retrieval.py]]
    scratchpad --> delegation[[AdvancedDelegationChecker<br/>retrieval.py<br/>tavily_search.py<br/>deep_verify.py]]
    scratchpad --> temporal[[AdvancedTemporalLogicAgent<br/>retrieval.py<br/>tavily_search.py]]
    scratchpad --> structure[[AdvancedStructureAgent<br/>retrieval.py<br/>tavily_search.py]]
    scratchpad --> language[[AdvancedLanguageReviewer<br/>retrieval.py<br/>tavily_search.py]]
    scratchpad --> rights[[FundamentalRightsAgent<br/>retrieval.py<br/>tavily_search.py]]
    scratchpad --> competence[[CompetenceAgent<br/>retrieval.py<br/>tavily_search.py]]

    constitution --> validation[[Validation & Canonicalization<br/>quality_gates.py<br/>deep_verify.py<br/>link_resolver.py]]
    collision --> validation
    harmonization --> validation
    delegation --> validation
    temporal --> validation
    structure --> validation
    language --> validation
    rights --> validation
    competence --> validation

    validation --> rfi[[RFI Optimization<br/>rfi_optimizer.py<br/>rfi_metrics.py]]
    rfi --> explainer[[ExplainerAgent<br/>explainer.py<br/>tavily_search.py]]
    explainer --> evaluation[[Evaluation & Export<br/>eval_agent.py<br/>eval_lcgs.py<br/>md_to_pdf.py]]
    evaluation --> outputs([Outputs<br/>reports/*.md<br/>reports/*.pdf<br/>eval_results_RFI.csv])
```

### Core Design Principles

**Atomic Design Pattern**: The system follows Eric Frost's atomic design methodology:
- **Atoms**: Individual tools, retrieval functions, embedding models
- **Molecules**: Combined tools like FAISS+Qdrant hybrid search
- **Organisms**: Individual agents with complete analysis capabilities
- **Templates**: Workflow orchestration patterns
- **Pages**: Complete analysis pipelines

**Modular Architecture**: Each component is independently testable and replaceable.

**Clean Code Principles**: Adherence to SOLID principles, separation of concerns, and comprehensive error handling.

---

## Core Technologies & Frameworks

### Primary Frameworks

#### LangChain & LangGraph
- **Version**: LangChain 0.1.14+, LangGraph 0.0.20+
- **Purpose**: Agent orchestration, workflow management, and LCEL chain composition
- **Key Features**:
  - State management for multi-agent coordination
  - Conditional routing and branching logic
  - Streaming support for progressive results
  - LCEL (LangChain Expression Language) for chain composition

#### OpenAI
- **Models**: GPT-5 (primary), O3 (reasoning-intensive tasks)
- **Usage**: 
  - Agent reasoning and analysis
  - Embedding generation (text-embedding-3-large)
  - HyDE (Hypothetical Document Embeddings)

#### Qdrant
- **Version**: 1.9.1+
- **Purpose**: Vector database for legal document collections
- **Collections**:
  - `bundesgesetze`: German federal law
  - `eu_law`: EU directives and regulations
  - Memory collections (semantic, episodic)

#### FAISS
- **Purpose**: Fast similarity search for PDF document analysis
- **Features**:
  - In-memory vector indexing
  - Semantic chunk-level search
  - Anchor-aware boosting

### Supporting Technologies

#### PDF Processing
- **pdfplumber**: Text extraction from legal PDFs
- **pdf2image + pytesseract**: OCR for scanned documents

#### NLP & ML
- **sentence-transformers**: Cross-encoder reranking
- **FlagEmbedding**: BGE reranker for high-quality ranking
- **colbert-ai**: Late interaction reranking
- **transformers**: BERT-based NLI and scoring

#### Evaluation & Metrics
- **bert-score**: Semantic similarity evaluation
- **sacrebleu**: Translation quality metrics adapted for legal text
- **RAGAS**: Retrieval-augmented generation assessment

#### Web & APIs
- **Tavily Search**: Authoritative legal web search
- **FastAPI**: Agent-to-agent communication server
- **Uvicorn**: ASGI server for API endpoints

#### Data Processing
- **Pydantic**: Type-safe data validation and serialization
- **tiktoken**: Token counting for context management
- **numpy + scipy**: Numerical operations and scoring

---

## Agents

The system employs nine specialized agents, each responsible for specific aspects of legal analysis. All agents inherit from `BaseAgent` and implement the LCEL (LangChain Expression Language) chain composition pattern.

### 1. Planner Agent (`AdvancedPlannerAgent`)
**Model**: O3 with high reasoning effort  
**Purpose**: Orchestrates the multi-agent workflow and determines agent execution sequence.

**Responsibilities**:
- Analyze document context and complexity
- Determine which agents to activate
- Set research mode (standard/detailed/intelligent)
- Coordinate scratchpad communication between agents
- Prioritize EU-context analysis when detected

**Key Features**:
- Collision-aware planning
- Dashboard integration for visualization
- Custom prompt propagation
- Dynamic agent scheduling (auto or all mode)

### 2. Constitution & EU Verifier (`ConstitutionEUVerifier`)
**Model**: GPT-5  
**Purpose**: Verify compliance with German Basic Law (Grundgesetz) and EU law.

**Responsibilities**:
- Constitutional principle verification (Art. 1-19 GG)
- EU law primacy assessment
- Fundamental rights compliance
- Subsidiarity and proportionality checks

**Key Features**:
- Web enhancement for current case law
- FAISS-based evidence extraction
- Dual-evidence validation
- Canonical source resolution

### 3. Collision Detector (`AdvancedCollisionDetector`)
**Model**: GPT-5 with high reasoning effort  
**Purpose**: Detect and classify legal norm conflicts.

**Collision Types**:
- **Vertical**: EU law vs. national law
- **Horizontal**: Federal law vs. federal law
- **Cross-system**: Constitutional vs. administrative law

**Legal Principles Applied**:
- Lex superior (hierarchy)
- Lex specialis (specific over general)
- Lex posterior (newer over older)

**Key Features**:
- Scratchpad-based collision tracking
- Resolution strategy recommendations
- Severity classification (critical/high/medium/low)
- Principle-based conflict resolution

### 4. Harmonization Agent (`AdvancedHarmonizationAgent`)
**Model**: GPT-5 with high reasoning effort  
**Purpose**: Analyze EU harmonization requirements and opening clauses.

**Harmonization Profiles**:
- **Full Harmonization**: Complete EU specification
- **Minimum Harmonization**: EU baseline with national flexibility
- **Mixed**: Combination of full and minimum

**Key Features**:
- Opening clause detection
- National discretion identification
- Transposition deadline tracking
- Harmonization strategy recommendations

### 5. Delegation Checker (`AdvancedDelegationChecker`)
**Model**: GPT-5 with high reasoning effort  
**Purpose**: Verify legislative delegation compliance (Art. 80 GG).

**Responsibilities**:
- Authorization basis verification
- Content, purpose, and extent clarity
- Parliamentary reservation compliance
- Essential elements doctrine (Wesentlichkeitstheorie)

**Key Features**:
- Collision-aware delegation analysis
- Authorization chain tracking
- Clarity metric computation

### 6. Temporal Logic Agent (`AdvancedTemporalLogicAgent`)
**Model**: GPT-5 with low reasoning effort  
**Purpose**: Analyze temporal provisions and transitional rules.

**Responsibilities**:
- Entry-into-force provisions
- Transitional arrangements
- Sunset clauses
- Temporal collision detection (lex posterior)

**Key Features**:
- Timeline extraction
- Temporal conflict identification
- Grace period analysis

### 7. Structure Agent (`AdvancedStructureAgent`)
**Model**: GPT-5 with low reasoning effort  
**Purpose**: Verify legal drafting structure and technique.

**Responsibilities**:
- Section/paragraph organization
- Cross-reference accuracy
- Definition consistency
- Structural collision detection

**Key Features**:
- HDR (Handbuch der Rechtsförmlichkeit) compliance
- Clarity metrics
- Dynamic reference analysis

### 8. Language Reviewer (`AdvancedLanguageReviewer`)
**Model**: GPT-5 with low reasoning effort  
**Purpose**: Review legal language and terminology.

**Responsibilities**:
- Terminology consistency
- Clarity and precision assessment
- Gender-neutral language verification
- Legal term collision detection

**Key Features**:
- Term glossary building
- Scope block extraction
- Language quality metrics

### 9. Fundamental Rights Agent (`FundamentalRightsAgent`)
**Model**: GPT-5 with low reasoning effort  
**Purpose**: Verify fundamental rights compliance (Art. 1-19 GG).

**Responsibilities**:
- Individual fundamental rights verification
- Proportionality test (Verhältnismäßigkeit)
- Citation requirement (Zitiergebot Art. 19 II GG)
- Essential elements doctrine

**Key Features**:
- Rights-specific analysis
- Three-step proportionality test
- Justification assessment

### 10. Competence Agent (`CompetenceAgent`)
**Model**: GPT-5 with low reasoning effort  
**Purpose**: Verify legislative competence (Bund/Länder/EU).

**Responsibilities**:
- Federal competence verification (Art. 70-74 GG)
- Concurrent legislation assessment (Art. 72 GG)
- EU competence principles
- Subsidiarity verification

**Key Features**:
- Multi-level governance analysis
- Competence conflict detection
- Necessity justification assessment

### 11. Explainer Agent (`ExplainerAgent`)
**Model**: GPT-5 with high reasoning effort  
**Purpose**: Generate comprehensive human-readable reports.

**Responsibilities**:
- Findings synthesis and consolidation
- Dashboard-enhanced reporting
- Web-context integration
- Custom prompt application
- Evidence and citation formatting

**Key Features**:
- Structured markdown report generation
- RFI metrics reporting
- Deduplication and clustering
- Quality assessment integration

### 12. Cross-Agent Learner (`CrossAgentLearner`)
**Model**: GPT-5  
**Purpose**: System-wide learning and optimization.

**Responsibilities**:
- Pattern detection across analyses
- Agent performance monitoring
- Strategy sharing and improvement
- Knowledge synthesis

**Key Features**:
- Retrieval strategy optimization
- Collective improvement tracking
- Router guidance generation
- System diagnostic reporting

### 13. Evaluation Agent (`EvalAgent`)
**Model**: GPT-5 with high reasoning effort  
**Purpose**: Validate analysis quality against reference standards.

**Evaluation Modes**:
- **LCGS**: Legislative Content Generation Score
- **RAGAS**: Retrieval-augmented generation assessment
- **HDR**: Handbuch der Rechtsförmlichkeit audit

**Key Features**:
- Pinpoint accuracy assessment
- Citation quality evaluation
- Evidence validation
- Comparative analysis with reference documents

---

## Tools & Infrastructure

### Retrieval & Search Tools

#### `retrieval.py`
**Purpose**: Core retrieval orchestration for Qdrant collections.

**Key Functions**:
- `dual_collection_search()`: Hybrid search across bundesgesetze and eu_law
- `robust_smart_collection_search()`: Retry-aware retrieval with query variants
- `to_retrieval_items()`: Normalize Qdrant responses to RetrievalItem objects

**Advanced Features**:
- HyDE (Hypothetical Document Embeddings)
- Cross-encoder reranking (BGE, BAAI)
- SPLADE lexical expansion
- ColBERT late-interaction reranking
- Query intent planning
- Reference expansion (cross-law cascades)
- Embedding hygiene and LRU caching

#### `faiss_pdf_store.py`
**Purpose**: FAISS-based vector store for PDF document analysis.

**Key Functions**:
- `load_pdf_to_faiss()`: Index PDF with semantic chunking
- `search_pdf_faiss()`: Dense vector search over PDF chunks
- `search_pdf_hybrid()`: Hybrid FAISS + anchor-aware search
- `compare_pdf_with_laws()`: Direct PDF-to-Qdrant comparison
- `extract_pdf_anchors()`: Extract legal anchors (§, Art., etc.)

**Advanced Features**:
- Anchor-aware boosting
- Legal structure-based chunking
- Semantic window generation
- Subprocess-based indexing (macOS OpenMP safety)
- Context gate filtering

#### `tavily_search.py`
**Purpose**: Web search integration for current legal information.

**Key Functions**:
- `tavily_search()`: Authoritative legal web search
- `search_current_legal_context()`: Multi-finding web enhancement
- `search_legal_topic()`: Topic-specific legal research

**Features**:
- Domain whitelist enforcement (gesetze-im-internet.de, eur-lex.europa.eu, etc.)
- Intelligent query construction with legal context
- Authority score validation
- Fallback mechanisms for API failures

#### `query_planner.py`
**Purpose**: Intent-aware query planning and optimization.

**Key Functions**:
- `plan_queries()`: Generate optimized query variants
- Intent classification (case law, legislative, constitutional)
- Query reformulation for low-score scenarios
- Recital/annex hop detection
- EuroVoc expansion (optional)

### Quality & Validation Tools

#### `rfi_metrics.py`
**Purpose**: Compute Retrieval Fitness Index (RFI) for analysis quality.

**RFI Components** (7 metrics, weighted):
1. **PAC** (PDF Anchor Coverage): 25% - PDF section matches
2. **HMQ** (Hybrid Match Quality): 20% - Normalized retrieval scores
3. **LMR** (Law-hint/ECLI/CELEX Match Rate): 15% - Pinpoint citations
4. **CRR** (Canonical Resolution Rate): 10% - Official source URLs
5. **DEA** (Dual-Evidence Availability): 10% - Quote + URL pairs
6. **TAS** (Tavily Authority Score): 10% - Web research quality
7. **HY** (HyDE Yield): 10% - Hypothetical document usage

**Key Functions**:
- `compute_rfi_from_state()`: Calculate all RFI components
- `append_rfi_csv()`: Log RFI metrics to CSV
- Component-level gap analysis

#### `rfi_optimizer.py`
**Purpose**: Iterative RFI optimization to achieve target quality.

**Key Functions**:
- `rfi_optimizer.optimize()`: Iterative finding enhancement
- `analyze_rfi_gaps()`: Identify quality deficiencies
- Component-specific force-compliance functions
- Priority-based optimization (critical components first)

**Optimization Strategies**:
- FORCE canonical resolution via link_resolver
- FORCE web research when TAS=0
- FORCE dual-evidence creation
- FORCE PDF section matches
- Enhanced citation normalization

#### `quality_gates.py`
**Purpose**: Pre-report quality gating and intelligent enforcement.

**Key Functions**:
- `validate_phase1_gates()`: Multi-stage quality validation
- CoVe (Chain-of-Verification) implementation
- Report gating based on CRR/DEA thresholds
- Intelligent canonicals/pinpoints/dual-evidence enforcement

**Quality Thresholds**:
- Minimum CRR: 0.55
- Minimum DEA: 0.50
- Report downgrade on failure (optional)

#### `deep_verify.py`
**Purpose**: Evidence verification and dual-evidence gate enforcement.

**Key Functions**:
- `verify_pinpoint()`: Exact pinpoint validation
- `verify_evidence_window()`: Context window verification
- `check_dual_evidence()`: Quote + URL validation
- Fuzzy matching for normative references
- ECLI/Randnummer validation for case law

### Processing & Utilities

#### `citation_resolver.py`
**Purpose**: Canonical URL resolution for legal citations.

**Key Functions**:
- `resolve_citation()`: Map citations to official URLs
- `resolve_multiple()`: Batch resolution
- Law-hint inference from context
- Domain fallbacks for official sources

**Supported Citation Formats**:
- German federal law: § X Abs. Y GesetzAbbr
- EU law: CELEX:XYYYYLXXXX, Art. X Directive/Regulation
- Case law: ECLI:CC:YYYY:XXXX, Az. X XXX/XX

#### `norm_normalizer.py`
**Purpose**: Legal norm extraction and normalization.

**Key Functions**:
- `normalize_norm_refs_and_citations()`: Extract and normalize citations
- `extract_scope_block()`: Scope and purpose extraction
- `build_term_glossary()`: Legal term glossary generation
- `tag_cross_references()`: Cross-reference identification
- `detect_basic_rights_and_citation()`: Art. 1-19 GG detection
- `compute_clarity_metrics()`: Language quality assessment

#### `link_resolver.py`
**Purpose**: Canonical link resolution with fallback strategies.

**Key Functions**:
- `resolve_canonical_url()`: Primary resolution
- `infer_law_hint()`: Context-based law identification
- `create_fallback_canonical()`: Synthetic canonical entries
- Domain whitelist enforcement

#### `pdf_loader.py`
**Purpose**: PDF and text file loading with metadata extraction.

**Key Functions**:
- `load_pdf()`: Extract text with structure preservation
- `extract_metadata()`: Author, title, date extraction
- OCR fallback for scanned documents
- Text file support (.txt, .md)

#### `chunker.py`
**Purpose**: Intelligent text chunking for embedding.

**Key Functions**:
- Token-based chunking with overlap
- Legal structure-aware splitting
- Anchor preservation
- Metadata propagation

#### `fusion.py`
**Purpose**: Result fusion and score normalization.

**Key Functions**:
- Reciprocal Rank Fusion (RRF)
- Min-max score normalization
- Collection weighting
- Deduplication

### Memory & Learning Tools

#### `memory_store.py`
**Purpose**: Three-layer memory system for agent state and learning.

**Memory Types**:
1. **Semantic Memory**: Long-term legal knowledge in Qdrant
2. **Episodic Memory**: Run-specific experiences and patterns
3. **Procedural Memory**: Lightweight filesystem-based strategy storage

**Key Functions**:
- `store_semantic()`: Store long-term legal insights
- `query_semantic()`: Retrieve relevant past knowledge
- `append_episodic()`: Log analysis events
- `get_procedural()`: Retrieve strategy patterns

#### `bo_tuner.py`
**Purpose**: Bayesian optimization for hyperparameter tuning.

**Key Functions**:
- Per-agent hyperparameter tuning
- RFI-based objective function
- Cost and time penalty weighting
- Trial history persistence

### Evaluation Tools

#### `eval_ragas.py`
**Purpose**: RAGAS-style retrieval-augmented generation evaluation.

**Metrics**:
- Faithfulness (NLI-based)
- Coverage (chrF, BLEU, BERTScore)
- Context Precision
- Hallucination detection

#### `eval_lcgs.py`
**Purpose**: Legislative Content Generation Score evaluation.

**Metrics**:
- Pinpoint accuracy
- Content overlap with reference
- Citation quality
- Evidence completeness

### Supporting Utilities

#### `logger.py`
**Purpose**: Structured logging for workflow observability.

**Log Levels**:
- Workflow start/complete
- Agent start/output/progress/reasoning/error
- Retrieval operations
- Quality gate status

#### `audit.py`
**Purpose**: LLM call auditing and token tracking.

**Key Functions**:
- `LangChainAuditCallbackHandler`: Capture LLM calls
- `AuditManager`: Generate compliance reports
- Token and cost tracking
- JSONL audit log generation

#### `prompt_loader.py`
**Purpose**: Dynamic prompt loading and management.

**Key Functions**:
- Load prompts from files (German language support)
- Template variable substitution
- Prompt versioning and metadata

#### `json_sanitizer.py`
**Purpose**: JSON sanitization for LLM inputs/outputs.

**Key Functions**:
- Pydantic model serialization
- Datetime conversion
- Circular reference handling
- Truncation for large objects

---

## Workflow & Orchestration

### LangGraph Workflow Architecture

The system uses LangGraph's `StateGraph` to orchestrate the multi-agent workflow. The graph is defined in `mas_legislative/graph/mas_graph_faiss.py`.

### State Schema

```python
class GraphState(TypedDict):
    # Input
    pdf_path: Optional[str]
    custom_prompt: str
    
    # Processing
    pdf_text: str
    pdf_anchors: List[Dict[str, Any]]
    plan: Dict[str, Any]
    agent_findings: Dict[str, List[Dict]]
    scratchpad: AgentScratchpad
    
    # Retrieval
    faiss_loaded: bool
    retrieval_supervisor: _RetrievalSupervisor
    
    # Output
    findings: List[Finding]
    validated_findings: List[Finding]
    report_md: str
    
    # Metrics
    rfi_metrics: Dict[str, float]
    memory_metrics: Dict[str, Any]
```

### Workflow Stages

#### 1. Preprocessing (`preprocess_node`)
**Purpose**: Initialize state and load PDF.

**Operations**:
- Load PDF text and extract metadata
- Initialize FAISS vector store for PDF
- Extract legal anchors (§, Art., etc.)
- Set up retrieval supervisor with budgets
- Initialize agent scratchpad

**Output**: Populated state with pdf_text, pdf_anchors, faiss_loaded.

#### 2. Planning (`planning_node`)
**Purpose**: Determine analysis strategy and agent sequence.

**Operations**:
- Analyze document complexity and context
- Detect EU vs. national law focus
- Set research mode (standard/detailed/intelligent)
- Generate agent execution plan
- Determine collection access per agent

**Output**: plan with agent_sequence, research_mode, priority_agents.

#### 3. Agent Execution (`agent_*_node` per agent)
**Purpose**: Execute specialized agent analysis.

**Operations** (per agent):
- Retrieve relevant legal context from Qdrant/FAISS/Web
- Apply agent-specific analysis prompts
- Generate findings with evidence
- Update scratchpad with insights
- Track retrieval budget usage

**Output**: agent_findings dict with findings per agent.

#### 4. Validation (`validate_findings_node`)
**Purpose**: Consolidate and validate findings.

**Operations**:
- Merge findings from all agents
- Deduplicate similar findings
- Apply quality gates (CoVe, dual-evidence, canonicals)
- Compute initial RFI metrics
- Filter low-confidence findings

**Output**: validated_findings list.

#### 5. RFI Optimization (`optimize_rfi_node`)
**Purpose**: Iteratively enhance findings to maximize RFI.

**Operations**:
- Analyze RFI gaps (component by component)
- FORCE missing components (TAS, CRR, DEA, PAC)
- Enhance citations and evidence
- Re-compute RFI after each iteration
- Stop when RFI >= 0.9 or max iterations reached

**Output**: validated_findings with enhanced evidence, rfi_metrics.

#### 6. Report Generation (`report_node`)
**Purpose**: Generate final markdown report.

**Operations**:
- Synthesize findings into structured report
- Apply custom prompt instructions
- Integrate web research context
- Format evidence and citations
- Add RFI component breakdown
- Generate metadata footer

**Output**: report_md markdown string.

### Workflow Graph

```
START
  │
  ▼
preprocess ────┐
  │            │
  ▼            │ (error)
planning       │
  │            │
  ▼            │
┌─────────────────────┐
│  Agent Execution    │ (conditional routing based on plan)
│  (parallel/sequence)│
├─────────────────────┤
│ - harmonization     │
│ - collision         │
│ - constitution_eu   │
│ - fundamental       │
│ - competence        │
│ - delegation        │
│ - temporal          │
│ - structure         │
│ - language          │
└─────────────────────┘
  │
  ▼
validate_findings
  │
  ▼
optimize_rfi ──────┐ (loop until RFI >= 0.9 or max_iter)
  │                │
  ▼                │
report_node        │
  │                │
  ▼                ▼
END            END (fallback)
```

### Execution Modes

#### Standard Mode
- Faster execution
- Reduced retrieval budget
- Fewer reranking passes
- Limited deep web usage

**Configuration**:
```bash
python main.py document.pdf --mode standard
```

#### Detailed Mode
- Maximum quality
- Expanded retrieval budget
- Multiple reranking passes
- Enhanced web research

**Configuration**:
```bash
python main.py document.pdf --mode detailed
```

#### Intelligent Mode
- Judge-driven micro-loops
- Selective escalation
- Tight retrieval budgets
- Quality-gated deep research

**Configuration**:
```bash
python main.py document.pdf --mode intelligent
```

### Agent Scheduling

#### Auto Mode (Default)
Planner determines which agents to activate based on document analysis.

**Configuration**:
```bash
python main.py document.pdf --agents auto
```

#### All Mode
Force execution of all agents sequentially.

**Configuration**:
```bash
python main.py document.pdf --agents all
```

### Retrieval Budget Supervision

The `_RetrievalSupervisor` class enforces finite resource usage per agent and mode:

**Budget Components**:
- `pdf_search_calls`: FAISS PDF search invocations
- `qdrant_calls`: Qdrant collection queries
- `deep_web_calls`: Tavily web search requests
- `stall_limit`: Maximum iterations without quality improvement

**Budget Profiles**:
- **Standard**: 24 PDF, 16 Qdrant, 2 Web, 2 stall
- **Detailed**: 48 PDF, 32 Qdrant, 4 Web, 3 stall
- **Intelligent**: 12 PDF, 10 Qdrant, 5 Web, 4 stall

**Per-Agent Overrides**: Specific agents (e.g., LanguageReviewer) have tighter budgets to prevent costly loops.

---

## Retrieval System

The MAT retrieval system is a sophisticated multi-stage pipeline combining dense vectors, sparse vectors, reranking, and web search.

### Architecture

```
Query
  │
  ▼
┌─────────────────────┐
│  Query Planning     │ (Intent detection, reformulation)
└─────────────────────┘
  │
  ├─── HyDE Generation (optional)
  │
  ▼
┌─────────────────────────────────┐
│  Hybrid Search (Dense + Sparse) │
├─────────────────────────────────┤
│  Dense: text-embedding-3-large   │
│  Sparse: SPLADE-like expansion   │
└─────────────────────────────────┘
  │
  ▼
┌─────────────────────┐
│  Prefetch (Top-N)   │ (Top-100 to Top-400 depending on mode)
└─────────────────────┘
  │
  ▼
┌─────────────────────┐
│  Cross-Encoder      │ (BGE reranker, FlagEmbedding)
│  Reranking          │
└─────────────────────┘
  │
  ├─── ColBERT Late Interaction (optional)
  │
  ▼
┌─────────────────────┐
│  Score Fusion       │ (RRF, normalization)
└─────────────────────┘
  │
  ▼
┌─────────────────────┐
│  Reference          │ (Cross-law cascade)
│  Expansion          │
└─────────────────────┘
  │
  ▼
┌─────────────────────┐
│  Quality Filtering  │ (Min score, dedup, context gate)
└─────────────────────┘
  │
  ▼
Final Results
```

### Retrieval Stages

#### Stage 1: Query Planning
**Module**: `query_planner.py`

**Operations**:
- Detect query intent (case law, legislative, constitutional)
- Extract legal markers (§, Art., ECLI, CELEX)
- Generate query variants for low-score scenarios
- Apply domain heuristics (recital/annex hops, doctrine seeds)

**Example**:
```
Input: "Art. 23 Abs. 1 NIS2-Richtlinie"
Output:
  - Primary: "Art. 23 Abs. 1 NIS2-Richtlinie"
  - Variant 1: "Art. 23 Abs. 1 CELEX:32022L2555"
  - Variant 2: "Meldepflichten Cybersicherheit Art. 23"
```

#### Stage 2: HyDE (Hypothetical Document Embeddings)
**Module**: `retrieval.py` (HyDE section)

**When Activated**:
- Legal queries with explicit anchors
- General queries (when HYDE_ALLOW_GENERAL=1)
- Low-score scenarios requiring enrichment

**Process**:
1. LLM generates short hypothetical passage answering the query
2. Embed hypothetical passage
3. Blend with original query embedding (HYDE_BLEND_ALPHA=0.7)

**Example**:
```
Query: "§ 24 KSG Klimaschutzprogramm"
HyDE Output: "Das Klimaschutzprogramm gemäß § 24 KSG legt konkrete Maßnahmen..."
Result: Blended embedding for enhanced recall
```

#### Stage 3: Hybrid Search
**Module**: `retrieval.py` (_search_single_collection)

**Dense Arm**:
- Model: text-embedding-3-large (OpenAI)
- Dimension: 3072
- Vector name: `text-dense` or `dense_vector`

**Sparse Arm**:
- Method: SPLADE-like lexical expansion
- Vector name: `lexical` (server-side tokenization) or local SPLADE
- Fallback: BM25 when sparse not available

**Fusion**: Reciprocal Rank Fusion (RRF) of dense and sparse results.

#### Stage 4: Reranking
**Module**: `retrieval.py` (reranking section), `colbert_sidecar.py`

**Cross-Encoder Reranking**:
- Model: BAAI/bge-reranker-large (FlagEmbedding)
- Fallback: sentence-transformers CrossEncoder
- TopN: 20-80 depending on mode
- Passes: 1-3 depending on mode

**ColBERT Late Interaction** (optional):
- Model: colbert-ai inference
- TopN: 100
- Late interaction for fine-grained matching

**Subprocess Isolation**: Heavy rerankers run in isolated subprocess to avoid OpenMP conflicts (macOS safety).

#### Stage 5: Score Fusion & Normalization
**Module**: `fusion.py`

**Operations**:
- Min-max score normalization per collection
- Collection weighting (configurable per agent)
- Reciprocal Rank Fusion (RRF)
- Deduplication by doc_id

**Example**:
```
bundesgesetze results: scores [0.95, 0.87, 0.82] → normalized [1.0, 0.67, 0.4]
eu_law results: scores [0.88, 0.79] → normalized [1.0, 0.45]
Weighted fusion: bundesgesetze (0.7) + eu_law (0.3)
```

#### Stage 6: Reference Expansion
**Module**: `retrieval.py` (reference expansion section)

**Process**:
1. Extract cited norms from top results (e.g., "siehe § 5 KSG")
2. Issue follow-up queries for cited norms
3. Merge with original results
4. Deduplicate
5. Respect max followup limit (default: 6)

**Use Case**: Automatically retrieve related norms referenced in top results.

#### Stage 7: Quality Filtering
**Module**: `retrieval.py`, `quality_gates.py`

**Filters**:
- Minimum normalized score threshold (PDF_MIN_NORM_SCORE=0.35)
- Maximum context chunks (MAX_CONTEXT_CHUNKS=4-10)
- Negative boilerplate filtering
- Payload filters (law_hint, CELEX, as_of_date)

### FAISS PDF Search

**Module**: `faiss_pdf_store.py`

**Purpose**: Enable direct semantic search over uploaded PDF documents.

**Process**:
1. **Chunking**: Split PDF text into semantic chunks (legal structure-aware)
2. **Embedding**: Generate embeddings for each chunk
3. **Indexing**: Build FAISS IndexFlatIP index (inner product)
4. **Anchor Extraction**: Extract legal anchors (§, Art., Abs., Satz)
5. **Search**: Query FAISS index with hybrid scoring

**Hybrid Scoring**:
- Base score: FAISS cosine similarity
- Exact anchor boost: +0.15 if exact anchor match
- Window anchor boost: +0.12 if anchor in nearby chunks
- Title boost: +0.06 if anchor in document title

**Subprocess Indexing**: PDF indexing runs in isolated subprocess (macOS OpenMP safety).

**Example**:
```python
load_pdf_to_faiss(pdf_path="/path/to/law.pdf")
results = search_pdf_faiss(query="§ 24 Abs. 2 Klimaschutzprogramm", top_k=10)
```

### Web Search Integration

**Module**: `tavily_search.py`

**Purpose**: Supplement vector retrieval with current legal information.

**When Activated**:
- Tavily Authority Score (TAS) = 0 (force web research)
- Low confidence findings (< 0.6)
- Constitutional/EU law context (2+ findings)
- High severity issues (3+)

**Domain Whitelist**:
- **German**: gesetze-im-internet.de, bgbl.de, juris.de, dejure.org, bundestag.de
- **EU**: eur-lex.europa.eu, curia.europa.eu

**Query Construction**:
- Extract legal concepts from finding text
- Add domain-specific keywords
- Include law hints (KSG, CELEX, ECLI)
- Apply negative filters when needed (e.g., -Grundgesetz when not constitutional)

**Example**:
```python
results = tavily_search(
    query="Art. 23 Abs. 1 NIS2-Richtlinie Meldepflicht",
    search_depth="advanced",
    max_results=5
)
# Returns: List of authoritative web results with snippets and URLs
```

### Retrieval Profiles

**Module**: `config.py` (RETRIEVAL_PROFILES)

**Standard Profile**:
```python
{
    "top_k_per_collection": 10,
    "hybrid_prefetch_multiplier": 1,
    "reranker_topn": 16,
    "rerank_passes": 1,
    "max_retries": 1,
    "enable_deep_web": False,
    "pdf_top_k": 6
}
```

**Detailed Profile**:
```python
{
    "top_k_per_collection": 25,
    "hybrid_prefetch_multiplier": 3,
    "reranker_topn": 80,
    "rerank_passes": 3,
    "max_retries": 4,
    "enable_deep_web": True,
    "pdf_top_k": 20
}
```

**Intelligent Profile**:
```python
{
    "top_k_per_collection": 14,
    "hybrid_prefetch_multiplier": 1,
    "reranker_topn": 30,
    "rerank_passes": 3,
    "max_retries": 4,
    "enable_deep_web": False,  # Only via judge escalation
    "pdf_top_k": 14
}
```

---

## Memory System

MAT implements a three-layer memory architecture inspired by cognitive science.

### Memory Architecture

```
┌──────────────────────────────────────────────────────┐
│               Semantic Memory (Long-term)            │
├──────────────────────────────────────────────────────┤
│  Storage: Qdrant collection                          │
│  Content: Legal principles, patterns, strategies     │
│  Retrieval: Dense + sparse vector search             │
│  Persistence: Permanent (across all analyses)        │
└──────────────────────────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────┐
│            Episodic Memory (Run-specific)            │
├──────────────────────────────────────────────────────┤
│  Storage: Qdrant collection + JSONL audit logs       │
│  Content: Analysis events, agent actions, findings   │
│  Retrieval: Temporal + similarity search             │
│  Persistence: Per-analysis run                       │
└──────────────────────────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────┐
│         Procedural Memory (Strategy storage)         │
├──────────────────────────────────────────────────────┤
│  Storage: Filesystem JSON                            │
│  Content: Successful strategies, parameter settings  │
│  Retrieval: Key-prefix lookup                        │
│  Persistence: Lightweight, manual cleanup            │
└──────────────────────────────────────────────────────┘
```

### Semantic Memory

**Purpose**: Store long-term legal knowledge, patterns, and principles.

**Collection**: `mas_legislative_Long-term_Semantic_memory` (Qdrant)

**Content Examples**:
- "Lex superior principle: EU law prevails over national law"
- "Art. 80 GG requires content, purpose, extent clarity"
- "NIS2 transposition: Member states must notify by Oct 17, 2024"

**Usage**:
```python
memory_store.store_semantic(
    key="eu_primacy_principle",
    content="EU law has primacy over conflicting national law...",
    metadata={"principle": "lex_superior", "legal_area": "eu_law"}
)

results = memory_store.query_semantic(
    query="How does EU law interact with national law?",
    top_k=5
)
```

**Activation**: Controlled via `ENABLE_MEMORY_SEMANTIC=1` (default: enabled).

### Episodic Memory

**Purpose**: Record run-specific analysis events for learning and debugging.

**Collection**: `mas_legislative_Episodic_Memory` (Qdrant) + JSONL audit files

**Content Examples**:
- Agent activation timestamps
- Retrieval queries and results
- Findings generation events
- Quality gate pass/fail
- RFI optimization iterations

**Usage**:
```python
memory_store.append_episodic({
    "event": "agent_executed",
    "agent": "ConstitutionEUVerifier",
    "findings_count": 3,
    "confidence_avg": 0.82,
    "timestamp": "2025-10-09T14:30:00Z"
})

recent_events = memory_store.query_episodic(
    filters={"agent": "ConstitutionEUVerifier"},
    limit=10
)
```

**Activation**: Controlled via `ENABLE_MEMORY_EPISODIC=1` (default: enabled).

### Procedural Memory

**Purpose**: Store lightweight strategy patterns and successful configurations.

**Storage**: Filesystem JSON (`/Users/karsten/MAT/mas_legislative/.procedural/`)

**Content Examples**:
- Successful retrieval strategy for specific document types
- Optimal reranker TopN settings
- Agent sequence patterns for EU directives

**Usage**:
```python
memory_store.set_procedural(
    "retrieval_strategy_nis2_directives",
    {
        "top_k": 25,
        "reranker_topn": 80,
        "enable_hyde": True,
        "success_rate": 0.95
    }
)

strategy = memory_store.get_procedural("retrieval_strategy_nis2_directives")
```

**Activation**: Controlled via `ENABLE_MEMORY_PROCEDURAL=1` (default: enabled).

### Cross-Agent Learning

**Module**: `cross_agent_learner.py`

**Purpose**: Analyze patterns across agent executions and optimize system behavior.

**Learning Cycles**:
1. **Knowledge Synthesis**: Aggregate findings from all agents
2. **Pattern Detection**: Identify recurring issues, successful strategies
3. **Performance Tracking**: Monitor agent-specific success rates
4. **Strategy Sharing**: Propagate successful patterns to memory

**Configuration**:
- `CROSS_AGENT_LEARNING_ENABLED=1`: Master switch
- `LEARNING_MEMORY_SIZE=1000`: Max stored patterns
- `PATTERN_DETECTION_THRESHOLD=1`: Min occurrences for pattern recognition
- `STRATEGY_SHARING_ENABLED=1`: Share patterns across analyses

---

## Quality Metrics

### Retrieval Fitness Index (RFI)

**Purpose**: Comprehensive quality assessment of analysis findings.

**Formula**:
```
RFI = 0.25×PAC + 0.20×HMQ + 0.15×LMR + 0.10×CRR + 0.10×DEA + 0.10×TAS + 0.10×HY
```

**Target**: RFI ≥ 0.90 (90% quality threshold)

#### Component Definitions

**1. PAC (PDF Anchor Coverage)**: 25% weight
- **Definition**: Proportion of findings with PDF section matches
- **Calculation**: findings_with_pdf_matches / total_findings
- **Requirement**: `pdf_section_matches.similarities[]` present
- **Target**: 1.0 (all findings anchored to PDF sections)

**2. HMQ (Hybrid Match Quality)**: 20% weight
- **Definition**: Average normalized retrieval score quality
- **Calculation**: mean(normalized_scores) across all retrieval results
- **Requirement**: Retrieval results with `normalized_score >= 0.6`
- **Target**: ≥ 0.85

**3. LMR (Law-hint/ECLI/CELEX Match Rate)**: 15% weight
- **Definition**: Proportion of findings with pinpoint citations
- **Calculation**: findings_with_pinpoint / total_findings
- **Pinpoint Requirements**:
  - Norms: § X Abs. Y or Art. X Abs. Y
  - Case law: ECLI + Randnummer
- **Target**: 1.0 (all findings with exact citations)

**4. CRR (Canonical Resolution Rate)**: 10% weight
- **Definition**: Proportion of findings with official source URLs
- **Calculation**: findings_with_canonical / total_findings
- **Requirement**: `canonical_sources[]` with official domains
- **Official Domains**: gesetze-im-internet.de, eur-lex.europa.eu, dejure.org
- **Target**: 1.0

**5. DEA (Dual-Evidence Availability)**: 10% weight
- **Definition**: Proportion of findings with quote + URL pairs
- **Calculation**: findings_with_dual_evidence / total_findings
- **Requirement**: `norm_evidence[]` with quote + url OR `evidence_snippet` + `evidence_url`
- **Target**: 1.0

**6. TAS (Tavily Authority Score)**: 10% weight
- **Definition**: Web research quality and authority
- **Calculation**: findings_with_web_research / total_findings
- **Requirement**: `web_research_results[]` with authoritative domains
- **Target**: ≥ 0.85

**7. HY (HyDE Yield)**: 10% weight
- **Definition**: HyDE usage rate for retrieval enhancement
- **Calculation**: queries_using_hyde / total_queries
- **Requirement**: Retrieval metadata `hyde_used=true`
- **Target**: ≥ 0.80

#### RFI Assessment Levels

- **EXCELLENT**: RFI ≥ 0.95
- **GOOD**: 0.80 ≤ RFI < 0.95
- **NEEDS_IMPROVEMENT**: 0.50 ≤ RFI < 0.80
- **CRITICAL**: RFI < 0.50

#### RFI Optimization Process

**Module**: `rfi_optimizer.py`

**Process**:
1. Compute initial RFI from validated findings
2. Identify critical gaps (components with score < 0.5)
3. Apply force-compliance functions per component:
   - **TAS=0**: FORCE web research via Tavily
   - **CRR=0**: FORCE canonical resolution via link_resolver
   - **DEA=0**: FORCE evidence creation with quote+URL
   - **PAC<0.5**: FORCE synthetic PDF section matches
   - **LMR<0.5**: FORCE citation normalization with Abs./Satz
4. Re-compute RFI
5. Repeat until RFI ≥ 0.9 or max iterations (5)

**Example Output**:
```
RFI ASSESSMENT: EXCELLENT
RFI: 0.953/1.000 | PAC 0.95 HMQ 0.87 LMR 1.00 CRR 1.00 DEA 1.00 TAS 0.90 HY 0.85

RFI OPTIMIZATION RECOMMENDATIONS:
   • Increase HMQ: Enhance retrieval reranking passes
   • Increase PAC: Expand PDF anchor window coverage
```

### Additional Quality Metrics

#### Confidence Metrics
- **Overall Confidence**: 0-1 scale per finding
- **Confidence Factors**: Evidence quality, citation completeness, source authority
- **Thresholds**: 
  - Low: < 0.6
  - Medium: 0.6-0.75
  - High: > 0.75

#### Collision Severity
- **Critical**: EU law violation, constitutional breach
- **High**: Direct norm conflict
- **Medium**: Potential inconsistency
- **Low**: Stylistic or minor issue

#### Evidence Quality
- **Pinpoint Accuracy**: Exact § X Abs. Y or Art. X Abs. Y
- **Evidence Window**: 80-token context around citation
- **Fuzzy Match**: 0.72 threshold for normative references, 0.62 for Randnummer
- **Dual Evidence**: Quote + URL present

---

## Installation & Setup

### System Requirements

- **Operating System**: macOS, Linux, or Windows (WSL recommended for Windows)
- **Python**: 3.11 (recommended) or 3.8+
- **Memory**: 16 GB RAM minimum, 32 GB recommended
- **Disk Space**: 10 GB for dependencies and vector stores
- **Qdrant**: Running Qdrant instance (local or remote)

### Prerequisites

#### 1. Conda Environment

```bash
# Create conda environment
conda create -n mat python=3.11
conda activate mat

# Install FAISS via conda-forge (ensures single OpenMP runtime)
conda install -c conda-forge faiss-cpu
```

#### 2. Qdrant Setup

**Option A: Local Qdrant (Docker)**
```bash
docker pull qdrant/qdrant
docker run -p 6333:6333 qdrant/qdrant
```

**Option B: Qdrant Cloud**
- Sign up at https://cloud.qdrant.io
- Create cluster and note host/API key

#### 3. API Keys

Required API keys:
- **OpenAI API Key**: For LLM inference and embeddings
- **Tavily API Key** (optional): For web search enhancement

### Installation Steps

#### 1. Clone Repository

```bash
cd /Users/karsten
git clone <repository-url> MAT
cd MAT
```

#### 2. Install Dependencies

```bash
cd mas_legislative
pip install -r requirements_mat.txt
```

#### 3. Environment Configuration

Create `.env` file in project root:

```bash
# Core API Keys
OPENAI_API_KEY=sk-...your-key...
TAVILY_API_KEY=tvly-...your-key...  # Optional

# Qdrant Configuration
QDRANT_HOST=localhost
QDRANT_PORT=6333
# For Qdrant Cloud, add:
# QDRANT_API_KEY=your-api-key

# Model Configuration
PLANNER_MODEL=o3
AGENT_MODEL=gpt-5
EMBEDDING_MODEL=text-embedding-3-large

# Reasoning Configuration
REASONING_EFFORT=high
O3_REASONING_TEMPERATURE=1.0
AGENT_TEMPERATURE=0.0

# Retrieval Configuration
MAS_RETRIEVAL_MODE=intelligent  # or standard, detailed
ENABLE_RERANKER=1
ENABLE_HYDE=1
ENABLE_SPLADE=1
ENABLE_COLBERT=1

# Quality Configuration
REQUIRE_CANONICAL=1
STRICT_DUAL_EVIDENCE=1
REPORT_GATING_ENABLED=1

# Memory Configuration
ENABLE_MEMORY_SEMANTIC=1
ENABLE_MEMORY_EPISODIC=1
ENABLE_MEMORY_PROCEDURAL=1

# Optimization Configuration
RFI_OPTIMIZER_STRICT=1
BAYESIAN_TUNER_ENABLED=1

# Logging & Audit
MAS_AUDIT_LOG_LEVEL=light  # none, light, full
LANGCHAIN_TRACING_V2=false  # Enable for LangSmith tracing
```

#### 4. Verify Installation

```bash
python -c "import langchain, langgraph, openai, qdrant_client, faiss; print('All dependencies installed successfully')"
```

#### 5. Test Qdrant Connection

```python
from qdrant_client import QdrantClient

client = QdrantClient(host="localhost", port=6333)
collections = client.get_collections()
print(f"Connected to Qdrant. Collections: {collections}")
```

### Data Setup

#### Load Legal Document Collections

**Note**: The system requires pre-populated Qdrant collections `bundesgesetze` and `eu_law`. Contact system administrator for collection loading scripts or data imports.

**Collection Structure**:
- **bundesgesetze**: German federal law chunks with metadata (law_abbreviation, paragraph, absatz, etc.)
- **eu_law**: EU directives and regulations with metadata (CELEX, article, etc.)

#### Verify Collections

```python
from qdrant_client import QdrantClient

client = QdrantClient(host="localhost", port=6333)

# Check bundesgesetze collection
bg_info = client.get_collection("bundesgesetze")
print(f"bundesgesetze: {bg_info.points_count} documents")

# Check eu_law collection
eu_info = client.get_collection("eu_law")
print(f"eu_law: {eu_info.points_count} documents")
```

---

## Usage

### Basic Usage

#### Analyze a PDF Document

```bash
cd /Users/karsten/MAT/mas_legislative

# Basic analysis
python main.py /path/to/document.pdf

# With custom output path
python main.py /path/to/document.pdf -o custom_report.md

# With custom analysis instructions
python main.py /path/to/document.pdf \
  --prompt "Fokussiere auf Datenschutz-Aspekte und DSGVO-Compliance"
```

#### Specify Retrieval Mode

```bash
# Standard mode (faster)
python main.py document.pdf --mode standard

# Detailed mode (maximum quality)
python main.py document.pdf --mode detailed

# Intelligent mode (judge-driven, optimal balance)
python main.py document.pdf --mode intelligent
```

#### Agent Scheduling

```bash
# Auto mode (planner decides)
python main.py document.pdf --agents auto

# All agents (force full analysis)
python main.py document.pdf --agents all
```

#### Export PDF Report

```bash
# Generate markdown + PDF
python main.py document.pdf --pdf
```

### Advanced Usage

#### Custom Audit Level

```bash
# No audit logs
python main.py document.pdf --audit none

# Light audit (essential events)
python main.py document.pdf --audit light

# Full audit (all LLM calls)
python main.py document.pdf --audit full
```

#### Evaluation Mode

```bash
# Run analysis with evaluation
python main.py document.pdf \
  --eval \
  --eval-pdf /path/to/reference.pdf \
  --eval-csv /path/to/results.csv
```

#### Prompt-Only Analysis (No PDF)

```bash
# Analyze based on prompt alone
python main.py \
  --prompt "Analysiere die verfassungsrechtlichen Implikationen der NIS2-Umsetzung in Deutschland"
```

### Example Use Cases

#### NIS2 Directive Compliance Analysis

```bash
python main.py /Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf \
  --prompt "Welche Abweichungen hat der NIS2 Regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555?" \
  --mode detailed \
  -o reports/nis2_compliance_analysis.md \
  --pdf
```

**Expected Output**: Comprehensive report identifying deviations from EU NIS2 directive, including shortened deadlines, increased penalties, and centralized oversight structure.

#### Constitutional Compliance Check

```bash
python main.py draft_law.pdf \
  --prompt "Prüfe Vereinbarkeit mit Art. 1-19 GG, insbesondere Verhältnismäßigkeit und Zitiergebot" \
  --agents all \
  --mode intelligent
```

**Expected Output**: Detailed fundamental rights assessment, proportionality analysis, and citation requirement verification.

#### EU-National Law Collision Detection

```bash
python main.py eu_implementation_draft.pdf \
  --prompt "Identifiziere Kollisionen zwischen EU-Vorgaben und nationaler Umsetzung" \
  --mode detailed
```

**Expected Output**: Collision dashboard with vertical conflicts, legal principles applied, and resolution strategies.

---

## Configuration

### Environment Variables

Comprehensive configuration reference for `.env` file.

#### Core Settings

```bash
# API Keys
OPENAI_API_KEY=sk-...           # Required
TAVILY_API_KEY=tvly-...         # Optional (web search)

# Qdrant
QDRANT_HOST=localhost           # Default: localhost
QDRANT_PORT=6333                # Default: 6333
QDRANT_COLLECTION=bundesgesetze # Primary collection

# Models
PLANNER_MODEL=o3                # Planner LLM
AGENT_MODEL=gpt-5               # Agent LLM
EMBEDDING_MODEL=text-embedding-3-large

# Reasoning
REASONING_EFFORT=high           # low, medium, high
O3_REASONING_TEMPERATURE=1.0    # 0.0-2.0
AGENT_TEMPERATURE=0.0           # 0.0-2.0
REASONING_FORCE=1               # Force O3 reasoning passes
ENABLE_REFLECTION=1             # Enable reflection loops
```

#### Retrieval Settings

```bash
# Retrieval Mode
MAS_RETRIEVAL_MODE=intelligent  # standard, detailed, intelligent

# Core Retrieval
TOP_K=16                        # Base top-k per collection
ENABLE_RERANKER=1               # Enable cross-encoder reranking
RERANKER_MODEL=BAAI/bge-reranker-large
RERANKER_TOPN=32                # Reranker pool size
PDF_RERANKER_TOPN=32            # PDF-specific reranker pool

# Advanced Retrieval
ENABLE_HYDE=1                   # Hypothetical Document Embeddings
HYDE_MODEL=gpt-5
HYDE_BLEND_ALPHA=0.7            # HyDE blend weight
HYDE_ALLOW_GENERAL=1            # HyDE for general queries
ENABLE_SPLADE=1                 # Sparse lexical expansion
ENABLE_COLBERT=1                # Late interaction reranking
ENABLE_REFERENCE_EXPANSION=1    # Cross-law cascade

# Query Planning
ENABLE_QUERY_PLANNER=1
INTENT_REFORMULATION_MAX=1      # Max query reformulations
ENABLE_ONTOLOGY_HEURISTICS=1    # Legal ontology rules
```

#### Quality Settings

```bash
# Evidence Requirements
STRICT_DUAL_EVIDENCE=1          # Enforce quote+URL
REQUIRE_CANONICAL=1             # Require official URLs
REQUIRE_ECLI_RN=1               # Require ECLI+Randnummer for case law
EVIDENCE_FUZZY_THRESHOLD=0.72   # Fuzzy match threshold
EVIDENCE_WINDOW_TOKENS=80       # Evidence window size

# Intelligent Enforcement
INTELLIGENT_ENFORCEMENT=1
INTELLIGENT_CANONICALS=1
INTELLIGENT_PINPOINTS=1
INTELLIGENT_DUAL_EVIDENCE=1

# Report Gating
REPORT_GATING_ENABLED=1
REPORT_MIN_CRR=0.55             # Min canonical resolution rate
REPORT_MIN_DEA=0.50             # Min dual-evidence availability
REPORT_DOWNGRADE_ON_FAIL=1      # Downgrade mode if gates fail
```

#### RFI Settings

```bash
# RFI Optimization
RFI_OPTIMIZER_STRICT=1
EARLY_EXIT_ENABLED=1
EARLY_EXIT_RFI_TAU=0.82         # RFI early exit threshold
EARLY_EXIT_PINPOINT_TAU=0.58
EARLY_EXIT_CANONICAL_TAU=0.70

# Component Weights (default)
# PAC: 25%, HMQ: 20%, LMR: 15%, CRR: 10%, DEA: 10%, TAS: 10%, HY: 10%
```

#### Memory Settings

```bash
# Memory Layers
ENABLE_MEMORY_SEMANTIC=1
ENABLE_MEMORY_EPISODIC=1
ENABLE_MEMORY_PROCEDURAL=1

# Collection Names
SEMANTIC_MEMORY_COLLECTION=mas_legislative_Long-term_Semantic_memory
EPISODIC_MEMORY_COLLECTION=mas_legislative_Episodic_Memory

# Cross-Agent Learning
CROSS_AGENT_LEARNING_ENABLED=1
LEARNING_MEMORY_SIZE=1000
PATTERN_DETECTION_THRESHOLD=1
STRATEGY_SHARING_ENABLED=1
```

#### Budget & Performance Settings

```bash
# Retrieval Budgets (per mode)
RETRIEVAL_SUPERVISOR_ENABLED=1

# Standard mode budgets
# pdf_search_calls=24, qdrant_calls=16, deep_web_calls=2, stall_limit=2

# Detailed mode budgets
# pdf_search_calls=48, qdrant_calls=32, deep_web_calls=4, stall_limit=3

# Intelligent mode budgets
# pdf_search_calls=12, qdrant_calls=10, deep_web_calls=5, stall_limit=4

# PDF Processing
ENABLE_PDF_FAISS_INDEXING=1
PDF_CHUNK_BATCH_CHARS=800000    # Batch size for PDF chunking
PDF_INDEX_IN_SUBPROCESS=1       # Subprocess isolation
PDF_MIN_NORM_SCORE=0.35         # Min score for PDF chunks
MAX_CONTEXT_CHUNKS=10           # Max PDF chunks in context
```

#### Audit & Logging Settings

```bash
# Audit
MAS_AUDIT_LOG_LEVEL=light       # none, light, full
TELEMETRY_ENABLED=1
TELEMETRY_LEVEL=light

# LangSmith (optional)
LANGCHAIN_TRACING_V2=false
LANGCHAIN_ENDPOINT=https://api.smith.langchain.com
LANGCHAIN_API_KEY=...
```

#### Evaluation Settings

```bash
# Evaluation Mode
RAGAS_MODE=1                    # 1=RAGAS, 0=LCGS
EVAL_STRICT=0                   # Strict evaluation mode

# RAGAS Thresholds
RAGAS_COSINE_THRESHOLD=0.60
RAGAS_CHRF_THRESHOLD=0.30
RAGAS_NLI_THRESHOLD=0.4
RAGAS_SAMPLE_SIZE=160

# LCGS (when RAGAS_MODE=0)
SCORING_MODE=LCGS               # LCGS or HDR_AUDIT
```

### Per-Agent Configuration

#### Model Overrides

```bash
# Override models per agent
ADVANCED_COLLISION_DETECTOR_MODEL=gpt-5
CONSTITUTION_EU_VERIFIER_MODEL=gpt-5
EXPLAINER_MODEL=gpt-5
# ... (see config.py AGENT_MODEL_MAP for full list)
```

#### Effort Overrides

```bash
# Override reasoning effort per agent
ADVANCED_COLLISION_DETECTOR_EFFORT=high
CONSTITUTION_EU_VERIFIER_EFFORT=high
EXPLAINER_EFFORT=high
# ... (see config.py AGENT_EFFORT_MAP for full list)
```

#### Collection Access

```bash
# Override collection access per agent
MAS_AGENT_COLLISION_DETECTOR_COLLECTIONS=bundesgesetze,eu_law
MAS_AGENT_FUNDAMENTAL_RIGHTS_AGENT_COLLECTIONS=bundesgesetze
# ... (see config.py AGENT_COLLECTIONS_POLICY for defaults)
```

#### Budget Overrides

```bash
# Override retrieval budgets per agent
# Example: Tighten LanguageReviewer budgets
ALR_PDF_SEARCH_CALLS=8
# ... (see config.py SUPERVISOR_AGENT_OVERRIDES for full list)
```

---

## Output & Reports

### Report Structure

MAT generates comprehensive markdown reports with the following structure:

#### 1. Executive Summary
- Document identification
- Analysis scope and custom instructions
- Key findings overview
- Collision dashboard (if applicable)

#### 2. Systematic Analysis
Organized by finding category:
- Constitutional compliance
- EU law compliance
- Collision detections
- Delegation issues
- Temporal provisions
- Structural concerns
- Language quality

#### 3. Detailed Findings
Each finding includes:
- **Issue**: Clear description of the legal issue
- **Confidence**: 0-1 scale with factors
- **Severity**: critical, high, medium, low
- **Citations**: Exact normative references (§ X Abs. Y, Art. X)
- **Evidence**: Quote + URL pairs (dual evidence)
- **Canonical Sources**: Official URLs (gesetze-im-internet.de, eur-lex.europa.eu)
- **PDF Anchors**: Section matches in original document
- **Web Research**: Current legal context (if applicable)
- **Analysis**: Detailed reasoning and recommendations

#### 4. Collision Dashboard (if applicable)
- Vertical collisions (EU-National)
- Horizontal collisions (National-National)
- Cross-system collisions (Constitutional-Administrative)
- Legal principles applied (lex superior, lex specialis, lex posterior)
- Resolution strategies

#### 5. Current Legal Developments (if web research used)
- Recent case law
- Legislative developments
- Official guidance documents
- Authority sources (BGH, BVerfG, EuGH, EU institutions)

#### 6. Technical Metadata
- Analysis duration
- LLM token counts (input/output)
- RFI component breakdown
- Optimization recommendations

### Example Report Excerpt

```markdown
# Rechtliche Analyse: NIS2-Umsetzungsgesetz Entwurf 2025

## Zusammenfassung

Dieses Dokument analysiert den Regierungsentwurf zur Umsetzung der NIS2-Richtlinie (EU) 2022/2555 vom 14. Dezember 2022.

**Analysefokus**: Abweichungen zwischen nationalem Entwurf und EU-Richtlinie

---

## Wesentliche Befunde

### 1. Verkürzte Meldefristen (Art. 23 Abs. 1 NIS2-RL)

**Konfidenz**: 0.87 (Hoch)  
**Schweregrad**: Hoch  

**Feststellung**: Der deutsche Entwurf sieht eine Meldepflicht von 12 Stunden vor, während die NIS2-Richtlinie 24 Stunden vorsieht (Art. 23 Abs. 1 NIS2-RL).

**Rechtsnorm-Evidenz**:
> "Die zuständige Behörde ist unverzüglich, spätestens aber innerhalb von 12 Stunden nach Kenntnisnahme zu unterrichten."
>
> Quelle: https://www.gesetze-im-internet.de/nis2umsg/§24.html

**Kanonische Quellen**:
- NIS2-Richtlinie: https://eur-lex.europa.eu/eli/dir/2022/2555/oj
- Deutscher Entwurf § 24: https://www.gesetze-im-internet.de/nis2umsg/§24.html

**PDF-Abschnitt**: Seite 15, § 24 Abs. 1 (Ähnlichkeit: 0.92)

**Web-Recherche**:
- BSI Leitfaden NIS2-Umsetzung (2024): Strengere nationale Meldefristen zulässig bei Begründung
- EuGH Rechtsprechung: Mitgliedstaaten dürfen höhere Schutzstandards setzen (Rs. C-...)

**Analyse**: Die Verkürzung der Meldefrist ist grundsätzlich zulässig als strengere nationale Maßnahme im Rahmen der Mindestharmonisierung. Jedoch erfordert Art. 23 Abs. 7 NIS2-RL eine Begründung für abweichende nationale Regelungen...

---

## Technische Laufzeit

Gesamtdauer der Analyse: 8.34 min  
LLM input: 145823  
LLM output: 12456  

### Retrieval Fitness Index (RFI) - EXCELLENT

**Gesamt-RFI: 0.953/1.000** (EXCELLENT)

#### Komponenten-Breakdown:
- **PAC** (PDF Anchor Coverage): 0.950 (Gewichtung: 25%)
- **HMQ** (Hybrid Match Quality): 0.870 (Gewichtung: 20%)
- **LMR** (Law-Hint/ECLI/CELEX Rate): 1.000 (Gewichtung: 15%)
- **CRR** (Canonical Resolution Rate): 1.000 (Gewichtung: 10%)
- **DEA** (Dual-Evidence Availability): 1.000 (Gewichtung: 10%)
- **TAS** (Tavily Authority Score): 0.900 (Gewichtung: 10%)
- **HY** (HyDE Yield): 0.850 (Gewichtung: 10%)

#### Optimierungsempfehlungen:
- Erhöhe HMQ durch zusätzliche Reranking-Passes für schwache Treffer
- Erweitere PAC durch breitere PDF-Anchor-Fenster
```

### Output Artifacts

#### Primary Report
- **File**: `reports/report.md` (default) or custom path via `-o`
- **Format**: Markdown with structured sections
- **Encoding**: UTF-8

#### PDF Report (optional)
- **File**: `reports/report.pdf` (generated with `--pdf` flag)
- **Format**: PDF via WeasyPrint or pdfkit
- **Styling**: Professional legal document formatting

#### Compliance Report
- **File**: `reports/compliance_YYYYMMDD_HHMMSS.json`
- **Format**: JSON
- **Content**: Structured compliance data for programmatic access

#### RFI Metrics CSV
- **File**: `reports/eval_results_RFI.csv`
- **Format**: CSV with headers
- **Content**: Time-series RFI metrics for all analyses
- **Columns**: timestamp, pdf_path, report_path, RFI, PAC, HMQ, LMR, CRR, DEA, TAS, HY, rfi_status, runtime_min

#### Audit Logs (optional)
- **File**: `reports/telemetry/audit_YYYYMMDD.jsonl`
- **Format**: JSONL (JSON Lines)
- **Content**: Detailed LLM calls, agent actions, retrieval events
- **Levels**: none, light, full (controlled by `--audit`)

### Accessing Outputs Programmatically

```python
import json

# Load compliance report
with open("reports/compliance_20251009_143000.json", "r") as f:
    compliance = json.load(f)

findings = compliance["findings"]
for finding in findings:
    print(f"Issue: {finding['issue']}")
    print(f"Confidence: {finding['confidence']}")
    print(f"Citations: {finding.get('citations', [])}")
    print()

# Load RFI metrics
import pandas as pd

rfi_df = pd.read_csv("reports/eval_results_RFI.csv")
print(rfi_df.tail(10))  # Last 10 analyses

# Calculate average RFI
avg_rfi = rfi_df["RFI"].mean()
print(f"Average RFI: {avg_rfi:.3f}")
```

---

## System Maintenance

### Monitoring

**Check Qdrant Status**:
```bash
curl http://localhost:6333/collections
```

**Monitor Memory Usage**:
```python
from mas_legislative.tools.memory_store import MemoryStore

store = MemoryStore()
stats = store.get_stats()
print(f"Semantic memory size: {stats['semantic_count']}")
print(f"Episodic memory size: {stats['episodic_count']}")
```

**View Recent Audit Logs**:
```bash
tail -f /Users/karsten/MAT/reports/telemetry/audit_$(date +%Y%m%d).jsonl
```

### Cleanup

**Clear Episodic Memory** (run-specific):
```python
from mas_legislative.tools.memory_store import MemoryStore

store = MemoryStore()
store.clear_episodic()
```

**Clear Procedural Memory** (strategy storage):
```bash
rm -rf /Users/karsten/MAT/mas_legislative/.procedural/*
```

**Archive Old Reports**:
```bash
mkdir -p /Users/karsten/MAT/reports/archive/$(date +%Y%m)
mv /Users/karsten/MAT/reports/*.md /Users/karsten/MAT/reports/archive/$(date +%Y%m)/
```

### Troubleshooting

**Issue**: GraphRecursionError
- **Cause**: Workflow recursion limit exceeded (fixed in FAISS architecture)
- **Solution**: Ensure using `build_faiss_graph()` (not deprecated `build_graph()`)

**Issue**: Qdrant connection refused
- **Cause**: Qdrant not running or wrong host/port
- **Solution**: Check `QDRANT_HOST` and `QDRANT_PORT`, verify Qdrant status

**Issue**: OpenAI rate limit
- **Cause**: Too many concurrent LLM calls
- **Solution**: Reduce `MAX_AGENT_RETRIES`, use `--mode standard` for lighter load

**Issue**: Low RFI scores
- **Cause**: Missing evidence, weak retrieval, no web research
- **Solution**: Enable RFI optimization, use `--mode detailed`, verify `TAVILY_API_KEY`

**Issue**: FAISS OMP error on macOS
- **Cause**: Multiple OpenMP runtimes loaded
- **Solution**: Install faiss-cpu via conda-forge, ensure `PDF_INDEX_IN_SUBPROCESS=1`

---

## Contributing

### Code Style

- **Python**: PEP 8 compliance, Black formatting (line-length=88)
- **Type Hints**: Mandatory for all public functions
- **Docstrings**: Google style for modules, classes, functions
- **Atomic Design**: Follow Eric Frost's atomic design pattern
- **Clean Code**: SOLID principles, separation of concerns

### Testing

```bash
# Run agent unit tests
pytest mas_legislative/agents/tests/

# Run retrieval tests
pytest mas_legislative/tools/tests/

# Run integration tests
pytest tests/integration/
```

### Development Workflow

1. Create feature branch
2. Implement changes following atomic design
3. Add tests for new functionality
4. Update documentation
5. Run linters and tests
6. Create pull request

---

## License

[Specify license - not provided in codebase]

---

## Contact & Support

**Project Maintainer**: MAT Legislative Team  
**Email**: team@mas-legislative.com  
**Repository**: [Specify repository URL]

---

## Appendix

### Glossary

- **CELEX**: EU legal document numbering system
- **ECLI**: European Case Law Identifier
- **GG**: Grundgesetz (German Basic Law)
- **HDR**: Handbuch der Rechtsförmlichkeit (Handbook of Legal Drafting)
- **HyDE**: Hypothetical Document Embeddings
- **LCGS**: Legislative Content Generation Score
- **NIS2**: Network and Information Security Directive 2
- **RAGAS**: Retrieval-Augmented Generation Assessment
- **RFI**: Retrieval Fitness Index
- **SPLADE**: Sparse Lexical and Expansion Model

### References

- LangChain Documentation: https://docs.langchain.com
- LangGraph Documentation: https://langchain-ai.github.io/langgraph/
- Qdrant Documentation: https://qdrant.tech/documentation/
- FAISS Documentation: https://faiss.ai/
- OpenAI API Reference: https://platform.openai.com/docs/api-reference
- Storey, M.-A., & Šašinka, C. (2011). Guidelines for software visualization. In H. C. Purchase, R. P. dos Santos, & A. J. Howse (Eds.), *Diagrammatic representation and inference* (pp. 157–172). Springer. https://doi.org/10.1007/978-3-642-23123-0_14

---

**Document Version**: 1.0  
**Last Updated**: October 9, 2025  
**MAT System Version**: 0.1.0
