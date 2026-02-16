"""
Hybrid Retriever for RAG Applications

Combines keyword search with optional semantic search for better retrieval.
Updated to work with SQLite-based Indexer.
"""

import logging
import json
import time
import numpy as np
from typing import List, Dict, Optional, Any
from .indexer import DocumentIndexer, ChunkRecord
from pathlib import Path

logger = logging.getLogger(__name__)

# Try to import sentence transformers for semantic search
try:
    from sentence_transformers import SentenceTransformer
    SEMANTIC_SEARCH_AVAILABLE = True
except ImportError:
    SEMANTIC_SEARCH_AVAILABLE = False
    logger.info("sentence-transformers not available - semantic search disabled")


class HybridRetriever:
    """
    Hybrid retrieval combining keyword and semantic search.
    
    Falls back to keyword-only search if semantic search is unavailable.
    """
    
    def __init__(
        self,
        indexer: DocumentIndexer,
        use_semantic: bool = True,
        semantic_model: str = "all-MiniLM-L6-v2",
        cache_path: Optional[Path] = None
    ):
        """
        Initialize the retriever.
        
        Args:
            indexer: Document indexer instance
            use_semantic: Whether to use semantic search (requires sentence-transformers)
            semantic_model: Name of sentence-transformers model
            cache_path: Path to embedding cache file
        """
        self.indexer = indexer
        self.use_semantic = use_semantic and SEMANTIC_SEARCH_AVAILABLE
        self.semantic_model = semantic_model
        
        if cache_path is None:
            # Default cache alongside index
            self.cache_path = self.indexer.index_path.parent / "index_embeddings.npy"
        else:
            self.cache_path = Path(cache_path)
            
        # Metadata cache for IDs (to align embeddings with chunks)
        self.ids_cache_path = self.cache_path.with_name("index_ids.json")
        
        # Initialize semantic search if available
        self.model = None
        self.embeddings = None
        self.chunk_ids: List[str] = [] # List of Chunk IDs corresponding to embeddings
        self.is_ready = not self.use_semantic # If no semantic wanted, we are ready immediately
        
        if not self.use_semantic:
            logger.info("Using keyword-only search")

    def initialize(self):
        """Perform actual loading of model and embeddings (lazy load)."""
        if not self.use_semantic or self.is_ready:
            return

        try:
            start_time = time.time()
            
            logger.info(f"Loading semantic model: {self.semantic_model}")
            self.model = SentenceTransformer(self.semantic_model)
            
            # Fetch current chunk IDs only (lightweight) to verify sync
            current_ids = self.indexer.get_chunk_ids_ordered()
            
            # Try to load from cache
            cache_valid = False
            if self.cache_path.exists() and self.ids_cache_path.exists():
                try:
                    logger.info(f"Loading embeddings from cache: {self.cache_path}")
                    self.embeddings = np.load(self.cache_path)
                    
                    with open(self.ids_cache_path, 'r') as f:
                        self.chunk_ids = json.load(f)
                    
                    # Verify sync
                    if len(self.embeddings) == len(self.chunk_ids):
                        if self.chunk_ids == current_ids:
                            cache_valid = True
                        else:
                            logger.info("Cache ID mismatch (index changed), rebuilding embeddings...")
                    else:
                        logger.info(f"Cache size mismatch ({len(self.embeddings)} vs {len(current_ids)}), rebuilding...")
                except Exception as e:
                    logger.warning(f"Failed to load cache: {e}")
            
            if not cache_valid:
                logger.info("Building embeddings for all chunks (batched)...")
                self.rebuild_embeddings()
                
            self.is_ready = True
            logger.info(f"Semantic search enabled (init took {time.time() - start_time:.2f}s)")
        except Exception as e:
            logger.warning(f"Failed to initialize semantic model: {e}")
            # Fallback to keyword only prevents crash
            self.use_semantic = False
            self.is_ready = True

    def save_cache(self):
        """Save current embeddings and IDs to disk."""
        if self.embeddings is not None and self.chunk_ids:
            try:
                np.save(self.cache_path, self.embeddings)
                with open(self.ids_cache_path, 'w') as f:
                    json.dump(self.chunk_ids, f)
                logger.info(f"Saved embeddings to {self.cache_path}")
            except Exception as e:
                logger.error(f"Error saving embedding cache: {e}")
    
    def rebuild_embeddings(self):
        """Rebuild embeddings after index changes (batched to limit memory)."""
        self.chunk_ids = []
        embedding_arrays = []
        batch_size = 128
        
        # Iterate over all chunks from indexer without loading all into RAM
        for batch in self.indexer.get_all_chunks_metadata_batched(batch_size=batch_size):
            ids_batch = [c['id'] for c in batch]
            texts_batch = [c['text'] for c in batch]
            self.chunk_ids.extend(ids_batch)
            
            if texts_batch:
                batch_emb = self.model.encode(texts_batch, show_progress_bar=False)
                embedding_arrays.append(batch_emb)
                
        if embedding_arrays:
            self.embeddings = np.vstack(embedding_arrays)
        else:
            self.embeddings = np.empty((0, 384))
            
        self.save_cache()
    
    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict] = None,
        keyword_weight: float = 0.3,
        semantic_weight: float = 0.7
    ) -> List[ChunkRecord]:
        """
        Retrieve relevant chunks using hybrid search.
        """
        # Trigger lazy init if not ready
        if self.use_semantic and not self.is_ready:
            self.initialize()

        # If semantic search not available/ready, use keyword only (indexer handles SQL filtering)
        if not self.use_semantic or self.embeddings is None or len(self.embeddings) == 0:
            return self.indexer.search(query, top_k=top_k, filters=filters)
        
        # 1. Get Keyword Results (Full records from SQLite)
        # We fetch 2x top_k to allow for re-ranking
        keyword_results = self.indexer.search(query, top_k=top_k * 2, filters=filters)
        keyword_scores = {chunk.id: chunk.relevance_score for chunk in keyword_results}
        
        # 2. Get Semantic Scores (Just IDs and scores)
        # This uses the numpy cache
        semantic_scores_map = self._semantic_search_scores(query, top_k=top_k * 4) # Fetch more candidates
        
        # 3. Combine Scores
        all_chunk_ids = set(keyword_scores.keys()) | set(semantic_scores_map.keys())
        combined_scores = {}
        
        max_keyword = max(keyword_scores.values()) if keyword_scores else 1.0
        if max_keyword == 0: max_keyword = 1.0
        
        max_semantic = max(semantic_scores_map.values()) if semantic_scores_map else 1.0
        if max_semantic == 0: max_semantic = 1.0
        
        relevant_ids = []
        
        for chunk_id in all_chunk_ids:
            kw_score = keyword_scores.get(chunk_id, 0.0) / max_keyword
            sem_score = semantic_scores_map.get(chunk_id, 0.0) / max_semantic
            
            # Normalize and weigh
            final_score = (kw_score * keyword_weight) + (sem_score * semantic_weight)
            combined_scores[chunk_id] = final_score * 100.0 # Scale to 0-100
            relevant_ids.append(chunk_id)

        # Sort by combined score
        relevant_ids.sort(key=lambda x: combined_scores[x], reverse=True)
        top_ids = relevant_ids[:top_k * 2] # Fetch slightly more to verify filters
        
        # 4. Fetch Full Records from DB for the winners
        # Map existing objects we already have
        chunk_map = {c.id: c for c in keyword_results}
        
        # Identify missing ones
        missing_ids = [tid for tid in top_ids if tid not in chunk_map]
        
        if missing_ids:
            fetched_chunks = self.indexer.get_chunks_by_ids(missing_ids)
            for c in fetched_chunks:
                chunk_map[c.id] = c
                
        # 5. Final Filtering
        # Semantic search might return chunks strictly by meaning, ignoring filters if not careful.
        # We must enforce filters on the final set.
        
        allowed_files = None
        allowed_basenames = None
        if filters and "source_file" in filters:
            sf = filters["source_file"]
            allowed_files = set(sf) if isinstance(sf, (list, tuple)) else {sf}
            # Also allow matching by basename if full path differs
            allowed_basenames = {Path(f).name for f in allowed_files if f}

        final_results = []
        for chunk_id in top_ids:
            if chunk_id not in chunk_map:
                continue
            chunk = chunk_map[chunk_id]
            
            # Check Source File Filter
            if allowed_files:
                current_file = chunk.source_file
                current_base = Path(current_file).name
                is_match = (current_file in allowed_files) or (current_base in allowed_basenames)
                
                # Check absolute/relative path mixing
                if not is_match:
                    for af in allowed_files:
                        if af and (current_file.endswith("/" + af) or current_file.endswith("\\" + af)):
                            is_match = True
                            break
                            
                if not is_match:
                    continue

            # Assign score and add
            chunk.relevance_score = combined_scores[chunk_id]
            # Minimum relevance threshold
            if chunk.relevance_score >= 15.0:
                final_results.append(chunk)

        return final_results[:top_k]
    
    def _semantic_search_scores(
        self,
        query: str,
        top_k: int = 20
    ) -> Dict[str, float]:
        """
        Perform semantic search and return dict of {chunk_id: score}.
        Does NOT access DB, only uses embeddings.
        """
        if not self.model or self.embeddings is None or len(self.embeddings) == 0:
            return {}
        
        if len(self.embeddings) != len(self.chunk_ids):
            return {}

        try:
            # Encode query
            query_embedding = self.model.encode([query])[0]
            
            # Dot product (unnormalized) or Cosine Similarity (normalized)
            # SentenceTransformers often normalizes embeddings by default, checking...
            # We'll compute cosine similarity explicitly to be safe.
            
            norm_embeddings = np.linalg.norm(self.embeddings, axis=1)
            norm_query = np.linalg.norm(query_embedding)
            
            if norm_query == 0: return {}
            
            # Avoid divide by zero
            norm_embeddings[norm_embeddings == 0] = 1e-10
            
            similarities = np.dot(self.embeddings, query_embedding) / (norm_embeddings * norm_query)
            
            # Top K indices
            # If we have fewer items than top_k, take all
            k = min(len(similarities), top_k)
            top_indices = np.argpartition(similarities, -k)[-k:]
            
            results = {}
            for idx in top_indices:
                score = float(similarities[idx]) * 100.0 # Scale 0-100 roughly
                chunk_id = self.chunk_ids[idx]
                results[chunk_id] = score
                
            return results
            
        except Exception as e:
            logger.error(f"Semantic search error: {e}")
            return {}
