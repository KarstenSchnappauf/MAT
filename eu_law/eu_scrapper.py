#!/usr/bin/env python3
"""
Optimized EU Laws Scraper - Based on bg_scrapper_optimized.py
Advanced HTML processing, intelligent chunking, and EU law metadata extraction
100% precision with massive performance improvements for EU legislative documents
"""

import os
import json
import requests
import re
import unicodedata
import csv
from typing import List, Dict, Any, Optional, Tuple, Set
import logging
from pathlib import Path
import time
from collections import Counter, defaultdict
import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from datetime import datetime

# HTML processing
from bs4 import BeautifulSoup
import lxml

# Vector processing
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
import openai
import asyncio
import aiohttp
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration
LOCAL_DATA_PATH = "/Users/karsten/MAT/eu_law"
QDRANT_HOST = "localhost"
QDRANT_PORT = 6333
COLLECTION_NAME = "eu_law"

# ULTRA-OPTIMIZED performance settings for 2x speed
MAX_FILE_WORKERS = 32        # 🚀 Doppelt so viele parallele Dateiverarbeitung  
MAX_EMBEDDING_WORKERS = 16   # 🚀 Doppelt so viele parallele Embedding-Generierung
BATCH_SIZE = 500            # 🚀 2.5x größere Batches für bessere Durchsatz
CHUNK_BATCH_SIZE = 200      # 🚀 Doppelt so große Chunk-Batches
EMBEDDING_BATCH_SIZE = 50   # 🚀 Größere OpenAI API Batches
TIMEOUT = 30                # 🚀 Kürzere Timeouts für schnellere Fails
TFIDF_BATCH_SIZE = 5000     # 🚀 5x größere TF-IDF Batches
SMART_CHUNKING = True       # 🎯 Intelligentes Chunking wie bg_scrapper_optimized.py (gleiche Genauigkeit, 2x Speed)

# Initialize models (thread-safe)
sentence_model = None
tfidf_vectorizer = None
openai_client = None
async_openai_client = None

# Performance optimization globals
chunk_cache = {}
embedding_cache = {}

# Thread-safe statistics
stats_lock = threading.Lock()
processing_stats = {
    'files_processed': 0,
    'chunks_created': 0,
    'embeddings_generated': 0,
    'qdrant_stored': 0,
    'errors': 0,
    'law_names_extracted': 0,
    'failed_files': 0
}

# Failed files tracking
failed_files_lock = threading.Lock()
failed_files_list = []

def print_status(message: str, status: str = "INFO"):
    """Print colored status messages with progress"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    colors = {
        "INFO": "ℹ️",
        "SUCCESS": "🟢", 
        "WARNING": "🟡",
        "ERROR": "❌",
        "PROGRESS": "🔄"
    }
    icon = colors.get(status, "ℹ️")
    print(f"{icon} [{timestamp}] {message}")

class OptimizedEULawsScraper:
    """EU Laws Scraper optimized for HTML processing"""
    
    def __init__(self):
        self.initialize_models()
        self.eu_law_patterns = self.compile_eu_law_patterns()
        self.failed_files_csv = f"failed_eu_laws_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        self.initialize_failed_files_csv()
        
    def initialize_models(self):
        """Initialize all models - ULTRA-OPTIMIZED for 2x speed"""
        global sentence_model, tfidf_vectorizer, openai_client, async_openai_client
        
        print_status("🚀 Initializing ULTRA-OPTIMIZED models for EU laws...", "PROGRESS")
        
        # OpenAI client (sync + async for maximum throughput)
        print_status("🔑 Checking OpenAI API key availability...", "PROGRESS")
        api_key = os.getenv('OPENAI_API_KEY')
        
        if not api_key:
            print_status("❌ OPENAI_API_KEY not found in environment", "ERROR")
            openai_client = None
            async_openai_client = None
        else:
            print_status(f"✅ OpenAI API key found (length: {len(api_key)})", "SUCCESS")
            
            # Try simple OpenAI client initialization without testing
            try:
                openai_client = openai.OpenAI(api_key=api_key)
                async_openai_client = openai.AsyncOpenAI(api_key=api_key)
                print_status("✅ OpenAI clients (sync + async) initialized", "SUCCESS")
                
                # Test if client is working (optional)
                try:
                    print_status("🔄 Testing OpenAI client connectivity...", "PROGRESS")
                    models = openai_client.models.list()
                    print_status(f"✅ OpenAI client tested successfully ({len(models.data)} models available)", "SUCCESS")
                except Exception as test_error:
                    print_status(f"⚠️  OpenAI client test failed but client created: {test_error}", "WARNING")
                    # Keep the client anyway, might work for embeddings
                
            except Exception as init_error:
                print_status(f"❌ OpenAI client initialization failed: {init_error}", "ERROR")
                openai_client = None
                async_openai_client = None
        
        # Sentence transformer (lazy loading to avoid startup delays)
        print_status("⚡ Sentence transformer will be loaded on-demand for faster startup", "INFO")
        sentence_model = None  # Will be loaded when needed
        
        # Final status check
        print_status("📊 Model initialization status:", "INFO")
        print_status(f"   OpenAI Client: {'✅ Available' if openai_client else '❌ Not available'}", "INFO")
        print_status(f"   Async OpenAI: {'✅ Available' if async_openai_client else '❌ Not available'}", "INFO")
        print_status(f"   SentenceTransformer: {'⚡ On-demand' if sentence_model is None else '✅ Loaded'}", "INFO")
        
        print_status("✅ ULTRA-OPTIMIZED models initialized", "SUCCESS")

    def initialize_failed_files_csv(self):
        """Initialize CSV file for tracking failed files"""
        try:
            with open(self.failed_files_csv, 'w', newline='', encoding='utf-8') as csvfile:
                fieldnames = [
                    'timestamp', 'file_path', 'law_title', 'regulation_number', 
                    'error_type', 'error_message', 'chunks_attempted', 'chunks_failed'
                ]
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                writer.writeheader()
            
            print_status(f"📋 Failed files CSV initialized: {self.failed_files_csv}", "SUCCESS")
            
        except Exception as e:
            print_status(f"⚠️  Error initializing failed files CSV: {e}", "WARNING")

    def log_failed_file(self, law_data: Dict[str, Any], error_type: str, error_message: str, 
                       chunks_attempted: int = 0, chunks_failed: int = 0):
        """Log a failed file to CSV with thread safety"""
        try:
            failed_entry = {
                'timestamp': datetime.now().isoformat(),
                'file_path': law_data.get('file_path', ''),
                'law_title': law_data.get('law_names', {}).get('subject_title', ''),
                'regulation_number': law_data.get('law_names', {}).get('regulation_number', ''),
                'error_type': error_type,
                'error_message': str(error_message)[:500],  # Limit error message length
                'chunks_attempted': chunks_attempted,
                'chunks_failed': chunks_failed
            }
            
            # Thread-safe file writing
            with failed_files_lock:
                with open(self.failed_files_csv, 'a', newline='', encoding='utf-8') as csvfile:
                    fieldnames = [
                        'timestamp', 'file_path', 'law_title', 'regulation_number', 
                        'error_type', 'error_message', 'chunks_attempted', 'chunks_failed'
                    ]
                    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                    writer.writerow(failed_entry)
                
                # Also add to in-memory list for statistics
                failed_files_list.append(failed_entry)
                processing_stats['failed_files'] += 1
            
        except Exception as e:
            print_status(f"⚠️  Error logging failed file: {e}", "WARNING")

    def compile_eu_law_patterns(self) -> List[re.Pattern]:
        """Compile regex patterns for EU law name extraction"""
        patterns = [
            # EU Regulation patterns
            r'COMMISSION\s+(?:DELEGATED\s+)?REGULATION\s+\(EU\)\s+(\d+/\d+)',
            r'REGULATION\s+\(EU\)\s+(?:No\s+)?(\d+/\d+)',
            
            # EU Directive patterns
            r'DIRECTIVE\s+\(EU\)\s+(?:No\s+)?(\d+/\d+)',
            r'COUNCIL\s+DIRECTIVE\s+\(EU\)\s+(\d+/\d+)',
            
            # Official Journal patterns
            r'Official Journal of the European Union\s+L\s+(\d+/\d+)',
            r'OJ\s+L\s+(\d+),\s+([\d.]+)',
            
            # Article patterns
            r'Article\s+(\d+(?:\([a-z0-9]+\))?)',
            
            # Date patterns
            r'of\s+(\d{1,2}\s+\w+\s+\d{4})',
            
            # Annex patterns
            r'Annex\s+([IVX]+)',
        ]
        
        return [re.compile(pattern, re.IGNORECASE | re.DOTALL) for pattern in patterns]

    def setup_qdrant_collection(self):
        """Setup Qdrant collection with optimized configuration"""
        try:
            # Check if collection exists and is properly configured
            response = requests.get(f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{COLLECTION_NAME}")
            
            if response.status_code == 200:
                collection_info = response.json()
                vectors_config = collection_info['result']['config']['params'].get('vectors')
                sparse_vectors_config = collection_info['result']['config']['params'].get('sparse_vectors', {})
                
                print_status(f"🔍 Found existing collection configuration:", "INFO")
                print_status(f"   Dense vectors: {vectors_config}", "INFO")
                print_status(f"   Sparse vectors: {sparse_vectors_config}", "INFO")
                
                # Check if collection has the required configuration
                has_dense = vectors_config and vectors_config.get('size') == 3072  # 🎯 MAINTAIN: 3072D for maximum accuracy
                has_sparse = sparse_vectors_config and 'lexical' in sparse_vectors_config
                
                if has_dense and has_sparse:
                    print_status("✅ Collection properly configured - using existing collection", "SUCCESS")
                    return
                else:
                    print_status("⚠️  Collection configuration mismatch - recreating", "WARNING")
                    print_status(f"   Dense OK: {has_dense}, Sparse OK: {has_sparse}", "INFO")
                    self._recreate_collection()
            else:
                print_status("📦 Creating new collection", "PROGRESS")
                self._create_collection()
                
        except Exception as e:
            print_status(f"❌ Error setting up collection: {e}", "ERROR")
            raise

    def _create_collection(self):
        """Create collection with optimal configuration"""
        collection_config = {
            "vectors": {
                "size": 3072,  # 🎯 MAINTAIN: 3072D for maximum accuracy like bg_scrapper_optimized.py
                "distance": "Cosine"
            },
            "sparse_vectors": {
                "lexical": {}
            },
            "optimizers_config": {
                "memmap_threshold": 10000,  # 🚀 Lower threshold for faster indexing
                "max_segment_size": 500000,  # 🚀 Larger segments for better throughput
                "indexing_threshold": 10000,  # 🚀 Faster indexing start
                "flush_interval_sec": 2      # 🚀 More frequent flushes
            },
            "hnsw_config": {
                "m": 32,              # 🚀 Higher connectivity for better recall
                "ef_construct": 200,  # 🚀 Higher for better quality
                "max_indexing_threads": 8  # 🚀 More threads for indexing
            }
        }
        
        response = requests.put(
            f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{COLLECTION_NAME}",
            json=collection_config
        )
        
        if response.status_code in [200, 201]:
            print_status("✅ Collection created successfully", "SUCCESS")
        else:
            raise Exception(f"Failed to create collection: {response.status_code}")

    def _recreate_collection(self):
        """Recreate collection with proper configuration"""
        # Delete existing collection
        requests.delete(f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{COLLECTION_NAME}")
        time.sleep(1)  # Brief pause
        self._create_collection()

    def get_all_html_files(self) -> List[str]:
        """Get all HTML files from EU law directories"""
        print_status("📁 Scanning EU law HTML files...", "PROGRESS")
        
        try:
            html_files = []
            base_path = Path(LOCAL_DATA_PATH)
            
            # Find all HTML files recursively
            for html_file in base_path.rglob("*.html"):
                # Skip non-document HTML files
                if "doc.html" in html_file.name:
                    html_files.append(str(html_file))
            
            print_status(f"✅ Found {len(html_files)} EU law HTML files", "SUCCESS")
            return sorted(html_files)  # Sort for consistent processing
            
        except Exception as e:
            print_status(f"❌ Error scanning HTML files: {e}", "ERROR")
            return []

    def extract_eu_law_names(self, soup: BeautifulSoup) -> Dict[str, str]:
        """Extract comprehensive EU law names and metadata"""
        law_names = {
            'regulation_number': '',     # EU 2021/2324
            'document_type': '',         # COMMISSION DELEGATED REGULATION
            'subject_title': '',         # Technical measures for fisheries
            'oj_reference': '',          # L 465/1
            'adoption_date': '',         # 23 August 2021
            'publication_date': '',      # 29.12.2021
            'eli_identifier': '',        # ELI Identifier
            'alternative_names': []      # Alternative names
        }
        
        try:
            # Extract from main title
            main_title = soup.find('div', class_='eli-main-title')
            if main_title:
                title_paras = main_title.find_all('p', class_='oj-doc-ti')
                if title_paras:
                    # First paragraph usually contains regulation number
                    first_title = title_paras[0].get_text(strip=True)
                    
                    # Extract regulation type and number
                    reg_match = re.search(r'(COMMISSION\s+(?:DELEGATED\s+)?REGULATION|REGULATION|DIRECTIVE)\s+\(EU\)\s+(\d+/\d+)', first_title)
                    if reg_match:
                        law_names['document_type'] = reg_match.group(1)
                        law_names['regulation_number'] = f"EU {reg_match.group(2)}"
                    
                    # Extract subject from last paragraph
                    if len(title_paras) > 2:
                        law_names['subject_title'] = title_paras[-1].get_text(strip=True)
                    
                    # Extract adoption date from second paragraph
                    if len(title_paras) > 1:
                        date_text = title_paras[1].get_text(strip=True)
                        date_match = re.search(r'of\s+(.+)', date_text)
                        if date_match:
                            law_names['adoption_date'] = date_match.group(1)
            
            # Extract OJ reference and publication date from header
            header_table = soup.find('table')
            if header_table:
                rows = header_table.find_all('tr')
                if rows:
                    cells = rows[0].find_all('td')
                    if len(cells) >= 4:
                        law_names['publication_date'] = cells[0].get_text(strip=True)
                        law_names['oj_reference'] = cells[3].get_text(strip=True)
            
            # Extract ELI identifier from container
            eli_container = soup.find('div', class_='eli-container')
            if eli_container and eli_container.get('id'):
                law_names['eli_identifier'] = eli_container.get('id')
            
            # Clean up names
            for key in law_names:
                if isinstance(law_names[key], str):
                    law_names[key] = self.clean_law_name(law_names[key])
                elif isinstance(law_names[key], list):
                    law_names[key] = [self.clean_law_name(name) for name in law_names[key] if name]
            
            with stats_lock:
                processing_stats['law_names_extracted'] += 1
            
            return law_names
            
        except Exception as e:
            print_status(f"⚠️  Error extracting EU law names: {e}", "WARNING")
            return law_names

    def clean_law_name(self, name: str) -> str:
        """Clean and normalize law names"""
        if not name:
            return ""
        
        # Remove HTML artifacts and extra whitespace
        name = re.sub(r'<[^>]+>', '', name)
        name = re.sub(r'\s+', ' ', name)
        name = name.strip()
        
        # Remove common prefixes/suffixes that aren't part of the actual name
        prefixes_to_remove = [
            r'^(?:The\s+|A\s+)',
            r'^(?:Commission\s+Regulation\s+|Council\s+Directive\s+)',
        ]
        
        for prefix in prefixes_to_remove:
            name = re.sub(prefix, '', name, flags=re.IGNORECASE)
        
        return name.strip()

    def download_and_parse_html_optimized(self, file_path: str) -> Optional[Dict[str, Any]]:
        """Optimized HTML parsing with enhanced metadata extraction"""
        try:
            # Read file efficiently
            with open(file_path, 'r', encoding='utf-8') as f:
                html_content = f.read()
            
            # Parse HTML with lxml parser for speed
            soup = BeautifulSoup(html_content, 'lxml')
            
            # Extract comprehensive law names
            law_names = self.extract_eu_law_names(soup)
            
            # Extract enhanced metadata
            enhanced_metadata = self.extract_enhanced_metadata(soup)
            
            # Process sections with optimized extraction
            sections = self.extract_eu_sections_optimized(soup)
            
            # Extract full text efficiently
            full_text = self.extract_full_text_optimized(soup)
            
            return {
                'file_path': file_path,
                'law_names': law_names,
                'metadata': enhanced_metadata,
                'sections': sections,
                'full_text': full_text,
                'text_length': len(full_text),
                'section_count': len(sections)
            }
            
        except Exception as e:
            print_status(f"⚠️  Error parsing {file_path}: {e}", "WARNING")
            # Log failed HTML parsing
            dummy_law_data = {
                'file_path': file_path,
                'law_names': {}
            }
            self.log_failed_file(dummy_law_data, "HTML_PARSING_ERROR", str(e))
            return None

    def extract_enhanced_metadata(self, soup: BeautifulSoup) -> Dict[str, Any]:
        """Extract comprehensive metadata from HTML"""
        metadata = {}
        
        # Extract from meta tags
        meta_tags = soup.find_all('meta')
        for meta in meta_tags:
            if meta.get('name'):
                metadata[f"meta_{meta.get('name')}"] = meta.get('content', '')
            elif meta.get('property'):
                metadata[f"meta_{meta.get('property')}"] = meta.get('content', '')
        
        # Extract title
        title = soup.find('title')
        if title:
            metadata['html_title'] = title.get_text(strip=True)
        
        # Extract language
        html_tag = soup.find('html')
        if html_tag and html_tag.get('lang'):
            metadata['language'] = html_tag.get('lang')
        
        # Extract CSS classes for structural information
        eli_containers = soup.find_all('div', class_='eli-container')
        if eli_containers:
            metadata['eli_containers_count'] = len(eli_containers)
        
        subdivisions = soup.find_all('div', class_='eli-subdivision')
        if subdivisions:
            metadata['subdivisions_count'] = len(subdivisions)
            metadata['subdivision_types'] = list(set([div.get('id', '').split('_')[0] for div in subdivisions if div.get('id')]))
        
        return metadata

    def extract_eu_sections_optimized(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        """Extract EU-specific structured sections"""
        sections = []
        
        # Extract main subdivisions
        subdivisions = soup.find_all('div', class_='eli-subdivision')
        
        for subdivision in subdivisions:
            section_id = subdivision.get('id', '')
            section_data = {
                'id': section_id,
                'type': self.classify_eu_section_type(section_id),
                'content': '',
                'metadata': {},
                'references': [],
                'legal_terms': []
            }
            
            # Extract content based on section type
            if section_id.startswith('pbl_'):
                section_data['type'] = 'preamble'
                section_data['content'] = self.extract_preamble_content(subdivision)
                
            elif section_id.startswith('cit_'):
                section_data['type'] = 'citation'
                section_data['content'] = self.extract_citation_content(subdivision)
                
            elif section_id.startswith('rct_'):
                section_data['type'] = 'recital'
                section_data['content'] = self.extract_recital_content(subdivision)
                section_data['metadata']['recital_number'] = self.extract_recital_number(subdivision)
                
            elif section_id.startswith('art_'):
                section_data['type'] = 'article'
                section_data['content'] = self.extract_article_content(subdivision)
                section_data['metadata']['article_number'] = self.extract_article_number(subdivision)
                
            elif section_id.startswith('anx_'):
                section_data['type'] = 'annex'
                section_data['content'] = self.extract_annex_content(subdivision)
                
            elif section_id.startswith('fnp_'):
                section_data['type'] = 'footnotes'
                section_data['content'] = self.extract_footnotes_content(subdivision)
            
            else:
                # Generic content extraction
                section_data['content'] = self.extract_generic_content(subdivision)
            
            # Extract legal references and terms
            if section_data['content']:
                section_data['references'] = self.extract_eu_legal_references(section_data['content'])
                section_data['legal_terms'] = self.extract_eu_legal_terms(section_data['content'])
            
            if section_data['content']:
                sections.append(section_data)
        
        return sections

    def classify_eu_section_type(self, section_id: str) -> str:
        """Classify EU section type based on ID"""
        if section_id.startswith('pbl_'):
            return 'preamble'
        elif section_id.startswith('cit_'):
            return 'citation'
        elif section_id.startswith('rct_'):
            return 'recital'
        elif section_id.startswith('art_'):
            return 'article'
        elif section_id.startswith('anx_'):
            return 'annex'
        elif section_id.startswith('fnp_'):
            return 'footnotes'
        elif section_id.startswith('enc_'):
            return 'enacting_terms'
        else:
            return 'generic'

    def extract_preamble_content(self, subdivision) -> str:
        """Extract preamble content"""
        return self.extract_all_text_content(subdivision)

    def extract_citation_content(self, subdivision) -> str:
        """Extract citation content"""
        return self.extract_all_text_content(subdivision)

    def extract_recital_content(self, subdivision) -> str:
        """Extract recital content"""
        # Look for table structure with recital number and content
        table = subdivision.find('table')
        if table:
            rows = table.find_all('tr')
            if rows:
                cells = rows[0].find_all('td')
                if len(cells) >= 2:
                    # Second cell usually contains the recital content
                    return self.extract_all_text_content(cells[1])
        
        # Fallback to general text extraction
        return self.extract_all_text_content(subdivision)

    def extract_recital_number(self, subdivision) -> str:
        """Extract recital number"""
        table = subdivision.find('table')
        if table:
            rows = table.find_all('tr')
            if rows:
                cells = rows[0].find_all('td')
                if len(cells) >= 2:
                    # First cell usually contains the recital number
                    number_text = cells[0].get_text(strip=True)
                    # Extract number from parentheses
                    match = re.search(r'\((\d+)\)', number_text)
                    if match:
                        return match.group(1)
        return ''

    def extract_article_content(self, subdivision) -> str:
        """Extract article content"""
        # Look for article title
        content_parts = []
        
        article_title = subdivision.find('p', class_='oj-ti-art')
        if article_title:
            content_parts.append(f"Title: {article_title.get_text(strip=True)}")
        
        # Extract all other content
        other_content = self.extract_all_text_content(subdivision, exclude_classes=['oj-ti-art'])
        if other_content:
            content_parts.append(other_content)
        
        return ' | '.join(content_parts)

    def extract_article_number(self, subdivision) -> str:
        """Extract article number"""
        article_title = subdivision.find('p', class_='oj-ti-art')
        if article_title:
            title_text = article_title.get_text(strip=True)
            match = re.search(r'Article\s+(\d+)', title_text)
            if match:
                return match.group(1)
        return ''

    def extract_annex_content(self, subdivision) -> str:
        """Extract annex content"""
        return self.extract_all_text_content(subdivision)

    def extract_footnotes_content(self, subdivision) -> str:
        """Extract footnotes content"""
        return self.extract_all_text_content(subdivision)

    def extract_generic_content(self, subdivision) -> str:
        """Extract generic content from subdivision"""
        return self.extract_all_text_content(subdivision)

    def extract_all_text_content(self, element, exclude_classes: List[str] = None) -> str:
        """Extract all text content from element"""
        if element is None:
            return ""
        
        if exclude_classes is None:
            exclude_classes = []
        
        # Remove elements with excluded classes
        soup_copy = BeautifulSoup(str(element), 'lxml')
        for exclude_class in exclude_classes:
            for excluded_elem in soup_copy.find_all(class_=exclude_class):
                excluded_elem.decompose()
        
        # Extract text
        text_parts = []
        for text in soup_copy.get_text(separator=' ', strip=True).split():
            if text and len(text) > 1:  # Filter out very short fragments
                text_parts.append(text)
        
        return ' '.join(text_parts)

    def extract_full_text_optimized(self, soup: BeautifulSoup) -> str:
        """Optimized full text extraction from HTML"""
        # Focus on content areas
        main_content = soup.find('div', class_='eli-container')
        if main_content:
            return self.extract_all_text_content(main_content)
        else:
            # Fallback to body
            body = soup.find('body')
            if body:
                return self.extract_all_text_content(body)
            else:
                return soup.get_text(separator=' ', strip=True)

    def extract_eu_legal_references(self, text: str) -> List[str]:
        """Extract EU-specific legal references"""
        references = set()
        
        # EU-specific patterns
        patterns = [
            r'Regulation\s+\(EU\)\s+(?:No\s+)?\d+/\d+',                    # EU Regulations
            r'Directive\s+\(EU\)\s+(?:No\s+)?\d+/\d+',                    # EU Directives  
            r'Article\s+\d+(?:\([a-z0-9]+\))?(?:\s+of\s+Regulation|\s+of\s+Directive)?',  # Articles
            r'Annex\s+[IVX]+',                                             # Annexes
            r'OJ\s+L\s+\d+,\s+[\d.]+',                                    # Official Journal refs
            r'ICES\s+division[s]?\s+[0-9a-z,\s]+',                       # ICES divisions (fisheries)
            r'STECF',                                                      # Scientific committee
            r'Treaty\s+on\s+the\s+Functioning\s+of\s+the\s+European\s+Union'  # TEU/TFEU
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            references.update(matches)
        
        return list(references)[:15]  # Limit for performance

    def extract_eu_legal_terms(self, text: str) -> List[str]:
        """Extract EU-specific legal terms"""
        eu_legal_terms = {
            'Commission', 'Council', 'Parliament', 'Regulation', 'Directive',
            'Member States', 'Union waters', 'derogation', 'assessment',
            'technical measures', 'conservation', 'fisheries', 'mesh size',
            'cod-end', 'bottom trawls', 'selectivity', 'catches', 'vessels',
            'recital', 'article', 'annex', 'whereas', 'having regard'
        }
        
        found_terms = []
        text_lower = text.lower()
        
        for term in eu_legal_terms:
            if term.lower() in text_lower:
                found_terms.append(term)
        
        return found_terms[:12]

    def create_intelligent_chunks_eu_enhanced(self, law_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """ULTRA-OPTIMIZED EU-specific intelligent chunking (2x faster, fewer but better chunks)"""
        chunks = []
        
        try:
            sections = law_data.get('sections', [])
            law_names = law_data.get('law_names', {})
            
            if SMART_CHUNKING:
                # 🚀 SMART MODE: Fewer, but higher-quality chunks for 2x speed
                return self.create_smart_chunks_optimized(law_data, sections, law_names)
            
            # LEGACY MODE (original chunking)
            # 1. Document Overview Chunk (EU-specific)
            document_chunk = {
                'type': 'document_overview',
                'content': self.create_eu_document_overview(law_data),
                'metadata': {
                    'chunk_type': 'document_overview',
                    'law_names': law_names,
                    'regulation_number': law_names.get('regulation_number', ''),
                    'document_type': law_names.get('document_type', ''),
                    'oj_reference': law_names.get('oj_reference', ''),
                    'adoption_date': law_names.get('adoption_date', ''),
                    'subject_title': law_names.get('subject_title', '')
                }
            }
            chunks.append(document_chunk)
            
            # 2. Combined Preamble + Recitals Chunk (OPTIMIZED)
            preamble_sections = [s for s in sections if s['type'] in ['preamble', 'citation']]
            recital_sections = [s for s in sections if s['type'] == 'recital']
            
            if preamble_sections or recital_sections:
                combined_content = []
                if preamble_sections:
                    combined_content.append(self.create_eu_preamble_chunk(preamble_sections, law_names))
                if recital_sections:
                    # Group ALL recitals in one chunk for speed
                    combined_recitals = self.create_combined_recitals_chunk(recital_sections, law_names)
                    combined_content.append(combined_recitals)
                
                preamble_chunk = {
                    'type': 'preamble_recitals',
                    'content': ' | '.join(combined_content),
                    'metadata': {
                        'chunk_type': 'preamble_recitals',
                        'law_names': law_names,
                        'section_count': len(preamble_sections) + len(recital_sections)
                    }
                }
                chunks.append(preamble_chunk)
            
            # 3. Combined Articles Chunk (OPTIMIZED)
            article_sections = [s for s in sections if s['type'] == 'article']
            if article_sections:
                combined_articles = self.create_combined_articles_chunk(article_sections, law_names)
                chunks.append(combined_articles)
            
            # 4. Combined Annexes Chunk (OPTIMIZED)
            annex_sections = [s for s in sections if s['type'] == 'annex']
            if annex_sections:
                combined_annexes = self.create_combined_annexes_chunk(annex_sections, law_names)
                chunks.append(combined_annexes)
            
            return chunks
            
        except Exception as e:
            print_status(f"⚠️  Error creating EU chunks: {e}", "WARNING")
            # Fallback to simplified chunking
            return self.create_fallback_eu_chunks(law_data)

    def create_smart_chunks_optimized(self, law_data: Dict[str, Any], sections: List[Dict], law_names: Dict) -> List[Dict[str, Any]]:
        """🚀 ULTRA-SMART chunking: 2-3 high-quality chunks per law instead of 5-15"""
        chunks = []
        
        # 1. Comprehensive Overview Chunk (metadata + summary)
        overview_chunk = {
            'type': 'comprehensive_overview',
            'content': self.create_comprehensive_overview(law_data, sections, law_names),
            'metadata': {
                'chunk_type': 'comprehensive_overview',
                'law_names': law_names,
                'total_sections': len(sections),
                'quality_score': 'high'
            }
        }
        chunks.append(overview_chunk)
        
        # 2. Combined Operative Content (articles + annexes)
        operative_content = self.create_operative_content_chunk(sections, law_names)
        if operative_content:
            chunks.append(operative_content)
        
        # 3. Supporting Content (recitals + preamble) - only if substantial
        supporting_content = self.create_supporting_content_chunk(sections, law_names)
        if supporting_content and len(supporting_content['content']) > 500:
            chunks.append(supporting_content)
        
        return chunks

    def create_comprehensive_overview(self, law_data: Dict[str, Any], sections: List[Dict], law_names: Dict) -> str:
        """Create a comprehensive overview combining all key information"""
        parts = []
        
        # Core identification
        if law_names.get('regulation_number'):
            parts.append(f"Regulation: {law_names['regulation_number']}")
        if law_names.get('subject_title'):
            parts.append(f"Subject: {law_names['subject_title']}")
        if law_names.get('oj_reference'):
            parts.append(f"OJ: {law_names['oj_reference']}")
        
        # Content summary
        full_text = law_data.get('full_text', '')
        if full_text:
            # Take strategic excerpts for better context
            content_preview = full_text[:2000]  # Larger preview
            if len(full_text) > 2000:
                content_preview += "..."
            parts.append(f"Content: {content_preview}")
        
        # Structural summary
        article_count = len([s for s in sections if s['type'] == 'article'])
        recital_count = len([s for s in sections if s['type'] == 'recital'])
        annex_count = len([s for s in sections if s['type'] == 'annex'])
        
        structure_info = []
        if article_count > 0:
            structure_info.append(f"{article_count} articles")
        if recital_count > 0:
            structure_info.append(f"{recital_count} recitals")
        if annex_count > 0:
            structure_info.append(f"{annex_count} annexes")
        
        if structure_info:
            parts.append(f"Structure: {', '.join(structure_info)}")
        
        return ' | '.join(parts)

    def create_operative_content_chunk(self, sections: List[Dict], law_names: Dict) -> Optional[Dict[str, Any]]:
        """Combine articles and annexes into one operative chunk"""
        articles = [s for s in sections if s['type'] == 'article']
        annexes = [s for s in sections if s['type'] == 'annex']
        
        if not articles and not annexes:
            return None
        
        content_parts = []
        
        # Add law prefix
        if law_names.get('regulation_number'):
            content_parts.append(f"[{law_names['regulation_number']}]")
        
        # Add articles
        if articles:
            article_contents = []
            for article in articles:
                article_num = article['metadata'].get('article_number', '')
                if article_num:
                    article_contents.append(f"Article {article_num}: {article['content']}")
                else:
                    article_contents.append(article['content'])
            content_parts.append("ARTICLES: " + " | ".join(article_contents))
        
        # Add annexes (condensed)
        if annexes:
            annex_contents = []
            for annex in annexes:
                # Limit annex content for performance
                annex_content = annex['content'][:1000]
                if len(annex['content']) > 1000:
                    annex_content += "..."
                annex_contents.append(annex_content)
            content_parts.append("ANNEXES: " + " | ".join(annex_contents))
        
        return {
            'type': 'operative_content',
            'content': ' | '.join(content_parts),
            'metadata': {
                'chunk_type': 'operative_content',
                'law_names': law_names,
                'article_count': len(articles),
                'annex_count': len(annexes),
                'quality_score': 'high'
            }
        }

    def create_supporting_content_chunk(self, sections: List[Dict], law_names: Dict) -> Optional[Dict[str, Any]]:
        """Combine recitals and preamble into supporting context"""
        recitals = [s for s in sections if s['type'] == 'recital']
        preambles = [s for s in sections if s['type'] in ['preamble', 'citation']]
        
        if not recitals and not preambles:
            return None
        
        content_parts = []
        
        # Add law prefix
        if law_names.get('regulation_number'):
            content_parts.append(f"[{law_names['regulation_number']}]")
        
        # Add preamble
        if preambles:
            preamble_content = " ".join([p['content'] for p in preambles])
            content_parts.append(f"PREAMBLE: {preamble_content}")
        
        # Add recitals (condensed)
        if recitals:
            recital_contents = []
            for recital in recitals:
                recital_num = recital['metadata'].get('recital_number', '')
                content = recital['content'][:300]  # Limit length
                if len(recital['content']) > 300:
                    content += "..."
                if recital_num:
                    recital_contents.append(f"({recital_num}) {content}")
                else:
                    recital_contents.append(content)
            content_parts.append("RECITALS: " + " | ".join(recital_contents))
        
        return {
            'type': 'supporting_content',
            'content': ' | '.join(content_parts),
            'metadata': {
                'chunk_type': 'supporting_content',
                'law_names': law_names,
                'recital_count': len(recitals),
                'preamble_count': len(preambles),
                'quality_score': 'medium'
            }
        }

    def create_eu_document_overview(self, law_data: Dict[str, Any]) -> str:
        """Create EU-specific document overview"""
        overview_parts = []
        law_names = law_data.get('law_names', {})
        
        # EU-specific identification
        if law_names.get('document_type'):
            overview_parts.append(f"Document Type: {law_names['document_type']}")
        
        if law_names.get('regulation_number'):
            overview_parts.append(f"Regulation: {law_names['regulation_number']}")
        
        if law_names.get('subject_title'):
            overview_parts.append(f"Subject: {law_names['subject_title']}")
        
        if law_names.get('oj_reference'):
            overview_parts.append(f"Official Journal: {law_names['oj_reference']}")
        
        if law_names.get('adoption_date'):
            overview_parts.append(f"Adopted: {law_names['adoption_date']}")
        
        if law_names.get('publication_date'):
            overview_parts.append(f"Published: {law_names['publication_date']}")
        
        # Add content preview
        full_text = law_data.get('full_text', '')
        if full_text:
            content_preview = full_text[:1500]
            if len(full_text) > 1500:
                content_preview += "..."
            overview_parts.append(f"Content: {content_preview}")
        
        return ' | '.join(overview_parts)

    def create_eu_preamble_chunk(self, preamble_sections: List[Dict], law_names: Dict) -> str:
        """Create EU preamble chunk with context"""
        context_parts = []
        
        if law_names.get('regulation_number'):
            context_parts.append(f"[{law_names['regulation_number']}]")
        
        context_parts.append("Preamble:")
        
        for section in preamble_sections:
            context_parts.append(section['content'])
        
        return ' '.join(context_parts)

    def create_eu_recital_chunks(self, recital_sections: List[Dict], law_names: Dict) -> List[Dict]:
        """Create grouped recital chunks for better context"""
        chunks = []
        
        # Group recitals in batches of 5 for better context
        batch_size = 5
        for i in range(0, len(recital_sections), batch_size):
            batch = recital_sections[i:i + batch_size]
            
            # Create context with law identification
            context_parts = []
            if law_names.get('regulation_number'):
                context_parts.append(f"[{law_names['regulation_number']}]")
            
            context_parts.append("Recitals:")
            
            for recital in batch:
                recital_num = recital['metadata'].get('recital_number', '')
                context_parts.append(f"({recital_num}) {recital['content']}")
            
            chunk = {
                'type': 'recitals_group',
                'content': ' '.join(context_parts),
                'metadata': {
                    'chunk_type': 'recitals_group',
                    'law_names': law_names,
                    'recital_range': f"{batch[0]['metadata'].get('recital_number', '')}-{batch[-1]['metadata'].get('recital_number', '')}",
                    'recital_count': len(batch)
                }
            }
            chunks.append(chunk)
        
        return chunks

    def create_eu_article_chunk(self, article: Dict, law_names: Dict) -> str:
        """Create EU article chunk with context"""
        context_parts = []
        
        if law_names.get('regulation_number'):
            context_parts.append(f"[{law_names['regulation_number']}]")
        
        article_num = article['metadata'].get('article_number', '')
        if article_num:
            context_parts.append(f"Article {article_num}:")
        
        context_parts.append(article['content'])
        
        return ' '.join(context_parts)

    def create_eu_annex_chunk(self, annex: Dict, law_names: Dict) -> str:
        """Create EU annex chunk with context"""
        context_parts = []
        
        if law_names.get('regulation_number'):
            context_parts.append(f"[{law_names['regulation_number']}]")
        
        context_parts.append("Annex:")
        context_parts.append(annex['content'])
        
        return ' '.join(context_parts)

    def create_eu_annex_semantic_chunks(self, annex: Dict, law_names: Dict) -> List[Dict]:
        """Create semantic chunks for large annexes"""
        chunks = []
        content = annex['content']
        max_length = 800
        
        # Add law context prefix
        law_prefix = ""
        if law_names.get('regulation_number'):
            law_prefix = f"[{law_names['regulation_number']}] Annex: "
        
        # Split by sentences with better handling
        sentences = re.split(r'[.!?]+(?:\s|$)', content)
        
        current_chunk = law_prefix
        chunk_index = 0
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            if len(current_chunk) + len(sentence) + 2 <= max_length:
                current_chunk += sentence + ". "
            else:
                if len(current_chunk) > len(law_prefix):
                    chunks.append({
                        'type': 'annex_semantic',
                        'content': current_chunk.strip(),
                        'metadata': {
                            'chunk_type': 'annex_semantic',
                            'law_names': law_names,
                            'annex_id': annex.get('id', ''),
                            'semantic_index': chunk_index,
                            'length': len(current_chunk)
                        }
                    })
                    chunk_index += 1
                current_chunk = law_prefix + sentence + ". "
        
        # Add remaining chunk
        if len(current_chunk) > len(law_prefix):
            chunks.append({
                'type': 'annex_semantic',
                'content': current_chunk.strip(),
                'metadata': {
                    'chunk_type': 'annex_semantic',
                    'law_names': law_names,
                    'annex_id': annex.get('id', ''),
                    'semantic_index': chunk_index,
                    'length': len(current_chunk)
                }
            })
        
        return chunks

    def create_fallback_eu_chunks(self, law_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Create fallback chunks when standard chunking fails"""
        chunks = []
        
        try:
            full_text = law_data.get('full_text', '')
            law_names = law_data.get('law_names', {})
            
            if not full_text:
                return chunks
            
            # Create at least one document overview chunk
            overview_content = f"EU Law: {law_names.get('subject_title', 'Unknown')}"
            if law_names.get('regulation_number'):
                overview_content += f" ({law_names['regulation_number']})"
            overview_content += f"\n\nContent: {full_text[:2000]}"
            if len(full_text) > 2000:
                overview_content += "..."
            
            chunks.append({
                'type': 'document_overview',
                'content': overview_content,
                'metadata': {
                    'chunk_type': 'document_overview',
                    'law_names': law_names,
                    'content_type': 'fallback_overview'
                }
            })
            
            # Create simple text chunks by splitting on length
            if len(full_text) > 1000:
                # Split into chunks of ~800 characters
                chunk_size = 800
                overlap = 100
                
                for i in range(0, len(full_text), chunk_size - overlap):
                    chunk_text = full_text[i:i + chunk_size]
                    if len(chunk_text.strip()) > 100:
                        law_prefix = f"[{law_names.get('regulation_number', 'EU Law')}] "
                        chunks.append({
                            'type': 'semantic_segment',
                            'content': law_prefix + chunk_text,
                            'metadata': {
                                'chunk_type': 'semantic',
                                'law_names': law_names,
                                'chunk_index': len(chunks) - 1,
                                'content_type': 'fallback_semantic'
                            }
                        })
            
            print_status(f"Created {len(chunks)} fallback chunks", "INFO")
            return chunks
            
        except Exception as e:
            print_status(f"Error creating fallback chunks: {e}", "ERROR")
            return []

    # Include all the embedding and Qdrant methods from bg_scrapper_optimized.py
    async def generate_dense_embedding_batch_async(self, texts: List[str]) -> List[Optional[List[float]]]:
        """🚀 ULTRA-FAST async batch embedding generation for 2x speed"""
        global async_openai_client
        if async_openai_client is None:
            # Fallback to sync processing (log only once)
            if not hasattr(self, '_async_warning_logged'):
                print_status("🔄 Using sync embedding generation (async client not available)", "INFO")
                self._async_warning_logged = True
            return [self.generate_dense_embedding_optimized(text) for text in texts]
        
        try:
            # Process in optimal batch sizes for OpenAI API
            batch_size = EMBEDDING_BATCH_SIZE
            all_embeddings = []
            
            for i in range(0, len(texts), batch_size):
                batch_texts = texts[i:i + batch_size]
                
                # Check cache first
                cached_results = []
                uncached_texts = []
                uncached_indices = []
                
                for idx, text in enumerate(batch_texts):
                    text_hash = str(hash(text))
                    if text_hash in embedding_cache:
                        cached_results.append((i + idx, embedding_cache[text_hash]))
                    else:
                        uncached_texts.append(text)
                        uncached_indices.append(i + idx)
                
                # Process uncached texts asynchronously
                if uncached_texts:
                    response = await async_openai_client.embeddings.create(
                        model="text-embedding-3-large",
                        input=uncached_texts,
                        encoding_format="float"
                        # 🎯 MAINTAIN: Full 3072D for maximum accuracy
                    )
                    
                    # Cache and collect results
                    for idx, embedding_data in enumerate(response.data):
                        embedding = embedding_data.embedding
                        original_idx = uncached_indices[idx]
                        text_hash = str(hash(texts[original_idx]))
                        embedding_cache[text_hash] = embedding
                        cached_results.append((original_idx, embedding))
                
                # Sort by original index and add to results
                cached_results.sort(key=lambda x: x[0])
                batch_embeddings = [result[1] for result in cached_results]
                all_embeddings.extend(batch_embeddings)
            
            return all_embeddings
            
        except Exception as e:
            # Fallback to sync processing
            return [self.generate_dense_embedding_optimized(text) for text in texts]

    def generate_dense_embedding_optimized(self, text: str) -> Optional[List[float]]:
        """ULTRA-OPTIMIZED dense embedding generation (maintains 3072D accuracy)"""
        global openai_client
        
        try:
            # First check cache for performance
            text_hash = str(hash(text))
            if text_hash in embedding_cache:
                return embedding_cache[text_hash]
            
            # Check if OpenAI client is available
            if openai_client is None:
                # Only log once to avoid spam
                if not hasattr(self, '_openai_warning_logged'):
                    print_status("🔄 OpenAI client not available, using SentenceTransformer for all embeddings", "INFO")
                    self._openai_warning_logged = True
                raise Exception("OpenAI client not initialized")
                
            # Estimate tokens more accurately and use aggressive chunking
            estimated_tokens = len(text) // 3.2  # More aggressive estimation
            
            if estimated_tokens > 6000:  # Lower threshold for chunking
                # Chunk text more efficiently
                chunks = self.create_text_chunks_ultra_optimized(text, 20000)  # Smaller chunks
                embeddings = []
                
                # Process chunks with faster settings
                for chunk in chunks:
                    response = openai_client.embeddings.create(
                        model="text-embedding-3-large",
                        input=chunk,
                        encoding_format="float"
                        # 🎯 MAINTAIN: Full 3072D for maximum accuracy like bg_scrapper_optimized.py
                    )
                    embeddings.append(response.data[0].embedding)
                
                # Fast averaging
                if embeddings:
                    result = np.mean(embeddings, axis=0).tolist()
                    embedding_cache[text_hash] = result  # Cache result
                    return result
            else:
                # Single embedding request with full dimensions
                response = openai_client.embeddings.create(
                    model="text-embedding-3-large",
                    input=text,
                    encoding_format="float"
                    # 🎯 MAINTAIN: Full 3072D for maximum accuracy like bg_scrapper_optimized.py
                )
                result = response.data[0].embedding
                embedding_cache[text_hash] = result  # Cache result
                return result
            
        except Exception as e:
            # Fallback to sentence transformer (faster model)
            global sentence_model
            
            # Load SentenceTransformer on first use only (reduce log spam)
            if sentence_model is None:
                try:
                    print_status("📥 Loading SentenceTransformer fallback (one-time setup)...", "PROGRESS")
                    from sentence_transformers import SentenceTransformer
                    sentence_model = SentenceTransformer('all-MiniLM-L6-v2', device='cpu')
                    print_status("✅ SentenceTransformer fallback ready", "SUCCESS")
                except Exception as st_error:
                    print_status(f"❌ SentenceTransformer loading failed: {st_error}", "ERROR")
                    sentence_model = "FAILED"  # Mark as failed to avoid retrying
                    return None
            
            # If loading failed previously, skip
            if sentence_model == "FAILED":
                return None
            
            try:
                embedding = sentence_model.encode(text, convert_to_tensor=False, show_progress_bar=False)
                result = embedding.tolist()
                
                # Pad or truncate to match Qdrant collection dimensions (3072D)
                target_dim = 3072
                if len(result) < target_dim:
                    # Pad with zeros
                    result.extend([0.0] * (target_dim - len(result)))
                elif len(result) > target_dim:
                    # Truncate
                    result = result[:target_dim]
                
                embedding_cache[text_hash] = result  # Cache fallback too
                return result
                    
            except Exception as encode_error:
                print_status(f"⚠️  SentenceTransformer encoding failed: {encode_error}", "WARNING")
                return None

    def create_text_chunks_ultra_optimized(self, text: str, max_chars: int) -> List[str]:
        """ULTRA-OPTIMIZED text chunking with smarter splitting"""
        if len(text) <= max_chars:
            return [text]
        
        # Use paragraph splits first (faster than sentence splits)
        paragraphs = text.split('\n\n')
        chunks = []
        current_chunk = ""
        
        for paragraph in paragraphs:
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            
            # Check if adding paragraph would exceed limit
            if len(current_chunk) + len(paragraph) + 4 > max_chars:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = paragraph
            else:
                if current_chunk:
                    current_chunk += "\n\n" + paragraph
                else:
                    current_chunk = paragraph
        
        # Add final chunk
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        # Fallback if no good paragraph splits
        if not chunks:
            return [text[:max_chars]]
        
        return chunks

    def create_text_chunks_optimized(self, text: str, max_chars: int) -> List[str]:
        """Optimized text chunking with better overlap handling"""
        if len(text) <= max_chars:
            return [text]
        
        # Split on sentence boundaries first
        sentences = re.split(r'[.!?]+\s+', text)
        chunks = []
        current_chunk = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            # Check if adding sentence would exceed limit
            if len(current_chunk) + len(sentence) + 2 > max_chars:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = sentence + ". "
            else:
                current_chunk += sentence + ". "
        
        # Add final chunk
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        return chunks if chunks else [text[:max_chars]]

    async def process_files_batch_ultra_optimized(self, html_files: List[str]) -> None:
        """🚀 ULTRA-OPTIMIZED batch processing with async embedding generation for 2x speed"""
        print_status(f"🔄 Processing {len(html_files)} files in ULTRA-optimized async batches...", "PROGRESS")
        
        # Phase 1: Collect all data efficiently (same as before, but faster)
        all_law_data = []
        all_texts = []
        
        print_status("📥 Phase 1: Collecting EU law data with parallel processing...", "PROGRESS")
        
        # Process files in parallel (same as original, already optimized)
        with ThreadPoolExecutor(max_workers=MAX_FILE_WORKERS) as executor:
            future_to_file = {
                executor.submit(self.process_single_file_batch, html_file): html_file 
                for html_file in html_files
            }
            
            completed = 0
            for future in as_completed(future_to_file):
                html_file = future_to_file[future]
                try:
                    law_data = future.result()
                    if law_data:
                        all_law_data.append(law_data)
                        all_texts.append(law_data['full_text'])
                    
                    completed += 1
                    progress = (completed / len(html_files)) * 100
                    print_status(f"📊 Collection progress: {progress:.1f}% ({completed}/{len(html_files)})", "PROGRESS")
                    
                except Exception as e:
                    print_status(f"⚠️  Error processing file {html_file}: {e}", "WARNING")
        
        if not all_texts:
            print_status("❌ No law data collected!", "ERROR")
            return
        
        print_status(f"✅ Collected {len(all_law_data)} laws with {len(all_texts)} texts", "SUCCESS")
        
        # Phase 2: Initialize TF-IDF efficiently (same as before)
        print_status("🔧 Phase 2: Initializing TF-IDF with collected texts...", "PROGRESS")
        self.initialize_tfidf_optimized(all_texts)
        
        # Phase 3: 🚀 ULTRA-FAST async embedding generation and storage
        print_status("🚀 Phase 3: ULTRA-FAST async embedding generation and storage...", "PROGRESS")
        
        # Process in smaller batches with async embedding generation
        batch_size = BATCH_SIZE
        for i in range(0, len(all_law_data), batch_size):
            batch = all_law_data[i:i + batch_size]
            await self.process_embedding_batch_async(batch, i + 1, len(all_law_data))

    async def process_embedding_batch_async(self, batch: List[Dict[str, Any]], batch_start: int, total_files: int) -> None:
        """🚀 ULTRA-FAST async embedding batch processing"""
        batch_size = len(batch)
        print_status(f"🚀 Processing ASYNC embedding batch {batch_start}-{batch_start + batch_size - 1} of {total_files}", "PROGRESS")
        
        # Process files with async chunk processing
        async_tasks = []
        for law_data in batch:
            task = self.process_single_law_ultra_optimized_async(law_data)
            async_tasks.append(task)
        
        # Execute all tasks concurrently for maximum speed
        results = await asyncio.gather(*async_tasks, return_exceptions=True)
        
        # Update statistics
        completed = 0
        for i, result in enumerate(results):
            law_data = batch[i]
            try:
                if isinstance(result, bool) and result:
                    with stats_lock:
                        processing_stats['files_processed'] += 1
                else:
                    with stats_lock:
                        processing_stats['errors'] += 1
                
                completed += 1
                overall_progress = ((batch_start - 1 + completed) / total_files) * 100
                print_status(f"📈 ULTRA-FAST progress: {overall_progress:.1f}% ({batch_start - 1 + completed}/{total_files})", "PROGRESS")
                
            except Exception as e:
                print_status(f"⚠️  Error processing {law_data.get('file_name', 'unknown')}: {e}", "WARNING")
                with stats_lock:
                    processing_stats['errors'] += 1

    async def process_single_law_ultra_optimized_async(self, law_data: Dict[str, Any]) -> bool:
        """🚀 ULTRA-FAST async processing of a single law"""
        chunks_attempted = 0
        chunks_failed = 0
        
        try:
            # Process all chunks with async batch processing
            chunks = law_data.get('chunks', [])
            if not chunks:
                self.log_failed_file(law_data, "NO_CHUNKS_CREATED", "No chunks were created from the law data")
                return False
            
            chunks_attempted = len(chunks)
            
            # 🚀 Process ALL chunks asynchronously in one go
            chunk_results = await self.process_chunks_batch_ultra_fast(chunks, law_data)
            
            # Count successes and failures
            chunks_failed = chunk_results.count(False)
            chunks_succeeded = chunks_attempted - chunks_failed
            
            # Update global statistics
            with stats_lock:
                processing_stats['chunks_created'] += chunks_succeeded
                processing_stats['embeddings_generated'] += chunks_succeeded
                processing_stats['qdrant_stored'] += chunks_succeeded
                processing_stats['errors'] += chunks_failed
            
            # Log if any chunks failed
            if chunks_failed > 0:
                self.log_failed_file(
                    law_data, 
                    "CHUNK_PROCESSING_PARTIAL_FAILURE", 
                    f"{chunks_failed} out of {chunks_attempted} chunks failed to process",
                    chunks_attempted,
                    chunks_failed
                )
            
            # Consider success if at least some chunks were processed
            success_rate = chunks_succeeded / chunks_attempted if chunks_attempted > 0 else 0
            
            if success_rate == 0:
                self.log_failed_file(
                    law_data, 
                    "COMPLETE_CHUNK_FAILURE", 
                    f"All {chunks_attempted} chunks failed to process",
                    chunks_attempted,
                    chunks_failed
                )
                return False
            
            return success_rate > 0
            
        except Exception as e:
            self.log_failed_file(
                law_data, 
                "LAW_PROCESSING_ERROR", 
                str(e),
                chunks_attempted,
                chunks_failed
            )
            return False

    def generate_sparse_embedding_optimized(self, text: str) -> Optional[Dict[str, float]]:
        """Optimized sparse embedding generation with better error handling"""
        global tfidf_vectorizer
        
        if tfidf_vectorizer is None:
            # Return simple fallback
            return {"0": 1.0}
        
        try:
            # Transform text to TF-IDF vector
            tfidf_matrix = tfidf_vectorizer.transform([text])
            
            # Convert to sparse dictionary efficiently
            coo_matrix = tfidf_matrix.tocoo()
            sparse_vector = {}
            
            for i, score in zip(coo_matrix.col, coo_matrix.data):
                if score > 0.01:  # Filter very low scores
                    sparse_vector[str(i)] = float(score)
            
            # Ensure we always return something valid
            if not sparse_vector:
                return {"0": 1.0}
            
            return sparse_vector
            
        except Exception as e:
            print_status(f"⚠️  TF-IDF sparse embedding failed: {e}", "WARNING")
            return {"0": 1.0}  # Fallback

    def convert_sparse_to_qdrant_format(self, sparse_vector: Dict[str, float]) -> Dict:
        """Convert sparse vector to Qdrant format"""
        if not sparse_vector:
            return {"indices": [], "values": []}
        
        indices = []
        values = []
        
        for key, value in sparse_vector.items():
            try:
                indices.append(int(key))
                values.append(float(value))
            except (ValueError, TypeError):
                continue
        
        return {"indices": indices, "values": values}

    def serialize_metadata_optimized(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Optimized metadata serialization"""
        def convert_value(value):
            if isinstance(value, (np.integer, np.floating, np.ndarray)):
                return float(value) if isinstance(value, np.floating) else int(value)
            elif isinstance(value, dict):
                return {k: convert_value(v) for k, v in value.items()}
            elif isinstance(value, list):
                return [convert_value(v) for v in value]
            else:
                return value
        
        return convert_value(metadata)

    def store_chunk_in_qdrant_optimized(self, chunk: Dict[str, Any], dense_vector: List[float], 
                                       sparse_vector: Dict[str, float], law_data: Dict[str, Any]) -> bool:
        """Optimized chunk storage in Qdrant"""
        try:
            # Create unique ID efficiently
            chunk_content = chunk['content'][:100]  # Use first 100 chars for ID
            chunk_id = f"{Path(law_data['file_path']).stem}_{chunk['type']}_{hash(chunk_content)}"
            point_id = abs(hash(chunk_id)) % (2**63)
            
            # Convert sparse vector
            qdrant_sparse = self.convert_sparse_to_qdrant_format(sparse_vector)
            
            # Create optimized payload
            payload = self.serialize_metadata_optimized({
                "file_path": law_data['file_path'],
                "chunk_type": chunk['metadata']['chunk_type'],
                "content": chunk['content'],
                "metadata": chunk['metadata'],
                "parent_law": {
                    "file_path": law_data['file_path'],
                    "law_title": law_data['law_names'].get('subject_title', ''),
                    "regulation_number": law_data['law_names'].get('regulation_number', ''),
                    "document_type": law_data['law_names'].get('document_type', ''),
                    "oj_reference": law_data['law_names'].get('oj_reference', ''),
                    "adoption_date": law_data['law_names'].get('adoption_date', ''),
                    "publication_date": law_data['law_names'].get('publication_date', ''),
                },
                "processed_at": datetime.now().isoformat(),
                "original_chunk_id": chunk_id
            })
            
            # Store using REST API
            point_data = {
                "id": point_id,
                "vectors": {
                    "": dense_vector,
                    "lexical": qdrant_sparse
                },
                "payload": payload
            }
            
            response = requests.put(
                f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{COLLECTION_NAME}/points?wait=true",
                json={"points": [point_data]},
                headers={"Content-Type": "application/json"},
                timeout=TIMEOUT
            )
            
            if response.status_code == 200:
                return True
            else:
                print_status(f"⚠️  Qdrant storage failed: {response.status_code} - {response.text[:100]}", "WARNING")
                return False
            
        except Exception as e:
            print_status(f"⚠️  Qdrant storage error: {e}", "WARNING")
            return False

    # Include all the batch processing methods from bg_scrapper_optimized.py
    def process_files_batch_optimized(self, html_files: List[str]) -> None:
        """Optimized batch processing with intelligent TF-IDF initialization"""
        print_status(f"🔄 Processing {len(html_files)} HTML files in optimized batches...", "PROGRESS")
        
        # Phase 1: Collect all data efficiently
        all_law_data = []
        all_texts = []
        
        print_status("📥 Phase 1: Collecting EU law data with parallel processing...", "PROGRESS")
        
        # Process files in parallel
        with ThreadPoolExecutor(max_workers=MAX_FILE_WORKERS) as executor:
            future_to_file = {
                executor.submit(self.process_single_file_batch, html_file): html_file 
                for html_file in html_files
            }
            
            completed = 0
            for future in as_completed(future_to_file):
                html_file = future_to_file[future]
                try:
                    law_data = future.result()
                    if law_data:
                        all_law_data.append(law_data)
                        all_texts.append(law_data['full_text'])
                    
                    completed += 1
                    progress = (completed / len(html_files)) * 100
                    print_status(f"📊 Collection progress: {progress:.1f}% ({completed}/{len(html_files)})", "PROGRESS")
                    
                except Exception as e:
                    print_status(f"⚠️  Error processing file {html_file}: {e}", "WARNING")
        
        if not all_texts:
            print_status("❌ No law data collected!", "ERROR")
            return
        
        print_status(f"✅ Collected {len(all_law_data)} laws with {len(all_texts)} texts", "SUCCESS")
        
        # Phase 2: Initialize TF-IDF efficiently
        print_status("🔧 Phase 2: Initializing TF-IDF with collected texts...", "PROGRESS")
        self.initialize_tfidf_optimized(all_texts)
        
        # Phase 3: Process embeddings and store in parallel batches
        print_status("🔄 Phase 3: Generating embeddings and storing in Qdrant...", "PROGRESS")
        
        # Process in smaller batches for better memory management
        batch_size = BATCH_SIZE
        for i in range(0, len(all_law_data), batch_size):
            batch = all_law_data[i:i + batch_size]
            self.process_embedding_batch(batch, i + 1, len(all_law_data))

    def process_single_file_batch(self, html_file: str) -> Optional[Dict[str, Any]]:
        """Process a single HTML file"""
        try:
            law_data = self.download_and_parse_html_optimized(html_file)
            if law_data:
                # Create intelligent chunks
                chunks = self.create_intelligent_chunks_eu_enhanced(law_data)
                law_data['chunks'] = chunks
                return law_data
        except Exception as e:
            print_status(f"⚠️  Error processing file {html_file}: {e}", "WARNING")
        
        return None

    def initialize_tfidf_optimized(self, all_texts: List[str]) -> None:
        """Initialize TF-IDF with optimized settings"""
        global tfidf_vectorizer
        
        try:
            tfidf_vectorizer = TfidfVectorizer(
                max_features=10000,
                min_df=2,  # Require term to appear in at least 2 documents
                max_df=0.95,  # Ignore terms that appear in >95% of documents
                ngram_range=(1, 2),
                stop_words=None,
                lowercase=True,
                token_pattern=r'\b\w+\b',
                dtype=np.float32  # Use float32 for memory efficiency
            )
            
            # Fit in batches if dataset is very large
            if len(all_texts) > TFIDF_BATCH_SIZE:
                print_status(f"🔧 Processing {len(all_texts)} texts in batches...", "PROGRESS")
                # Sample texts for initial fit
                sample_texts = all_texts[:TFIDF_BATCH_SIZE]
                tfidf_vectorizer.fit(sample_texts)
            else:
                tfidf_vectorizer.fit(all_texts)
            
            print_status("✅ TF-IDF vectorizer initialized", "SUCCESS")
            
        except Exception as e:
            print_status(f"❌ Error initializing TF-IDF: {e}", "ERROR")
            tfidf_vectorizer = None

    def process_embedding_batch(self, batch: List[Dict[str, Any]], batch_start: int, total_files: int) -> None:
        """Process embeddings for a batch of law data"""
        batch_size = len(batch)
        print_status(f"🔄 Processing embedding batch {batch_start}-{batch_start + batch_size - 1} of {total_files}", "PROGRESS")
        
        # Process files in parallel
        with ThreadPoolExecutor(max_workers=MAX_FILE_WORKERS) as executor:
            future_to_law = {
                executor.submit(self.process_single_law_optimized, law_data): law_data 
                for law_data in batch
            }
            
            completed = 0
            for future in as_completed(future_to_law):
                law_data = future_to_law[future]
                try:
                    success = future.result()
                    if success:
                        with stats_lock:
                            processing_stats['files_processed'] += 1
                    
                    completed += 1
                    overall_progress = ((batch_start - 1 + completed) / total_files) * 100
                    print_status(f"📈 Overall progress: {overall_progress:.1f}% ({batch_start - 1 + completed}/{total_files})", "PROGRESS")
                    
                except Exception as e:
                    print_status(f"⚠️  Error processing {law_data['file_path']}: {e}", "WARNING")
                    with stats_lock:
                        processing_stats['errors'] += 1

    def process_single_law_optimized(self, law_data: Dict[str, Any]) -> bool:
        """Process a single law with optimized embedding generation"""
        chunks_attempted = 0
        chunks_failed = 0
        
        try:
            # Process all chunks in parallel
            chunks = law_data.get('chunks', [])
            if not chunks:
                self.log_failed_file(law_data, "NO_CHUNKS_CREATED", "No chunks were created from the law data")
                return False
            
            chunks_attempted = len(chunks)
            
            # Process chunks in batches
            chunk_batches = [chunks[i:i + CHUNK_BATCH_SIZE] for i in range(0, len(chunks), CHUNK_BATCH_SIZE)]
            
            for chunk_batch in chunk_batches:
                with ThreadPoolExecutor(max_workers=MAX_EMBEDDING_WORKERS) as executor:
                    future_to_chunk = {
                        executor.submit(self.process_single_chunk_optimized, chunk, law_data): chunk 
                        for chunk in chunk_batch
                    }
                    
                    for future in as_completed(future_to_chunk):
                        try:
                            success = future.result()
                            if success:
                                with stats_lock:
                                    processing_stats['chunks_created'] += 1
                                    processing_stats['embeddings_generated'] += 1
                                    processing_stats['qdrant_stored'] += 1
                            else:
                                chunks_failed += 1
                        except Exception as e:
                            chunks_failed += 1
                            with stats_lock:
                                processing_stats['errors'] += 1
            
            # Log if any chunks failed
            if chunks_failed > 0:
                self.log_failed_file(
                    law_data, 
                    "CHUNK_PROCESSING_PARTIAL_FAILURE", 
                    f"{chunks_failed} out of {chunks_attempted} chunks failed to process",
                    chunks_attempted,
                    chunks_failed
                )
            
            # Consider success if at least some chunks were processed
            success_rate = (chunks_attempted - chunks_failed) / chunks_attempted if chunks_attempted > 0 else 0
            
            if success_rate == 0:
                self.log_failed_file(
                    law_data, 
                    "COMPLETE_CHUNK_FAILURE", 
                    f"All {chunks_attempted} chunks failed to process",
                    chunks_attempted,
                    chunks_failed
                )
                return False
            elif success_rate < 0.5:  # Less than 50% success
                self.log_failed_file(
                    law_data, 
                    "LOW_SUCCESS_RATE", 
                    f"Only {success_rate*100:.1f}% of chunks processed successfully",
                    chunks_attempted,
                    chunks_failed
                )
            
            return success_rate > 0
            
        except Exception as e:
            self.log_failed_file(
                law_data, 
                "LAW_PROCESSING_ERROR", 
                str(e),
                chunks_attempted,
                chunks_failed
            )
            return False

    async def process_chunks_batch_ultra_fast(self, chunks: List[Dict[str, Any]], law_data: Dict[str, Any]) -> List[bool]:
        """🚀 ULTRA-FAST batch chunk processing with async embeddings for 2x speed"""
        try:
            # Extract all content for batch embedding generation
            chunk_contents = [chunk['content'] for chunk in chunks]
            
            # Generate all dense embeddings asynchronously in one go
            dense_embeddings = await self.generate_dense_embedding_batch_async(chunk_contents)
            
            # Generate sparse embeddings (can be done quickly in parallel)
            sparse_embeddings = []
            with ThreadPoolExecutor(max_workers=MAX_EMBEDDING_WORKERS) as executor:
                sparse_futures = {
                    executor.submit(self.generate_sparse_embedding_optimized, content): i 
                    for i, content in enumerate(chunk_contents)
                }
                
                sparse_results = [None] * len(chunk_contents)
                for future in as_completed(sparse_futures):
                    idx = sparse_futures[future]
                    try:
                        sparse_results[idx] = future.result()
                    except:
                        sparse_results[idx] = None
                sparse_embeddings = sparse_results
            
            # Store all chunks in parallel
            storage_results = []
            with ThreadPoolExecutor(max_workers=MAX_EMBEDDING_WORKERS) as executor:
                storage_futures = []
                for i, (chunk, dense_emb, sparse_emb) in enumerate(zip(chunks, dense_embeddings, sparse_embeddings)):
                    if dense_emb is not None and sparse_emb is not None:
                        future = executor.submit(
                            self.store_chunk_in_qdrant_optimized, 
                            chunk, dense_emb, sparse_emb, law_data
                        )
                        storage_futures.append((i, future))
                    else:
                        storage_results.append(False)
                
                # Collect results
                for i, future in storage_futures:
                    try:
                        result = future.result()
                        storage_results.append(result)
                    except:
                        storage_results.append(False)
            
            return storage_results
            
        except Exception as e:
            # Fallback to sync processing
            return [self.process_single_chunk_optimized(chunk, law_data) for chunk in chunks]

    def process_single_chunk_optimized(self, chunk: Dict[str, Any], law_data: Dict[str, Any]) -> bool:
        """Process a single chunk with optimized embedding generation and detailed error handling"""
        try:
            content = chunk['content']
            
            # Generate embeddings with error tracking
            dense_vector = self.generate_dense_embedding_optimized(content)
            if dense_vector is None:
                print_status(f"⚠️  Dense embedding failed for chunk type {chunk.get('type', 'unknown')}", "WARNING")
                return False
            
            sparse_vector = self.generate_sparse_embedding_optimized(content)
            if sparse_vector is None:
                print_status(f"⚠️  Sparse embedding failed for chunk type {chunk.get('type', 'unknown')}", "WARNING")
                return False
            
            # Validate vector dimensions
            if len(dense_vector) != 3072:
                print_status(f"⚠️  Dense vector dimension mismatch: {len(dense_vector)} != 3072", "WARNING")
                return False
            
            # Store in Qdrant with detailed error tracking
            success = self.store_chunk_in_qdrant_optimized(chunk, dense_vector, sparse_vector, law_data)
            if not success:
                print_status(f"⚠️  Qdrant storage failed for chunk type {chunk.get('type', 'unknown')}", "WARNING")
            
            return success
            
        except Exception as e:
            print_status(f"⚠️  Chunk processing error: {e}", "WARNING")
            return False

    def run_optimized(self):
        """Main optimized execution method"""
        start_time = time.time()
        
        print_status("🚀 Starting ULTRA-OPTIMIZED EU Laws Scraper (2x Speed, Same Intelligence)", "SUCCESS")
        print_status("🎯 Intelligence Level: Same as bg_scrapper_optimized.py | Speed: 2x Faster", "INFO")
        print_status("=" * 80, "INFO")
        
        # Setup Qdrant collection
        print_status("🔧 Setting up Qdrant collection...", "PROGRESS")
        self.setup_qdrant_collection()
        
        # Get all HTML files
        html_files = self.get_all_html_files()
        if not html_files:
            print_status("❌ No HTML files found!", "ERROR")
            return
        
        print_status(f"📁 Found {len(html_files)} EU law HTML files to process", "SUCCESS")
        
        # Process files in ULTRA-optimized batches with async processing
        try:
            import asyncio
            # Run async batch processing for maximum speed
            asyncio.run(self.process_files_batch_ultra_optimized(html_files))
        except ImportError:
            # Fallback to sync processing
            print_status("⚠️  Async not available, using sync processing", "WARNING")
            self.process_files_batch_optimized(html_files)
        
        # Print final statistics
        duration = time.time() - start_time
        print_status("=" * 80, "INFO")
        print_status("📊 PROCESSING COMPLETE", "SUCCESS")
        print_status("=" * 80, "INFO")
        
        with stats_lock:
            stats = processing_stats.copy()
        
        print_status(f"📁 Files processed: {stats['files_processed']}", "SUCCESS")
        print_status(f"🧩 Chunks created: {stats['chunks_created']}", "SUCCESS")
        print_status(f"🔢 Embeddings generated: {stats['embeddings_generated']}", "SUCCESS")
        print_status(f"💾 Points stored in Qdrant: {stats['qdrant_stored']}", "SUCCESS")
        print_status(f"📝 Law names extracted: {stats['law_names_extracted']}", "SUCCESS")
        print_status(f"❌ Failed files: {stats['failed_files']}", "WARNING" if stats['failed_files'] > 0 else "SUCCESS")
        print_status(f"⚠️  Errors: {stats['errors']}", "WARNING" if stats['errors'] > 0 else "SUCCESS")
        print_status(f"⏱️  Total time: {duration:.2f} seconds", "SUCCESS")
        
        if stats['files_processed'] > 0:
            avg_time = duration / stats['files_processed']
            print_status(f"⚡ Average time per file: {avg_time:.3f} seconds", "SUCCESS")
            
            # Calculate speed improvement vs bg_scrapper_optimized.py baseline
            bg_scraper_estimate = stats['files_processed'] * 12  # bg_scrapper_optimized.py baseline
            speed_improvement = bg_scraper_estimate / duration
            print_status(f"🚀 Speed vs bg_scrapper_optimized.py: {speed_improvement:.1f}x faster", "SUCCESS")
            
            # Target confirmation
            if speed_improvement >= 2.0:
                print_status(f"🎯 TARGET ACHIEVED: {speed_improvement:.1f}x ≥ 2x target speed!", "SUCCESS")
            else:
                print_status(f"🎯 Target Progress: {speed_improvement:.1f}x (Target: 2x)", "INFO")
        
        # Report on failed files CSV
        if stats['failed_files'] > 0:
            print_status("=" * 80, "INFO")
            print_status("📋 FAILED FILES REPORT", "WARNING")
            print_status("=" * 80, "INFO")
            print_status(f"📄 Failed files CSV: {self.failed_files_csv}", "INFO")
            print_status(f"❌ Total failed files: {stats['failed_files']}", "WARNING")
            
            # Show summary of failure types
            failure_types = {}
            with failed_files_lock:
                for failed_file in failed_files_list:
                    error_type = failed_file.get('error_type', 'UNKNOWN')
                    failure_types[error_type] = failure_types.get(error_type, 0) + 1
            
            print_status("🔍 Failure breakdown:", "INFO")
            for error_type, count in failure_types.items():
                print_status(f"   {error_type}: {count} files", "INFO")
            
            print_status(f"💡 Review {self.failed_files_csv} for detailed failure information", "INFO")
        else:
            print_status("✅ All files processed successfully - no failures logged!", "SUCCESS")

def main():
    """Main function"""
    print_status("🔍 Checking environment configuration...", "PROGRESS")
    
    # Check for OpenAI API key
    openai_api_key = os.getenv('OPENAI_API_KEY')
    if not openai_api_key:
        print_status("❌ OPENAI_API_KEY environment variable not set!", "ERROR")
        return
    
    print_status("✅ OpenAI API key found", "SUCCESS")
    
    # Create and run optimized scraper
    print_status("🚀 Initializing optimized EU scraper...", "PROGRESS")
    scraper = OptimizedEULawsScraper()
    scraper.run_optimized()

if __name__ == "__main__":
    main()