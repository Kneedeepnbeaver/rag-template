# RAG Template Architecture

## Overview

The RAG Template is a desktop application built with Electron, React, and Python. It provides a complete RAG (Retrieval-Augmented Generation) system for document processing, indexing, and AI-powered analysis.

## System Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Electron App                         │
│  ┌──────────────┐         ┌──────────────┐            │
│  │  Main Process│         │  Renderer    │            │
│  │  (Node.js)   │◄───────►│  (React)     │            │
│  └──────┬───────┘  IPC    └──────────────┘            │
│         │                                                │
│         │ Spawns                                          │
└─────────┼────────────────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────────────────────┐
│              Python Flask Backend                       │
│  ┌──────────────────────────────────────────┐         │
│  │  API Server (server_rag.py)               │         │
│  │  - RESTful endpoints                      │         │
│  │  - Document management                    │         │
│  │  - RAG operations                        │         │
│  └──────────────────────────────────────────┘         │
└─────────────────────────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────────────────────┐
│              RAG System                                 │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐            │
│  │ Chunker  │─►│ Indexer  │─►│ Retriever│            │
│  └──────────┘  └──────────┘  └────┬─────┘            │
│                                     │                   │
│                              ┌──────▼─────┐            │
│                              │   Agent    │            │
│                              └────────────┘            │
└─────────────────────────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────────────────────┐
│              Data Storage                                │
│  - documents/          (source files)                    │
│  - document_chunks/   (index.jsonl)                      │
│  - generated_content/ (output files)                     │
│  - document_metadata.json                                │
└─────────────────────────────────────────────────────────┘
```

## Component Details

### Frontend (Electron + React)

**Main Process** (`electron/main.js`)
- Window management
- Python server spawning
- IPC handlers for native dialogs
- Menu creation

**Renderer Process** (`src/`)
- React application
- Views: Library, Analysis, Chat, Import, Settings
- Contexts: OracleContext for state management
- Components: Sidebar, etc.

**Communication**
- IPC (Inter-Process Communication) for native dialogs
- HTTP REST API to Python backend (localhost:5001)

### Backend (Python Flask)

**API Server** (`api/server_rag.py`)
- RESTful endpoints
- Document import/management
- RAG operations (chunk, index, search, generate)
- Health checks and status

**Core Utilities** (`backend_core/`)
- `config.py`: Configuration management, paths, utilities
- `normalizer.py`: Text normalization (VTT, case conversion, PII removal)

### RAG System (`rag/`)

**Chunker** (`chunker.py`)
- Smart text chunking at sentence boundaries
- Configurable chunk size and overlap
- Metadata extraction (configurable patterns)
- PDF and text file support

**Indexer** (`indexer.py`)
- JSONL-based chunk storage
- Keyword search with relevance scoring
- Metadata filtering
- Statistics and management

**Retriever** (`retriever.py`)
- Hybrid retrieval (keyword + semantic)
- Embedding-based semantic search (optional)
- Combined scoring algorithm
- Graceful fallback to keyword-only

**Agent** (`agent.py`)
- RAG-powered generation
- Configurable prompts (from `config/artifacts.json`)
- Chat interface
- Source citation tracking

## Data Flow

### Document Import Flow

```
1. User imports file
   ↓
2. File copied to documents/
   ↓
3. Backend extracts metadata (optional)
   ↓
4. File chunked by GenericChunker
   ↓
5. Chunks added to DocumentIndexer
   ↓
6. Index saved to document_chunks/index.jsonl
   ↓
7. Embeddings built (if semantic search enabled)
   ↓
8. Metadata saved to document_metadata.json
```

### Search Flow

```
1. User enters query
   ↓
2. Frontend sends POST /rag/search
   ↓
3. HybridRetriever.retrieve()
   ├─► Keyword search (DocumentIndexer)
   └─► Semantic search (embeddings)
   ↓
4. Results combined and scored
   ↓
5. Top-k chunks returned
   ↓
6. Frontend displays results
```

### Generation Flow

```
1. User selects documents + artifact type
   ↓
2. Frontend sends POST /rag/generate
   ↓
3. RAGAgent.generate_with_rag()
   ├─► Retrieve relevant chunks
   ├─► Build context from chunks
   ├─► Load prompt template from config
   └─► Call Ollama API
   ↓
4. Generated content returned
   ↓
5. Auto-saved to generated_content/
   ↓
6. Frontend displays result
```

## Configuration System

### Configuration Files

1. **`config/app.json`**
   - App metadata (name, version, branding)
   - Feature toggles

2. **`config/artifacts.json`**
   - Artifact type definitions
   - System prompts
   - Instruction templates

3. **`config/metadata_patterns.json`**
   - Regex patterns for metadata extraction
   - Extraction settings

4. **`config/features.json`**
   - Feature toggles
   - UI visibility controls

### Configuration Loading

- Backend: `backend_core/config.py` loads JSON configs
- Frontend: Fetches configs via HTTP or loads from localStorage
- Hot reload: Configs can be reloaded without restart

## Extension Points

### 1. Custom Metadata Extraction

Create custom extractor in `config/customization/metadata_extractors.py`:

```python
def extract_custom_metadata(text: str, filename: str) -> dict:
    # Your extraction logic
    return {"custom_field": "value"}
```

### 2. Custom Artifact Types

Add to `config/artifacts.json`:

```json
{
  "id": "custom_artifact",
  "name": "Custom Artifact",
  "systemPrompt": "...",
  "instructionTemplate": "..."
}
```

### 3. Custom Views

Add new React components in `electron-app/src/views/` and register in `App.tsx`.

### 4. Custom Prompt Templates

Modify `config/artifacts.json` or create custom template system.

## Performance Considerations

### Indexing
- Chunking: ~1000 chars/ms
- Indexing: ~100 chunks/second
- Embeddings: ~200ms per 100 chunks (first run)

### Search
- Keyword search: <100ms for 1000 chunks
- Semantic search: ~200ms for 1000 chunks
- Hybrid search: ~250ms (combines both)

### Generation
- Depends on LLM (Ollama): 10-30 seconds typical

### Optimization Tips
1. Use appropriate chunk size (1000-1500 chars)
2. Enable semantic search only if needed
3. Batch index updates
4. Cache embeddings
5. Use filters to narrow search space

## Security

- **Local Processing**: All data stays on device
- **No Cloud Dependencies**: Works offline (with local LLM)
- **Input Validation**: All user inputs validated
- **Path Sanitization**: Prevents path traversal attacks
- **Secure IPC**: Electron IPC properly secured

## Deployment

### Development
- Python: `python server_rag.py`
- Electron: `npm run dev`

### Production
- Build Python: `npm run build:python` (PyInstaller)
- Build React: `npm run build` (Vite)
- Package: `npm run make` (Electron Forge)

### Distribution
- macOS: DMG in `release/`
- Windows: NSIS installer in `release/`
- Linux: AppImage in `release/`

## Future Enhancements

- Vector database integration (Chroma, Pinecone)
- Advanced filtering (date ranges, complex queries)
- Batch processing API
- Caching layer
- Analytics dashboard
- Multi-modal support (images, tables)
