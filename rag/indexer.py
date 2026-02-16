"""
Document Indexer for RAG Applications

Provides fast chunk-level indexing and retrieval with keyword search using SQLite.
"""

import json
import logging
import sqlite3
import sys
from pathlib import Path
from typing import List, Dict, Optional, Any
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)


@dataclass
class ChunkRecord:
    """Represents a document chunk with metadata."""
    id: str
    text: str
    source_file: str
    chunk_index: int
    total_chunks: int
    chunk_hash: str
    content_hash: str
    char_count: int
    word_count: int
    token_count: int
    processing_date: str
    # Generic metadata fields
    filename: str = ""
    date: str = ""
    document_type: str = "document"
    # Additional metadata (stored as dict in JSON, flattened for dataclass)
    metadata: str = "{}"  # JSON string for flexible metadata
    # Search metadata - not stored in DB, calculated at runtime
    relevance_score: float = 0.0


class DocumentIndexer:
    """
    Document indexer for fast chunk-level search and retrieval using SQLite.
    
    Provides persistent storage and efficient keyword-based search 
    without loading the entire index into memory.
    """
    
    def __init__(self, index_path: Optional[Path] = None):
        """
        Initialize the SQLite indexer.
        
        Args:
            index_path: Path to SQLite DB file (default: document_chunks/index.db)
        """
        if index_path is None:
            # Import BASE_DIR from backend config to ensure persistent storage location
            # Add parent to path for config import if needed
            sys.path.insert(0, str(Path(__file__).parent.parent))
            from backend_core.config import BASE_DIR
            
            # Save index in data/document_chunks so it's with other persistent data
            # Changed extension to .db for SQLite
            index_path = BASE_DIR / "data" / "document_chunks" / "index.db"
        
        self.index_path = Path(index_path)
        
        # Create directory if it doesn't exist
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        
        self._init_db()
        
        # Check if we need to migrate from JSONL
        self._check_migration()

    def _get_connection(self):
        """Get a configured SQLite connection with performance pragmas."""
        conn = sqlite3.connect(self.index_path)
        conn.row_factory = sqlite3.Row  # Access columns by name
        # Reduce I/O and improve write throughput (safe for single-process use)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=-64000")  # 64MB cache
        return conn

    def _init_db(self):
        """Initialize database schema."""
        try:
            with self._get_connection() as conn:
                # Main chunks table
                conn.execute("""
                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    text TEXT,
                    source_file TEXT,
                    chunk_index INTEGER,
                    total_chunks INTEGER,
                    chunk_hash TEXT,
                    content_hash TEXT,
                    char_count INTEGER,
                    word_count INTEGER,
                    token_count INTEGER,
                    processing_date TEXT,
                    filename TEXT,
                    date TEXT,
                    document_type TEXT,
                    metadata TEXT
                )
                """)
                
                # Indices for fast lookups and filtering
                conn.execute("CREATE INDEX IF NOT EXISTS idx_source_file ON chunks(source_file)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_document_type ON chunks(document_type)")
        except Exception as e:
            logger.error(f"Failed to initialize database: {e}")
            raise

    def _check_migration(self):
        """Migrate from old JSONL if it exists and DB is empty."""
        jsonl_path = self.index_path.with_name("index.jsonl")
        
        # Check if DB is empty
        is_empty = True
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("SELECT count(*) FROM chunks")
                if cursor.fetchone()[0] > 0:
                    is_empty = False
        except:
            pass # DB might not exist yet

        if is_empty and jsonl_path.exists():
            logger.info(f"Migrating existing index from {jsonl_path} to SQLite...")
            try:
                chunks_to_add = []
                with open(jsonl_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        try:
                            chunk_dict = json.loads(line)
                            chunks_to_add.append(chunk_dict)
                            # Batch insert every 1000 to avoid memory spikes
                            if len(chunks_to_add) >= 1000:
                                self.add_chunks(chunks_to_add)
                                chunks_to_add = []
                        except:
                            continue
                
                if chunks_to_add:
                    self.add_chunks(chunks_to_add)
                
                logger.info("Migration complete.")
                # Optional: Rename old file to .bak?
                jsonl_path.rename(jsonl_path.with_suffix(".jsonl.bak"))
            except Exception as e:
                logger.error(f"Migration failed: {e}")

    def add_chunks(self, chunks: List[Dict]) -> int:
        """
        Add chunks to the index using batched executemany for lower memory and faster writes.
        """
        if not chunks:
            return 0

        fields = (
            "id", "text", "source_file", "chunk_index", "total_chunks", "chunk_hash",
            "content_hash", "char_count", "word_count", "token_count", "processing_date",
            "filename", "date", "document_type", "metadata"
        )
        placeholders = ", ".join(["?"] * len(fields))
        sql = f"INSERT OR REPLACE INTO chunks ({', '.join(fields)}) VALUES ({placeholders})"

        batch_size = 500  # Balance memory vs round-trips
        added = 0
        try:
            with self._get_connection() as conn:
                for i in range(0, len(chunks), batch_size):
                    batch = chunks[i:i + batch_size]
                    rows = []
                    for chunk_dict in batch:
                        try:
                            meta = chunk_dict.get("metadata", {})
                            metadata_str = json.dumps(meta) if isinstance(meta, dict) else str(meta)
                            rows.append((
                                chunk_dict.get("id"),
                                chunk_dict.get("text", ""),
                                chunk_dict.get("source_file", ""),
                                chunk_dict.get("chunk_index", 0),
                                chunk_dict.get("total_chunks", 0),
                                chunk_dict.get("chunk_hash", ""),
                                chunk_dict.get("content_hash", ""),
                                chunk_dict.get("char_count", 0),
                                chunk_dict.get("word_count", 0),
                                chunk_dict.get("token_count", 0),
                                chunk_dict.get("processing_date", ""),
                                chunk_dict.get("filename", ""),
                                chunk_dict.get("date", ""),
                                chunk_dict.get("document_type", "document"),
                                metadata_str,
                            ))
                        except Exception as e:
                            logger.warning(f"Skipping invalid chunk: {e}")
                            continue
                    if rows:
                        conn.executemany(sql, rows)
                        added += len(rows)
                conn.commit()
        except Exception as e:
            logger.error(f"Batch add failed: {e}")
        return added
    
    def remove_by_file(self, filename: str) -> int:
        """Remove all chunks from a specific file."""
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("DELETE FROM chunks WHERE source_file = ?", (filename,))
                removed = cursor.rowcount
            
            if removed > 0:
                logger.info(f"Removed {removed} chunks from {filename}")
            return removed
        except Exception as e:
            logger.error(f"Remove failed: {e}")
            return 0
    
    def search(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict] = None
    ) -> List[ChunkRecord]:
        """
        Search using SQL and simple scoring.
        """
        query_lower = query.lower()
        query_terms = set(query_lower.split())
        
        # Construct Base Query
        sql = "SELECT * FROM chunks"
        params = []
        where_clauses = []
        
        # 1. Apply Filters (Hard Constraints)
        if filters:
            for key, value in filters.items():
                if key in ['document_type', 'filename']:
                    if isinstance(value, list):
                        if not value:
                            continue
                        placeholders = ",".join(["?"] * len(value))
                        where_clauses.append(f"{key} IN ({placeholders})")
                        params.extend(value)
                    else:
                        where_clauses.append(f"{key} = ?")
                        params.append(value)
                elif key == 'source_file':
                    # Match flexibly: index may store "library/foo.txt" while Library sends "foo.txt"
                    if isinstance(value, list):
                        if not value:
                            continue
                        parts = []
                        for f in value:
                            f = f.strip() if f else ""
                            if not f:
                                continue
                            parts.append("(source_file = ? OR source_file LIKE ? OR source_file LIKE ?)")
                            params.extend([f, "%/" + f, "%\\" + f])
                        if parts:
                            where_clauses.append("(" + " OR ".join(parts) + ")")
                    else:
                        v = (value or "").strip() if isinstance(value, str) else str(value or "")
                        if v:
                            where_clauses.append("(source_file = ? OR source_file LIKE ? OR source_file LIKE ?)")
                            params.extend([v, "%/" + v, "%\\" + v])
        
        if where_clauses and params:
            sql += " WHERE " + " AND ".join(where_clauses)
        # Cap rows fetched to limit memory; we only need top_k after scoring
        search_cap = 3000
        sql += f" LIMIT {search_cap}"
        
        scored_chunks = []
        
        try:
            with self._get_connection() as conn:
                cursor = conn.execute(sql, params)
                
                # Iterate and score (Client-side scoring for flexibility matching old logic)
                for row in cursor:
                    text_lower = row['text'].lower() if row['text'] else ""
                    
                    # Exact phrase match
                    if query_lower in text_lower:
                        score = 100.0
                    else:
                        score = 0.0
                        for term in query_terms:
                            if term in text_lower:
                                count = text_lower.count(term)
                                score += count * 10
                        
                    if score > 0:
                        # Convert Row to ChunkRecord
                        chunk = ChunkRecord(
                            id=row['id'],
                            text=row['text'],
                            source_file=row['source_file'],
                            chunk_index=row['chunk_index'],
                            total_chunks=row['total_chunks'],
                            chunk_hash=row['chunk_hash'],
                            content_hash=row['content_hash'],
                            char_count=row['char_count'],
                            word_count=row['word_count'],
                            token_count=row['token_count'],
                            processing_date=row['processing_date'],
                            filename=row['filename'],
                            date=row['date'],
                            document_type=row['document_type'],
                            metadata=row['metadata'],
                            relevance_score=score
                        )
                        scored_chunks.append(chunk)

            # Sort and return top_k
            scored_chunks.sort(key=lambda x: x.relevance_score, reverse=True)
            return scored_chunks[:top_k]
            
        except Exception as e:
            logger.error(f"Search failed: {e}")
            return []

    def get_by_file(self, filename: str) -> List[ChunkRecord]:
        """Get all chunks from a specific file."""
        chunks = []
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("SELECT * FROM chunks WHERE source_file = ?", (filename,))
                for row in cursor:
                    chunk = ChunkRecord(
                        id=row['id'],
                        text=row['text'],
                        source_file=row['source_file'],
                        chunk_index=row['chunk_index'],
                        total_chunks=row['total_chunks'],
                        chunk_hash=row['chunk_hash'],
                        content_hash=row['content_hash'],
                        char_count=row['char_count'],
                        word_count=row['word_count'],
                        token_count=row['token_count'],
                        processing_date=row['processing_date'],
                        filename=row['filename'],
                        date=row['date'],
                        document_type=row['document_type'],
                        metadata=row['metadata']
                    )
                    chunks.append(chunk)
        except Exception as e:
            logger.error(f"Get by file failed: {e}")
        return chunks
    
    def save(self) -> None:
        """No-op for SQLite as data is saved immediately on write."""
        pass
    
    def load(self) -> None:
        """No-op for SQLite as data is queried on demand."""
        pass
    
    def rebuild(self, chunks: List[Dict]) -> None:
        """Rebuild the entire index from scratch."""
        try:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM chunks") # Truncate
            
            # Re-add all chunks
            if chunks:
                self.add_chunks(chunks)
                
            logger.info(f"Rebuilt index with {len(chunks)} chunks")
        except Exception as e:
            logger.error(f"Rebuild failed: {e}")
    
    def get_all_chunks_metadata(self) -> List[Dict]:
        """
        Get lightweight metadata for all chunks (id, text) for embedding generation.
        Returns list of dicts: {'id': str, 'text': str}
        """
        results = []
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("SELECT id, text FROM chunks ORDER BY id")
                for row in cursor:
                    results.append({'id': row['id'], 'text': row['text']})
        except Exception as e:
            logger.error(f"Failed to get all chunks metadata: {e}")
        return results

    def get_chunk_ids_ordered(self) -> List[str]:
        """Lightweight: return ordered list of chunk IDs only (for cache sync check)."""
        ids = []
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("SELECT id FROM chunks ORDER BY id")
                for row in cursor:
                    ids.append(row['id'])
        except Exception as e:
            logger.error(f"Failed to get chunk IDs: {e}")
        return ids

    def get_indexed_source_files(self) -> set:
        """Return set of source_file names that have chunks in the index (for sync ghost pruning)."""
        names = set()
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("SELECT DISTINCT source_file FROM chunks")
                for row in cursor:
                    if row['source_file']:
                        names.add(row['source_file'])
        except Exception as e:
            logger.error(f"Failed to get indexed source files: {e}")
        return names

    def get_all_chunks_metadata_batched(self, batch_size: int = 256):
        """
        Yield batches of {id, text} for embedding generation without loading all into memory.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("SELECT id, text FROM chunks ORDER BY id")
                batch = []
                for row in cursor:
                    batch.append({'id': row['id'], 'text': row['text']})
                    if len(batch) >= batch_size:
                        yield batch
                        batch = []
                if batch:
                    yield batch
        except Exception as e:
            logger.error(f"Failed to get chunks metadata (batched): {e}")

    def get_chunks_by_ids(self, ids: List[str]) -> List[ChunkRecord]:
        """Fetch full chunk records for a list of IDs."""
        if not ids:
            return []
            
        chunks = []
        try:
            with self._get_connection() as conn:
                # SQLite has limits on number of host parameters, batch if needed
                # For typical top_k (10-20), this is fine.
                placeholders = ",".join(["?"] * len(ids))
                sql = f"SELECT * FROM chunks WHERE id IN ({placeholders})"
                cursor = conn.execute(sql, ids)
                
                # We need to return them in the order requested if possible, 
                # or just return map. The retriever will sort them by score anyway.
                results_map = {}
                for row in cursor:
                     chunk = ChunkRecord(
                        id=row['id'],
                        text=row['text'],
                        source_file=row['source_file'],
                        chunk_index=row['chunk_index'],
                        total_chunks=row['total_chunks'],
                        chunk_hash=row['chunk_hash'],
                        content_hash=row['content_hash'],
                        char_count=row['char_count'],
                        word_count=row['word_count'],
                        token_count=row['token_count'],
                        processing_date=row['processing_date'],
                        filename=row['filename'],
                        date=row['date'],
                        document_type=row['document_type'],
                        metadata=row['metadata']
                    )
                     results_map[chunk.id] = chunk
                
                # integrity check
                for i in ids:
                    if i in results_map:
                        chunks.append(results_map[i])
                        
        except Exception as e:
            logger.error(f"Batch get by ids failed: {e}")
        return chunks

    def stats(self) -> Dict:
        """Get index statistics."""
        stats = {
            "total_chunks": 0,
            "total_words": 0,
            "unique_files": 0,
            "total_disk_files": 0,
            "document_types": {},
            "index_path": str(self.index_path),
            "index_size_mb": 0
        }
        
        try:
            if self.index_path.exists():
                stats["index_size_mb"] = self.index_path.stat().st_size / (1024 * 1024)
                
            with self._get_connection() as conn:
                # Count total chunks
                cursor = conn.execute("SELECT count(*) FROM chunks")
                row = cursor.fetchone()
                if row:
                    stats["total_chunks"] = row[0]
                
                # Sum words
                cursor = conn.execute("SELECT sum(word_count) FROM chunks")
                row = cursor.fetchone()
                if row and row[0]:
                    stats["total_words"] = row[0]
                
                # Count unique files
                cursor = conn.execute("SELECT count(distinct source_file) FROM chunks")
                row = cursor.fetchone()
                if row:
                    stats["unique_files"] = row[0]
                
                # Document Types breakdown
                cursor = conn.execute("SELECT document_type, count(*) as cnt FROM chunks GROUP BY document_type")
                for row in cursor:
                    doc_type = row['document_type'] if row['document_type'] else "Unknown"
                    stats["document_types"][doc_type] = row['cnt']
                    
            # Count disk files
            try:
                # Import BASE_DIR slightly hacky but needed to find library path
                # Ideally pass this in query or constructor
                sys.path.insert(0, str(Path(__file__).parent.parent))
                from backend_core.config import BASE_DIR
                stats["total_disk_files"] = len(list(BASE_DIR.joinpath('library').rglob('*')))
            except:
                pass
                
        except Exception as e:
            logger.error(f"Stats failed: {e}")
            
        return stats
