#!/usr/bin/env python3
"""
German Laws Scraper and Vector Database Loader
Downloads XML files from GitHub, processes them, and stores as vectors in Qdrant
"""

import os
import json
import requests
import xml.etree.ElementTree as ET
from typing import List, Dict, Any, Optional
import logging
from pathlib import Path
import time
from collections import Counter

# Vector processing
import numpy as np
# Lazy import for sentence_transformers to avoid PyTorch issues
# from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer


# Qdrant
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct, 
    CollectionInfo, OptimizersConfigDiff
)

# OpenAI for embeddings
import openai

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
    print("✅ Environment variables loaded from .env file")
except ImportError:
    print("⚠️  python-dotenv not found, using system environment variables")
    print("   Install with: pip install python-dotenv")
except Exception as e:
    print(f"⚠️  Error loading .env file: {e}")
    print("   Using system environment variables")

# Configuration
LOCAL_DATA_PATH = "/Users/karsten/MAT/gesetze-im-internet-data/data/items"
QDRANT_HOST = "localhost"
QDRANT_PORT = 6333
COLLECTION_NAME = "bundesgesetze"

# Setup logging with better formatting
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('scraper.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Add console output for better visibility
def print_status(message: str, level: str = "INFO"):
    """Print status message with timestamp and formatting"""
    timestamp = time.strftime("%H:%M:%S")
    if level == "SUCCESS":
        print(f"🟢 [{timestamp}] {message}")
    elif level == "WARNING":
        print(f"🟡 [{timestamp}] {message}")
    elif level == "ERROR":
        print(f"🔴 [{timestamp}] {message}")
    elif level == "PROGRESS":
        print(f"🔄 [{timestamp}] {message}")
    else:
        print(f"ℹ️  [{timestamp}] {message}")
    logger.info(message)

class GermanLawsScraper:
    def __init__(self, openai_api_key: str):
        """Initialize the scraper with OpenAI API key"""
        self.openai_api_key = openai_api_key
        openai.api_key = openai_api_key
        
        # Initialize clients
        self.qdrant_client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
        
        # Initialize models
        self.dense_model = None  # Will be initialized lazily if needed
        self.sparse_model = None  # Will be initialized with TF-IDF
        
        # Statistics
        self.stats = {
            'total_files': 0,
            'processed_files': 0,
            'failed_files': 0,
            'total_paragraphs': 0
        }
        
    def get_all_law_folders(self) -> List[str]:
        """Get all law folders from local filesystem"""
        print_status("Scanning all law folders from local filesystem...", "PROGRESS")
        
        try:
            import os
            if not os.path.exists(LOCAL_DATA_PATH):
                print_status(f"❌ Local data path not found: {LOCAL_DATA_PATH}", "ERROR")
                return []
            
            folders = []
            for item in os.listdir(LOCAL_DATA_PATH):
                item_path = os.path.join(LOCAL_DATA_PATH, item)
                if os.path.isdir(item_path):
                    folders.append(item)
            
            print_status(f"Found {len(folders)} law folders", "SUCCESS")
            return folders
            
        except Exception as e:
            logger.error(f"Error scanning local folders: {e}")
            return []
    
    def get_xml_files_in_folder(self, folder_name: str) -> List[str]:
        """Get all XML files in a specific law folder from local filesystem"""
        try:
            import os
            folder_path = os.path.join(LOCAL_DATA_PATH, folder_name)
            
            if not os.path.exists(folder_path):
                logger.error(f"Folder not found: {folder_path}")
                return []
            
            xml_files = []
            for item in os.listdir(folder_path):
                if item.endswith('.xml'):
                    xml_files.append(item)
            
            return xml_files
            
        except Exception as e:
            logger.error(f"Error scanning XML files for {folder_name}: {e}")
            return []
    
    def download_and_parse_xml(self, folder_name: str, xml_file: str) -> Optional[Dict[str, Any]]:
        """Read and parse XML file from local filesystem"""
        try:
            import os
            file_path = os.path.join(LOCAL_DATA_PATH, folder_name, xml_file)
            
            if not os.path.exists(file_path):
                logger.error(f"XML file not found: {file_path}")
                return None
            
            with open(file_path, 'r', encoding='utf-8') as f:
                xml_content = f.read()
            
            # Parse XML
            root = ET.fromstring(xml_content)
            
            # Extract metadata and content
            law_data = {
                'folder_name': folder_name,
                'file_name': xml_file,
                'raw_xml': xml_content,
                'metadata': {},
                'paragraphs': [],
                'text_content': ''
            }
            
            # Extract basic metadata
            for tag in ['titel', 'abkuerzung', 'fundstelle', 'stand']:
                element = root.find(tag)
                if element is not None:
                    law_data['metadata'][tag] = element.text
            
            # Extract paragraphs and their content with enhanced structure
            paragraphs = root.findall('.//norm')
            for i, para in enumerate(paragraphs):
                # Extract paragraph number and structure
                para_id = para.get('id', f'para_{i}')
                para_number = self.extract_paragraph_number(para)
                para_level = self.get_paragraph_level(para)
                
                # Clean and structure content
                content = ET.tostring(para, encoding='unicode', method='text').strip()
                clean_content = self.clean_juridical_text(content)
                
                # Extract references and legal terms
                references = self.extract_legal_references(content)
                legal_terms = self.extract_legal_terms(content)
                
                para_data = {
                    'id': para_id,
                    'number': para_number,
                    'level': para_level,
                    'content': clean_content,
                    'raw_xml': ET.tostring(para, encoding='unicode'),
                    'references': references,
                    'legal_terms': legal_terms,
                    'word_count': len(clean_content.split())
                }
                law_data['paragraphs'].append(para_data)
                law_data['text_content'] += clean_content + ' '
            
            law_data['text_content'] = law_data['text_content'].strip()
            self.stats['total_paragraphs'] += len(paragraphs)
            
            return law_data
            
        except Exception as e:
            logger.error(f"Error processing {folder_name}/{xml_file}: {e}")
            self.stats['failed_files'] += 1
            return None
    
    def extract_paragraph_number(self, para_element) -> str:
        """Extract paragraph number from XML element"""
        # Look for common paragraph number patterns
        text = ET.tostring(para_element, encoding='unicode', method='text')
        
        # Common patterns: § 1, §1, Art. 1, Abs. 1, etc.
        import re
        patterns = [
            r'§\s*(\d+[a-z]?)',  # § 1, §1a
            r'Art\.\s*(\d+)',    # Art. 1
            r'Abs\.\s*(\d+)',    # Abs. 1
            r'Nr\.\s*(\d+)',     # Nr. 1
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(0).strip()
        
        return "unbekannt"
    
    def get_paragraph_level(self, para_element) -> int:
        """Determine hierarchy level of paragraph"""
        # For xml.etree.ElementTree, we can't easily get parent
        # So we'll use a simpler approach based on the element structure
        level = 0
        # Check if element has specific attributes or structure that indicates level
        if para_element.get('id'):
            # Try to extract level from ID or other attributes
            level = 0  # Default level
        return level
    
    def clean_juridical_text(self, text: str) -> str:
        """Clean and normalize juridical text"""
        import re
        
        # Remove excessive whitespace
        text = re.sub(r'\s+', ' ', text)
        
        # Normalize common juridical abbreviations
        replacements = {
            'bzw.': 'beziehungsweise',
            'u.a.': 'unter anderem',
            'i.V.m.': 'in Verbindung mit',
            'i.d.F.': 'in der Fassung',
            'vgl.': 'vergleiche',
            'z.B.': 'zum Beispiel',
            'etc.': 'et cetera',
            'usw.': 'und so weiter'
        }
        
        for abbr, full in replacements.items():
            text = text.replace(abbr, full)
        
        # Remove common XML artifacts
        text = re.sub(r'<[^>]+>', '', text)
        
        return text.strip()
    
    def extract_legal_references(self, text: str) -> List[str]:
        """Extract legal references from text"""
        import re
        
        references = []
        
        # Patterns for legal references
        patterns = [
            r'§\s*\d+[a-z]?\s*(?:Abs\.\s*\d+)?',  # § 1 Abs. 2
            r'Art\.\s*\d+',                        # Art. 1
            r'BGB',                                # BGB
            r'StGB',                               # StGB
            r'GG',                                 # Grundgesetz
            r'BVerfG',                             # Bundesverfassungsgericht
            r'BGH',                                # Bundesgerichtshof
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            references.extend(matches)
        
        return list(set(references))  # Remove duplicates
    
    def extract_legal_terms(self, text: str) -> List[str]:
        """Extract important legal terms"""
        import re
        
        # Common legal terms
        legal_terms = [
            'Recht', 'Gesetz', 'Verordnung', 'Vorschrift', 'Bestimmung',
            'Anspruch', 'Pflicht', 'Verbot', 'Erlaubnis', 'Zulässigkeit',
            'Verwaltungsakt', 'Bescheid', 'Urteil', 'Beschluss',
            'Klage', 'Einspruch', 'Widerspruch', 'Berufung',
            'Schadensersatz', 'Entschädigung', 'Strafe', 'Bußgeld',
            'Verwarnung', 'Ermahnung', 'Belehrung', 'Hinweis'
        ]
        
        found_terms = []
        for term in legal_terms:
            if re.search(rf'\b{term}\b', text, re.IGNORECASE):
                found_terms.append(term)
        
        return found_terms
    
    def create_intelligent_chunks(self, law_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Create intelligent chunks for better agent performance"""
        chunks = []
        
        # Create document-level chunk
        doc_chunk = {
            'type': 'document',
            'content': law_data['text_content'][:2000],  # First 2000 chars for overview
            'metadata': {
                'chunk_type': 'document_overview',
                'law_title': law_data['metadata'].get('titel', ''),
                'law_abbreviation': law_data['metadata'].get('abkuerzung', ''),
                'paragraph_count': len(law_data['paragraphs'])
            }
        }
        chunks.append(doc_chunk)
        
        # Create paragraph-level chunks with context
        for i, para in enumerate(law_data['paragraphs']):
            # Get context from surrounding paragraphs
            context_start = max(0, i-1)
            context_end = min(len(law_data['paragraphs']), i+2)
            
            context_paras = law_data['paragraphs'][context_start:context_end]
            context_text = ' '.join([p['content'] for p in context_paras])
            
            para_chunk = {
                'type': 'paragraph',
                'content': para['content'],
                'context': context_text,
                'metadata': {
                    'chunk_type': 'paragraph',
                    'paragraph_number': para['number'],
                    'paragraph_level': para['level'],
                    'references': para['references'],
                    'legal_terms': para['legal_terms'],
                    'word_count': para['word_count'],
                    'law_title': law_data['metadata'].get('titel', ''),
                    'law_abbreviation': law_data['metadata'].get('abkuerzung', '')
                }
            }
            chunks.append(para_chunk)
        
        # Create semantic chunks for longer paragraphs
        for para in law_data['paragraphs']:
            if para['word_count'] > 100:  # Long paragraphs get semantic chunks
                semantic_chunks = self.create_semantic_chunks(para['content'])
                for j, chunk in enumerate(semantic_chunks):
                    semantic_chunk = {
                        'type': 'semantic',
                        'content': chunk,
                        'metadata': {
                            'chunk_type': 'semantic_segment',
                            'paragraph_number': para['number'],
                            'segment_index': j,
                            'law_title': law_data['metadata'].get('titel', ''),
                            'law_abbreviation': law_data['metadata'].get('abkuerzung', '')
                        }
                    }
                    chunks.append(semantic_chunk)
        
        return chunks
    
    def create_semantic_chunks(self, text: str, max_length: int = 500) -> List[str]:
        """Create semantic chunks by splitting on sentence boundaries"""
        import re
        
        # Split on sentence boundaries
        sentences = re.split(r'[.!?]+', text)
        chunks = []
        current_chunk = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
                
            if len(current_chunk) + len(sentence) < max_length:
                current_chunk += sentence + ". "
            else:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = sentence + ". "
        
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        return chunks
    
    def generate_dense_embedding(self, text: str) -> List[float]:
        """Generate dense embedding using OpenAI or fallback"""
        try:
            # Check text length and chunk if necessary
            # OpenAI text-embedding-3-large has a limit of 8192 tokens
            # For German legal text, roughly 1 token = 3.5 characters
            max_chars = 28000  # More conservative estimate for 8192 tokens
            
            # Check estimated tokens first
            estimated_tokens = self.estimate_tokens(text)
            if estimated_tokens > 7000:  # Conservative limit
                print_status(f"⚠️  Text too long ({len(text)} chars, ~{estimated_tokens} tokens), chunking for OpenAI...", "WARNING")
                # Split into chunks and average the embeddings
                chunks = self.create_text_chunks(text, max_chars)
                chunk_embeddings = []
                
                for i, chunk in enumerate(chunks):
                    chunk_tokens = self.estimate_tokens(chunk)
                    print_status(f"   Processing chunk {i+1}/{len(chunks)} ({len(chunk)} chars, ~{chunk_tokens} tokens)", "PROGRESS")
                    client = openai.OpenAI(api_key=self.openai_api_key)
                    response = client.embeddings.create(
                        input=chunk,
                        model="text-embedding-3-large"
                    )
                    chunk_embeddings.append(response.data[0].embedding)
                
                # Average the chunk embeddings
                avg_embedding = np.mean(chunk_embeddings, axis=0).tolist()
                return avg_embedding
            else:
                # Text is short enough, process normally
                client = openai.OpenAI(api_key=self.openai_api_key)
                response = client.embeddings.create(
                    input=text,
                    model="text-embedding-3-large"
                )
                return response.data[0].embedding
                
        except Exception as e:
            logger.warning(f"OpenAI embedding failed, using fallback: {e}")
            # Fallback to sentence-transformers (lazy import)
            if self.dense_model is None:
                try:
                    from sentence_transformers import SentenceTransformer
                    self.dense_model = SentenceTransformer('all-MiniLM-L6-v2')
                except Exception as import_error:
                    logger.error(f"Failed to import sentence_transformers: {import_error}")
                    # Return a dummy embedding if all else fails
                    return [0.0] * 384  # Default size for all-MiniLM-L6-v2
            
            embedding = self.dense_model.encode(text)
            return embedding.tolist()
    
    def create_text_chunks(self, text: str, max_chars: int) -> List[str]:
        """Create overlapping chunks of text for embedding"""
        import re
        
        # Split on sentence boundaries first
        sentences = re.split(r'[.!?]+', text)
        chunks = []
        current_chunk = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            # If adding this sentence would exceed the limit
            if len(current_chunk) + len(sentence) > max_chars:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = sentence + ". "
            else:
                current_chunk += sentence + ". "
        
        # Add the last chunk
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        # If we still have chunks that are too long, split them further
        final_chunks = []
        for chunk in chunks:
            if len(chunk) > max_chars:
                # Split into smaller pieces with more overlap
                sub_chunks = [chunk[i:i+max_chars] for i in range(0, len(chunk), max_chars//3)]
                final_chunks.extend(sub_chunks)
            else:
                final_chunks.append(chunk)
        
        # Final safety check - ensure no chunk exceeds token limit
        safe_chunks = []
        for chunk in final_chunks:
            estimated_tokens = len(chunk) // 3.5  # Conservative token estimation
            if estimated_tokens > 7000:  # Leave some buffer
                # Split this chunk further
                sub_chunks = [chunk[i:i+20000] for i in range(0, len(chunk), 15000)]
                safe_chunks.extend(sub_chunks)
            else:
                safe_chunks.append(chunk)
        
        return safe_chunks
    
    def estimate_tokens(self, text: str) -> int:
        """Estimate token count for text"""
        # Conservative estimation: 1 token ≈ 3.5 characters for German legal text
        return int(len(text) / 3.5)
    
    def generate_sparse_embedding(self, text: str, all_texts: List[str]) -> Dict[str, float]:
        """Generate lexical sparse embedding using TF-IDF"""
        if self.sparse_model is None:
            # Initialize TF-IDF vectorizer
            from sklearn.feature_extraction.text import TfidfVectorizer
            self.sparse_model = TfidfVectorizer(
                max_features=10000,  # Match collection size
                min_df=1,
                max_df=0.95,
                ngram_range=(1, 2),  # Unigrams and bigrams for legal terms
                stop_words=None,  # Keep all words for legal context
                lowercase=True
            )
            # Fit on all texts
            self.sparse_model.fit(all_texts)
        
        # Transform the current text
        try:
            tfidf_matrix = self.sparse_model.transform([text])
            feature_names = self.sparse_model.get_feature_names_out()
            
            # Convert to sparse vector format
            sparse_vector = {}
            for i, score in enumerate(tfidf_matrix.toarray()[0]):
                if score > 0:
                    sparse_vector[str(i)] = float(score)
            
            # Ensure we have a valid sparse vector
            if not sparse_vector:
                sparse_vector = {"0": 1.0}
            
            return sparse_vector
            
        except Exception as e:
            logger.warning(f"TF-IDF sparse embedding failed: {e}")
            return {"0": 1.0}  # Fallback
    
    def convert_sparse_to_qdrant_format(self, sparse_vector: Dict[str, float]) -> Dict[str, List]:
        """Convert sparse vector from dict format to Qdrant format"""
        sparse_indices = []
        sparse_values = []
        for index, value in sparse_vector.items():
            sparse_indices.append(int(index))
            sparse_values.append(value)
        return {
            "indices": sparse_indices,
            "values": sparse_values
        }
    
    def setup_qdrant_collection(self):
        """Setup Qdrant collection with proper configuration for both dense and sparse vectors"""
        try:
            # Check if collection exists
            collections = self.qdrant_client.get_collections()
            collection_names = [col.name for col in collections.collections]
            
            if COLLECTION_NAME in collection_names:
                print_status(f"Collection '{COLLECTION_NAME}' already exists", "SUCCESS")
                # Verify the collection has the correct configuration
                collection_info = self.qdrant_client.get_collection(COLLECTION_NAME)
                vectors_config = collection_info.config.params.vectors
                sparse_vectors_config = collection_info.config.params.sparse_vectors
                if vectors_config and 'lexical' in sparse_vectors_config:
                    print_status("✅ Collection has both unnamed default and lexical vectors", "SUCCESS")
                else:
                    print_status("⚠️  Collection missing vector types, recreating...", "WARNING")
                    self.qdrant_client.delete_collection(COLLECTION_NAME)
                    self._create_collection()
                return
            
            # Create collection with both dense and sparse vectors
            self._create_collection()
            
        except Exception as e:
            logger.error(f"Error setting up Qdrant collection: {e}")
            raise
    
    def _create_collection(self):
        """Create the collection with proper configuration"""
        from qdrant_client.models import SparseVectorParams
        
        self.qdrant_client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=3072, distance=Distance.COSINE),  # Creates unnamed default vector
            sparse_vectors_config={"lexical": SparseVectorParams()},  # Named sparse vector
            optimizers_config=OptimizersConfigDiff(
                memmap_threshold=10000
            )
        )
        print_status(f"✅ Created collection '{COLLECTION_NAME}' with unnamed default and lexical vectors", "SUCCESS")
    
    def store_in_qdrant(self, law_data: Dict[str, Any], dense_vector: List[float], 
                       sparse_vector: Dict[str, float]):
        """Store law data in Qdrant with both dense and sparse vectors using REST API"""
        try:
            # Create a valid numeric ID from folder and filename
            import hashlib
            id_string = f"{law_data['folder_name']}_{law_data['file_name']}"
            point_id = int(hashlib.md5(id_string.encode()).hexdigest()[:8], 16)
            
            # Prepare payload
            payload = {
                "folder_name": law_data['folder_name'],
                "file_name": law_data['file_name'],
                "metadata": law_data['metadata'],
                "sections": law_data.get('sections', []),
                "paragraphs": law_data['paragraphs'],
                "text_content": law_data['text_content'],
                "paragraph_count": len(law_data['paragraphs']),
                "section_count": len(law_data.get('sections', [])),
                "norm_count": law_data.get('norm_count', 0),
                "processed_at": time.time()
            }
            
            # Convert sparse vector to Qdrant format
            sparse_qdrant_format = self.convert_sparse_to_qdrant_format(sparse_vector)
            
            # Use REST API directly to support both vector types
            point_data = {
                "id": point_id,
                "vectors": {
                    "dense": dense_vector,
                    "sparse": sparse_qdrant_format
                },
                "payload": payload
            }
            
            # Use REST API for multi-vector collections
            import requests
            print_status(f"📤 Storing point {point_id} in Qdrant...", "PROGRESS")
            try:
                # Prepare point data for REST API with correct vector names
                point_data = {
                    "id": point_id,
                    "vectors": {
                        "": dense_vector,  # Empty string for unnamed dense vector
                        "lexical": sparse_qdrant_format
                    },
                    "payload": payload
                }
                
                response = requests.put(
                    f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{COLLECTION_NAME}/points?wait=true",
                    json={"points": [point_data]},
                    headers={"Content-Type": "application/json"}
                )
                
                if response.status_code != 200:
                    print_status(f"❌ Qdrant API Error: {response.status_code} - {response.text}", "ERROR")
                    response.raise_for_status()
                else:
                    print_status(f"✅ Successfully stored point {point_id}", "SUCCESS")
                    
            except Exception as e:
                print_status(f"❌ Failed to store point {point_id}: {e}", "ERROR")
                raise
            
            self.stats['processed_files'] += 1
            
        except Exception as e:
            logger.error(f"Error storing in Qdrant: {e}")
            self.stats['failed_files'] += 1
    
    def store_chunk_in_qdrant(self, chunk_id: str, chunk: Dict[str, Any], 
                             dense_vector: List[float], sparse_vector: Dict[str, float],
                             law_data: Dict[str, Any]):
        """Store chunk data in Qdrant for better agent performance"""
        try:
            # Create a valid numeric ID from chunk_id
            import hashlib
            point_id = int(hashlib.md5(chunk_id.encode()).hexdigest()[:8], 16)
            
            # Prepare payload
            payload = {
                "chunk_type": chunk['type'],
                "content": chunk['content'],
                "context": chunk.get('context', ''),
                "metadata": chunk['metadata'],
                "parent_law": {
                    "folder_name": law_data['folder_name'],
                    "file_name": law_data['file_name'],
                    "law_title": law_data['metadata'].get('titel', ''),
                    "law_abbreviation": law_data['metadata'].get('abkuerzung', ''),
                    "ausfertigung_datum": law_data['metadata'].get('ausfertigung_datum', ''),
                    "fundstelle": law_data['metadata'].get('fundstelle', '')
                },
                "processed_at": time.time()
            }
            
            # Convert sparse vector to Qdrant format
            sparse_qdrant_format = self.convert_sparse_to_qdrant_format(sparse_vector)
            
            # Use REST API directly to support both vector types
            point_data = {
                "id": point_id,
                "vectors": {
                    "dense": dense_vector,
                    "sparse": sparse_qdrant_format
                },
                "payload": payload
            }
            
            # Use REST API for multi-vector collections
            import requests
            print_status(f"📤 Storing chunk {point_id} in Qdrant...", "PROGRESS")
            try:
                # Prepare point data for REST API with correct vector names
                point_data = {
                    "id": point_id,
                    "vectors": {
                        "": dense_vector,  # Empty string for unnamed dense vector
                        "lexical": sparse_qdrant_format
                    },
                    "payload": payload
                }
                
                response = requests.put(
                    f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{COLLECTION_NAME}/points?wait=true",
                    json={"points": [point_data]},
                    headers={"Content-Type": "application/json"}
                )
                
                if response.status_code != 200:
                    print_status(f"❌ Qdrant API Error: {response.status_code} - {response.text}", "ERROR")
                    response.raise_for_status()
                else:
                    print_status(f"✅ Successfully stored chunk {point_id}", "SUCCESS")
                    
            except Exception as e:
                print_status(f"❌ Failed to store chunk {point_id}: {e}", "ERROR")
                raise
            
        except Exception as e:
            logger.error(f"Error storing chunk in Qdrant: {e}")
            if hasattr(e, 'response') and e.response is not None:
                logger.error(f"Response status: {e.response.status_code}")
                logger.error(f"Response text: {e.response.text}")
    
    def run(self):
        """Main execution method"""
        print_status("🚀 Starting German Laws Scraper...", "SUCCESS")
        print_status("=" * 60)
        
        # Setup Qdrant collection
        print_status("Setting up Qdrant collection...", "PROGRESS")
        self.setup_qdrant_collection()
        
        # Get all law folders
        folders = self.get_all_law_folders()
        
        # Check if we found any folders
        if not folders:
            print_status("❌ No law folders found! Check GitHub API access.", "ERROR")
            print_status("   This might be due to:", "ERROR")
            print_status("   - GitHub API rate limiting", "ERROR")
            print_status("   - Network connectivity issues", "ERROR")
            print_status("   - Repository structure changes", "ERROR")
            return
        
        # Collect all texts for BM25 initialization
        all_texts = []
        all_law_data = []
        
        # First pass: collect all data
        print_status("📥 First pass: collecting all law data...", "PROGRESS")
        for i, folder in enumerate(folders):
            print_status(f"📁 Processing folder {i+1}/{len(folders)}: {folder}", "PROGRESS")
            xml_files = self.get_xml_files_in_folder(folder)
            
            for xml_file in xml_files:
                law_data = self.download_and_parse_xml(folder, xml_file)
                if law_data:
                    # Create intelligent chunks for better agent performance
                    chunks = self.create_intelligent_chunks(law_data)
                    law_data['chunks'] = chunks
                    
                    all_law_data.append(law_data)
                    all_texts.append(law_data['text_content'])
                    self.stats['total_files'] += 1
        
        # Check if we collected any data
        if not all_texts:
            print_status("❌ No law data collected! Check XML file access.", "ERROR")
            print_status("   This might be due to:", "ERROR")
            print_status("   - Empty folders", "ERROR")
            print_status("   - XML parsing errors", "ERROR")
            print_status("   - Network issues", "ERROR")
            return
        
        # Initialize TF-IDF with all texts
        print_status("🔧 Initializing TF-IDF with all collected texts...", "PROGRESS")
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.sparse_model = TfidfVectorizer(
            max_features=10000,  # Match collection size
            min_df=1,
            max_df=0.95,
            ngram_range=(1, 2),  # Unigrams and bigrams for legal terms
            stop_words=None,  # Keep all words for legal context
            lowercase=True
        )
        # Fit on all texts
        self.sparse_model.fit(all_texts)
        
        # Second pass: generate vectors and store
        print_status("🔄 Second pass: generating vectors and storing in Qdrant...", "PROGRESS")
        for i, law_data in enumerate(all_law_data):
            print_status(f"📄 Processing {i+1}/{len(all_law_data)}: {law_data['folder_name']}/{law_data['file_name']}", "PROGRESS")
            
            # Store main document
            dense_vector = self.generate_dense_embedding(law_data['text_content'])
            sparse_vector = self.generate_sparse_embedding(law_data['text_content'], all_texts)
            self.store_in_qdrant(law_data, dense_vector, sparse_vector)
            
            # Store intelligent chunks for better agent performance
            for j, chunk in enumerate(law_data['chunks']):
                chunk_id = f"{law_data['folder_name']}_{law_data['file_name']}_chunk_{j}"
                
                # Generate embeddings for chunk
                chunk_dense = self.generate_dense_embedding(chunk['content'])
                chunk_sparse = self.generate_sparse_embedding(chunk['content'], all_texts)
                
                # Store chunk
                self.store_chunk_in_qdrant(chunk_id, chunk, chunk_dense, chunk_sparse, law_data)
            
            # Small delay to avoid rate limiting
            time.sleep(0.1)
        
        # Print final statistics
        print_status("=" * 60)
        print_status("📊 FINAL STATISTICS", "SUCCESS")
        print_status("=" * 60)
        print_status(f"📄 Total files found: {self.stats['total_files']}", "SUCCESS")
        print_status(f"✅ Successfully processed: {self.stats['processed_files']}", "SUCCESS")
        print_status(f"❌ Failed files: {self.stats['failed_files']}", "WARNING" if self.stats['failed_files'] > 0 else "SUCCESS")
        print_status(f"📝 Total paragraphs: {self.stats['total_paragraphs']}", "SUCCESS")
        
        # Get collection info
        try:
            collection_info = self.qdrant_client.get_collection(COLLECTION_NAME)
            print_status(f"🗄️  Qdrant collection points: {collection_info.points_count}", "SUCCESS")
        except Exception as e:
            print_status(f"Error getting collection info: {e}", "ERROR")

def main():
    """Main function"""
    print_status("🔍 Checking environment configuration...", "PROGRESS")
    
    # Check for OpenAI API key
    openai_api_key = os.getenv('OPENAI_API_KEY')
    if not openai_api_key:
        print_status("❌ OPENAI_API_KEY environment variable not set!", "ERROR")
        print_status("   Please create a .env file with your OpenAI API key", "ERROR")
        print_status("   Example: cp env_example.txt .env && nano .env", "ERROR")
        return
    
    print_status("✅ OpenAI API key found", "SUCCESS")
    
    # Create and run scraper
    print_status("🚀 Initializing scraper...", "PROGRESS")
    scraper = GermanLawsScraper(openai_api_key)
    scraper.run()

if __name__ == "__main__":
    main()
