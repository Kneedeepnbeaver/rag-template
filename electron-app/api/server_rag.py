"""
RAG Template API Server

Flask API server with RAG support for document processing and retrieval.
Loads configuration from config files for customization.
"""

import sys
# Force unbuffered output for debugging
sys.stdout.reconfigure(line_buffering=True)
print("DEBUG: Starting server_rag.py...", file=sys.stdout, flush=True)

import os
import subprocess
from pathlib import Path
import io

# Handle PyInstaller packaged mode - add rag package to path if needed
if getattr(sys, 'frozen', False):
    # Running in a PyInstaller bundle
    if hasattr(sys, '_MEIPASS'):
        # Add rag and backend_core packages to path from temp directory
        base_path = Path(sys._MEIPASS)
        rag_path = base_path / 'rag'
        backend_core_path = base_path / 'backend_core'
        
        # Add to sys.path if they exist
        if rag_path.exists():
            sys.path.insert(0, str(rag_path.parent))
            print(f"DEBUG: Added rag package path: {rag_path.parent}", file=sys.stdout, flush=True)
        if backend_core_path.exists():
            sys.path.insert(0, str(backend_core_path.parent))
            print(f"DEBUG: Added backend_core package path: {backend_core_path.parent}", file=sys.stdout, flush=True)
else:
    # In development mode, ensure PROJECT_ROOT is on path
    _this_file = Path(__file__).resolve()
    _project_root = _this_file.parent.parent.parent  # Go up from electron-app/api/server_rag.py
    if str(_project_root) not in sys.path:
        sys.path.insert(0, str(_project_root))
        print(f"DEBUG: Added project root to path: {_project_root}", file=sys.stdout, flush=True)

print("DEBUG: Importing Flask...", file=sys.stdout, flush=True)
from flask import Flask, jsonify, request, Response, stream_with_context
from flask_cors import CORS
import logging
import re
import threading
import time
import json
from datetime import datetime

# --- CONFIGURATION & PATHS ---
try:
    from backend_core import config
    print("DEBUG: Imported backend_core successfully", file=sys.stdout, flush=True)
    BACKEND_IMPORT_ERROR = None
except Exception as e:
    print(f"DEBUG: Failed to import backend_core: {e}", file=sys.stdout, flush=True)
    config = None
    BACKEND_IMPORT_ERROR = str(e)

# Determine root directory
if config and hasattr(config, 'BASE_DIR'):
    root_dir = config.BASE_DIR
    print(f"DEBUG: Using config.BASE_DIR: {root_dir}", file=sys.stdout, flush=True)
else:
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        root_dir = Path(sys._MEIPASS)
    else:
        root_dir = Path(__file__).parent.parent.parent.resolve()
    print(f"DEBUG: Calculated root_dir from __file__: {root_dir}", file=sys.stdout, flush=True)

# Use config paths
if config:
    METADATA_JSON = config.METADATA_JSON
    DOCUMENTS_DIR = config.DOCUMENTS_DIR
    OUTPUT_DIR = config.OUTPUT_DIR
else:
    METADATA_JSON = root_dir / "document_metadata.json"
    DOCUMENTS_DIR = root_dir / "documents"
    OUTPUT_DIR = root_dir / "generated_content"

print(f"DEBUG: METADATA_JSON path: {METADATA_JSON}", file=sys.stdout, flush=True)

# Import RAG components
print("DEBUG: Importing RAG components...", file=sys.stdout, flush=True)

RAG_AVAILABLE = False
try:
    from rag import (
        GenericChunker,
        DocumentIndexer,
        HybridRetriever,
        RAGAgent
    )
    RAG_AVAILABLE = True
    print("DEBUG: RAG components imported successfully", file=sys.stdout, flush=True)
except ImportError as e:
    import traceback
    error_details = traceback.format_exc()
    logging.warning(f"RAG components not available: {e}")
    print(f"DEBUG: RAG ImportError: {e}", file=sys.stdout, flush=True)
    RAG_AVAILABLE = False
except Exception as e:
    import traceback
    error_details = traceback.format_exc()
    print(f"DEBUG: RAG General error: {e}", file=sys.stdout, flush=True)
    RAG_AVAILABLE = False

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

# Initialize RAG components
indexer = None
retriever = None
rag_agent = None

if RAG_AVAILABLE:
    try:
        indexer = DocumentIndexer()
        # RAG uses SQLite index at data/document_chunks/index.db (see rag/indexer.py)
        index_path = getattr(indexer, 'index_path', None)
        logging.info(f"RAG index (SQLite): {index_path}")
        print(f"DEBUG: RAG index (SQLite): {index_path}", file=sys.stdout, flush=True)
        retriever = HybridRetriever(indexer)
        rag_agent = RAGAgent(indexer, retriever)
        
        # Start initialization in a background thread
        def background_init():
            time.sleep(2)
            logging.info("Starting background RAG initialization...")
            try:
                retriever.initialize()
                logging.info("Background RAG initialization complete")
            except Exception as e:
                logging.error(f"Background initialization error: {e}")
                
        init_thread = threading.Thread(target=background_init, daemon=True)
        init_thread.start()
        logging.info("RAG components created (SQLite index); background init thread started")
    except Exception as e:
        logging.error(f"Failed to initialize RAG system: {e}")
        RAG_AVAILABLE = False

@app.before_request
def log_request():
    print(f"Request: {request.method} {request.path}", file=sys.stderr)

# ===== CORE ENDPOINTS =====

def _check_ollama_reachable() -> bool:
    """Check if Ollama is reachable on localhost:11434."""
    try:
        import requests
        r = requests.get("http://localhost:11434/api/tags", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


@app.route('/health', methods=['GET'])
def health():
    ollama_reachable = _check_ollama_reachable()
    index_stats = indexer.stats() if indexer else None
    if index_stats is not None:
        index_stats["index_backend"] = "sqlite"
    return jsonify({
        "status": "ok",
        "rag_available": RAG_AVAILABLE,
        "ollama_reachable": ollama_reachable,
        "semantic_status": "ready" if (retriever and retriever.is_ready) else "loading",
        "index_stats": index_stats
    })

# --- PATH SECURITY HELPERS ---

# Supported extensions for library/import
ALLOWED_LIBRARY_EXTENSIONS = {'.txt', '.pdf', '.md', '.docx', '.epub', '.vtt'}

def _resolve_path_under(base: Path, *parts) -> Path | None:
    """
    Resolve a path under a base directory. Returns None if the path would escape the base.
    Use for validating that user-provided paths stay within allowed directories.
    """
    try:
        base_resolved = base.resolve()
        joined = base_resolved
        for p in parts:
            joined = joined / p
        full = joined.resolve()
        full.relative_to(base_resolved)  # raises ValueError if escapes
        return full
    except (ValueError, OSError, RuntimeError):
        return None

def _sanitize_library_filename(filename: str) -> str | None:
    """
    Sanitize a filename or relative path for use with DOCUMENTS_DIR.
    Accepts basenames (e.g. 'doc.txt') or relative paths (e.g. 'articles/doc.txt').
    Returns None if invalid (absolute path, '..', empty, or reserved).
    """
    if not filename or not isinstance(filename, str):
        return None
    name = filename.strip().replace('\\', '/')
    if not name or name.startswith('/') or '..' in name:
        return None
    parts = [p for p in name.split('/') if p and p not in ('.', '..')]
    if not parts:
        return None
    # Normalize to forward-slash relative path
    safe = '/'.join(parts)
    return safe if safe else None


def _content_slug(content: str, max_length: int = 50) -> str | None:
    """
    Extract a safe filename stem from content (first # heading or first non-empty line).
    Returns a slug (lowercase, spaces to underscores, alphanumeric + hyphen/underscore) or None.
    """
    if not content or not isinstance(content, str):
        return None
    line = None
    for raw in content.strip().splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith('# '):
            line = s[2:].strip()
            break
        if s.startswith('#'):
            line = s.lstrip('#').strip()
            break
        line = s
        break
    if not line:
        return None
    slug = re.sub(r'[^\w\s\-]', '', line)
    slug = re.sub(r'[\s_]+', '_', slug).strip('_').lower()
    slug = slug[:max_length] if slug else None
    return slug if slug else None


def _resolve_library_file(filename: str) -> Path | None:
    """Resolve a library filename (or relative path) to a safe path under DOCUMENTS_DIR. Returns None if invalid."""
    safe = _sanitize_library_filename(filename)
    if not safe:
        return None
    try:
        path = (DOCUMENTS_DIR / safe).resolve()
        path.relative_to(DOCUMENTS_DIR.resolve())
        return path
    except (ValueError, OSError, RuntimeError):
        return None

def _resolve_style_guide_file(filename: str) -> Path | None:
    """Resolve a style guide filename to a safe path under STYLE_GUIDES_DIR. Returns None if invalid."""
    safe = _sanitize_library_filename(filename)  # same sanitization rules
    if not safe:
        return None
    return _resolve_path_under(STYLE_GUIDES_DIR, safe)

def _resolve_import_source(source_path: str) -> Path | None:
    """
    Validate an import source path. For folder/file import, we accept user-chosen paths
    but ensure they resolve to a real path (no null bytes, reasonable length).
    Does NOT restrict to a specific directory - the user may select anywhere.
    """
    if not source_path or not isinstance(source_path, str):
        return None
    if '\0' in source_path or len(source_path) > 4096:
        return None
    try:
        p = Path(source_path).resolve()
        return p if p.exists() else None
    except (OSError, RuntimeError):
        return None

# --- HELPER FUNCTIONS ---

def _generate_document_metadata(content: str, artifact_type: str, tone: str, query: str, sources: list, filepath: str, chunks: list = None) -> dict:
    """
    Generate metadata for a document aligned with the existing metadata schema.
    
    Args:
        content: The generated document markdown content
        artifact_type: Type of artifact (e.g., 'Outline', 'Full Article')
        tone: The tone used (e.g., 'Professional', 'Conversational')
        query: The original query/topic
        sources: List of source documents used
        filepath: Path to the saved markdown file
        chunks: Optional list of {source_file, text, relevance} for outline metadata
    
    Returns:
        Dictionary with document metadata fields
    """
    import re
    from datetime import datetime
    
    # Extract title from markdown (first # heading)
    title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else query
    
    # Remove markdown title and other headings to get clean text for summary
    clean_text = re.sub(r'^#{1,6}\s+.+$', '', content, flags=re.MULTILINE)
    clean_text = re.sub(r'\*\*(.+?)\*\*', r'\1', clean_text)  # Remove bold
    clean_text = re.sub(r'\*(.+?)\*', r'\1', clean_text)  # Remove italic
    clean_text = re.sub(r'\[(.+?)\]\(.+?\)', r'\1', clean_text)  # Remove links
    
    # Generate summary from first 2-3 paragraphs
    paragraphs = [p.strip() for p in clean_text.split('\n\n') if p.strip() and len(p.strip()) > 50]
    summary = ' '.join(paragraphs[:2])[:300] + '...' if paragraphs else query
    
    # Extract keywords (simple approach - can be enhanced with NLP)
    # For now, use query words + extract capitalized words
    query_words = set(word.lower() for word in query.split() if len(word) > 3)
    capitalized_words = set(re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b', content))
    keywords = ' | '.join(list(query_words)[:5] + list(capitalized_words)[:5])
    
    # Get filename
    filename = Path(filepath).name
    
    # Count words
    word_count = len(content.split())
    reading_time = max(1, word_count // 200)  # Assume 200 words per minute
    
    # Build metadata object aligned with existing schema
    metadata = {
        "Filename": filename,
        "Title": title,
        "Category": "Generated Content",
        "Tags": "",
        "URL": "",  # Generated content doesn't have a URL yet
        "Tone": tone,
        "Content Type": artifact_type,
        "Summary": summary,
        "Keywords": keywords,
        "Key Takeaways": "",  # Could be extracted with AI
        "Key Questions": "",  # Could be extracted with AI
        "Primary Entities": "",  # Could be extracted with NLP
        "Target Audience": "General Audience",
        "Suggested Future Topics": "",
        "Word Count": word_count,
        "Reading Time": reading_time,
        "Generated Date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "Query": query,
        "Sources Used": [s.get('file', '') for s in sources] if sources else [],
    }
    # Store full chunks for outlines so First Draft can cite specific passages
    if chunks:
        metadata["Chunks"] = chunks

    return metadata

def _write_minimal_sidecar(file_path: Path, rel_filename: str) -> None:
    """Write minimal sidecar JSON for an imported file so sync/library and SQLite index have basic metadata."""
    from datetime import datetime
    sidecar = file_path.with_suffix('.json')
    if sidecar.exists():
        return  # Leave existing sidecar (e.g. from a previous import) intact
    stem = file_path.stem.replace('_', ' ').replace('-', ' ')
    title = stem[:80] if stem else file_path.name
    minimal = {
        "Filename": rel_filename,
        "Title": title,
        "Content Type": "Article",
        "Source": "Library",
        "Generated Date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        with open(sidecar, 'w', encoding='utf-8') as f:
            json.dump(minimal, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logging.warning(f"Could not write minimal sidecar for {file_path}: {e}")


def _generate_import_metadata(filename: str, content: str) -> dict:
    """
    Generate comprehensive metadata for an imported document using LLM analysis.
    
    Args:
        filename: The filename of the imported document
        content: The full text content of the document
    
    Returns:
        Dictionary with comprehensive metadata fields
    """
    import re
    from datetime import datetime
    
    # Extract smart title from filename
    # Remove extension and timestamp patterns
    title = filename.rsplit('.', 1)[0]  # Remove extension
    title = re.sub(r'_\d{8}_\d{6}$', '', title)  # Remove timestamp if present
    title = title.replace('_', ' ').replace('-', ' ')  # Replace separators with spaces
    title = ' '.join(word.capitalize() for word in title.split())  # Title case
    
    # Truncate content for LLM analysis (first 3000 chars to stay within context)
    analysis_content = content[:3000] if len(content) > 3000 else content
    
    # Create LLM prompt for metadata extraction
    metadata_prompt = f"""Analyze this document and extract metadata in JSON format.

DOCUMENT TITLE: {title}

DOCUMENT CONTENT:
{analysis_content}

Generate a JSON object with these fields:
- "title": A cleaned up, professional title (e.g. book title or article headline).
- "author": The author name(s) or "Unknown".
- "source_type": One of: "Book", "Magazine", "Blog Post", "Newspaper", "Web Article", "Academic Paper", "Legislative Text", "Article", "Other".
- "publication": The name of the publication (e.g., Book Title, Magazine Name) if applicable.
- "chapter": Chapter title or number if applicable (e.g., "Chapter 1").
- "tone": The tone of the writing (e.g. "Formal", "Academic", "Conversational", "Persuasive").
- "summary": A 2-3 sentence summary of the main ideas (max 300 chars).
- "keywords": 5-8 relevant keywords separated by " | ".
- "key_takeaways": 3-5 key takeaways as a single string, separated by " | ".
- "target_audience": Who would benefit from this content (e.g., "General Audience", "Professionals").
- "primary_entities": Main people, organizations, or concepts mentioned (separated by " | ").
- "suggested_topics": 2-3 related topics for future exploration (separated by " | ").

Return ONLY valid JSON, no other text."""

    try:
        # Call LLM for metadata generation
        if config:
            llm_response = config.call_ollama(
                metadata_prompt,
                model=config.DEFAULT_MODEL,
                options={"temperature": 0.3}  # Lower temperature for more consistent output
            )
            
            # Try to parse JSON from response
            json_match = re.search(r'\{[\s\S]*\}', llm_response)
            if json_match:
                llm_metadata = json.loads(json_match.group(0))
            else:
                raise ValueError("No JSON found in LLM response")
        else:
            raise ValueError("Config not available")

    except Exception as e:
        logging.warning(f"LLM metadata generation failed: {e}")
        # Fallback metadata
        llm_metadata = {
            "summary": f"Content from {title}",
            "keywords": "",
            "key_takeaways": "",
            "target_audience": "General Audience",
            "primary_entities": "",
            "suggested_topics": "",
            "author": "Unknown",
            "source_type": "Article",
            "publication": "",
            "chapter": "",
            "tone": "Informational"
        }
    
    # Count words
    word_count = len(content.split())
    reading_time = max(1, word_count // 200)
    
    # Build comprehensive metadata object
    metadata = {
        "Filename": filename,
        "Title": llm_metadata.get("title", title),
        "Author": llm_metadata.get("author", "Unknown"),
        "Content Type": llm_metadata.get("source_type", "Article"),
        "Publication": llm_metadata.get("publication", ""),
        "Chapter": llm_metadata.get("chapter", ""),
        "Category": "Imported Content",
        "Tags": "",
        "URL": "",
        "Tone": llm_metadata.get("tone", "Informational"),
        "Summary": llm_metadata.get("summary", "")[:300],
        "Keywords": llm_metadata.get("keywords", ""),
        "Key Takeaways": llm_metadata.get("key_takeaways", ""),
        "Key Questions": "",
        "Primary Entities": llm_metadata.get("primary_entities", ""),
        "Target Audience": llm_metadata.get("target_audience", "General Audience"),
        "Suggested Future Topics": llm_metadata.get("suggested_topics", ""),
        "Word Count": word_count,
        "Reading Time": reading_time,
        "Import Date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    
    return metadata

@app.route('/library', methods=['GET'])
def list_library():
    """Returns the content of document_metadata.json"""
    if not METADATA_JSON.exists():
        return jsonify([])
    
    try:
        import json
        with open(METADATA_JSON, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return jsonify(data)
    except Exception as e:
        logging.error(f"Error reading metadata: {e}")
        return jsonify([])

@app.route('/sync', methods=['POST'])
def sync_metadata():
    """Aggregates metadata from sidecar JSONs in the Library only.
    Library = source material for RAG and citations. Generated content (outlines,
    first drafts, polished posts) is not included so the index stays clean and
    citations point to real sources, not your own outputs."""
    from datetime import datetime
    try:
        combined_metadata = []
        seen_filenames = set()
        
        # Helper to process directory (recursive via rglob)
        def process_dir(directory, source_type):
            if not directory.exists():
                return
            # Use rglob for recursive scanning of subdirectories
            for f in directory.rglob('*'):
                if f.name.startswith('.') or not f.is_file():
                    continue
                if f.suffix.lower() == '.json':
                    continue
                # Skip unsupported extensions
                if f.suffix.lower() not in ALLOWED_LIBRARY_EXTENSIONS:
                    continue
                # Check for sidecar JSON (e.g. file.txt -> file.json)
                sidecar = f.with_suffix('.json')
                meta = {}
                if sidecar.exists():
                    try:
                        with open(sidecar, 'r', encoding='utf-8') as jf:
                            meta = json.load(jf)
                    except Exception as e:
                        logging.warning(f"Failed to read sidecar {sidecar}: {e}")
                rel_str = str(f.relative_to(directory)).replace('\\', '/')
                if not meta:
                    meta = {
                        "Filename": rel_str,
                        "Title": f.stem,
                        "Generated Date": datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                        "Content Type": "Unknown",
                        "Source": source_type
                    }
                meta['Filename'] = rel_str
                if rel_str not in seen_filenames:
                    combined_metadata.append(meta)
                    seen_filenames.add(rel_str)

        # Process Library only (source material). Generated content is excluded
        # so the Library list and RAG index stay source-only for clear citations.
        process_dir(DOCUMENTS_DIR, "Library")

        # Save to Master Metadata
        with open(METADATA_JSON, 'w', encoding='utf-8') as f:
            json.dump(combined_metadata, f, indent=2)

        # 4. Prune RAG Index (Ghost Files)
        pruned_count = 0
        if RAG_AVAILABLE and indexer:
            valid_filenames = seen_filenames
            # SQLite indexer: get indexed files from DB (no in-memory .chunks)
            indexed_files = indexer.get_indexed_source_files()
            ghost_files = indexed_files - valid_filenames
            
            if ghost_files:
                for ghost in ghost_files:
                    indexer.remove_by_file(ghost)
                indexer.save()
                pruned_count = len(ghost_files)
                logging.info(f"Pruned {pruned_count} ghost files from RAG index")
            
        return jsonify({"status": "success", "count": len(combined_metadata), "pruned": pruned_count})

    except Exception as e:
        logging.error(f"Sync failed: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/library/search', methods=['POST'])
def search_library():
    """Searches full text and returns matching metadata entries."""
    data = request.json
    query = data.get('query', '')
    
    if not query:
        return list_library()
    
    # Use RAG search if available
    if RAG_AVAILABLE and indexer:
        try:
            chunks = rag_agent.search_documents(query, top_k=20)
            # Get unique files from chunks
            unique_files = set(chunk['file'] for chunk in chunks)
            
            # Get full metadata for these files
            full_library = []
            if METADATA_JSON.exists():
                import json
                with open(METADATA_JSON, 'r', encoding='utf-8') as f:
                    full_library = json.load(f)
            
            filtered_docs = [doc for doc in full_library if doc.get('Filename') in unique_files]
            return jsonify(filtered_docs)
        except Exception as e:
            logging.error(f"RAG search error: {e}")
    
    # Fallback to keyword search
    matching_filenames = config.search_documents(query) if config else []
    full_library = []
    if METADATA_JSON.exists():
        import json
        with open(METADATA_JSON, 'r', encoding='utf-8') as f:
            full_library = json.load(f)
    
    filtered_docs = [doc for doc in full_library if doc.get('Filename') in matching_filenames]
    return jsonify(filtered_docs)


@app.route('/library/update', methods=['POST'])
def update_library_metadata():
    """Update a single document's metadata (including citation fields) by Filename."""
    if not METADATA_JSON.exists():
        return jsonify({"status": "error", "error": "Metadata file not found"}), 404

    data = request.json or {}
    filename = data.get("Filename")
    if not filename:
        return jsonify({"status": "error", "error": "Filename required"}), 400

    # Allowlist fields that can be updated from the UI.
    allowed_fields = {
        "Document Title",
        "Document Date",
        "Sender/Organization",
        "Bill Number",
        "Position",
        "Summary",
        "Key Arguments",
        "Stakeholders",
        "Keywords",
        # New Metadata Fields
        "Title",
        "Author",
        "Publication",
        "Chapter",
        "Content Type",
        "Tone",
        "Target Audience",
        "Primary Entities",
        "Key Takeaways",
        "Suggested Future Topics",
        # Citation fields (structured)
        "citation_author",
        "citation_year",
        "citation_title",
        "citation_publisher",
        "citation_container",
        "citation_url",
        "citation_accessed",
        "citation_notes",
    }

    # Basic validation/sanitization
    updates = {}
    for k in allowed_fields:
        if k in data:
            v = data.get(k)
            if v is None:
                updates[k] = ""
            elif isinstance(v, (str, int, float)):
                s = str(v).strip()
                # Cap individual fields to prevent accidental huge writes.
                if len(s) > 2000:
                    return jsonify({"status": "error", "error": f"Field too large: {k}"}), 400
                updates[k] = s
            else:
                return jsonify({"status": "error", "error": f"Invalid type for field: {k}"}), 400

    try:
        import json
        with open(METADATA_JSON, "r", encoding="utf-8") as f:
            docs = json.load(f) or []

        updated = False
        for doc in docs:
            if isinstance(doc, dict) and doc.get("Filename") == filename:
                doc.update(updates)
                updated = True
                break

        if not updated:
            return jsonify({"status": "error", "error": "Document not found"}), 404

        with open(METADATA_JSON, "w", encoding="utf-8") as f:
            json.dump(docs, f, indent=2, ensure_ascii=False)

        return jsonify({"status": "success"})
    except Exception as e:
        logging.error(f"Error updating metadata: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500

@app.route('/models', methods=['GET'])
def list_models():
    models = config.list_ollama_models() if config else []
    return jsonify(models)


@app.route('/artifacts', methods=['GET'])
def list_artifacts():
    """Return artifact definitions to power UI dropdowns."""
    if config is None:
        return jsonify({"error": f"Backend not initialized: {BACKEND_IMPORT_ERROR}"}), 503
    artifacts_config = config.get_artifacts_config() or {}
    return jsonify(artifacts_config.get("artifacts", []))


@app.route('/prompt-rules', methods=['GET'])
def get_prompt_rules():
    """Get current machine-wide prompt rules configuration."""
    if config is None:
        return jsonify({"error": f"Backend not initialized: {BACKEND_IMPORT_ERROR}"}), 503
    try:
        return jsonify(config.get_prompt_rules_config())
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/prompt-rules', methods=['PUT'])
def put_prompt_rules():
    """Validate and persist machine-wide prompt rules configuration."""
    if config is None:
        return jsonify({"error": f"Backend not initialized: {BACKEND_IMPORT_ERROR}"}), 503
    try:
        data = request.json
        saved = config.save_prompt_rules_config(data)
        return jsonify({"status": "success", "config": saved})
    except ValueError as e:
        return jsonify({"status": "error", "error": str(e)}), 400
    except Exception as e:
        logging.error(f"Failed saving prompt rules: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500

# --- STYLE GUIDE MANAGEMENT ---

STYLE_GUIDES_DIR = root_dir / "style_guides"
if not STYLE_GUIDES_DIR.exists():
    STYLE_GUIDES_DIR.mkdir(parents=True, exist_ok=True)

def _extract_text_from_content(file_bytes, filename):
    """Extract text from file content (bytes)."""
    content = ""
    filename = filename.lower()
    
    try:
        if filename.endswith('.epub'):
            import zipfile
            import re
            
            # Read into memory
            with zipfile.ZipFile(file_bytes) as z:
                # Find html files
                html_files = [n for n in z.namelist() if n.lower().endswith(('.html', '.xhtml'))]
                # Sort to maintain some order
                html_files.sort()
                
                for hf in html_files:
                    with z.open(hf) as f:
                        text = f.read().decode('utf-8', errors='ignore')
                        # Strip tags
                        text = re.sub(r'<[^>]+>', ' ', text)
                        content += text + "\n"
                        
        elif filename.endswith('.pdf'):
            import pdfplumber
            with pdfplumber.open(file_bytes) as pdf:
                for page in pdf.pages:
                    extract = page.extract_text()
                    if extract:
                        content += extract + "\n"
                        
        elif filename.endswith('.docx'):
            from docx import Document
            doc = Document(file_bytes)
            content = "\n".join([p.text for p in doc.paragraphs])
            
        else:
            # Text based
            content = file_bytes.read().decode('utf-8', errors='ignore')
            
        return content
    except Exception as e:
        logging.error(f"Error extracting text from {filename}: {e}")
        return ""

def _generate_rules_from_text(content):
    """Generate generic prompt rules from text using LLM."""
    if not config: return None
    
    # Limit content length for LLM (e.g. 20k chars)
    content = content[:25000]
    
    prompt = f"""Analyze the following text (style guide or document) and extract structured prompt rules.
    
    TEXT CONTENT:
    {content}
    
    Generate a JSON object compatible with this schema:
    {{
        "persona": "Description of the AI's role/persona",
        "audience": "Description of the target audience",
        "tone": "Description of the desired tone",
        "dos": ["List of specific things to DO (max 10)"],
        "donts": ["List of specific things NOT to do (max 10)"],
        "format": {{ "type": "markdown", "required_headings": ["List", "of", "headings"] }},
        "length": {{ "style": "balanced" }},
        "grounding": {{ "mode": "docs_only" }},
        "citations": {{ "mode": "none", "style": "apa" }}
    }}
    
    Only return the JSON. Do not include markdown formatting like ```json.
    """
    
    response = config.call_ollama(prompt, options={"temperature": 0.1, "num_ctx": 4096})
    
    # Extract JSON
    import json
    import re
    json_match = re.search(r'\{[\s\S]*\}', response)
    if json_match:
        try:
            json_str = json_match.group(0)
            # simple cleanup for trailing commas
            json_str = re.sub(r',(\s*[}\]])', r'\1', json_str)
            rules = json.loads(json_str)
            return rules
        except Exception as e:
            logging.error(f"JSON parse error: {e}")
            raise ValueError(f"Failed to parse LLM JSON: {e}")
    
    raise ValueError("No JSON found in LLM response")

# Max size for /read-file to avoid OOM (e.g. batch outline selection)
READ_FILE_MAX_BYTES = 5 * 1024 * 1024  # 5 MB

@app.route('/read-file', methods=['POST'])
def read_file():
    """Read content from a local file path. Capped at READ_FILE_MAX_BYTES to limit memory."""
    data = request.json
    path_str = data.get('path')
    if not path_str:
        return jsonify({"error": "Path required"}), 400
        
    try:
        p = Path(path_str)
        if not p.exists() or not p.is_file():
            return jsonify({"error": f"File not found: {path_str}"}), 404

        size = p.stat().st_size
        if size > READ_FILE_MAX_BYTES:
            return jsonify({
                "error": f"File too large ({size // (1024*1024)} MB). Max allowed: {READ_FILE_MAX_BYTES // (1024*1024)} MB for memory safety."
            }), 413
            
        # Read as bytes (size already checked)
        with open(p, 'rb') as f:
            content_bytes = f.read()
            
        # Use simple text decode for common types, or the extractor for complex ones
        if p.suffix.lower() in ['.txt', '.md', '.json', '.py', '.js', '.ts', '.html', '.css']:
             content = content_bytes.decode('utf-8', errors='replace')
        else:
             content = _extract_text_from_content(content_bytes, p.name)
             
        return jsonify({"content": content, "filename": p.name})
    except Exception as e:
        logging.error(f"Error reading file {path_str}: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/style-guides', methods=['GET'])
def list_style_guides():
    """List stored style guide files."""
    files = []
    if STYLE_GUIDES_DIR.exists():
        for f in STYLE_GUIDES_DIR.glob('*'):
            if not f.name.startswith('.'):
                files.append({
                    "filename": f.name,
                    "size": f.stat().st_size,
                    "created": f.stat().st_ctime
                })
    return jsonify(files)

@app.route('/style-guides', methods=['POST'])
def upload_style_guide():
    """Upload a style guide file."""
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
        
    try:
        filename = file.filename
        safe_filename = "".join([c for c in filename if c.isalpha() or c.isdigit() or c in '._- '])
        path = STYLE_GUIDES_DIR / safe_filename
        file.save(path)
        return jsonify({"status": "success", "filename": safe_filename})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/style-guides/from-library', methods=['POST'])
def create_style_guide_from_library():
    """Create a style guide from a library document (copy content into style_guides)."""
    data = request.json or {}
    filename = data.get('filename')
    if not filename:
        return jsonify({"error": "filename required"}), 400
    try:
        path = _resolve_library_file(filename)
        if path is None or not path.exists():
            return jsonify({"error": "Library file not found or invalid"}), 404
        content = config.get_full_text(str(path.relative_to(DOCUMENTS_DIR)).replace('\\', '/'))
        if not content or content.startswith('[Error'):
            return jsonify({"error": "Could not read library file content"}), 400
        # Derive safe name: path stem with slashes → underscores, .txt
        base = Path(filename).stem
        safe_stem = "".join(c for c in base.replace('/', '_').replace('\\', '_') if c.isalnum() or c in '._- ')
        if not safe_stem:
            safe_stem = "library_doc"
        safe_name = safe_stem + ".txt"
        dest = STYLE_GUIDES_DIR / safe_name
        n = 0
        while dest.exists():
            n += 1
            safe_name = f"{safe_stem}_{n}.txt"
            dest = STYLE_GUIDES_DIR / safe_name
        dest.write_text(content, encoding='utf-8')
        return jsonify({"status": "success", "filename": safe_name})
    except Exception as e:
        logging.error(f"Create style guide from library failed: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/style-guides/<filename>', methods=['DELETE'])
def delete_style_guide(filename):
    """Delete a style guide file."""
    try:
        safe_filename = "".join([c for c in filename if c.isalpha() or c.isdigit() or c in '._- '])
        path = STYLE_GUIDES_DIR / safe_filename
        if path.exists():
            path.unlink()
            return jsonify({"status": "success"})
        return jsonify({"error": "File not found"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/style-guides/analyze', methods=['POST'])
def analyze_style_guide():
    """Analyze a stored style guide file."""
    data = request.json or {}
    filename = data.get('filename')
    if not filename:
        return jsonify({"error": "Filename required"}), 400
        
    try:
        path = _resolve_style_guide_file(filename)
        if path is None:
            return jsonify({"error": "File not found or invalid filename"}), 404
            
        # Read file chunks/bytes
        with open(path, 'rb') as f:
            # We need to wrap it in BytesIO-like object or just pass bytes
            # Reusing the extract logic which expects a file-like object mostly or just needs bytes
            import io
            file_bytes = io.BytesIO(f.read())
            
        content = _extract_text_from_content(file_bytes, filename)
        if not content:
            return jsonify({"error": "Could not extract text from file"}), 400
            
        rules = _generate_rules_from_text(content)
        return jsonify({"status": "success", "rules": rules})
        
    except Exception as e:
        logging.error(f"Analysis failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/polish', methods=['POST'])
def polish_document():
    """
    Rewrite a document to emulate a tone or style. Uses style guide and/or emulation source (library doc).
    Content creation is separate; this is for fine-tuning an existing draft.
    """
    if config is None:
        return jsonify({"error": "Backend not initialized"}), 503
    data = request.json or {}
    content = data.get('content', '').strip()
    if not content:
        return jsonify({"error": "content required"}), 400

    style_guide_name = data.get('style_guide')  # filename in style_guides
    emulation_source = data.get('emulation_source')  # library doc path
    extra_instructions = (data.get('instructions') or '').strip()
    outline_content = (data.get('outline_content') or '').strip()  # optional: from first-draft sidecar for fidelity

    style_parts = []
    try:
        if style_guide_name:
            path = _resolve_style_guide_file(style_guide_name)
            if path and path.exists():
                import io
                with open(path, 'rb') as f:
                    file_bytes = io.BytesIO(f.read())
                sg_content = _extract_text_from_content(file_bytes, style_guide_name)
                if sg_content:
                    rules = _generate_rules_from_text(sg_content)
                    if rules:
                        style_parts.append(f"Persona/voice: {rules.get('persona', '')}")
                        if rules.get('tone'):
                            style_parts.append(f"Tone: {rules.get('tone', '')}")
                        for d in (rules.get('dos') or [])[:5]:
                            style_parts.append(f"Do: {d}")
                        for d in (rules.get('donts') or [])[:5]:
                            style_parts.append(f"Don't: {d}")
        if emulation_source:
            rules = _get_emulation_for_library_file(emulation_source)
            if rules:
                style_parts.append(f"Emulate this voice: {rules.get('persona', '')}")
                if rules.get('tone'):
                    style_parts.append(f"Tone: {rules.get('tone', '')}")
                for d in (rules.get('dos') or [])[:5]:
                    style_parts.append(f"Do: {d}")
                for d in (rules.get('donts') or [])[:5]:
                    style_parts.append(f"Don't: {d}")
    except Exception as e:
        logging.warning(f"Style/emulation prep failed: {e}")

    if extra_instructions:
        style_parts.append(f"Additional instructions: {extra_instructions}")

    style_block = "\n".join(style_parts) if style_parts else "Match the original tone but improve clarity and flow."

    outline_block = ""
    if outline_content:
        outline_block = f"""
REFERENCE OUTLINE (ensure the polished piece covers every point below; do not drop sections or key points):
---
{outline_content[:25000]}
---
"""
    # Cap content length for the prompt
    content_for_llm = content[:60000]
    if len(content) > 60000:
        content_for_llm += "\n\n[Document truncated for length.]"

    prompt = f"""Rewrite the following document according to the style instructions below.
Preserve the structure, headings, and factual content. Change only tone, sentence structure, and word choice to match the target style.

IMPORTANT: Output continuous prose suitable for a finished article or blog post. If the document contains rhetorical questions, question-and-answer pairs, or "Can you tell me more..."-style interjections, rewrite those as flowing narrative paragraphs instead. Do not preserve a Q&A or Socratic-dialogue format; produce a single, readable article with no embedded questions unless they are genuine quoted dialogue.

STYLE INSTRUCTIONS:
{style_block}
{outline_block}
DOCUMENT TO REWRITE:
{content_for_llm}

Output only the rewritten document, no preamble or commentary."""

    try:
        model = data.get('model') or config.DEFAULT_MODEL
        rewritten = config.call_ollama(prompt, model=model, options={"temperature": 0.4, "num_ctx": 8192})
        rewritten = rewritten.strip()
        return jsonify({"status": "success", "content": rewritten})
    except Exception as e:
        logging.error(f"Polish failed: {e}")
        return jsonify({"error": str(e)}), 500


def _estimate_reading_difficulty(text: str) -> str:
    """Simple heuristic: avg words per sentence and word length -> easy/medium/technical."""
    import re
    text = re.sub(r'#+\s*', '', text)
    sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip()]
    if not sentences:
        return "Unknown"
    words = re.findall(r'\b\w+\b', text)
    if not words:
        return "Unknown"
    avg_sentence_len = len(words) / max(1, len(sentences))
    avg_word_len = sum(len(w) for w in words) / len(words)
    if avg_sentence_len <= 15 and avg_word_len <= 5:
        return "Easy"
    if avg_sentence_len <= 22 and avg_word_len <= 6:
        return "Medium"
    return "Technical"


@app.route('/polish/seo', methods=['POST'])
def polish_seo():
    """
    Generate SEO metadata from content: description, title suggestions, keywords,
    word count, read time, difficulty.
    """
    if config is None:
        return jsonify({"error": "Backend not initialized"}), 503
    data = request.json or {}
    content = (data.get('content') or '').strip()
    if not content:
        return jsonify({"error": "content required"}), 400

    # Strip markdown headers for word count / difficulty
    import re
    plain = re.sub(r'#+\s*', '', content)
    plain = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', plain)
    words = re.findall(r'\b\w+\b', plain)
    word_count = len(words)
    read_time_minutes = max(1, word_count // 200)
    difficulty = _estimate_reading_difficulty(plain)

    # LLM: description, titles, keywords (use first ~4000 chars to stay within context)
    excerpt = content[:4000]
    prompt = f"""Based on the following article text, provide SEO metadata as JSON only (no markdown, no explanation).

Article excerpt:
{excerpt}

Return a single JSON object with these exact keys:
- "description": A meta description (1-2 sentences, max 155 characters, compelling for search).
- "title_suggestions": An array of 2-3 alternative titles (each under 60 chars, SEO-friendly).
- "keywords": An array of 5-10 keywords or short phrases (comma-separated concepts).
- "focus_keyword": One primary keyword or phrase for the article.

Output only the JSON object, nothing else."""

    try:
        model = data.get('model') or config.DEFAULT_MODEL
        response = config.call_ollama(prompt, model=model, options={"temperature": 0.3, "num_ctx": 4096})
        response = response.strip()
        if response.startswith("```"):
            response = re.sub(r'^```\w*\n?', '', response).rstrip('`')
        json_match = re.search(r'\{[\s\S]*\}', response)
        if not json_match:
            return jsonify({
                "error": "Could not parse SEO response",
                "word_count": word_count,
                "read_time_minutes": read_time_minutes,
                "difficulty": difficulty,
            }), 500
        seo = json.loads(json_match.group(0))
        seo["word_count"] = word_count
        seo["read_time_minutes"] = read_time_minutes
        seo["difficulty"] = difficulty
        # Slug suggestion from first title or content
        first_title = (seo.get("title_suggestions") or [""])[0] or content[:50]
        slug = re.sub(r'[^\w\s-]', '', first_title).strip().replace(' ', '-').lower()[:60]
        seo["slug_suggestion"] = re.sub(r'-+', '-', slug)
        return jsonify(seo)
    except Exception as e:
        logging.error(f"SEO metadata failed: {e}")
        return jsonify({
            "error": str(e),
            "word_count": word_count,
            "read_time_minutes": read_time_minutes,
            "difficulty": difficulty,
        }), 500


# CEFR / US grade levels for reading-level analysis (aligned with word-processor MorrisModule)
_CEFR_LEVELS = [
    {"level": "A1 (Beginner)", "us_grade": "1st - 2nd grade", "description": "Can understand and use familiar everyday expressions. Can introduce themselves and interact if the other person speaks slowly.", "usage": "Vulgate English: conversations of the mass of people. Shoptalk, Localism, Slang."},
    {"level": "A2 (Elementary)", "us_grade": "3rd - 4th grade", "description": "Can understand frequently used expressions and communicate in simple, routine tasks.", "usage": "Simple, routine tasks."},
    {"level": "B1 (Intermediate)", "us_grade": "5th - 7th grade", "description": "Can handle most situations while traveling, describe experiences, and express opinions on familiar topics.", "usage": "Informal English: general audiences, books, magazines, news articles, business letters. Most fiction/business books are 7-9th grade level."},
    {"level": "B2 (Upper Intermediate)", "us_grade": "8th - 10th grade", "description": "Can interact with fluency and spontaneity, producing detailed text on complex subjects.", "usage": "Detailed text on complex subjects."},
    {"level": "C1 (Advanced)", "us_grade": "11th - 12th grade", "description": "Can understand implicit meaning, express themselves flexibly in academic, professional, and social situations.", "usage": "Formal English: restricted audience. Detailed scientific reports, engineering."},
    {"level": "C2 (Proficiency)", "us_grade": "College Level", "description": "Can understand virtually everything, express themselves precisely, and handle complex linguistic tasks.", "usage": "Complex linguistic tasks."},
]


@app.route('/analyze-reading-level', methods=['POST'])
def analyze_reading_level():
    """
    Analyze the English proficiency / reading level of text (CEFR + US grade).
    Body: content (required), model (optional).
    """
    if config is None:
        return jsonify({"error": "Backend not initialized"}), 503
    data = request.json or {}
    content = (data.get('content') or '').strip()
    if not content:
        return jsonify({"error": "content required"}), 400
    criteria = "\n".join(
        f"- {g['level']} / {g['us_grade']}: {g['description']}. Usage: {g['usage']}"
        for g in _CEFR_LEVELS
    )
    prompt = f"""Analyze the English proficiency level of the following text based on these criteria:

{criteria}

Target Text:
"{content[:6000]}"

Provide a concise analysis in this format:
Level: [Level] ([US Grade])
Reasoning: [Brief explanation of why, referencing vocabulary and sentence structure]"""
    try:
        model = data.get('model') or config.DEFAULT_MODEL
        response = config.call_ollama(prompt, model=model, options={"temperature": 0.3, "num_ctx": 4096})
        response = response.strip()
        # Parse Level: ... and Reasoning: ... if possible
        level_line = ""
        reasoning = ""
        for line in response.split("\n"):
            if line.strip().lower().startswith("level:"):
                level_line = line.replace("Level:", "").strip()
            elif line.strip().lower().startswith("reasoning:"):
                reasoning = line.replace("Reasoning:", "").strip()
        if not level_line:
            level_line = response.split("\n")[0][:80] if response else ""
        if not reasoning:
            reasoning = "\n".join(response.split("\n")[1:]).strip() if "\n" in response else ""
        return jsonify({"level": level_line, "us_grade": "", "reasoning": reasoning or response})
    except Exception as e:
        logging.error(f"Analyze reading level failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/rewrite-to-level', methods=['POST'])
def rewrite_to_level():
    """
    Rewrite text to a target CEFR/US grade level. Body: content, target_level (e.g. 'B1 (Intermediate)'), model (optional).
    """
    if config is None:
        return jsonify({"error": "Backend not initialized"}), 503
    data = request.json or {}
    content = (data.get('content') or '').strip()
    target_level = (data.get('target_level') or "B2 (Upper Intermediate)").strip()
    if not content:
        return jsonify({"error": "content required"}), 400
    level_data = next((g for g in _CEFR_LEVELS if g["level"] == target_level), _CEFR_LEVELS[3])
    target_desc = f"{level_data['level']} ({level_data['us_grade']}) - {level_data['description']}"
    prompt = f"""Rewrite the following text to match this English proficiency level:

Target Level: {target_desc}

Maintain the original meaning but adjust vocabulary and sentence structure to match the target level exactly.

Original Text:
"{content[:8000]}"

Return only the rewritten text, no explanation."""
    try:
        model = data.get('model') or config.DEFAULT_MODEL
        response = config.call_ollama(prompt, model=model, options={"temperature": 0.5, "num_ctx": 8192})
        return jsonify({"content": response.strip()})
    except Exception as e:
        logging.error(f"Rewrite to level failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/polish/rewrite-for-audience', methods=['POST'])
def rewrite_for_audience():
    """
    Rewrite content so it fits a specific target audience (tone, vocabulary, examples).
    Body: content (required), target_audience (required), model (optional).
    """
    if config is None:
        return jsonify({"error": "Backend not initialized"}), 503
    data = request.json or {}
    content = (data.get('content') or '').strip()
    target_audience = (data.get('target_audience') or '').strip()
    if not content:
        return jsonify({"error": "content required"}), 400
    if not target_audience:
        return jsonify({"error": "target_audience required"}), 400
    prompt = f"""Rewrite the following text so it fits and engages this specific target audience: "{target_audience}".

Adjust:
- Tone and register (formal/informal, technical/accessible)
- Vocabulary and sentence complexity
- Examples and references so they resonate with this audience
- Depth of explanation (assume what they already know or need explained)

Keep the same meaning and structure. Do not add or remove major sections.

Original text:
"{content[:8000]}"

Return only the rewritten text, no explanation or meta-commentary."""
    try:
        model = data.get('model') or config.DEFAULT_MODEL
        response = config.call_ollama(prompt, model=model, options={"temperature": 0.5, "num_ctx": 8192})
        return jsonify({"content": response.strip()})
    except Exception as e:
        logging.error(f"Rewrite for audience failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/prompt-rules/generate-from-file', methods=['POST'])
def generate_rules_from_file():
    """Generates prompt rules by analyzing uploaded file(s)."""
    if config is None:
        return jsonify({"error": "Backend not initialized"}), 503

    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
        
    try:
        # Use common extraction
        import io
        # Read file into bytes for sharing
        file_content = file.read()
        file_bytes = io.BytesIO(file_content)
        
        content = _extract_text_from_content(file_bytes, file.filename)
        rules = _generate_rules_from_text(content)
        
        return jsonify({"status": "success", "rules": rules})

    except Exception as e:
        logging.error(f"Error processing file: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/generate', methods=['POST'])
def generate_artifact():
    """Generate artifact using metadata (non-RAG)."""
    data = request.json
    selected_docs = data.get('selected_docs', [])
    artifact_type = data.get('artifact_type', 'Executive Summary')
    tone = data.get('tone', 'Professional')
    instructions = data.get('instructions', '')
    model = data.get('model')
    
    if not selected_docs:
        return jsonify({"error": "No documents selected"}), 400
    
    # Build context from metadata
    context = ""
    for i, doc in enumerate(selected_docs):
        context += f"═══ DOCUMENT {i+1} ═══\n"
        for key, value in doc.items():
            if value:
                context += f"{key}: {value}\n"
        context += "\n"
    
    # Get artifact config
    artifacts_config = config.get_artifacts_config() if config else {}
    artifacts = artifacts_config.get('artifacts', [])
    artifact_config = next((a for a in artifacts if a.get('name') == artifact_type), {})
    
    # When instructions contain the outline (pasted or from RAG), enforce follow-outline strictly
    has_outline_instruction = instructions and "USE THIS EXACT OUTLINE" in instructions
    
    if has_outline_instruction:
        system_prompt = f"""You are writing a full blog post. Your output MUST follow the outline structure in the user message: same section headings, same order, same topics. Do not add or remove sections. The outline defines the ONLY subject—write only about that. Start with: # {artifact_type}. No intro or meta-commentary."""
        instruction_template = "Write the full blog post using ONLY the outline and context below. Follow the outline structure exactly."
    else:
        system_prompt = artifact_config.get('systemPrompt', 'You are a helpful assistant.')
        instruction_template = artifact_config.get('instructionTemplate', 'Analyze and synthesize the documents.')
    
    # Create prompt
    prompt = f"""{system_prompt}

TASK: {artifact_type}

INSTRUCTIONS:
{instruction_template}

TONE: {tone}
{f'ADDITIONAL: {instructions}' if instructions else ''}

SOURCE DOCUMENTS:
{context}

FORMAT REQUIREMENTS:
- Use Markdown with clear headers (##, ###)
- Be actionable and concrete
- Start with: # {artifact_type}

Begin:"""
    
    result_md = config.call_ollama(prompt, model=model) if config else "Error: Backend not available"
    
    # Auto-save
    safe_type = artifact_type.replace(" ", "_").replace("/", "_")
    auto_save_path = config.export_to_file(
        result_md,
        "md",
        filename_prefix=f"{safe_type}"
    ) if config else None
    
    return jsonify({
        "markdown": result_md,
        "auto_saved_path": str(auto_save_path) if auto_save_path else None
    })

@app.route('/import/list-files', methods=['POST'])
def list_files_in_directory():
    """Recursively list all supported files in a directory."""
    try:
        data = request.json or {}
        directory_path = data.get('path')
        
        if not directory_path:
            return jsonify({"error": "No directory path provided"}), 400

        path = _resolve_import_source(directory_path)
        if path is None:
            return jsonify({"error": "Path not found or invalid"}), 404
        if not path.is_dir():
            return jsonify({"error": "Path is not a directory"}), 400
            
        supported_extensions = ALLOWED_LIBRARY_EXTENSIONS
        files = []
        max_files = 10000  # Prevent runaway enumeration
        max_depth = 20     # Limit recursion depth

        for root, _, filenames in os.walk(path):
            depth = Path(root).relative_to(path).parts if path != Path(root) else ()
            if len(depth) >= max_depth:
                continue
            for file in filenames:
                if len(files) >= max_files:
                    break
                if file.startswith('.'):
                    continue
                file_path = Path(root) / file
                if file_path.suffix.lower() in supported_extensions:
                    files.append(str(file_path))
            if len(files) >= max_files:
                break
                    
        files.sort()
        return jsonify({"status": "success", "files": files, "count": len(files)})
        
    except Exception as e:
        logging.error(f"Error listing files: {e}")
        return jsonify({"error": "Failed to list files"}), 500

@app.route('/import/folder', methods=['POST'])
def import_folder():
    if config is None:
        return jsonify({"error": f"Backend not initialized: {BACKEND_IMPORT_ERROR}"}), 503
        
    try:
        data = request.json or {}
        source_path = data.get('path')
        if not source_path:
            return jsonify({"error": "No path provided"}), 400
        
        import shutil
        src = _resolve_import_source(source_path)
        if src is None:
            return jsonify({"error": "Path not found or invalid"}), 404
        
        count = 0
        last_filename = None
        allowed = ['.txt', '.pdf', '.md', '.docx', '.vtt']
        used_dest_names = set()

        def make_unique_dest_name(rel_path: Path, base_name: str) -> str:
            """Generate a unique flat filename; use parent path prefix when in subdirs."""
            if len(rel_path.parts) > 1:
                flat = "_".join(rel_path.parts)
            else:
                flat = base_name
            safe = _sanitize_library_filename(flat) or base_name
            if safe in used_dest_names:
                stem, ext = Path(safe).stem, Path(safe).suffix
                n = 2
                while f"{stem}_{n}{ext}" in used_dest_names:
                    n += 1
                safe = f"{stem}_{n}{ext}"
            used_dest_names.add(safe)
            return safe

        if src.is_file():
            if src.suffix.lower() in allowed:
                dest_name = make_unique_dest_name(Path(src.name), src.name)
                dest = _resolve_path_under(DOCUMENTS_DIR, dest_name)
                if dest:
                    shutil.copy(src, dest)
                    _write_minimal_sidecar(dest, dest_name)
                    count = 1
                    last_filename = dest_name
        elif src.is_dir():
            for item in src.rglob('*'):
                if not item.is_file():
                    continue
                if item.suffix.lower() not in allowed:
                    continue
                try:
                    rel = item.relative_to(src)
                except ValueError:
                    rel = Path(item.name)
                dest_name = make_unique_dest_name(rel, item.name)
                dest = _resolve_path_under(DOCUMENTS_DIR, dest_name)
                if dest:
                    shutil.copy(item, dest)
                    _write_minimal_sidecar(dest, dest_name)
                    count += 1
                    last_filename = dest_name
        
        result = {"count": count}
        if last_filename and count == 1:
            result["filename"] = last_filename
        return jsonify(result)
    except Exception as e:
        logging.error(f"Import folder error: {e}")
        return jsonify({"error": "Import failed"}), 500

@app.route('/import/paste', methods=['POST'])
def import_paste():
    data = request.json or {}
    title = data.get('title', 'Untitled')
    content = data.get('content', '')
    
    if not content:
        return jsonify({"error": "No content"}), 400
    
    import datetime
    safe_title = "".join([c for c in str(title) if c.isalpha() or c.isdigit() or c == ' ']).rstrip().replace(' ', '_')
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_filename = f"{safe_title}_{timestamp}.txt" if safe_title else f"pasted_{timestamp}.txt"
    filename = _sanitize_library_filename(raw_filename) or f"pasted_{timestamp}.txt"
    dest = _resolve_path_under(DOCUMENTS_DIR, filename)
    if dest is None:
        return jsonify({"error": "Invalid filename"}), 400
    
    with open(dest, "w", encoding="utf-8") as f:
        f.write(content)
    _write_minimal_sidecar(dest, filename)
    return jsonify({"filename": filename})

@app.route('/import/generate-metadata', methods=['POST'])
def generate_import_metadata():
    """Generate metadata for an imported document using LLM analysis."""
    if config is None:
        return jsonify({"error": f"Backend not initialized: {BACKEND_IMPORT_ERROR}"}), 503
    
    data = request.json or {}
    filename = data.get('filename')
    
    if not filename:
        return jsonify({"error": "No filename provided"}), 400
    
    file_path = _resolve_library_file(filename)
    if file_path is None or not file_path.exists():
        return jsonify({"error": "File not found or invalid filename"}), 404
    
    try:
        rel_str = str(file_path.relative_to(DOCUMENTS_DIR)).replace('\\', '/')
        content = config.get_full_text(rel_str)
        
        if not content or content.startswith('[Error'):
            return jsonify({"error": f"Could not read file content: {content}"}), 500
        
        metadata = _generate_import_metadata(rel_str, content)
        
        # Save metadata as JSON alongside the document (file_path is validated)
        metadata_path = file_path.with_suffix('.json')
        with open(metadata_path, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
        
        return jsonify({
            "status": "success",
            "metadata": metadata,
            "metadata_path": str(metadata_path)
        })
    
    except Exception as e:
        logging.error(f"Metadata generation error: {e}")
        return jsonify({"error": f"Metadata generation failed: {str(e)}"}), 500

@app.route('/open-folder', methods=['POST'])
def open_folder():
    folder = request.json.get('folder', 'library')
    if folder == 'library':
        path = DOCUMENTS_DIR
    elif folder == 'generated_content':
        path = OUTPUT_DIR
    else:
        path = OUTPUT_DIR
    path = path.resolve()
    
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)])
    elif sys.platform == "win32":
        os.startfile(path)
    
    return jsonify({"status": "opened"})

# ===== RAG ENDPOINTS =====

@app.route('/rag/chunk', methods=['POST'])
def chunk_document():
    """Chunk a document and add to index."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503
    
    data = request.json
    filename = data.get('filename')
    text = data.get('text')
    chunk_size = data.get('chunk_size', 1000)
    overlap = data.get('overlap', 200)
    
    if not filename or not text:
        return jsonify({"error": "filename and text required"}), 400
    
    try:
        chunker = GenericChunker(chunk_size=chunk_size, overlap=overlap)
        chunks = chunker.chunk_document(text, filename)
        
        # Add to index
        added = indexer.add_chunks(chunks)
        indexer.save()
        
        # Rebuild embeddings if using semantic search
        if retriever.use_semantic:
            retriever.rebuild_embeddings()
        
        return jsonify({
            "status": "success",
            "chunks_created": len(chunks),
            "chunks_added": added
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/rag/reindex', methods=['POST'])
def reindex_all():
    """Rebuild the RAG index from Library documents only (recursive).
    Generated content is not indexed so search and citations use source material only."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503
    
    try:
        all_chunks = []
        chunker = GenericChunker()
        allowed_extensions = {'.txt', '.pdf', '.md', '.docx', '.vtt'}
        processed_files = 0
        
        def scan_and_chunk(root_dir):
            nonlocal processed_files
            if not root_dir.exists():
                return
            for file_path in root_dir.rglob('*'):
                if not file_path.is_file() or file_path.suffix.lower() not in allowed_extensions:
                    continue
                try:
                    chunks = chunker.chunk_file(file_path)
                    rel_str = str(file_path.relative_to(root_dir)).replace('\\', '/')
                    for c in chunks:
                        c['source_file'] = rel_str
                    all_chunks.extend(chunks)
                    processed_files += 1
                except Exception as e:
                    logging.error(f"Error chunking {file_path}: {e}")
        
        scan_and_chunk(DOCUMENTS_DIR)
        # Do not index OUTPUT_DIR (generated_content); keep RAG source-only.

        indexer.rebuild(all_chunks)
        
        if retriever and getattr(retriever, 'use_semantic', False):
            retriever.rebuild_embeddings()
        
        return jsonify({
            "status": "success",
            "total_chunks": len(all_chunks),
            "files_processed": processed_files
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/rag/index-file', methods=['POST'])
def index_single_file():
    """Index a single file that was just imported."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503
    
    data = request.json or {}
    filename = data.get('filename')
    
    if not filename:
        return jsonify({"error": "filename required"}), 400
    
    try:
        file_path = _resolve_library_file(filename)
        if file_path is None or not file_path.exists():
            return jsonify({"error": "Invalid filename or file not found"}), 404
        
        # Chunk the file; use path relative to DOCUMENTS_DIR so index matches sync/library
        chunker = GenericChunker()
        chunks = chunker.chunk_file(file_path)
        rel_str = str(file_path.relative_to(DOCUMENTS_DIR)).replace('\\', '/')
        for c in chunks:
            c['source_file'] = rel_str

        # Enrich chunks with sidecar metadata for SQLite (document_type, date, metadata JSON)
        meta_path = file_path.with_suffix('.json')
        if meta_path.exists():
            try:
                with open(meta_path, 'r', encoding='utf-8') as jf:
                    sidecar = json.load(jf)
                doc_type = sidecar.get('Content Type', sidecar.get('Blog', 'Article')) or 'Article'
                doc_date = sidecar.get('Generated Date', sidecar.get('Import Date', ''))
                title = sidecar.get('Title', '')
                source = sidecar.get('Source', 'Library')
                for c in chunks:
                    c['document_type'] = doc_type
                    if doc_date:
                        c['date'] = doc_date
                    meta = dict(c.get('metadata') or {})
                    if title:
                        meta['title'] = title
                    meta['source_type'] = source
                    c['metadata'] = meta
            except Exception as e:
                logging.warning(f"Could not read sidecar for index enrichment: {e}")

        # Add to SQLite index
        added = indexer.add_chunks(chunks)
        indexer.save()

        # Rebuild embeddings so semantic search includes the new chunks
        if retriever and retriever.use_semantic:
            retriever.rebuild_embeddings()

        return jsonify({
            "status": "success",
            "chunks_added": added,
            "filename": rel_str,
            "total_chunks": len(chunks)
        })
    except Exception as e:
        logging.error(f"Error indexing file {filename}: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/rag/status', methods=['GET'])
def rag_status():
    """Return RAG index backend and stats. Use to confirm SQLite and whether reindex is needed."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG not available", "index_backend": None}), 503
    stats = indexer.stats() if indexer else {}
    total = stats.get("total_chunks", 0)
    return jsonify({
        "index_backend": "sqlite",
        "index_path": stats.get("index_path", ""),
        "total_chunks": total,
        "unique_files": stats.get("unique_files", 0),
        "reindex_recommended": total == 0,
    })


@app.route('/rag/search', methods=['POST'])
def rag_search():
    """Search using RAG retrieval."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503
    
    data = request.json
    query = data.get('query', '')
    top_k = data.get('top_k', 20)
    filters = data.get('filters')
    
    if not query:
        return jsonify({"error": "query required"}), 400
    
    try:
        results = rag_agent.search_documents(query, top_k=top_k, filters=filters)
        return jsonify(results)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def _analyze_style(content: str) -> str:
    """Analyze text to extract a style guide (freeform)."""
    if not config: return ""
    prompt = f"""Analyze the writing style of the following text to create a style emulation guide.
Focus on:
- Sentence structure (length, complexity, rhythm)
- Vocabulary (choice of words, jargon level)
- Tone (voice, emotion, formality)
- Rhetorical devices used

TEXT SAMPLE:
{content[:4000]}

Return specific, actionable instructions on how to write in this exact style. Do not describe the content, only the style. Start with "Write in a style that..."."""
    
    try:
        return config.call_ollama(prompt, model=config.DEFAULT_MODEL, options={"temperature": 0.2})
    except Exception as e:
        logging.error(f"Style analysis failed: {e}")
        return ""


# Cache for tone emulation: (source_key, mtime) -> style_guide_str or rules dict, so we don't re-run LLM every generate
_style_emulation_cache = {}
_STYLE_CACHE_MAX = 50  # limit entries


def _get_emulation_for_library_file(tone_source_file: str):
    """Get style emulation (structured rules) for a library file. Uses cache keyed by path + mtime."""
    path = _resolve_library_file(tone_source_file)
    if path is None or not path.exists():
        return None
    mtime = path.stat().st_mtime
    cache_key = ("library", tone_source_file, mtime)
    if cache_key in _style_emulation_cache:
        return _style_emulation_cache[cache_key]
    content = config.get_full_text(str(path.relative_to(DOCUMENTS_DIR)).replace("\\", "/"))
    if not content or content.startswith("[Error"):
        return None
    try:
        rules = _generate_rules_from_text(content)
    except Exception as e:
        logging.warning(f"Style rules generation failed for {tone_source_file}: {e}")
        return None
    if not rules:
        return None
    while len(_style_emulation_cache) >= _STYLE_CACHE_MAX:
        _style_emulation_cache.pop(next(iter(_style_emulation_cache)))
    _style_emulation_cache[cache_key] = rules
    return rules

@app.route('/rag/generate', methods=['POST'])
def rag_generate():
    """Generate artifact using RAG."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503
    
    data = request.json
    query = data.get('query', '')
    artifact_type = data.get('artifact_type', 'executive_summary')
    tone = data.get('tone', 'Professional')
    instructions = data.get('instructions', '')
    top_k = data.get('top_k', 5)
    model = data.get('model', config.DEFAULT_MODEL if config else 'llama3.2:latest')
    
    # Map selected_docs to source_file filters if provided
    filters = data.get('filters', {})
    selected_docs = data.get('selected_docs', [])
    if selected_docs and 'source_file' not in filters:
        filters['source_file'] = [doc['Filename'] if isinstance(doc, dict) else doc for doc in selected_docs]
        
    system_persona = data.get('system_persona')

    # Handle Tone Emulation (library doc → structured rules, cached so we don't re-analyze every request)
    tone_source_file = data.get('tone_source_file')
    if tone_source_file:
        try:
            logging.info(f"Emulating style from: {tone_source_file}")
            rules = _get_emulation_for_library_file(tone_source_file)
            if rules:
                # Merge persona + dos/donts into system_persona (same format as style-guide dropdown)
                base_persona = (system_persona or "").strip()
                persona = (rules.get("persona") or "").strip()
                dos = rules.get("dos") or []
                donts = rules.get("donts") or []
                parts = [base_persona, persona] if base_persona else [persona]
                if dos or donts:
                    parts.append("\n".join([f"Do: {d}" for d in dos] + [f"Don't: {d}" for d in donts]))
                system_persona = "\n\n".join(p for p in parts if p)
                instructions += f"\n\n[Write in the style of the emulated source: {tone_source_file}. Follow the persona and rules above.]"
                tone = f"Emulated: {tone_source_file}"
        except Exception as e:
            logging.error(f"Tone emulation failed: {e}")
    
    if not query:
        return jsonify({"error": "query required"}), 400
    
    try:
        result = rag_agent.generate_with_rag(
            query=query,
            artifact_type=artifact_type,
            tone=tone,
            additional_instructions=instructions,
            top_k=top_k,
            filters=filters,
            system_persona=system_persona,
            model=model
        )
        
        # Auto-save with context-aware filename (slug from first heading / line)
        safe_type = artifact_type.replace(" ", "_").replace("/", "_")
        slug = _content_slug(result.get('content', ''))
        prefix = f"RAG_{safe_type}_{slug}" if slug else f"RAG_{safe_type}"
        auto_save_path = config.export_to_file(
            result['content'],
            "md",
            filename_prefix=prefix,
            artifact_type=artifact_type
        ) if config else None
        
        result['auto_saved_path'] = str(auto_save_path) if auto_save_path else None
        
        # Generate and save metadata for generated documents
        if auto_save_path:
            try:
                metadata = _generate_document_metadata(
                    content=result['content'],
                    artifact_type=artifact_type,
                    tone=tone,
                    query=query,
                    sources=result.get('sources', []),
                    filepath=auto_save_path,
                    chunks=result.get('chunks')
                )
                
                # Save metadata as JSON alongside the markdown file
                metadata_path = Path(auto_save_path).with_suffix('.json')
                with open(metadata_path, 'w', encoding='utf-8') as f:
                    json.dump(metadata, f, indent=2, ensure_ascii=False)
                
                result['metadata_path'] = str(metadata_path)
                result['metadata'] = metadata
            except Exception as e:
                logging.warning(f"Failed to generate metadata: {e}")
        
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def _get_sources_metadata(citation_basenames: list) -> list:
    """
    Resolve citation basenames to library document metadata (title, author, date, filename).
    Returns list of dicts with keys: title, author, date, filename. Used for Sources section and sidecar.
    """
    if not citation_basenames:
        return []
    library = []
    if METADATA_JSON.exists():
        try:
            with open(METADATA_JSON, 'r', encoding='utf-8') as f:
                library = json.load(f)
        except Exception as e:
            logging.warning(f"Could not read library metadata: {e}")
            return []
    if not library:
        return []

    def filename_matches(doc_filename: str, base_name: str) -> bool:
        fn = (doc_filename or "").replace("\\", "/")
        return fn == base_name or fn.endswith("/" + base_name)

    seen = set()
    result = []
    for doc in library:
        fn = doc.get("Filename") or ""
        base = Path(fn).name
        if base not in seen and any(filename_matches(fn, c) for c in citation_basenames):
            seen.add(base)
            title = doc.get("Title") or doc.get("Document Title") or base or "Untitled"
            author = doc.get("Author") or ""
            date = doc.get("Generated Date") or doc.get("Import Date") or doc.get("Document Date") or ""
            result.append({"title": title, "author": author, "date": date, "filename": fn})
    return result


def _build_sources_section(citation_basenames: list) -> str:
    """
    Build a "Sources" / "Works Cited" markdown section from library metadata for the given citation filenames.
    """
    entries_meta = _get_sources_metadata(citation_basenames)
    if not entries_meta:
        return ""
    lines = ["## Sources", ""]
    for i, e in enumerate(entries_meta, 1):
        parts = [e["title"]]
        if e.get("author"):
            parts.append(e["author"])
        if e.get("date"):
            parts.append(e["date"])
        lines.append(f"{i}. " + ". ".join(parts))
    lines.append("")
    return "\n".join(lines)


def _resolve_outline_path(path_str: str):
    """Resolve outline path to a file under OUTPUT_DIR or absolute path under OUTPUT_DIR. Returns Path or None."""
    if path_str is None or (isinstance(path_str, str) and not path_str.strip()):
        return None
    path_str = str(path_str).strip()
    p = Path(path_str)
    if not p.is_absolute():
        p = OUTPUT_DIR / path_str
    try:
        p = p.resolve()
        p.relative_to(OUTPUT_DIR.resolve())
    except (ValueError, OSError):
        logging.warning("Outline path not under OUTPUT_DIR or invalid: %s", path_str)
        return None
    if not p.exists():
        logging.warning("Outline file does not exist: %s", p)
        return None
    return p


@app.route('/outlines', methods=['GET'])
def list_outlines():
    """List saved outlines from the outlines subfolder inside generated_content."""
    try:
        # Use same base as export: generated_content under config (or root_dir)
        base = OUTPUT_DIR.resolve() if hasattr(OUTPUT_DIR, 'resolve') else Path(OUTPUT_DIR)
        outlines_dir = base / "outlines"
        outlines_dir.mkdir(parents=True, exist_ok=True)
        logging.info(f"Listing outlines from: {outlines_dir}")
        result = []
        for f in sorted(outlines_dir.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
            meta_path = f.with_suffix('.json')
            title = f.stem
            if meta_path.exists():
                try:
                    with open(meta_path, 'r', encoding='utf-8') as jf:
                        meta = json.load(jf)
                        title = meta.get('Title', title)
                except Exception:
                    pass
            result.append({"path": str(f.resolve()), "filename": f.name, "title": title})
        return jsonify(result)
    except Exception as e:
        outlines_path = (OUTPUT_DIR / "outlines") if hasattr(OUTPUT_DIR, '__truediv__') else str(OUTPUT_DIR) + "/outlines"
        logging.exception("list_outlines failed for %s: %s", outlines_path, e)
        return jsonify([])


@app.route('/outlines/save-from-chat', methods=['POST'])
def save_outline_from_chat():
    """
    Save a chat response as an outline. Writes the response text to generated_content/outlines
    and saves sources/chunks as JSON metadata so First Draft can use them for citations.
    Body: content (required), sources (list, optional), query (optional).
    """
    data = request.json or {}
    content = (data.get('content') or '').strip()
    sources = data.get('sources') or []
    query = (data.get('query') or '').strip()

    if not content:
        return jsonify({"error": "content required"}), 400

    try:
        base = OUTPUT_DIR.resolve() if hasattr(OUTPUT_DIR, 'resolve') else Path(OUTPUT_DIR)
        outlines_dir = base / "outlines"
        outlines_dir.mkdir(parents=True, exist_ok=True)

        title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else (query[:80] if query else "Chat outline")
        safe_stem = "".join(c for c in title if c.isalnum() or c in ' ._-')[:60].strip().replace(' ', '_')
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"Chat_Outline_{safe_stem}_{timestamp}.md" if safe_stem else f"Chat_Outline_{timestamp}.md"
        filepath = outlines_dir / filename
        filepath.write_text(content, encoding='utf-8')

        sources_used = [s.get('file', '') or s.get('source_file', '') for s in sources]
        chunks = []
        for s in sources:
            f = s.get('file', '') or s.get('source_file', '')
            t = s.get('text', '') or s.get('preview', '')
            if f or t:
                chunks.append({"source_file": f, "text": t})

        metadata = _generate_document_metadata(
            content=content,
            artifact_type='Outline',
            tone='Professional',
            query=query or title,
            sources=[{"file": f} for f in sources_used],
            filepath=str(filepath),
            chunks=chunks if chunks else None
        )
        metadata["Title"] = title
        metadata_path = filepath.with_suffix('.json')
        with open(metadata_path, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
        return jsonify({
            "saved_path": str(filepath),
            "metadata_path": str(metadata_path),
            "title": title,
        })
    except Exception as e:
        logging.exception("save_outline_from_chat failed: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route('/first-draft', methods=['POST'])
def first_draft():
    """
    Write a first draft from one or more outlines. Uses outline metadata Chunks (if present) for grounding and citations.
    Body: outline_path (single path), outline_paths (list of paths), OR outline_content (string); optional prompt, model.
    """
    if config is None:
        return jsonify({"error": "Backend not initialized"}), 503
    data = request.json or {}
    outline_path = data.get('outline_path')
    outline_paths = data.get('outline_paths')
    if outline_paths is not None and not isinstance(outline_paths, list):
        outline_paths = [outline_paths]
    if not outline_paths and outline_path:
        outline_paths = [outline_path]
    outline_content = data.get('outline_content', '').strip()
    prompt_extra = (data.get('prompt') or '').strip()
    model = data.get('model') or config.DEFAULT_MODEL
    target_length = data.get('target_length')  # optional, e.g. 800
    tone = (data.get('tone') or '').strip()  # optional, e.g. Professional, Friendly
    target_audience = (data.get('target_audience') or '').strip()  # optional
    persona = (data.get('persona') or '').strip()  # optional: preset voice/lens (e.g. historian, psychologist)

    chunks = []
    if outline_paths:
        outline_parts = []
        for op in outline_paths:
            op_str = str(op).strip() if op is not None else ""
            if not op_str:
                continue
            path = _resolve_outline_path(op_str)
            if not path:
                return jsonify({"error": f"Outline file not found or path invalid: {op_str!r}"}), 400
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    outline_parts.append(f.read())
            except Exception as e:
                return jsonify({"error": str(e)}), 500
            meta_path = path.with_suffix('.json')
            if meta_path.exists():
                try:
                    with open(meta_path, 'r', encoding='utf-8') as jf:
                        meta = json.load(jf)
                        these = meta.get('Chunks') or meta.get('chunks') or []
                        chunks.extend(these)
                except Exception:
                    pass
        if not outline_parts:
            return jsonify({"error": "No valid outline paths provided"}), 400
        outline_content = "\n\n--- Next outline ---\n\n".join(outline_parts)
    elif outline_path:
        path = _resolve_outline_path(outline_path)
        if not path:
            return jsonify({"error": "Outline file not found or path invalid"}), 400
        try:
            with open(path, 'r', encoding='utf-8') as f:
                outline_content = f.read()
        except Exception as e:
            return jsonify({"error": str(e)}), 500
        meta_path = path.with_suffix('.json')
        if meta_path.exists():
            try:
                with open(meta_path, 'r', encoding='utf-8') as jf:
                    meta = json.load(jf)
                    chunks = meta.get('Chunks') or meta.get('chunks') or []
            except Exception:
                pass
    else:
        chunks = data.get('chunks') or []

    if not outline_content:
        return jsonify({"error": "outline_path or outline_content required"}), 400

    # Track what was used for sidecar: outline paths (if any) and whether outline came from paste/chat
    outlines_used = []
    if outline_paths:
        outlines_used = [str(op).strip() for op in outline_paths if op]
    elif outline_path:
        outlines_used = [str(outline_path).strip()]
    outline_content_preview = outline_content[:500] if not (outline_paths or outline_path) else None

    # Build context from saved chunks; use basename-only for File: so citations match library
    context_block = ""
    valid_citation_names = []
    if chunks:
        for i, c in enumerate(chunks, 1):
            raw_src = c.get('source_file', '') or c.get('file', '')
            src = Path(raw_src).name if raw_src else ""
            if src and src not in valid_citation_names:
                valid_citation_names.append(src)
            text = c.get('text', '') or c.get('preview', '')
            context_block += f"\n═══ SOURCE {i} ═══\nFile: {src}\n\n{text}\n\n"
        logging.info(f"First draft: loaded {len(chunks)} chunks, citation names: {valid_citation_names}")
    else:
        logging.warning("First draft: no chunks found for this outline. Draft will be instructed not to invent sources.")

    citation_rule = ""
    if valid_citation_names:
        names_list = ", ".join(repr(n) for n in valid_citation_names)
        citation_rule = f" You may ONLY cite these exact source names (copy them exactly): {names_list}. FORBIDDEN: Do not cite, mention, or refer to any source, document, study, or publication that is not in this list. Every fact or quote must come from the SOURCE CHUNKS below and use one of these names."

    length_instruction = ""
    if isinstance(target_length, (int, float)) and target_length > 0:
        length_instruction = f" Aim for approximately {int(target_length)} words so the piece is substantial and well-developed."
    tone_instruction = ""
    if tone:
        tone_instruction = f" Tone: {tone}. Keep the narrative voice consistent with this."
    audience_instruction = ""
    if target_audience:
        audience_instruction = f" Target audience: {target_audience}. Write so the content fits and engages this audience (vocabulary, examples, and depth)."

    persona_block = (persona + "\n\n") if persona else ""
    system = f"""{persona_block}You are writing a strong first draft of a blog post or essay. The draft must include ALL the information in the outline—every section, bullet, and key point—expanded into full prose. Do not summarize or drop outline content; cover everything.{length_instruction}{tone_instruction}{audience_instruction}

SOURCES AND CITATIONS (critical — follow strictly):
- You may use ONLY the SOURCE CHUNKS provided below for facts, quotes, numbers, names, and dates. Every factual claim or direct quote MUST be traceable to a specific chunk. After any fact or quote, cite the chunk's File name (e.g. "According to [filename], ..." or "... (see [filename]).").{citation_rule}
- Do NOT invent, assume, or cite any source not in the SOURCE CHUNKS list. Do NOT add specific numbers, names, dates, or quotes that do not appear in the chunks. If the outline mentions a person, place, or event, include ONLY details that appear in the chunks—do not fill in from general knowledge.
- If no source chunks are provided, do not add any citations or references to named sources; write from the outline only.

STRUCTURE AND COVERAGE:
- Follow the outline's structure: each outline section or main point becomes at least one full paragraph (or more if the outline has subsections). Do not collapse multiple outline points into one short paragraph; give each point proper development.
- **Introduction:** One or more paragraphs that set up the topic and draw the reader in. If the outline has an intro or key theme, cover it here.
- **Body:** For every section, heading, or bullet in the outline, write at least one well-developed paragraph. Use SOURCE CHUNKS for facts and quotes; cite the exact File name. Do not omit any outline point.
- **Conclusion:** One or more paragraphs that close the narrative and leave a clear takeaway. If the outline has concluding points, include them.

REQUIREMENTS:
- Include every part of the outline. The draft must be at least as comprehensive as the outline, not a shortened version. Expand outline bullets into full paragraphs with citations from the SOURCE CHUNKS where applicable.
- Start with the post title as # heading. Use ## subheadings for main sections if the outline has them. Vary sentence length. No meta-commentary. Output only the draft in Markdown."""

    user = f"""--- OUTLINE (you must include every section and point below; expand each into full paragraph(s) with citations from SOURCE CHUNKS where applicable) ---\n{outline_content}\n--- END OUTLINE ---\n\n"""
    if context_block:
        user += f"""--- SOURCE CHUNKS (these are your ONLY sources; every fact or quote must come from here and cite the File name shown) ---\n{context_block}\n--- END SOURCES ---\n\n"""
        if valid_citation_names:
            user += f"Allowed citation names (you may ONLY use these, no other source names): {', '.join(valid_citation_names)}\n\n"
    else:
        user += "No source chunks were provided with this outline. Do not invent or cite any sources, studies, or documents. Write from the outline content only; do not add fake citations.\n\n"
    if prompt_extra:
        user += f"Additional instructions: {prompt_extra}\n\n"
    user += """Write the first draft now. Cover every part of the outline above—do not omit or summarize away any section or bullet. Expand each into full prose. Use SOURCE CHUNKS for facts and quotes; cite only the exact file names from the SOURCE CHUNKS list. Do not make up sources or facts not present in the chunks."""

    try:
        full_prompt = f"{system}\n\n{user}"
        draft = config.call_ollama(full_prompt, model=model, options={"temperature": 0.4, "num_ctx": 8192})
        draft = draft.strip()

        # Append Sources section from library metadata (title, author, date)
        if valid_citation_names:
            sources_block = _build_sources_section(valid_citation_names)
            if sources_block:
                draft = draft.rstrip() + "\n\n" + sources_block

        # Auto-save draft and write JSON sidecar for Polish and traceability (context-aware filename from title)
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = _content_slug(draft)
        blog_dir = OUTPUT_DIR / "blog_posts"
        blog_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{slug}_{timestamp}" if slug else f"FirstDraft_{timestamp}"
        save_path = blog_dir / f"{stem}.md"
        with open(save_path, 'w', encoding='utf-8') as f:
            f.write(draft)

        # Sidecar metadata: outlines used, full outline for Polish, prompt, sources, and fields for Polish
        sources_meta = _get_sources_metadata(valid_citation_names)
        word_count = len(draft.split())
        outline_for_sidecar = (outline_content[:30000] + "...") if len(outline_content) > 30000 else outline_content
        sidecar = {
            "draft_filename": save_path.name,
            "generated_at": datetime.now().isoformat(),
            "outlines_used": outlines_used,
            "outline_content_preview": outline_content_preview,
            "outline_content": outline_for_sidecar or None,
            "prompt": prompt_extra or None,
            "persona": persona or None,
            "target_length": int(target_length) if isinstance(target_length, (int, float)) and target_length > 0 else None,
            "tone": tone or None,
            "target_audience": target_audience or None,
            "model": model,
            "sources": sources_meta,
            "citation_filenames": valid_citation_names,
            "word_count": word_count,
        }
        sidecar_path = save_path.with_suffix('.json')
        try:
            with open(sidecar_path, 'w', encoding='utf-8') as f:
                json.dump(sidecar, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logging.warning(f"Could not write first-draft sidecar: {e}")

        return jsonify({
            "status": "success",
            "content": draft,
            "auto_saved_path": str(save_path),
            "metadata_path": str(sidecar_path),
        })
    except Exception as e:
        logging.error(f"First draft failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/save-as', methods=['POST'])
def save_as():
    """
    Write content to a file at the given path (from Electron save dialog).
    Body: content (string), path (string, absolute or relative to OUTPUT_DIR).
    """
    data = request.json or {}
    content = data.get('content')
    path_str = data.get('path')
    if path_str is None or not path_str.strip():
        return jsonify({"error": "path required"}), 400
    path_str = str(path_str).strip().replace('\\', '/')
    try:
        p = Path(path_str)
        if not p.is_absolute():
            p = (OUTPUT_DIR / path_str).resolve()
        p = p.resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(content if content is not None else '')
        return jsonify({"path": str(p)})
    except Exception as e:
        logging.error(f"save-as failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/rag/chat', methods=['POST'])
def rag_chat():
    """Chat with RAG agent."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503
    
    data = request.json
    data = data or {}
    message = data.get('message', '')
    history = data.get('history', [])
    system_persona = data.get('system_persona')
    top_k = data.get('top_k', 5)
    filters = data.get('filters') or {}
    model = data.get('model')

    # Normalize filters: frontend may send filename, indexer expects source_file
    if 'filename' in filters and 'source_file' not in filters:
        filters = dict(filters)
        filters['source_file'] = filters.pop('filename')
    selected_docs = data.get('selected_docs', [])
    if selected_docs and 'source_file' not in filters:
        filters = dict(filters) if filters else {}
        filters['source_file'] = [d.get('Filename', d) if isinstance(d, dict) else d for d in selected_docs]
    
    if not message:
        return jsonify({"error": "message required"}), 400
    
    try:
        result = rag_agent.chat_with_rag(
            message=message,
            history=history,
            system_persona=system_persona,
            top_k=top_k,
            filters=filters if filters else None,
            model=model
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/rag/chat/stream', methods=['POST'])
def rag_chat_stream():
    """Stream chat response as NDJSON."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503

    data = request.json or {}
    message = data.get('message', '')
    history = data.get('history', [])
    system_persona = data.get('system_persona')
    top_k = data.get('top_k', 5)
    filters = data.get('filters') or {}
    model = data.get('model')
    if 'filename' in filters and 'source_file' not in filters:
        filters = dict(filters)
        filters['source_file'] = filters.pop('filename')
    selected_docs = data.get('selected_docs', [])
    if selected_docs and 'source_file' not in filters:
        filters = dict(filters) if filters else {}
        filters['source_file'] = [d.get('Filename', d) if isinstance(d, dict) else d for d in selected_docs]
    if not message:
        return jsonify({"error": "message required"}), 400

    def generate():
        try:
            for item in rag_agent.chat_with_rag_stream(
                message=message,
                history=history,
                system_persona=system_persona,
                top_k=top_k,
                filters=filters if filters else None,
                model=model
            ):
                yield json.dumps(item, ensure_ascii=False) + "\n"
        except Exception as e:
            yield json.dumps({"chunk": f"Error: {str(e)}", "done": True, "sources": []}) + "\n"

    return Response(
        stream_with_context(generate()),
        mimetype='application/x-ndjson',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'}
    )


@app.route('/rag/stats', methods=['GET'])
def rag_stats():
    """Get RAG system statistics."""
    if not RAG_AVAILABLE:
        return jsonify({"error": "RAG system not available"}), 503

    try:
        stats = indexer.stats()
        stats['semantic_search_enabled'] = retriever.use_semantic if retriever else False
        return jsonify(stats)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/reset', methods=['POST'])
def reset_vault():
    """
    Reset generated content and rebuild the RAG index.

    This is used by the Settings "Nuke the Vault" action.
    - Deletes all files in OUTPUT_DIR (generated_content)
    - Attempts to fully reindex documents for RAG if available
    """
    if config is None:
        return jsonify({"status": "error", "error": f"Backend not initialized: {BACKEND_IMPORT_ERROR}"}), 503

    try:
        import shutil

        # 1) Clear generated content directory
        try:
            if config.OUTPUT_DIR.exists():
                for item in config.OUTPUT_DIR.iterdir():
                    if item.is_file():
                        item.unlink()
                    elif item.is_dir():
                        shutil.rmtree(item)
        except Exception as e:
            logging.warning(f"Failed to fully clear OUTPUT_DIR: {e}")

        # 2) Rebuild RAG index if available
        reindex_summary = None
        if RAG_AVAILABLE and indexer:
            try:
                # Reuse the existing /rag/reindex implementation
                resp = reindex_all()
                # resp is a Flask Response; try to extract JSON payload
                try:
                    reindex_summary = resp.get_json()
                except Exception:
                    reindex_summary = None
            except Exception as e:
                logging.error(f"Error during reindex in /reset: {e}")

        return jsonify({
            "status": "success",
            "reindexed": bool(reindex_summary),
            "details": reindex_summary,
        })
    except Exception as e:
        logging.error(f"Vault reset error: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500

if __name__ == "__main__":
    # Run on port 5001 to avoid MacOS AirPlay conflict
    print("DEBUG: Starting Flask app run on port 5001...", file=sys.stdout, flush=True)
    app.run(host="127.0.0.1", port=5001, debug=False)
