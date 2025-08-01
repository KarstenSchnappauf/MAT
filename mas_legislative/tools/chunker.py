from typing import List, Dict
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import *
import tiktoken

enc = tiktoken.get_encoding("cl100k_base")

def count_tokens(text:str) -> int:
    return len(enc.encode(text))

def chunk_text(text:str) -> List[Dict]:
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks = []
    buffer = []
    token_count = 0
    idx = 0
    for para in paragraphs:
        ptokens = count_tokens(para)
        if token_count + ptokens > MAX_CHUNK_TOKENS:
            chunk_text = "\n".join(buffer)
            chunks.append({"id": f"chunk_{idx}", "text": chunk_text})
            idx += 1
            # overlap last CHUNK_OVERLAP tokens
            overlap_tokens = enc.encode(chunk_text)[-CHUNK_OVERLAP:]
            buffer = [enc.decode(overlap_tokens), para]
            token_count = count_tokens(buffer[0]) + ptokens
        else:
            buffer.append(para)
            token_count += ptokens
    if buffer:
        chunks.append({"id": f"chunk_{idx}", "text": "\n".join(buffer)})
    return chunks
