"""
Generic Chunker

Splits text into manageable chunks for RAG indexing.
"""

import hashlib
import uuid
import re
from typing import List, Dict, Optional, Any
from datetime import datetime
import logging

try:
    import tiktoken
except ImportError:
    tiktoken = None

logger = logging.getLogger(__name__)

class GenericChunker:
    """
    Splits text into chunks based on sentence boundaries and token counts.
    """
    
    def __init__(
        self,
        chunk_size: int = 500,
        chunk_overlap: int = 50,
        model_name: str = "gpt-3.5-turbo"
    ):
        """
        Initialize the chunker.
        
        Args:
            chunk_size: Target tokens per chunk
            chunk_overlap: Overlap tokens between chunks
            model_name: Model name for tokenizer
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.model_name = model_name
        self.tokenizer = None
        
        if tiktoken:
            try:
                self.tokenizer = tiktoken.encoding_for_model(model_name)
            except:
                self.tokenizer = tiktoken.get_encoding("cl100k_base")
        else:
            logger.warning("tiktoken not found, using character estimation")

    def count_tokens(self, text: str) -> int:
        """Count tokens in text."""
        if not text:
            return 0
        if self.tokenizer:
            return len(self.tokenizer.encode(text))
        else:
            # Rough estimation: 4 chars per token
            return len(text) // 4

    def chunk_text(self, text: str) -> List[str]:
        """
        Split text into chunks.
        
        Simple sentence-based splitting with overlap.
        """
        if not text:
            return []

        # Split into sentences (simple regex)
        # Look for [.!?] followed by space and capital letter or newline
        sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])|(?<=[.!?])\s*\n\s*', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        chunks = []
        current_chunk = []
        current_tokens = 0
        
        for sentence in sentences:
            sentence_tokens = self.count_tokens(sentence)
            
            if current_tokens + sentence_tokens > self.chunk_size:
                # Save current chunk
                if current_chunk:
                    chunks.append(" ".join(current_chunk))
                
                # Start new chunk with overlap
                # Keep last few sentences that fit in overlap
                overlap_tokens = 0
                overlap_sentences = []
                for s in reversed(current_chunk):
                    s_tok = self.count_tokens(s)
                    if overlap_tokens + s_tok <= self.chunk_overlap:
                        overlap_sentences.insert(0, s)
                        overlap_tokens += s_tok
                    else:
                        break
                
                current_chunk = overlap_sentences
                current_tokens = overlap_tokens
            
            current_chunk.append(sentence)
            current_tokens += sentence_tokens
        
        # Add last chunk
        if current_chunk:
            chunks.append(" ".join(current_chunk))
        
        # Fallback if no sentences detected (e.g. code or messy text)
        if not chunks and text:
            # Just character split
            char_size = self.chunk_size * 4
            char_overlap = self.chunk_overlap * 4
            for i in range(0, len(text), char_size - char_overlap):
                chunks.append(text[i:i + char_size])
                
        return chunks

    def extract_metadata(self, text: str, filename: str) -> Dict[str, Any]:
        """
        Extract basic metadata from text and filename.
        """
        metadata = {
            "source": filename,
            "processed_date": datetime.now().isoformat()
        }
        
        # Extract dates from filename (YYYY-MM-DD or YYYYMMDD)
        date_match = re.search(r'\d{4}[-_]\d{2}[-_]\d{2}', filename)
        if date_match:
            metadata["date"] = date_match.group(0)
        else:
            date_match_compact = re.search(r'\d{8}', filename)
            if date_match_compact:
                s = date_match_compact.group(0)
                metadata["date"] = f"{s[:4]}-{s[4:6]}-{s[6:]}"

        return metadata

    def chunk_document(
        self,
        text: str,
        filename: str,
        extract_metadata: bool = True
    ) -> List[Dict]:
        """
        Chunk a document and return list of dicts with metadata.
        """
        text_chunks = self.chunk_text(text)
        doc_metadata = self.extract_metadata(text, filename) if extract_metadata else {}
        
        results = []
        doc_hash = hashlib.md5(text.encode('utf-8')).hexdigest()
        
        for i, chunk_text in enumerate(text_chunks):
            # Create content hash
            content_hash = hashlib.md5(chunk_text.encode('utf-8')).hexdigest()
            
            # Create stable chunk ID
            chunk_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{filename}-{i}-{content_hash}"))
            
            chunk_record = {
                "id": chunk_id,
                "text": chunk_text,
                "source_file": filename,
                "chunk_index": i,
                "total_chunks": len(text_chunks),
                "chunk_hash": chunk_id,
                "content_hash": content_hash,
                "char_count": len(chunk_text),
                "word_count": len(chunk_text.split()),
                "token_count": self.count_tokens(chunk_text),
                "processing_date": datetime.now().isoformat(),
                "filename": filename,
                "document_type": getattr(self, 'doc_type', 'document'),
                "metadata": doc_metadata
            }
            results.append(chunk_record)
            
        return results

    def chunk_file(self, file_path: str) -> List[Dict]:
        """Read and chunk a file from disk."""
        path = Path(file_path)
        if not path.exists():
            logger.error(f"File not found: {file_path}")
            return []
            
        try:
            text = ""
            if path.suffix.lower() == '.pdf':
                try:
                    import pdfplumber
                    with pdfplumber.open(path) as pdf:
                        for page in pdf.pages:
                            text += (page.extract_text() or "") + "\n"
                except ImportError:
                    logger.error("pdfplumber not installed")
                    return []
            elif path.suffix.lower() == '.docx':
                try:
                    from docx import Document
                    doc = Document(path)
                    text = "\n".join([p.text for p in doc.paragraphs])
                except ImportError:
                    logger.error("python-docx not installed")
                    return []
            else:
                # Assume text
                with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                    text = f.read()
            
            return self.chunk_document(text, path.name)
            
        except Exception as e:
            logger.error(f"Error processing file {file_path}: {e}")
            return []

# Alias for backward compatibility
DocumentChunker = GenericChunker
