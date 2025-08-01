#!/usr/bin/env python3
"""
Robust processor for failed German laws with enhanced error handling
Specifically designed to handle complex XML structures and partial failures
"""

import os
import sys
import csv
import json
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional
import requests
import re
import numpy as np
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from sklearn.feature_extraction.text import TfidfVectorizer
import openai
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration
QDRANT_HOST = "localhost"
QDRANT_PORT = 6333
COLLECTION_NAME = "bundesgesetze"
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')

# Initialize OpenAI client
try:
    openai_client = openai.OpenAI(api_key=OPENAI_API_KEY)
except Exception as e:
    print(f"Warning: OpenAI client initialization failed: {e}")
    openai_client = None

# Global variables for thread safety
processing_stats = {
    'total_files': 0,
    'successful_files': 0,
    'failed_files': 0,
    'total_chunks': 0,
    'successful_chunks': 0,
    'failed_chunks': 0
}
stats_lock = threading.Lock()
tfidf_vectorizer = None
tfidf_lock = threading.Lock()

def print_status(message: str, status_type: str = "INFO"):
    """Print status message with timestamp"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    colors = {
        "INFO": "\033[94m",
        "SUCCESS": "\033[92m", 
        "WARNING": "\033[93m",
        "ERROR": "\033[91m",
        "RESET": "\033[0m"
    }
    color = colors.get(status_type, colors["INFO"])
    print(f"{color}[{timestamp}] {message}{colors['RESET']}")

def extract_law_names_robust(xml_content: str) -> Dict[str, str]:
    """Robust law name extraction with multiple fallback strategies"""
    law_names = {
        'jurabk': '',
        'amtabk': '',
        'langue': '', 
        'kurzue': '',
        'titel': '',
        'gliederungstitel': '',
        'haupttitel': ''
    }
    
    try:
        root = ET.fromstring(xml_content)
        
        # Strategy 1: Extract from metadaten
        for metadaten in root.findall('.//metadaten'):
            for key in law_names.keys():
                if key in law_names and not law_names[key]:
                    elem = metadaten.find(key)
                    if elem is not None and elem.text:
                        law_names[key] = elem.text.strip()
        
        # Strategy 2: Extract from titel elements
        if not law_names['titel']:
            titel_elem = root.find('.//titel')
            if titel_elem is not None and titel_elem.text:
                law_names['titel'] = titel_elem.text.strip()
        
        # Strategy 3: Extract from gliederungstitel
        if not law_names['gliederungstitel']:
            gliederung_elem = root.find('.//gliederungstitel')
            if gliederung_elem is not None and gliederung_elem.text:
                law_names['gliederungstitel'] = gliederung_elem.text.strip()
        
        # Determine haupttitel (main title) with priority
        if law_names['langue']:
            law_names['haupttitel'] = law_names['langue']
        elif law_names['kurzue']:
            law_names['haupttitel'] = law_names['kurzue']
        elif law_names['titel']:
            law_names['haupttitel'] = law_names['titel']
        elif law_names['gliederungstitel']:
            law_names['haupttitel'] = law_names['gliederungstitel']
        elif law_names['jurabk']:
            law_names['haupttitel'] = law_names['jurabk']
        else:
            law_names['haupttitel'] = 'Unbekanntes Gesetz'
            
    except Exception as e:
        print_status(f"Error extracting law names: {e}", "WARNING")
        law_names['haupttitel'] = 'Unbekanntes Gesetz'
    
    return law_names

def extract_text_from_element_robust(element) -> str:
    """Robust text extraction from XML element"""
    try:
        texts = []
        
        # Strategy 1: Direct text content
        if element.text:
            texts.append(element.text.strip())
        
        # Strategy 2: Iterate through all child elements
        for child in element.iter():
            if child.text and child.text.strip():
                text = child.text.strip()
                if len(text) > 2 and text not in texts:
                    texts.append(text)
            if child.tail and child.tail.strip():
                tail = child.tail.strip()
                if len(tail) > 2 and tail not in texts:
                    texts.append(tail)
        
        # Strategy 3: Use itertext() if available
        if hasattr(element, 'itertext'):
            for text in element.itertext():
                text = text.strip()
                if text and len(text) > 2 and text not in texts:
                    texts.append(text)
        
        return ' '.join(texts)
        
    except Exception as e:
        print_status(f"Error extracting text from element: {e}", "WARNING")
        try:
            # Fallback: convert to string and extract text
            element_str = ET.tostring(element, encoding='unicode')
            # Remove XML tags
            clean_text = re.sub(r'<[^>]+>', ' ', element_str)
            # Clean up whitespace
            clean_text = re.sub(r'\s+', ' ', clean_text).strip()
            return clean_text
        except Exception:
            return ""

def split_into_sentences_robust(text: str) -> List[str]:
    """Robust sentence splitting with better handling of legal texts"""
    try:
        # Clean text first
        text = re.sub(r'\s+', ' ', text).strip()
        
        # Split on sentence endings, but be careful with abbreviations
        sentences = re.split(r'(?<=[.!?])\s+(?=[A-ZÄÖÜ])', text)
        
        # Filter out very short sentences and clean
        clean_sentences = []
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) > 10:  # Only meaningful sentences
                clean_sentences.append(sentence)
        
        return clean_sentences
        
    except Exception as e:
        print_status(f"Error splitting sentences: {e}", "WARNING")
        # Fallback: split by periods
        return [s.strip() for s in text.split('.') if len(s.strip()) > 10]

def create_robust_chunks(xml_content: str, law_names: Dict[str, str]) -> List[Dict[str, Any]]:
    """Create robust intelligent chunks with extensive error handling"""
    chunks = []
    
    try:
        root = ET.fromstring(xml_content)
        
        # Extract full text with multiple strategies
        full_text_elements = []
        
        # Strategy 1: Iterate through all elements
        for elem in root.iter():
            try:
                if elem.text and elem.text.strip():
                    clean_text = elem.text.strip()
                    if len(clean_text) > 5:
                        full_text_elements.append(clean_text)
                if elem.tail and elem.tail.strip():
                    clean_tail = elem.tail.strip()
                    if len(clean_tail) > 5:
                        full_text_elements.append(clean_tail)
            except Exception:
                continue
        
        full_text = ' '.join(full_text_elements)
        
        # Strategy 2: If no text extracted, use itertext
        if not full_text or len(full_text.strip()) < 100:
            try:
                full_text = ' '.join(root.itertext())
            except Exception:
                pass
        
        # Strategy 3: Final fallback - use raw XML
        if not full_text or len(full_text.strip()) < 50:
            full_text = xml_content[:3000]
        
        # 1. Document Overview Chunk
        try:
            overview_content = f"Gesetz: {law_names.get('haupttitel', 'Unbekannt')}"
            if law_names.get('jurabk'):
                overview_content += f" ({law_names['jurabk']})"
            overview_content += f"\n\nInhalt: {full_text[:2000]}"
            if len(full_text) > 2000:
                overview_content += "..."
            
            chunks.append({
                'content': overview_content,
                'chunk_type': 'document_overview',
                'metadata': {
                    'law_name': law_names.get('haupttitel', ''),
                    'abbreviation': law_names.get('jurabk', ''),
                    'content_type': 'overview',
                    'text_length': len(full_text)
                }
            })
        except Exception as e:
            print_status(f"Error creating document overview: {e}", "WARNING")
        
        # 2. Paragraph Chunks with robust processing
        try:
            norms = root.findall('.//norm')
            for i, norm in enumerate(norms):
                try:
                    # Extract paragraph content with multiple strategies
                    paragraph_text = ""
                    
                    # Strategy 1: Content element
                    content_elem = norm.find('.//text//Content')
                    if content_elem is not None:
                        paragraph_text = extract_text_from_element_robust(content_elem)
                    
                    # Strategy 2: Text element
                    if not paragraph_text or len(paragraph_text.strip()) < 30:
                        text_elem = norm.find('.//text')
                        if text_elem is not None:
                            paragraph_text = extract_text_from_element_robust(text_elem)
                    
                    # Strategy 3: All text from norm
                    if not paragraph_text or len(paragraph_text.strip()) < 30:
                        paragraph_text = extract_text_from_element_robust(norm)
                    
                    # Only create chunk if we have meaningful content
                    if paragraph_text and len(paragraph_text.strip()) > 30:
                        # Get paragraph identifier
                        enbez_elem = norm.find('.//enbez')
                        titel_elem = norm.find('.//titel')
                        
                        paragraph_id = f"Norm {i+1}"
                        if enbez_elem is not None and enbez_elem.text:
                            paragraph_id = enbez_elem.text.strip()
                        
                        paragraph_title = ""
                        if titel_elem is not None and titel_elem.text:
                            paragraph_title = titel_elem.text.strip()
                        
                        # Create enhanced content
                        enhanced_content = f"Gesetz: {law_names.get('jurabk', 'Unbekannt')}\n"
                        enhanced_content += f"Paragraph: {paragraph_id}"
                        if paragraph_title:
                            enhanced_content += f" - {paragraph_title}"
                        enhanced_content += f"\n\n{paragraph_text}"
                        
                        chunks.append({
                            'content': enhanced_content,
                            'chunk_type': 'paragraph',
                            'metadata': {
                                'law_name': law_names.get('haupttitel', ''),
                                'abbreviation': law_names.get('jurabk', ''),
                                'paragraph_id': paragraph_id,
                                'paragraph_title': paragraph_title,
                                'content_type': 'paragraph',
                                'norm_index': i
                            }
                        })
                        
                except Exception as e:
                    print_status(f"Error processing norm {i}: {e}", "WARNING")
                    # Try to create a minimal chunk
                    try:
                        basic_text = ET.tostring(norm, encoding='unicode')[:800]
                        if basic_text:
                            chunks.append({
                                'content': f"Gesetz: {law_names.get('jurabk', 'Unbekannt')}\nNorm {i+1}: {basic_text}",
                                'chunk_type': 'paragraph',
                                'metadata': {
                                    'law_name': law_names.get('haupttitel', ''),
                                    'abbreviation': law_names.get('jurabk', ''),
                                    'paragraph_id': f"Norm {i+1}",
                                    'content_type': 'paragraph_fallback',
                                    'norm_index': i
                                }
                            })
                    except Exception:
                        continue
                        
        except Exception as e:
            print_status(f"Error processing paragraphs: {e}", "WARNING")
        
        # 3. Semantic Chunks with robust sentence splitting
        try:
            sentences = split_into_sentences_robust(full_text)
            if sentences:
                semantic_chunks = []
                current_chunk = []
                current_length = 0
                
                law_prefix = f"[{law_names.get('jurabk', 'Gesetz')}] "
                
                for sentence in sentences:
                    try:
                        sentence = sentence.strip()
                        if not sentence or len(sentence) < 15:
                            continue
                        
                        sentence_length = len(sentence)
                        
                        if current_length + sentence_length > 800 and current_chunk:
                            chunk_text = law_prefix + ' '.join(current_chunk)
                            if len(chunk_text.strip()) > 100:
                                semantic_chunks.append(chunk_text)
                            current_chunk = [sentence]
                            current_length = len(law_prefix) + sentence_length
                        else:
                            current_chunk.append(sentence)
                            current_length += sentence_length
                            
                    except Exception:
                        continue
                
                # Add remaining chunk
                if current_chunk:
                    chunk_text = law_prefix + ' '.join(current_chunk)
                    if len(chunk_text.strip()) > 100:
                        semantic_chunks.append(chunk_text)
                
                # Create semantic chunk objects
                for i, semantic_chunk in enumerate(semantic_chunks):
                    try:
                        chunks.append({
                            'content': semantic_chunk,
                            'chunk_type': 'semantic',
                            'metadata': {
                                'law_name': law_names.get('haupttitel', ''),
                                'abbreviation': law_names.get('jurabk', ''),
                                'chunk_index': i,
                                'content_type': 'semantic'
                            }
                        })
                    except Exception:
                        continue
                        
        except Exception as e:
            print_status(f"Error creating semantic chunks: {e}", "WARNING")
        
        # Ensure we have at least one chunk
        if not chunks:
            print_status("No chunks created, creating emergency fallback", "WARNING")
            chunks.append({
                'content': f"Gesetz: {law_names.get('haupttitel', 'Unbekannt')} ({law_names.get('jurabk', 'Unbekannt')})\n\nNotfall-Chunk: {xml_content[:1000]}",
                'chunk_type': 'document_overview',
                'metadata': {
                    'law_name': law_names.get('haupttitel', ''),
                    'abbreviation': law_names.get('jurabk', ''),
                    'content_type': 'emergency_fallback'
                }
            })
        
        return chunks
        
    except Exception as e:
        print_status(f"Critical error in chunk creation: {e}", "ERROR")
        # Return emergency fallback
        try:
            return [{
                'content': f"Gesetz: {law_names.get('haupttitel', 'Unbekannt')} - Kritischer Fehler bei Verarbeitung: {str(e)}",
                'chunk_type': 'document_overview',
                'metadata': {
                    'law_name': law_names.get('haupttitel', ''),
                    'abbreviation': law_names.get('jurabk', ''),
                    'content_type': 'critical_error_fallback'
                }
            }]
        except Exception:
            return []

def serialize_metadata_simple(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """Simple metadata serialization for Qdrant"""
    if not isinstance(metadata, dict):
        return {}
    
    serialized = {}
    for key, value in metadata.items():
        if isinstance(value, (str, int, float, bool)):
            serialized[key] = value
        elif isinstance(value, np.integer):
            serialized[key] = int(value)
        elif isinstance(value, np.floating):
            serialized[key] = float(value)
        elif isinstance(value, (list, dict)):
            serialized[key] = str(value)[:200]  # Convert to string and limit length
        else:
            serialized[key] = str(value)[:200]
    
    return serialized

def chunk_text_for_embedding(text: str, max_tokens: int = 7000) -> List[str]:
    """Chunk text to fit within token limits"""
    if not text:
        return []
    
    # Rough estimation: 1 token ≈ 4 characters
    max_chars = max_tokens * 4
    
    if len(text) <= max_chars:
        return [text]
    
    # Split into chunks
    chunks = []
    words = text.split()
    current_chunk = []
    current_length = 0
    
    for word in words:
        word_length = len(word) + 1  # +1 for space
        if current_length + word_length > max_chars and current_chunk:
            chunks.append(' '.join(current_chunk))
            current_chunk = [word]
            current_length = word_length
        else:
            current_chunk.append(word)
            current_length += word_length
    
    if current_chunk:
        chunks.append(' '.join(current_chunk))
    
    return chunks

def generate_dense_embedding_robust(text: str) -> Optional[List[float]]:
    """Generate dense embedding with robust error handling and token limit management"""
    try:
        if not openai_client:
            print_status("OpenAI client not available, using fallback", "WARNING")
            raise Exception("OpenAI client not initialized")
            
        if not text or not text.strip():
            return None
            
        # Clean and prepare text
        text = text.strip()
        if len(text) < 10:
            return None
        
        # Handle long texts by chunking
        text_chunks = chunk_text_for_embedding(text, max_tokens=7000)
        
        if len(text_chunks) == 1:
            # Single chunk - direct embedding
            response = openai_client.embeddings.create(
                model="text-embedding-3-large",
                input=text_chunks[0],
                encoding_format="float"
            )
            return response.data[0].embedding
        
        else:
            # Multiple chunks - average embeddings
            embeddings = []
            for chunk in text_chunks[:3]:  # Limit to first 3 chunks
                try:
                    response = openai_client.embeddings.create(
                        model="text-embedding-3-large",
                        input=chunk,
                        encoding_format="float"
                    )
                    embeddings.append(response.data[0].embedding)
                except Exception as e:
                    print_status(f"Error embedding chunk: {e}", "WARNING")
                    continue
            
            if embeddings:
                # Average the embeddings
                avg_embedding = np.mean(embeddings, axis=0).tolist()
                return avg_embedding
            else:
                return None
        
    except Exception as e:
        print_status(f"Error generating dense embedding: {e}", "WARNING")
        
        # Fallback to sentence transformers if available
        try:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer('all-MiniLM-L6-v2')
            embedding = model.encode(text[:5000])  # Limit text length
            return embedding.tolist()
        except Exception:
            print_status("Sentence transformers fallback failed", "WARNING")
            return None

def generate_sparse_embedding_robust(text: str) -> Optional[Dict[str, float]]:
    """Generate sparse embedding with robust error handling"""
    global tfidf_vectorizer
    
    try:
        with tfidf_lock:
            if tfidf_vectorizer is None:
                # Initialize with robust settings
                tfidf_vectorizer = TfidfVectorizer(
                    max_features=10000,
                    ngram_range=(1, 2),
                    stop_words=None,
                    lowercase=True,
                    dtype=np.float32
                )
                # Fit on sample text
                sample_texts = [text[:1000], "Beispieltext für TF-IDF", "Gesetz Paragraph Artikel"]
                tfidf_vectorizer.fit(sample_texts)
        
        # Transform text
        sparse_vector = tfidf_vectorizer.transform([text])
        
        # Convert to dictionary format
        feature_names = tfidf_vectorizer.get_feature_names_out()
        sparse_dict = {}
        
        # Get non-zero indices and values
        cx = sparse_vector.tocoo()
        for i, v in zip(cx.col, cx.data):
            if v > 0:
                sparse_dict[str(i)] = float(v)
        
        return sparse_dict if sparse_dict else None
        
    except Exception as e:
        print_status(f"Error generating sparse embedding: {e}", "WARNING")
        return None

def store_chunk_in_qdrant_robust(chunk: Dict[str, Any], chunk_id: str) -> bool:
    """Store chunk in Qdrant with robust error handling"""
    try:
        # Generate embeddings
        dense_embedding = generate_dense_embedding_robust(chunk['content'])
        sparse_embedding = generate_sparse_embedding_robust(chunk['content'])
        
        if not dense_embedding:
            print_status(f"Failed to generate dense embedding for chunk {chunk_id}", "WARNING")
            return False
        
        # Prepare point data - FIXED FORMAT
        point_data = {
            "id": abs(hash(chunk_id)) % (2**63),  # Ensure positive integer ID
            "vector": dense_embedding,  # Direct assignment for unnamed dense vector
            "payload": {
                "chunk_id": chunk_id,
                "content": chunk['content'][:1000],  # Limit content length
                "chunk_type": chunk['chunk_type'],
                "metadata": serialize_metadata_simple(chunk['metadata'])
            }
        }
        
        # Store in Qdrant
        response = requests.put(
            f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{COLLECTION_NAME}/points",
            json={"points": [point_data]},
            headers={"Content-Type": "application/json"},
            timeout=30
        )
        
        if response.status_code in [200, 201]:
            return True
        else:
            print_status(f"Qdrant storage failed for {chunk_id}: {response.text}", "WARNING")
            return False
            
    except Exception as e:
        print_status(f"Error storing chunk {chunk_id}: {e}", "WARNING")
        return False

def process_failed_law(folder_name: str, file_name: str, base_path: str) -> Dict[str, Any]:
    """Process a single failed law with comprehensive error handling"""
    result = {
        'folder_name': folder_name,
        'file_name': file_name,
        'success': False,
        'chunks_created': 0,
        'chunks_stored': 0,
        'error': None
    }
    
    try:
        # Read XML file
        file_path = os.path.join(base_path, folder_name, file_name)
        
        if not os.path.exists(file_path):
            result['error'] = f"File not found: {file_path}"
            return result
        
        with open(file_path, 'r', encoding='utf-8') as f:
            xml_content = f.read()
        
        # Extract law names
        law_names = extract_law_names_robust(xml_content)
        
        # Create chunks
        chunks = create_robust_chunks(xml_content, law_names)
        result['chunks_created'] = len(chunks)
        
        if not chunks:
            result['error'] = "No chunks could be created"
            return result
        
        # Store chunks in Qdrant
        successful_chunks = 0
        for i, chunk in enumerate(chunks):
            chunk_id = f"{folder_name}_{file_name}_{chunk['chunk_type']}_{i}"
            
            if store_chunk_in_qdrant_robust(chunk, chunk_id):
                successful_chunks += 1
            else:
                print_status(f"Failed to store chunk {chunk_id}", "WARNING")
        
        result['chunks_stored'] = successful_chunks
        result['success'] = successful_chunks > 0
        
        if successful_chunks == 0:
            result['error'] = "No chunks could be stored in Qdrant"
        elif successful_chunks < len(chunks):
            result['error'] = f"Only {successful_chunks}/{len(chunks)} chunks stored"
        
        # Update global stats
        with stats_lock:
            processing_stats['total_chunks'] += len(chunks)
            processing_stats['successful_chunks'] += successful_chunks
            processing_stats['failed_chunks'] += (len(chunks) - successful_chunks)
        
        return result
        
    except Exception as e:
        result['error'] = str(e)
        print_status(f"Error processing {folder_name}/{file_name}: {e}", "ERROR")
        return result

def load_failed_laws_list(csv_file: str) -> List[Dict[str, str]]:
    """Load failed laws from CSV file"""
    failed_laws = []
    
    try:
        with open(csv_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                failed_laws.append({
                    'folder_name': row['folder_name'],
                    'file_name': row['file_name'],
                    'law_title': row.get('law_title', ''),
                    'law_abbreviation': row.get('law_abbreviation', ''),
                    'error_type': row.get('error_type', ''),
                    'error_message': row.get('error_message', '')
                })
    except Exception as e:
        print_status(f"Error loading failed laws CSV: {e}", "ERROR")
        return []
    
    return failed_laws

def main():
    """Main processing function"""
    print_status("🚀 Starting robust processing of failed German laws", "INFO")
    
    # Configuration
    base_path = "/Users/karsten/MAT/gesetze-im-internet-data/data/items"
    failed_laws_csv = "failed_laws_20250731_101653.csv"
    
    # Check if files exist
    if not os.path.exists(failed_laws_csv):
        print_status(f"Failed laws CSV not found: {failed_laws_csv}", "ERROR")
        return
    
    if not os.path.exists(base_path):
        print_status(f"Base path not found: {base_path}", "ERROR")
        return
    
    # Load failed laws
    failed_laws = load_failed_laws_list(failed_laws_csv)
    
    if not failed_laws:
        print_status("No failed laws to process", "WARNING")
        return
    
    print_status(f"📋 Found {len(failed_laws)} failed laws to process", "INFO")
    
    # Initialize stats
    with stats_lock:
        processing_stats['total_files'] = len(failed_laws)
    
    # Process failed laws with threading
    results = []
    max_workers = 4  # Conservative number for stability
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_law = {
            executor.submit(process_failed_law, law['folder_name'], law['file_name'], base_path): law
            for law in failed_laws
        }
        
        # Process results
        for future in as_completed(future_to_law):
            law = future_to_law[future]
            try:
                result = future.result()
                results.append(result)
                
                with stats_lock:
                    if result['success']:
                        processing_stats['successful_files'] += 1
                    else:
                        processing_stats['failed_files'] += 1
                
                # Progress update
                completed = len(results)
                print_status(f"📊 Progress: {completed}/{len(failed_laws)} files processed", "INFO")
                
            except Exception as e:
                print_status(f"Error processing {law['folder_name']}/{law['file_name']}: {e}", "ERROR")
                with stats_lock:
                    processing_stats['failed_files'] += 1
    
    # Generate final report
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_file = f"failed_laws_processing_report_{timestamp}.json"
    
    final_report = {
        'timestamp': datetime.now().isoformat(),
        'processing_stats': processing_stats,
        'results': results,
        'summary': {
            'total_files_processed': len(results),
            'successful_files': processing_stats['successful_files'],
            'failed_files': processing_stats['failed_files'],
            'success_rate': (processing_stats['successful_files'] / max(1, len(results))) * 100,
            'total_chunks_created': processing_stats['total_chunks'],
            'successful_chunks': processing_stats['successful_chunks'],
            'failed_chunks': processing_stats['failed_chunks'],
            'chunk_success_rate': (processing_stats['successful_chunks'] / max(1, processing_stats['total_chunks'])) * 100
        }
    }
    
    with open(report_file, 'w', encoding='utf-8') as f:
        json.dump(final_report, f, indent=2, ensure_ascii=False)
    
    # Print final statistics
    print_status("="*60, "INFO")
    print_status("🎯 FINAL PROCESSING REPORT", "SUCCESS")
    print_status("="*60, "INFO")
    print_status(f"📁 Total files processed: {len(results)}", "INFO")
    print_status(f"✅ Successful files: {processing_stats['successful_files']}", "SUCCESS")
    print_status(f"❌ Failed files: {processing_stats['failed_files']}", "ERROR")
    print_status(f"📊 File success rate: {final_report['summary']['success_rate']:.1f}%", "INFO")
    print_status(f"📦 Total chunks created: {processing_stats['total_chunks']}", "INFO")
    print_status(f"💾 Chunks stored in Qdrant: {processing_stats['successful_chunks']}", "SUCCESS")
    print_status(f"🔄 Chunk success rate: {final_report['summary']['chunk_success_rate']:.1f}%", "INFO")
    print_status(f"📋 Detailed report saved: {report_file}", "INFO")
    print_status("="*60, "INFO")

if __name__ == "__main__":
    main()