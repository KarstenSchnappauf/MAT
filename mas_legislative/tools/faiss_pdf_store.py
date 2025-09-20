"""
FAISS Vector Store for PDF Content
Eliminates chunk iteration and enables direct semantic search within PDF documents
"""

import sys
import os
from typing import List, Dict, Optional, Any, Tuple
import re
import tempfile
import shutil

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mas_legislative.config import EMBEDDING_MODEL, OPENAI_API_KEY
from mas_legislative.config import ENABLE_PDF_FAISS_INDEXING, PDF_ANCHOR_EXACT_BOOST, PDF_ANCHOR_WINDOW_BOOST, PDF_ANCHOR_TITLE_BOOST, PDF_RERANKER_TOPN
from mas_legislative.config import PDF_CHUNK_BATCH_CHARS, ENABLE_PDF_ANCHOR_WINDOWS, PDF_ANCHOR_WINDOWS_MAX
from mas_legislative.config import PDF_INDEX_IN_SUBPROCESS
from mas_legislative.config import get_retrieval_profile
from mas_legislative.config import RERANKER_MODEL
try:
    # Optional flags; keep defaults if missing
    from mas_legislative.config import RERANKER_IN_SUBPROCESS, RERANKER_TOPN as _RERANKER_TOPN
    RERANKER_IN_SUBPROCESS = int(RERANKER_IN_SUBPROCESS)
    RERANKER_TOPN = int(_RERANKER_TOPN)
except Exception:
    RERANKER_IN_SUBPROCESS = 1
from mas_legislative.utils.logger import logger
from mas_legislative.utils.text_sanitizer import sanitize_pdf_text
import time as _t

try:
    import faiss
    from langchain_openai import OpenAIEmbeddings
    # Ensure LangSmith env vars are loaded if needed
    from dotenv import load_dotenv
    load_dotenv(os.getenv("ENV_FILE", ".env"))
    from langchain_community.vectorstores import FAISS
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain.schema import Document
    FAISS_AVAILABLE = True
except ImportError:
    FAISS_AVAILABLE = False
    logger.log_error("FAISS", ImportError("FAISS or required dependencies not available"), {
        "suggestion": "Install faiss-cpu and langchain-community"
    })

def _faiss_index_worker(json_path: str, out_dir: str, model: str, api_key: str, batch_chars: int) -> None:
    """Top-level worker to build a FAISS index in a subprocess (picklable target).

    Reads a JSON list of {text, metadata} and writes a FAISS store to out_dir.
    """
    import os as _os
    import json as _j
    import traceback as _tb
    try:
        # Stabilize thread settings to avoid OpenMP collisions on macOS
        _os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
        _os.environ.setdefault("OMP_NUM_THREADS", "1")
        _os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
        _os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
        _os.environ.setdefault("MKL_NUM_THREADS", "1")
        _os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

        # Ensure output directory exists
        try:
            _os.makedirs(out_dir, exist_ok=True)
        except Exception:
            pass

        # Imports inside worker to keep parent process clean
        try:
            import faiss as _f
            try:
                _f.omp_set_num_threads(1)
            except Exception:
                pass
        except Exception as _fe:
            import sys as _s
            print(f"[FAISS_WORKER_ERROR] faiss import failed: {_fe}", file=_s.stderr)
            raise

        from langchain_community.vectorstores import FAISS as _FAISS
        from langchain.schema import Document as _Doc
        from langchain_openai import OpenAIEmbeddings as _Emb

        # Load payload
        with open(json_path, "r", encoding="utf-8") as rf:
            raw = _j.load(rf)
        docs = [_Doc(page_content=it.get("text", ""), metadata=it.get("metadata", {})) for it in raw]
        emb = _Emb(model=model, openai_api_key=api_key)

        # Chunked build to respect token/char budgets
        MAX = int(batch_chars)
        batches: list[list[_Doc]] = []
        cur: list[_Doc] = []
        nchar = 0
        for dd in docs:
            c = len(dd.page_content)
            if nchar + c > MAX and cur:
                batches.append(cur)
                cur = [dd]
                nchar = c
            else:
                cur.append(dd)
                nchar += c
        if cur:
            batches.append(cur)
        if not batches:
            return  # nothing to do

        # Build and save index
        vs = _FAISS.from_documents(batches[0], emb)
        for b in batches[1:]:
            bs = _FAISS.from_documents(b, emb)
            vs.merge_from(bs)
        vs.save_local(out_dir)

    except Exception as _err:
        import sys as _s
        print(f"[FAISS_WORKER_ERROR] {_err}", file=_s.stderr)
        _tb.print_exc(file=_s.stderr)
        raise


class PDFVectorStore:
    """FAISS-based vector store for PDF content with semantic search capabilities"""
    
    def __init__(self):
        self.available = FAISS_AVAILABLE
        self.embeddings = None
        self.vector_store = None
        self.pdf_content = ""
        self.documents = []
        self._is_loaded = False  # Track if FAISS is actually loaded
        self._last_pdf_path = ""  # Track last loaded PDF
        # Sparse lexical index (TF-IDF as BM25-lite)
        self._sparse_vectorizer = None
        self._sparse_matrix = None
        # Anchor inventory extracted from PDF text (compact tokens like §13(1)s2, Art23(1), ECLI..., Rn123)
        self._anchor_inventory: List[str] = []
        # Count of synthetic anchor-window documents added to the vector store
        self._anchor_docs_count: int = 0
        # Simple in-memory query history to avoid repeated identical searches in short time
        self._recent_queries: list[tuple[str, float]] = []  # (query_norm, timestamp)
        
        if self.available:
            try:
                self.embeddings = OpenAIEmbeddings(
                    model=EMBEDDING_MODEL,
                    openai_api_key=OPENAI_API_KEY
                )
                logger.log_agent_start("FAISS_PDF", "initialization", {
                    "available": True,
                    "embedding_model": EMBEDDING_MODEL,
                    "embeddings_initialized": True
                })
            except Exception as e:
                self.available = False
                logger.log_error("FAISS_PDF", e, {
                    "action": "embeddings_initialization",
                    "fallback": "disabling_faiss"
                })
        else:
            logger.log_agent_start("FAISS_PDF", "initialization", {
                "available": False,
                "reason": "faiss_dependencies_missing"
            })

    def load_pdf_content(self, pdf_text: str, pdf_path: str = "") -> bool:
        """
        Load PDF content into FAISS vector store for semantic search
        
        Args:
            pdf_text: Full text content of the PDF
            pdf_path: Path to the PDF file (for metadata)
            
        Returns:
            True if successfully loaded, False otherwise
        """
        if not self.available or int(ENABLE_PDF_FAISS_INDEXING) != 1:
            logger.log_error("FAISS_PDF", Exception("FAISS not available"), {
                "action": "load_pdf_content",
                "fallback": "chunk_based_processing_or_sparse_only",
                "enabled": int(ENABLE_PDF_FAISS_INDEXING)
            })
            return False
            
        # Check if already loaded for this PDF
        if self._is_loaded and self._last_pdf_path == pdf_path and self.vector_store is not None:
            logger.log_agent_progress("FAISS_PDF", "PDF already loaded and persistent", 
                                    f"Reusing existing FAISS store for {pdf_path}")
            return True
        
        # Sanitize incoming content to mitigate duplicated glyph overlays
        # Allow baseline toggle to disable overlay-specific cleanup for A/B tests
        if os.getenv("BASELINE_NO_OVERLAY_FIX", "0") != "1":
            pdf_text = sanitize_pdf_text(pdf_text)

        logger.log_agent_start("FAISS_PDF", "pdf_content_loading", {
            "pdf_path": pdf_path,
            "content_length": len(pdf_text),
            "strategy": "intelligent_chunking_for_vector_store"
        })
        
        try:
            # Store full content
            self.pdf_content = pdf_text
            # Build anchor inventory early for downstream boosting
            try:
                self._anchor_inventory = extract_pdf_anchors(self.pdf_content)
            except Exception:
                self._anchor_inventory = []
            
            # Create intelligent chunks optimized for legal content
            chunks = self._create_intelligent_legal_chunks(pdf_text)
            
            # Convert to LangChain Documents
            self.documents = []
            for i, chunk in enumerate(chunks):
                doc = Document(
                    page_content=chunk["text"],
                    metadata={
                        "chunk_id": i,
                        "pdf_path": pdf_path,
                        "chunk_type": chunk.get("type", "general"),
                        "section_title": chunk.get("section_title", ""),
                        "start_pos": chunk.get("start_pos", 0),
                        "end_pos": chunk.get("end_pos", len(chunk["text"])),
                        "page_id": chunk.get("page_id"),
                        "anchor": chunk.get("anchor", "")
                    }
                )
                self.documents.append(doc)

            # Create additional compact anchor-window documents to improve pinpoint recall
            # These windows are short contexts around statutory/case anchors and will be searchable separately
            try:
                if int(ENABLE_PDF_ANCHOR_WINDOWS) == 1:
                    anchor_windows: List[Document] = []
                    win_id = 0
                    for base in chunks:
                        ctype = base.get("type")
                        if ctype not in ("paragraph", "article", "randnummer"):
                            continue
                        txt: str = base.get("text", "")
                        if not txt or len(txt) < 120:
                            continue
                        # Build a compact window (first ~400 chars) and one centered on the first Abs./Rn hit if available
                        head = txt[:400].strip()
                        variants = [head]
                        try:
                            m_abs = re.search(r"\b(Abs\.?\s*\d+|Rn\.?\s*\d+)\b", txt, flags=re.IGNORECASE)
                            if m_abs:
                                s = max(0, m_abs.start() - 240)
                                e = min(len(txt), m_abs.end() + 240)
                                mid = txt[s:e].strip()
                                if len(mid) >= 120:
                                    variants.append(mid)
                        except Exception:
                            pass
                        for v in variants[:2]:
                            anchor_windows.append(Document(
                                page_content=v,
                                metadata={
                                    "chunk_id": len(self.documents) + win_id,
                                    "pdf_path": pdf_path,
                                    "chunk_type": "anchor_window",
                                    "section_title": (base.get("section_title") or "").strip(),
                                    "start_pos": base.get("start_pos", 0),
                                    "end_pos": base.get("end_pos", 0),
                                    "page_id": base.get("page_id"),
                                    "anchor": base.get("anchor", "")
                                }
                            ))
                            win_id += 1
                            if win_id >= int(PDF_ANCHOR_WINDOWS_MAX):
                                break
                        if win_id >= int(PDF_ANCHOR_WINDOWS_MAX):
                            break
                    if anchor_windows:
                        self.documents.extend(anchor_windows)
                        self._anchor_docs_count = len(anchor_windows)
                        logger.log_agent_progress("FAISS_PDF", "anchor_windows_created", f"added={self._anchor_docs_count}")
            except Exception as _aw_err:
                logger.log_error("FAISS_PDF", _aw_err, {"action": "build_anchor_windows"})
            
            # Create FAISS vector store with chunked processing for large PDFs
            logger.log_agent_progress("FAISS_PDF", "Creating FAISS vector store with smart chunking")
            
            if self.documents:
                # 🔧 Process documents in smaller batches to avoid token limits
                self.vector_store = self._create_chunked_vector_store(self.documents)
                # Build sparse lexical index
                try:
                    # Lightweight TF-IDF (pure Python) to avoid numpy/pyarrow/scikit-learn issues
                    corpus = [doc.page_content for doc in self.documents]
                    from collections import Counter, defaultdict
                    import math
                    df: dict[str, int] = defaultdict(int)
                    tokenized: list[list[str]] = []
                    for text in corpus:
                        toks = [t.lower() for t in re.findall(r"\b\w+\b", text)]
                        tokenized.append(toks)
                        for tok in set(toks):
                            df[tok] += 1
                    N = max(1, len(corpus))
                    # Store a minimal structure for later use
                    self._sparse_vectorizer = {
                        "df": df,
                        "N": N,
                    }
                    # Build a very small TF-IDF matrix proxy (list of dicts)
                    mat: list[dict[str, float]] = []
                    for toks in tokenized:
                        tf = Counter(toks)
                        row: dict[str, float] = {}
                        for tok, cnt in tf.items():
                            idf = math.log((N + 1) / (1 + df.get(tok, 0))) + 1.0
                            row[tok] = (cnt / max(1, len(toks))) * idf
                        mat.append(row)
                    self._sparse_matrix = mat
                except Exception as lex_err:
                    self._sparse_vectorizer = None
                    self._sparse_matrix = None
                    logger.log_error("FAISS_PDF", lex_err, {"action": "build_sparse_index"})
                
                # Mark as successfully loaded and persistent
                self._is_loaded = True
                self._last_pdf_path = pdf_path
                
                logger.log_agent_output("FAISS_PDF", "pdf_content_loading", {
                    "success": True,
                    "documents_created": len(self.documents),
                    "vector_store_created": True,
                    "searchable_chunks": len(chunks),
                    "full_content_available": bool(self.pdf_content),
                    "persistent": True,
                    "pdf_path_cached": pdf_path
                }, {
                    "content_length": len(pdf_text),
                    "chunks_count": len(chunks),
                    "avg_chunk_size": len(pdf_text) // len(chunks) if chunks else 0
                })
                
                return True
            else:
                logger.log_error("FAISS_PDF", Exception("No documents created from PDF"), {
                    "pdf_length": len(pdf_text),
                    "chunks_created": len(chunks)
                })
                return False
                
        except Exception as e:
            # Reset state on error
            self._is_loaded = False
            self._last_pdf_path = ""
            self.vector_store = None
            
            logger.log_error("FAISS_PDF", e, {
                "pdf_path": pdf_path,
                "content_length": len(pdf_text),
                "action": "faiss_vector_store_creation"
            })
            return False

    def search_pdf_content(self, query: str, top_k: int = 5, 
                          filter_metadata: Dict[str, Any] = None) -> List[Dict[str, Any]]:
        """
        Search PDF content using semantic similarity
        
        Args:
            query: Search query
            top_k: Number of results to return
            filter_metadata: Optional metadata filters
            
        Returns:
            List of search results with content and metadata
        """
        if not self.available or not self.vector_store or not self._is_loaded:
            logger.log_agent_progress("FAISS_PDF", "Search unavailable", 
                                    f"Available: {self.available}, VectorStore: {self.vector_store is not None}, Loaded: {self._is_loaded}")
            return []
        
        # Deduplicate: skip if same normalized query was executed very recently
        try:
            import time as _t, re as _re
            q_norm = _re.sub(r"\s+", " ", (query or "").strip()).lower()
            now = float(_t.time())
            # keep only last N entries and those within window
            WINDOW_S = float(os.getenv("FAISS_PDF_QUERY_COOLDOWN_S", "4.0"))
            MAX_HIST = 64
            self._recent_queries = [(q, ts) for (q, ts) in (self._recent_queries or []) if (now - ts) <= WINDOW_S]
            if len(self._recent_queries) > MAX_HIST:
                self._recent_queries = self._recent_queries[-MAX_HIST:]
            if any(q_norm == q for (q, _ts) in self._recent_queries):
                logger.log_agent_progress("FAISS_PDF", "semantic_search_skipped_duplicate", q_norm[:80])
                return []
            self._recent_queries.append((q_norm, now))
        except Exception:
            pass

        logger.log_agent_start("FAISS_PDF", "semantic_search", {
            "query": query[:100] + "..." if len(query) > 100 else query,
            "top_k": top_k,
            "filters_applied": bool(filter_metadata)
        })
        
        try:
            # Perform similarity search
            search_results = self.vector_store.similarity_search_with_score(
                query, k=top_k
            )
            
            # Format results
            formatted_results = []
            for doc, score in search_results:
                # Skip if filters don't match
                if filter_metadata:
                    if not all(doc.metadata.get(k) == v for k, v in filter_metadata.items()):
                        continue
                
                result = {
                    "content": doc.page_content,
                    "metadata": doc.metadata,
                    "similarity_score": float(score),
                    "source": "pdf_faiss",
                    "chunk_id": doc.metadata.get("chunk_id", 0),
                    "section_title": doc.metadata.get("section_title", ""),
                    "chunk_type": doc.metadata.get("chunk_type", "general")
                }
                formatted_results.append(result)
            
            logger.log_agent_output("FAISS_PDF", "semantic_search", {
                "results_found": len(formatted_results),
                "query_successful": True,
                "top_score": formatted_results[0]["similarity_score"] if formatted_results else 0.0,
                "result_types": list(set(r["chunk_type"] for r in formatted_results))
            })
            
            return formatted_results
            
        except Exception as e:
            logger.log_error("FAISS_PDF", e, {
                "query": query[:50],
                "action": "semantic_search"
            })
            return []

    def get_legal_sections(self, section_types: List[str] = None) -> List[Dict[str, Any]]:
        """
        Get specific legal sections from the PDF
        
        Args:
            section_types: Types of sections to retrieve (e.g., ['article', 'paragraph'])
            
        Returns:
            List of legal sections with metadata
        """
        if not self.documents:
            return []
        
        sections = []
        for doc in self.documents:
            chunk_type = doc.metadata.get("chunk_type", "general")
            
            # Filter by section types if specified
            if section_types and chunk_type not in section_types:
                continue
                
            section = {
                "content": doc.page_content,
                "type": chunk_type,
                "title": doc.metadata.get("section_title", ""),
                "chunk_id": doc.metadata.get("chunk_id", 0),
                "start_pos": doc.metadata.get("start_pos", 0),
                "end_pos": doc.metadata.get("end_pos", 0),
                "page_id": doc.metadata.get("page_id"),
                "anchor": doc.metadata.get("anchor", "")
            }
            sections.append(section)
        
        return sections

    def compare_with_external_content(self, external_content: str, 
                                    comparison_focus: str = "") -> Dict[str, Any]:
        """
        Compare PDF content with external legal content (e.g., from Qdrant)
        
        Args:
            external_content: External legal text to compare against
            comparison_focus: Specific focus for the comparison
            
        Returns:
            Comparison results with similarities and differences
        """
        if not self.available or not self.vector_store or not self._is_loaded:
            return {
                "available": False, 
                "error": f"FAISS not available - Available: {self.available}, VectorStore: {self.vector_store is not None}, Loaded: {self._is_loaded}"
            }
        
        logger.log_agent_start("FAISS_PDF", "content_comparison", {
            "external_content_length": len(external_content),
            "comparison_focus": comparison_focus,
            "pdf_content_available": bool(self.pdf_content)
        })
        
        try:
            # Find most relevant PDF sections for comparison
            relevant_sections = self.search_pdf_content(
                external_content[:500],  # Use beginning of external content as query
                top_k=10
            )
            
            # Analyze similarities and differences
            comparison_result = {
                "pdf_sections_relevant": len(relevant_sections),
                "similarities": [],
                "potential_differences": [],
                "focus_areas": [],
                "comparison_focus": comparison_focus
            }
            
            # Extract key themes from external content for focused comparison
            if comparison_focus:
                focus_results = self.search_pdf_content(comparison_focus, top_k=5)
                comparison_result["focus_areas"] = [
                    {
                        "section": result.get("section_title", ""),
                        "content_preview": result.get("content", "")[:200] + "..." if len(result.get("content", "")) > 200 else result.get("content", ""),
                        "similarity_score": result.get("similarity_score", 0.0),
                        "anchor": (result.get("metadata", {}) or {}).get("anchor", ""),
                        "page_id": (result.get("metadata", {}) or {}).get("page_id"),
                        "chunk_type": result.get("chunk_type", "")
                    }
                    for result in focus_results
                ]
            
            # Identify top similarities
            for result in relevant_sections[:5]:  # Top 5 most similar
                similarity = {
                    "pdf_section": result.get("section_title") or f"Abschnitt {result.get('chunk_id')}",
                    "content_preview": result.get("content", "")[:150] + "..." if len(result.get("content", "")) > 150 else result.get("content", ""),
                    "similarity_score": result.get("similarity_score", 0.0),
                    "chunk_type": result.get("chunk_type", ""),
                    "anchor": (result.get("metadata", {}) or {}).get("anchor", ""),
                    "page_id": (result.get("metadata", {}) or {}).get("page_id"),
                }
                comparison_result["similarities"].append(similarity)
            
            logger.log_agent_output("FAISS_PDF", "content_comparison", {
                "comparison_successful": True,
                "relevant_sections_found": len(relevant_sections),
                "focus_areas_analyzed": len(comparison_result["focus_areas"]),
                "similarities_identified": len(comparison_result["similarities"])
            })
            
            return comparison_result
            
        except Exception as e:
            logger.log_error("FAISS_PDF", e, {
                "external_content_length": len(external_content),
                "comparison_focus": comparison_focus,
                "action": "content_comparison"
            })
            return {"available": False, "error": str(e)}

    def _create_intelligent_legal_chunks(self, text: str) -> List[Dict[str, Any]]:
        """Create intelligent chunks optimized for legal content analysis"""
        
        import re

        chunks: List[Dict[str, Any]] = []

        # Detect explicit page markers inserted by pdf_loader: __PAGE_{i}__
        page_markers = []  # list of (start_index, end_index, page_id)
        for m in re.finditer(r"__PAGE_(\d+)__", text):
            page_markers.append((m.start(), m.end(), int(m.group(1))))

        def _page_id_for_offset(offset: int) -> int:
            pid = 1
            for s, e, p in page_markers:
                if s <= offset:
                    pid = p
                else:
                    break
            return pid

        def _strip_page_markers(s: str) -> str:
            # Strip standalone page marker lines and inline tokens
            s = re.sub(r"^__PAGE_\d+__$", "", s, flags=re.MULTILINE)
            s = re.sub(r"\s*__PAGE_\d+__\s*", "\n", s)
            return s.strip()

        # Legal section patterns (German/EU law) with anchors
        section_patterns = [
            # Randnummern: Accept variants like "Rn. 12", "Rdnr. 12", or leading numeric paragraphs "12 ..."
            (r"^(?:Rn\.?|Rdnr\.?|Randnummer)\s*\d+[\s\S]*?(?=\n(?:Rn\.?|Rdnr\.?|Randnummer)\s*\d+|\Z)", "randnummer"),
            (r"^\(?\d{1,4}\)?\s+[A-ZÄÖÜa-z].*?(?=\n\(?\d{1,4}\)?\s+[A-ZÄÖÜa-z]|\Z)", "randnummer"),
            # Paragraphs like: § 23 ... (Abs. 2 Satz 2)
            (r"^§\s*\d+[a-zA-Z]?[^\n]*?(?:\n.+?)*?(?=\n§|\nArt\.|\nArtikel|\nKapitel|\nAbschnitt|\Z)", "paragraph"),
            # Articles like: Art. 6 (1) ...
            (r"^Art\.?\s*\d+[a-zA-Z]?[^\n]*?(?:\n.+?)*?(?=\nArt\.|\nArtikel|\nKapitel|\nAbschnitt|\Z)", "article"),
            # Court opinions structure (German): Leitsätze, Tenor, Gründe
            (r"^Leitsätze[\s\S]*?(?=\nTenor|\nGründe|\Z)", "leitsaetze"),
            (r"^Tenor[\s\S]*?(?=\nGründe|\nLeitsätze|\Z)", "tenor"),
            (r"^Gründe[\s\S]*?(?=\nTenor|\nLeitsätze|\Z)", "gruende"),
            # Recitals: Erwägungsgrund(e) (1) ... or lines starting with (1) in recital block
            (r"^(?:Erwägungsgründe?|Recital)s?\s*\n(?:\(\d+\)[\s\S]*?)(?=\n\(\d+\)|\nArt\.|\nArtikel|\Z)", "recital"),
            # Chapters/Sections
            (r"^Kapitel\s+\d+[\s\S]*?(?=\nKapitel|\nAbschnitt|\Z)", "chapter"),
            (r"^Abschnitt\s+\d+[\s\S]*?(?=\nAbschnitt|\nKapitel|\Z)", "section"),
            # Books/Parts (Buch/Teil)
            (r"^Buch\s+\w+[\s\S]*?(?=\nBuch|\nTeil|\Z)", "book"),
            (r"^Teil\s+\w+[\s\S]*?(?=\nTeil|\nBuch|\Z)", "part"),
            # Footnotes blocks (heuristic)
            (r"^(?:Fußnoten?|Fussnoten?|Fn\.)[\s\S]*?(?=\n\n|\Z)", "footnote"),
            # Numbered lists / paragraphs
            (r"^(?:\d+\.|\([a-zA-Z]\)|[a-zA-Z]\))[\s\S]*?(?=\n(?:\d+\.|\([a-zA-Z]\)|[a-zA-Z]\))|\Z)", "listitem"),
        ]

        flags = re.IGNORECASE | re.MULTILINE

        for pattern, section_type in section_patterns:
            for match in re.finditer(pattern, text, flags):
                start_pos = match.start()
                end_pos = match.end()
                section_text = _strip_page_markers(match.group(0))

                if len(section_text) <= 50:
                    continue

                # Extract title and compute a stable anchor when possible
                first_line = section_text.split("\n", 1)[0].strip()
                anchor = ""
                # Randnummer anchors like rn12
                if section_type == "randnummer":
                    m_rn = re.match(r"^(?:Rn\.?|Rdnr\.?|Randnummer|\(?)(\d{1,4})", first_line, flags=re.IGNORECASE)
                    if m_rn:
                        anchor = f"rn{m_rn.group(1)}"
                # § anchors like §23(2)s2
                m_para = re.search(r"§\s*(\d+[a-zA-Z]?)", first_line)
                if m_para:
                    par = m_para.group(1)
                    abs_m = re.search(r"\((\d+)\)|Abs\.?\s*(\d+)", section_text)
                    satz_m = re.search(r"Satz\s*(\d+)|S\.?\s*(\d+)", section_text)
                    absn = abs_m.group(1) if abs_m and abs_m.group(1) else (abs_m.group(2) if abs_m else None)
                    satz = satz_m.group(1) if satz_m and satz_m.group(1) else (satz_m.group(2) if satz_m else None)
                    anchor = anchor or f"§{par}"
                    if absn:
                        anchor += f"({absn})"
                    if satz:
                        anchor += f"s{satz}"
                else:
                    # Article anchors like art6(1)
                    m_art = re.search(r"Art\.?\s*(\d+[a-zA-Z]?)", first_line)
                    if m_art:
                        art = m_art.group(1)
                        par_m = re.search(r"\((\d+)\)", section_text)
                        anchor = anchor or f"art{art}"
                        if par_m:
                            anchor += f"({par_m.group(1)})"

                chunks.append({
                    "text": section_text,
                    "type": section_type,
                    "section_title": first_line,
                    "start_pos": start_pos,
                    "end_pos": end_pos,
                    "length": len(section_text),
                    "page_id": _page_id_for_offset(start_pos),
                    "anchor": anchor or ""
                })

        # If this looks like a court opinion but chunking is still coarse, resplit Gründe/numbered paragraphs into fine Randnummern
        try:
            looks_like_judgment = bool(re.search(r"\b(BVerfG|Leitsätze|Tenor|Gründe)\b", text, flags=re.IGNORECASE))
            if looks_like_judgment and len(chunks) < 120:
                rn_chunks: List[Dict[str, Any]] = []
                # Build a robust RN splitter across the full text
                for m in re.finditer(r"(?m)^(\(?\d{1,4}\)?)\s+.+?$", text):
                    start = m.start()
                    # Find the end by looking ahead to the next RN line
                    nxt = re.search(r"(?m)^(\(?\d{1,4}\)?)\s+.+?$", text[m.end():])
                    end = (m.end() + nxt.start()) if nxt else len(text)
                    block = _strip_page_markers(text[start:end]).strip()
                    if len(block) < 80:
                        continue
                    # Cap overly long RN blocks by splitting on sentence boundaries ~400-600 chars
                    ptr = 0
                    while ptr < len(block):
                        slice_end = min(ptr + 600, len(block))
                        # try to cut at sentence boundary
                        cut = block.rfind('. ', ptr, slice_end)
                        if cut == -1 or cut - ptr < 200:
                            cut = slice_end
                        segment = block[ptr:cut].strip()
                        if len(segment) >= 120:
                            first_ln = segment.split('\n', 1)[0].strip()
                            # derive RN number from the heading at m.group(1)
                            rn_num = re.sub(r"[^0-9]", "", m.group(1)) or ""
                            anchor = f"rn{rn_num}" if rn_num else ""
                            rn_chunks.append({
                                "text": segment,
                                "type": "randnummer",
                                "section_title": first_ln,
                                "start_pos": start + ptr,
                                "end_pos": start + cut,
                                "length": len(segment),
                                "page_id": _page_id_for_offset(start + ptr),
                                "anchor": anchor,
                            })
                        ptr = cut
                # If we produced a meaningful set, prefer these over coarse Gründe/semantic chunks
                if len(rn_chunks) >= 50:
                    # keep any existing 
                    chunks = [c for c in chunks if c.get("type") not in ("gruende", "semantic")] + rn_chunks
        except Exception:
            pass

        # If no legal sections found, create semantic chunks
        if not chunks:
            chunks = self._create_semantic_chunks(text)

        # Propagate page_id and anchors for all chunks
        for ch in chunks:
            if ch.get("page_id") is None:
                ch["page_id"] = _page_id_for_offset(ch.get("start_pos", 0))
            if not ch.get("anchor"):
                # Derive a weak anchor from the first line when possible
                first_line = (ch.get("text", "").split("\n", 1)[0] or "").strip()
                m1 = re.search(r"^§\s*\d+[a-zA-Z]?", first_line)
                m2 = re.search(r"^Art\.?\s*\d+[a-zA-Z]?", first_line, flags=re.IGNORECASE)
                if m1:
                    ch["anchor"] = re.sub(r"\s+", "", m1.group(0))
                elif m2:
                    ch["anchor"] = re.sub(r"\s+", "", m2.group(0)).lower()

        # Sort by position in document
        chunks.sort(key=lambda x: x.get("start_pos", 0))

        return chunks

    def _create_semantic_chunks(self, text: str, max_chunk_size: int = 1000, overlap: int = 100) -> List[Dict[str, Any]]:
        """Create semantic chunks when no legal structure is detected"""
        
        chunks = []
        words = text.split()
        
        current_chunk = []
        current_size = 0
        position = 0
        
        for word in words:
            current_chunk.append(word)
            current_size += len(word) + 1  # +1 for space
            
            if current_size >= max_chunk_size:
                chunk_text = " ".join(current_chunk)
                chunk = {
                    "text": chunk_text,
                    "type": "semantic",
                    "section_title": chunk_text[:50] + "..." if len(chunk_text) > 50 else chunk_text,
                    "start_pos": position,
                    "end_pos": position + len(chunk_text),
                    "length": len(chunk_text)
                }
                chunks.append(chunk)
                
                # Create overlap for next chunk
                overlap_words = current_chunk[-overlap//10:] if len(current_chunk) > overlap//10 else []
                current_chunk = overlap_words
                current_size = sum(len(word) + 1 for word in overlap_words)
                position += len(chunk_text) - current_size
        
        # Add remaining content
        if current_chunk:
            chunk_text = " ".join(current_chunk)
            chunk = {
                "text": chunk_text,
                "type": "semantic",
                "section_title": chunk_text[:50] + "..." if len(chunk_text) > 50 else chunk_text,
                "start_pos": position,
                "end_pos": position + len(chunk_text),
                "length": len(chunk_text)
            }
            chunks.append(chunk)
        
        return chunks

    def save_vector_store(self, path: str) -> bool:
        """Save FAISS vector store to disk"""
        if not self.vector_store:
            return False
        
        try:
            self.vector_store.save_local(path)
            logger.log_agent_progress("FAISS_PDF", "Vector store saved", f"Location: {path}")
            return True
        except Exception as e:
            logger.log_error("FAISS_PDF", e, {"action": "save_vector_store", "path": path})
            return False

    def load_vector_store(self, path: str) -> bool:
        """Load FAISS vector store from disk"""
        if not self.available:
            return False
        
        try:
            self.vector_store = FAISS.load_local(path, self.embeddings, allow_dangerous_deserialization=True)
            logger.log_agent_progress("FAISS_PDF", "Vector store loaded", f"Location: {path}")
            return True
        except Exception as e:
            logger.log_error("FAISS_PDF", e, {"action": "load_vector_store", "path": path})
            return False
    
    def _create_chunked_vector_store(self, documents: List[Document]) -> Optional[FAISS]:
        """🔧 Create FAISS vector store with chunked processing to avoid token limits"""
        try:
            # Optional isolation: build FAISS index in a clean subprocess to avoid OpenMP collisions on macOS
            if int(PDF_INDEX_IN_SUBPROCESS) == 1:
                try:
                    import multiprocessing as _mp
                    import tempfile as _tf
                    import json as _json
                    import shutil as _sh
                    save_dir = _tf.mkdtemp(prefix="faiss_pdf_store_")
                    # Serialize documents into a lightweight list of dicts for the worker
                    payload: list[dict] = [
                        {"text": d.page_content, "metadata": d.metadata}
                        for d in documents
                    ]
                    payload_path = os.path.join(save_dir, "docs.json")
                    with open(payload_path, "w", encoding="utf-8") as wf:
                        _json.dump(payload, wf)

                    ctx = _mp.get_context("spawn")
                    p = ctx.Process(target=_faiss_index_worker, args=(payload_path, save_dir, EMBEDDING_MODEL, OPENAI_API_KEY or "", int(PDF_CHUNK_BATCH_CHARS)))
                    logger.log_agent_progress("FAISS_PDF", "subprocess_indexing", f"Spawned worker to build FAISS index in {save_dir}")
                    p.start(); p.join()
                    if p.exitcode != 0:
                        raise RuntimeError(f"Subprocess FAISS build failed with exit code {p.exitcode}")
                    # Load the built index back into current process
                    store = FAISS.load_local(save_dir, self.embeddings, allow_dangerous_deserialization=True)
                    # Cleanup temp dir
                    try:
                        _sh.rmtree(save_dir, ignore_errors=True)
                    except Exception:
                        pass
                    logger.log_agent_output("FAISS_PDF", "chunked_vector_store_created", {
                        "total_documents": len(documents),
                        "batches_processed": "subprocess",
                        "success": True
                    })
                    return store
                except Exception as iso_err:
                    logger.log_error("FAISS_PDF", iso_err, {"action": "subprocess_indexing_failed", "fallback": "in_process"})

            # Calculate optimal batch size based on token limits
            # OpenAI embedding API has ~300k token limit per request
            # Estimate ~4 chars per token, aim for ~200k tokens per batch for safety
            
            MAX_CHARS_PER_BATCH = int(PDF_CHUNK_BATCH_CHARS)
            
            batches = []
            current_batch = []
            current_chars = 0
            
            for doc in documents:
                doc_chars = len(doc.page_content)
                
                # If adding this document would exceed batch limit, start new batch
                if current_chars + doc_chars > MAX_CHARS_PER_BATCH and current_batch:
                    batches.append(current_batch)
                    current_batch = [doc]
                    current_chars = doc_chars
                else:
                    current_batch.append(doc)
                    current_chars += doc_chars
            
            # Add final batch
            if current_batch:
                batches.append(current_batch)
            
            logger.log_agent_progress("FAISS_PDF", "chunked_processing", 
                                    f"Processing {len(documents)} documents in {len(batches)} batches")
            
            # Create vector store from first batch
            if not batches:
                return None
            
            vector_store = FAISS.from_documents(batches[0], self.embeddings)
            
            # Add remaining batches
            for i, batch in enumerate(batches[1:], 1):
                # progress bar style log
                bar_total = len(batches)
                done = i + 1
                pct = int((done / bar_total) * 100)
                filled = pct // 5
                bar = "█" * filled + "░" * (20 - filled)
                logger.log_agent_progress("FAISS_PDF", "processing_batch", f"Batch {done}/{bar_total}  [{bar}] {pct}%")
                
                # Create temporary vector store for this batch
                batch_store = FAISS.from_documents(batch, self.embeddings)
                
                # Merge with main vector store
                vector_store.merge_from(batch_store)
            
            logger.log_agent_output("FAISS_PDF", "chunked_vector_store_created", {
                "total_documents": len(documents),
                "batches_processed": len(batches),
                "success": True
            })
            
            return vector_store
            
        except Exception as e:
            logger.log_error("FAISS_PDF", e, {
                "action": "chunked_vector_store_creation",
                "documents_count": len(documents),
                "fallback": "returning_none"
            })
            return None


# Global instance for easy access
pdf_vector_store = PDFVectorStore()


def load_pdf_to_faiss(pdf_text: str, pdf_path: str = "") -> bool:
    """Convenience function to load PDF content into FAISS"""
    return pdf_vector_store.load_pdf_content(pdf_text, pdf_path)


def search_pdf_faiss(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """Convenience function to search PDF content in FAISS"""
    return pdf_vector_store.search_pdf_content(query, top_k)


def search_pdf_sparse(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """Search PDF content using sparse lexical TF-IDF index if available."""
    try:
        vec = pdf_vector_store._sparse_vectorizer
        mat = pdf_vector_store._sparse_matrix
        if vec is None or mat is None:
            return []
        # Pure Python TF-IDF scoring
        import re as _re
        from collections import Counter
        toks = [t.lower() for t in _re.findall(r"\b\w+\b", query or "")]
        if not toks:
            return []
        df = vec.get("df", {}) if isinstance(vec, dict) else {}
        N = int(vec.get("N", 1)) if isinstance(vec, dict) else 1
        # Build simple query vector
        qtf = Counter(toks)
        def _idf(tok: str) -> float:
            import math
            return math.log((N + 1) / (1 + int(df.get(tok, 0)))) + 1.0
        qweights = {tok: (cnt / len(toks)) * _idf(tok) for tok, cnt in qtf.items()}
        # Score each document row in mat (list[dict])
        scores = []
        for row in mat:
            # cosine-like dot with query weights over shared tokens
            s = 0.0
            for tok, qw in qweights.items():
                tw = row.get(tok)
                if tw:
                    s += qw * float(tw)
            scores.append(s)
        if not scores:
            return []
        # Select top-k indices
        top_idx = sorted(range(len(scores)), key=lambda i: -scores[i])[:max(1, top_k)]
        results = []
        for i in top_idx:
            doc = pdf_vector_store.documents[int(i)]
            results.append({
                "content": doc.page_content,
                "metadata": doc.metadata,
                "similarity_score": float(scores[int(i)]),
                "source": "pdf_sparse",
                "chunk_id": doc.metadata.get("chunk_id", 0),
                "section_title": doc.metadata.get("section_title", ""),
                "chunk_type": doc.metadata.get("chunk_type", "general")
            })
        return results
    except Exception as e:
        logger.log_error("FAISS_PDF", e, {"action": "sparse_search"})
        return []


def search_pdf_hybrid(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """Combine FAISS dense search with sparse lexical search and merge results."""
    # Use profile default for PDF hybrid top_k when caller passes default
    try:
        prof = get_retrieval_profile()
        if not top_k or top_k == 5:
            top_k = int(prof.get("pdf_top_k", 8))
    except Exception:
        top_k = 8 if (not top_k or top_k == 5) else top_k

    # Lightweight LRU cache for qualified anchor queries (per-PDF)
    # Keyed by (last_pdf_path + normalized query), TTL controlled via env
    try:
        import re as _re
        _LRU_TTL_S = float(os.getenv("FAISS_PDF_LRU_TTL_S", "600"))
        _LRU_MAX = int(os.getenv("FAISS_PDF_LRU_MAX", "128"))
        # module-level cache buckets
        global _FAISS_PDF_LRU_CACHE  # type: ignore[var-annotated]
        if '_FAISS_PDF_LRU_CACHE' not in globals():
            _FAISS_PDF_LRU_CACHE = {}

        def _is_qualified_anchor_query(_q: str) -> bool:
            t = (_q or "")
            if _re.search(r"ECLI:\S+", t, flags=_re.IGNORECASE):
                return True
            if _re.search(r"CELEX:\S+", t, flags=_re.IGNORECASE):
                return True
            # § <num> with Abs./Satz or parentheses
            if _re.search(r"§\s*\d+[a-zA-Z]?(?:[^\n]{0,40}?(?:Abs\.?|Absatz|Satz|\(\d+\)))", t, flags=_re.IGNORECASE):
                return True
            # Art. <num> with Abs. or parentheses
            if _re.search(r"Art\.?\s*\d+[a-zA-Z]?(?:[^\n]{0,40}?(?:Abs\.?|\(\d+\)))", t, flags=_re.IGNORECASE):
                return True
            return False

        def _lru_key(_q: str) -> str:
            try:
                base = (pdf_vector_store._last_pdf_path or "")
            except Exception:
                base = ""
            qn = _re.sub(r"\s+", " ", (_q or "").strip()).lower()
            return f"{base}|{qn}"

        def _lru_get(_key: str):
            ent = _FAISS_PDF_LRU_CACHE.get(_key)
            if not ent:
                return None
            ts, results = ent
            if (float(_t.time()) - float(ts)) <= _LRU_TTL_S:
                return results
            # expired → drop
            try:
                del _FAISS_PDF_LRU_CACHE[_key]
            except Exception:
                pass
            return None

        def _lru_put(_key: str, results: List[Dict[str, Any]]):
            # Evict oldest if above cap
            try:
                if len(_FAISS_PDF_LRU_CACHE) >= max(8, _LRU_MAX):
                    # drop ~10% oldest
                    kts = sorted(((k, v[0]) for k, v in _FAISS_PDF_LRU_CACHE.items()), key=lambda x: x[1])
                    drop = max(1, int(0.1 * len(kts)))
                    for k, _ in kts[:drop]:
                        _FAISS_PDF_LRU_CACHE.pop(k, None)
            except Exception:
                pass
            _FAISS_PDF_LRU_CACHE[_key] = (float(_t.time()), list(results or []))

        q_key = _lru_key(query)
        if _is_qualified_anchor_query(query):
            cached = _lru_get(q_key)
            if cached:
                try:
                    logger.log_agent_progress("FAISS_PDF", "hybrid_cache_hit", f"pairs_n=0 ttl_s={int(_LRU_TTL_S)} len={len(cached)}")
                except Exception:
                    pass
                # Return a sliced copy to respect caller top_k
                cached_sorted = sorted(list(cached), key=lambda x: float(x.get("normalized_score", 0.0)), reverse=True)
                return cached_sorted[:max(1, top_k)]
    except Exception:
        pass

    # Bare‑Anchor‑Guard: skip heavy search for naked anchors like "§ 1" / "Art. 5"
    try:
        import re as _re
        q = (query or "").strip()
        is_bare_para = bool(_re.match(r"^§\s*\d+[a-zA-Z]?$", q))
        is_bare_art = bool(_re.match(r"^(?:Art\.?\s*)\d+[a-zA-Z]?$", q, flags=_re.IGNORECASE))
        if is_bare_para or is_bare_art:
            # Build a small, targeted result set from anchor inventory and paragraph/title matches
            out: list[dict] = []
            try:
                token = _re.sub(r"\s+", "", q)
                inv = get_anchor_inventory()
                # Prefer exact/startswith anchor matches
                preferred = {a for a in inv if a.lower().startswith(token.lower())}
            except Exception:
                preferred = set()
                token = _re.sub(r"\s+", "", q)
            try:
                docs = pdf_vector_store.documents or []
                for d in docs:
                    meta = getattr(d, "metadata", {}) or {}
                    ch_type = meta.get("chunk_type", "")
                    if ch_type not in ("anchor_window", "paragraph"):
                        continue
                    a = (meta.get("anchor") or "").strip()
                    title = (meta.get("section_title") or "")
                    score = 0.0
                    if a and token and a.lower().startswith(token.lower()):
                        score += 0.9
                    if preferred and a in preferred:
                        score += 0.2
                    if not a and token and title.lower().startswith(token.lower()):
                        score += 0.6
                    if score <= 0.0:
                        continue
                    out.append({
                        "content": d.page_content,
                        "metadata": meta,
                        "similarity_score": score,
                        "normalized_score": min(1.0, score),
                        "source": "pdf_anchor_guard",
                        "chunk_id": meta.get("chunk_id", 0),
                        "section_title": title,
                        "chunk_type": ch_type,
                    })
                out.sort(key=lambda x: x.get("normalized_score", 0.0), reverse=True)
                return out[:max(1, min(top_k, 8))]
            except Exception:
                # Fallback: run a very small FAISS search limited to tiny top_k
                return search_pdf_faiss(q, top_k=max(1, min(6, top_k)))
    except Exception:
        pass
    dense = search_pdf_faiss(query, top_k * 2)
    sparse = search_pdf_sparse(query, top_k * 2)
    # Normalize scores per source and merge by chunk_id preference
    def _norm(res):
        if not res:
            return []
        scores = [r.get("similarity_score", 0.0) for r in res]
        mx = max(scores) if scores else 1.0
        mn = min(scores) if scores else 0.0
        rng = (mx - mn) or 1.0
        for r in res:
            r["normalized_score"] = (r.get("similarity_score", 0.0) - mn) / rng
        return res
    dense = _norm(dense)
    sparse = _norm(sparse)
    merged: Dict[Any, Dict[str, Any]] = {}
    for r in dense + sparse:
        key = r.get("chunk_id")
        if key in merged:
            # combine by max normalized
            merged[key]["normalized_score"] = max(merged[key]["normalized_score"], r.get("normalized_score", 0.0))
            # prefer anchor/page_id metadata if present
            if r.get("metadata"):
                merged[key]["metadata"].update(r["metadata"])  # type: ignore
        else:
            merged[key] = dict(r)
    out = list(merged.values())

    # Anchor-aware boosting: if query contains statutory/case tokens, boost anchor_window and exact-anchor matches
    try:
        q = (query or "")
        has_anchor = bool(re.search(r"(Art\.?|§|ECLI:|Rn\.)", q, flags=re.IGNORECASE))
        if has_anchor:
            # Normalize potential anchor key from query for quick matching
            qnorm = re.sub(r"\s+", "", q)
            for r in out:
                meta = r.get("metadata", {}) or {}
                a = (meta.get("anchor") or "").strip()
                boost = 0.0
                if a and a.lower() in qnorm.lower():
                    boost += float(PDF_ANCHOR_EXACT_BOOST)
                if r.get("chunk_type") == "anchor_window":
                    boost += float(PDF_ANCHOR_WINDOW_BOOST)
                # soft boost if section title carries the anchor
                st = (r.get("section_title") or "")
                if a and a and a.lower() in st.lower():
                    boost += float(PDF_ANCHOR_TITLE_BOOST)
                if boost > 0:
                    base = float(r.get("normalized_score", 0.0) or 0.0)
                    r["normalized_score"] = min(1.0, base + boost)
    except Exception:
        pass

    # Lightweight reranking: use shared retrieval reranker loader (supports gemma2 trust_remote_code)
    # Early‑Exit before reranker: strong anchor hit → skip reranking
    try:
        if out:
            best = max(out, key=lambda x: float(x.get("normalized_score", 0.0)))
            best_ns = float(best.get("normalized_score", 0.0))
            best_type = str(best.get("chunk_type", ""))
            if best_ns >= 0.92 and best_type in {"anchor_window", "paragraph"}:
                try:
                    logger.log_agent_progress("FAISS_PDF", "reranker_early_exit", f"best_ns={best_ns:.3f} type={best_type}")
                except Exception:
                    pass
                out.sort(key=lambda x: x.get("normalized_score", 0.0), reverse=True)
                # Cache for qualified anchors
                try:
                    import re as _re
                    if _re.search(r"(Art\.?|§|ECLI:|CELEX:)", query, flags=_re.IGNORECASE):
                        _lru_put(q_key, out)
                        logger.log_agent_progress("FAISS_PDF", "hybrid_cache_store", f"len={len(out)}")
                except Exception:
                    pass
                return out[:max(1, top_k)]
    except Exception:
        pass

    try:
        def _embed(txt: str) -> List[float]:
            try:
                from mas_legislative.tools.retrieval import embed_text as _emb
                return _emb(txt)
            except Exception:
                return []

        reranked = out
        from mas_legislative.tools.retrieval import _get_reranker as _get_rk
        rk = _get_rk()
        if rk is not None and (hasattr(rk, "compute_score") or hasattr(rk, "predict")):
            # Reduce candidate pool for speed without large quality loss
            pool_size = max(top_k * 2, int(PDF_RERANKER_TOPN))
            pool_size = min(pool_size, 32)  # cap to 32
            pairs = [(query, r.get("content", "")[:700]) for r in out[:pool_size]]  # 700 chars to reduce tokenization cost
            _t0 = _t.time()
            scores = None
            if hasattr(rk, "compute_score"):
                scores = rk.compute_score(pairs, normalize=True)
            elif hasattr(rk, "predict"):
                scores = rk.predict(pairs)
            _dt_ms = int((_t.time() - _t0) * 1000)
            if scores is not None and len(scores) > 0:
                tmp = list(zip(out[:len(scores)], [float(s) for s in scores]))
                tmp.sort(key=lambda x: x[1], reverse=True)
                reranked = [r for (r, _) in tmp]
            try:
                logger.log_agent_output("FAISS_PDF", "reranker_telemetry", {"pairs_n": len(pairs or []), "reranker_ms": _dt_ms})
            except Exception:
                pass
        else:
            # Fallback: cosine between query/content embeddings
            try:
                import numpy as _np
                qv = _np.array(_embed(query), dtype=_np.float32)
                qn = float(_np.linalg.norm(qv) + 1e-8)
                scored = []
                _pool = out[:max(top_k*2, int(PDF_RERANKER_TOPN))]
                _t0 = _t.time()
                for r in _pool:
                    cv = _np.array(_embed(r.get("content", "")[:800]), dtype=_np.float32)
                    cn = float(_np.linalg.norm(cv) + 1e-8)
                    cos = float(_np.dot(qv, cv) / (qn * cn)) if qn > 0 and cn > 0 else 0.0
                    scored.append((r, cos))
                scored.sort(key=lambda x: x[1], reverse=True)
                reranked = [r for (r, _) in scored]
                try:
                    _dt_ms = int((_t.time() - _t0) * 1000)
                    logger.log_agent_output("FAISS_PDF", "reranker_telemetry", {"pairs_n": len(_pool), "reranker_ms": _dt_ms})
                except Exception:
                    pass
            except Exception:
                reranked = out
        out = reranked
    except Exception:
        pass

    out.sort(key=lambda x: x.get("normalized_score", 0.0), reverse=True)
    # Store in LRU cache for qualified anchors
    try:
        import re as _re
        if _re.search(r"(Art\.?|§|ECLI:|CELEX:)", query, flags=_re.IGNORECASE):
            _lru_put(q_key, out)
            logger.log_agent_progress("FAISS_PDF", "hybrid_cache_store", f"len={len(out)}")
    except Exception:
        pass
    return out[:max(1, top_k)]


def compare_pdf_with_laws(external_law_content: str, focus: str = "") -> Dict[str, Any]:
    """Convenience function to compare PDF with external law content"""
    return pdf_vector_store.compare_with_external_content(external_law_content, focus)


def is_faiss_loaded() -> bool:
    """Check if FAISS is loaded and available"""
    return pdf_vector_store.available and pdf_vector_store._is_loaded and pdf_vector_store.vector_store is not None


def get_faiss_status() -> Dict[str, Any]:
    """Get detailed FAISS status for debugging"""
    return {
        "available": pdf_vector_store.available,
        "is_loaded": pdf_vector_store._is_loaded,
        "vector_store_exists": pdf_vector_store.vector_store is not None,
        "documents_count": len(pdf_vector_store.documents),
        "last_pdf_path": pdf_vector_store._last_pdf_path,
        "pdf_content_length": len(pdf_vector_store.pdf_content)
    }

def get_anchor_inventory() -> List[str]:
    """Return extracted anchor tokens for the currently loaded PDF (best-effort)."""
    try:
        return list(pdf_vector_store._anchor_inventory or [])
    except Exception:
        return []

# ------------------------------
# Utilities: anchor extraction
# ------------------------------
def extract_pdf_anchors(pdf_text: str) -> List[str]:
    """Extract statutory/case pinpoints from draft PDF text as seed anchors.

    Returns compact tokens like "§13(1)s2", "Art23(1)", or ECLI/Rn hints.
    Designed to be lightweight and robust to noisy OCR.
    """
    if not isinstance(pdf_text, str) or not pdf_text.strip():
        return []

    text = pdf_text
    anchors: List[str] = []

    try:
        # § 13 Abs. 1 S. 2 → §13(1)s2
        para_pattern = re.compile(r"§\s*(\d+[a-zA-Z]?)\s*(Abs\.|Absatz)?\s*([0-9]+)?\s*(S\.|Satz)?\s*([0-9]+)?", re.IGNORECASE)
        for m in para_pattern.finditer(text):
            par = m.group(1)
            abs_ = m.group(3)
            satz = m.group(5)
            token = f"§{par}"
            if abs_:
                token += f"({abs_})"
            if satz:
                token += f"s{satz}"
            if len(token) > 1:
                anchors.append(token)

        # Art. 23 Abs. 1 → Art23(1)
        art_pattern = re.compile(r"Art\.?\s*(\d+[a-zA-Z]?)\s*(Abs\.|Absatz)?\s*([0-9]+)?", re.IGNORECASE)
        for m in art_pattern.finditer(text):
            art = m.group(1)
            abs_ = m.group(3)
            token = f"Art{art}"
            if abs_:
                token += f"({abs_})"
            anchors.append(token)

        # ECLI:... Rn. 123 → keep ECLI and Rn
        ecli_pattern = re.compile(r"ECLI:[A-Z]{2,}:[A-Z]{2,}:[0-9]{4}:[A-Z0-9\.:-]+", re.IGNORECASE)
        for m in ecli_pattern.finditer(text):
            anchors.append(m.group(0))
        rn_pattern = re.compile(r"\bRn\.?\s*(\d+)\b", re.IGNORECASE)
        for m in rn_pattern.finditer(text):
            anchors.append(f"Rn{m.group(1)}")
    except Exception:
        return list(dict.fromkeys(anchors))[:40]

    # Deduplicate and cap
    anchors = list(dict.fromkeys([a.strip() for a in anchors if a and len(a) <= 32]))
    return anchors[:40]