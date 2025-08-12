"""
FAISS Vector Store for PDF Content
Eliminates chunk iteration and enables direct semantic search within PDF documents
"""

import sys
import os
from typing import List, Dict, Optional, Any, Tuple
import tempfile
import shutil

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mas_legislative.config import EMBEDDING_MODEL, OPENAI_API_KEY
from mas_legislative.utils.logger import logger
from mas_legislative.utils.text_sanitizer import sanitize_pdf_text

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
        if not self.available:
            logger.log_error("FAISS_PDF", Exception("FAISS not available"), {
                "action": "load_pdf_content",
                "fallback": "chunk_based_processing"
            })
            return False
            
        # Check if already loaded for this PDF
        if self._is_loaded and self._last_pdf_path == pdf_path and self.vector_store is not None:
            logger.log_agent_progress("FAISS_PDF", "PDF already loaded and persistent", 
                                    f"Reusing existing FAISS store for {pdf_path}")
            return True
        
        # Sanitize incoming content to mitigate duplicated glyph overlays
        pdf_text = sanitize_pdf_text(pdf_text)

        logger.log_agent_start("FAISS_PDF", "pdf_content_loading", {
            "pdf_path": pdf_path,
            "content_length": len(pdf_text),
            "strategy": "intelligent_chunking_for_vector_store"
        })
        
        try:
            # Store full content
            self.pdf_content = pdf_text
            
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
                        "end_pos": chunk.get("end_pos", len(chunk["text"]))
                    }
                )
                self.documents.append(doc)
            
            # Create FAISS vector store with chunked processing for large PDFs
            logger.log_agent_progress("FAISS_PDF", "Creating FAISS vector store with smart chunking")
            
            if self.documents:
                # 🔧 Process documents in smaller batches to avoid token limits
                self.vector_store = self._create_chunked_vector_store(self.documents)
                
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
                "end_pos": doc.metadata.get("end_pos", 0)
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
                        "section": result["section_title"],
                        "content_preview": result["content"][:200] + "..." if len(result["content"]) > 200 else result["content"],
                        "similarity_score": result["similarity_score"]
                    }
                    for result in focus_results
                ]
            
            # Identify top similarities
            for result in relevant_sections[:5]:  # Top 5 most similar
                similarity = {
                    "pdf_section": result["section_title"] or f"Abschnitt {result['chunk_id']}",
                    "content_preview": result["content"][:150] + "..." if len(result["content"]) > 150 else result["content"],
                    "similarity_score": result["similarity_score"],
                    "chunk_type": result["chunk_type"]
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
        
        chunks = []
        
        # Legal section patterns (German law)
        section_patterns = [
            (r'§\s*\d+[a-z]?\s+.*?(?=\n§|\n\n|\Z)', 'paragraph'),  # Paragraphs
            (r'Art\.?\s*\d+[a-z]?\s+.*?(?=\nArt\.?|\n\n|\Z)', 'article'),  # Articles
            (r'Kapitel\s+\d+.*?(?=\nKapitel|\n\n|\Z)', 'chapter'),  # Chapters
            (r'Abschnitt\s+\d+.*?(?=\nAbschnitt|\n\n|\Z)', 'section'),  # Sections
        ]
        
        # Find legal sections
        remaining_text = text
        position = 0
        
        for pattern, section_type in section_patterns:
            matches = re.finditer(pattern, remaining_text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
            
            for match in matches:
                start_pos = position + match.start()
                end_pos = position + match.end()
                section_text = match.group(0).strip()
                
                if len(section_text) > 50:  # Only meaningful sections
                    # Extract title from first line
                    lines = section_text.split('\n')
                    title = lines[0].strip() if lines else ""
                    
                    chunk = {
                        "text": section_text,
                        "type": section_type,
                        "section_title": title,
                        "start_pos": start_pos,
                        "end_pos": end_pos,
                        "length": len(section_text)
                    }
                    chunks.append(chunk)
        
        # If no legal sections found, create semantic chunks
        if not chunks:
            chunks = self._create_semantic_chunks(text)
        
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
            self.vector_store = FAISS.load_local(path, self.embeddings)
            logger.log_agent_progress("FAISS_PDF", "Vector store loaded", f"Location: {path}")
            return True
        except Exception as e:
            logger.log_error("FAISS_PDF", e, {"action": "load_vector_store", "path": path})
            return False
    
    def _create_chunked_vector_store(self, documents: List[Document]) -> Optional[FAISS]:
        """🔧 Create FAISS vector store with chunked processing to avoid token limits"""
        try:
            # Calculate optimal batch size based on token limits
            # OpenAI embedding API has ~300k token limit per request
            # Estimate ~4 chars per token, aim for ~200k tokens per batch for safety
            
            MAX_CHARS_PER_BATCH = 200000 * 4  # ~800k characters per batch
            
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
                logger.log_agent_progress("FAISS_PDF", "processing_batch", f"Batch {i+1}/{len(batches)}")
                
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