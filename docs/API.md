# API Documentation

Complete API reference for the RAG Template backend.

## Base URL

All endpoints are served at `http://localhost:5001`

## Core Endpoints

### Health Check

**GET** `/health`

Returns system status and RAG availability.

**Response:**
```json
{
  "status": "ok",
  "rag_available": true,
  "semantic_status": "ready",
  "index_stats": {
    "total_chunks": 245,
    "unique_files": 18
  }
}
```

### Library Management

**GET** `/library`

Returns all documents in the library.

**Response:**
```json
[
  {
    "Filename": "document.txt",
    "Document Title": "My Document",
    "Document Date": "2024-01-15",
    "Summary": "Document summary..."
  }
]
```

**POST** `/library/search`

Search documents by query.

**Request:**
```json
{
  "query": "search term"
}
```

**Response:**
```json
[
  {
    "Filename": "document.txt",
    "Document Title": "My Document",
    ...
  }
]
```

**POST** `/library/update`

Update metadata for a document.

**Request:**
```json
{
  "Filename": "document.txt",
  "Document Title": "Updated Title",
  "Summary": "Updated summary"
}
```

**Response:**
```json
{
  "status": "success",
  "message": "Metadata updated"
}
```

### Models

**GET** `/models`

List available Ollama models.

**Response:**
```json
["llama3.2:latest", "phi3:latest"]
```

### Import

**POST** `/import/folder`

Import files from a folder.

**Request:**
```json
{
  "path": "/path/to/folder"
}
```

**Response:**
```json
{
  "count": 5
}
```

**POST** `/import/paste`

Import pasted content.

**Request:**
```json
{
  "title": "My Document",
  "content": "Document content here..."
}
```

**Response:**
```json
{
  "filename": "My_Document_20240115_123456.txt"
}
```

### Generation

**POST** `/generate`

Generate artifact from selected documents (non-RAG).

**Request:**
```json
{
  "selected_docs": [
    {"Filename": "doc1.txt", ...}
  ],
  "artifact_type": "Executive Summary",
  "tone": "Professional",
  "instructions": "Focus on key points",
  "model": "llama3.2:latest"
}
```

**Response:**
```json
{
  "markdown": "# Executive Summary\n\n...",
  "auto_saved_path": "/path/to/file.md"
}
```

## RAG Endpoints

### Chunking

**POST** `/rag/chunk`

Chunk a document and add to index.

**Request:**
```json
{
  "filename": "document.txt",
  "text": "Document content...",
  "chunk_size": 1000,
  "overlap": 200
}
```

**Response:**
```json
{
  "status": "success",
  "chunks_created": 15,
  "chunks_added": 15
}
```

### Indexing

**POST** `/rag/reindex`

Rebuild the entire index from all documents.

**Response:**
```json
{
  "status": "success",
  "total_chunks": 245,
  "files_processed": 18
}
```

**POST** `/rag/index-file`

Index a single file.

**Request:**
```json
{
  "filename": "document.txt"
}
```

**Response:**
```json
{
  "status": "success",
  "chunks_added": 15,
  "filename": "document.txt",
  "total_chunks": 15
}
```

### Search

**POST** `/rag/search`

Search using RAG retrieval.

**Request:**
```json
{
  "query": "climate policy",
  "top_k": 10,
  "filters": {
    "source_file": ["doc1.txt", "doc2.txt"]
  }
}
```

**Response:**
```json
[
  {
    "id": "uuid",
    "text": "Chunk text...",
    "file": "document.txt",
    "relevance": 95.5,
    "chunk_index": 0,
    "total_chunks": 5
  }
]
```

### Generation

**POST** `/rag/generate`

Generate artifact using RAG.

**Request:**
```json
{
  "query": "housing affordability",
  "artifact_type": "executive_summary",
  "tone": "Professional",
  "instructions": "Focus on urban areas",
  "top_k": 5,
  "filters": {
    "source_file": ["doc1.txt"]
  },
  "system_persona": "You are a policy analyst..."
}
```

**Response:**
```json
{
  "content": "# Executive Summary\n\n...",
  "sources": [
    {
      "file": "document.txt",
      "relevance": 95.5,
      "preview": "Text preview..."
    }
  ],
  "chunks_used": 5,
  "query": "housing affordability",
  "artifact_type": "executive_summary",
  "auto_saved_path": "/path/to/file.md"
}
```

### Chat

**POST** `/rag/chat`

Chat with RAG agent.

**Request:**
```json
{
  "message": "What are the main points?",
  "history": [
    {"role": "user", "content": "Previous question"},
    {"role": "assistant", "content": "Previous answer"}
  ],
  "system_persona": "You are a helpful assistant...",
  "top_k": 5,
  "filters": {
    "source_file": ["doc1.txt"]
  }
}
```

**Response:**
```json
{
  "answer": "Based on the documents...",
  "sources": [
    {
      "file": "document.txt",
      "relevance": 95.5,
      "text": "Full chunk text..."
    }
  ],
  "chunks_used": 5
}
```

### Statistics

**GET** `/rag/stats`

Get RAG system statistics.

**Response:**
```json
{
  "total_chunks": 245,
  "total_words": 50000,
  "unique_files": 18,
  "document_types": {
    "document": 18
  },
  "index_path": "/path/to/index.jsonl",
  "index_size_mb": 2.5,
  "semantic_search_enabled": true
}
```

### Preview

**POST** `/rag/preview`

Preview chunks that would be used for generation.

**Request:**
```json
{
  "query": "climate policy",
  "top_k": 10,
  "min_relevance": 35,
  "filters": {
    "source_file": ["doc1.txt"]
  }
}
```

**Response:**
```json
{
  "chunks": [
    {
      "id": "uuid",
      "text": "Chunk text...",
      "file": "document.txt",
      "relevance": 95.5
    }
  ],
  "total_chunks": 10,
  "total_words": 5000,
  "total_chars": 25000,
  "estimated_tokens": 6500
}
```

## Error Responses

All endpoints may return error responses:

```json
{
  "error": "Error message here"
}
```

Common HTTP status codes:
- `400` - Bad Request (missing/invalid parameters)
- `404` - Not Found (resource doesn't exist)
- `500` - Internal Server Error
- `503` - Service Unavailable (RAG system not available)

## Rate Limiting

Currently no rate limiting is implemented. Consider adding for production use.

## CORS

CORS is enabled for all origins in development. Restrict in production.
