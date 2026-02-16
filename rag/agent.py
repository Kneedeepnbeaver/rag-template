"""
Generic RAG Agent

Combines retrieval and generation for RAG applications.
Loads artifact types and prompts from configuration.

Philosophy — two missions:
  Mission One (Research): Library and Chat. Explore, search, answer questions,
  summarize, suggest. The agent helps users find and understand their sources.
  Mission Two (Content Generation): Stenographer, documentor. When generating artifacts
  (outlines, articles, reports, etc.), the agent uses ONLY the research available to
  document the ideas. It does not invent, pad with generic content, or go beyond
  the retrieved sources; it documents what the research says.
"""

import logging
import requests
import json
from typing import List, Dict, Optional, Any
from .retriever import HybridRetriever
from .indexer import DocumentIndexer, ChunkRecord
from pathlib import Path
import sys

# Add parent to path for config import
sys.path.insert(0, str(Path(__file__).parent.parent))
from backend_core.config import (
    get_artifacts_config,
    merge_prompt_rules,
    render_system_rules,
    render_user_directives,
)

logger = logging.getLogger(__name__)

# Mission Two: role preamble — grounded in research but with room for natural writing
MISSION_TWO_PREAMBLE = """You are operating in **Mission Two: Content Writer, Stenographer, Documentor**.
Ground your content in the research provided: facts, ideas, and substance should come from the retrieved sources. Write with natural flow and voice; the goal is an engaging read that stays true to the outline and the research, not a rigid or over-cited report. Style and persona rules are guidelines to shape tone—apply them in a way that keeps the writing readable and varied."""


class RAGAgent:
    """
    RAG agent for document analysis and generation.
    
    Combines document retrieval with LLM generation for
    context-aware content creation.
    """
    
    def __init__(
        self,
        indexer: DocumentIndexer,
        retriever: Optional[HybridRetriever] = None,
        ollama_url: str = "http://localhost:11434",
        model: str = "llama3.2:latest"
    ):
        """
        Initialize the RAG agent.
        
        Args:
            indexer: Document indexer
            retriever: Hybrid retriever (creates one if not provided)
            ollama_url: Ollama API URL
            model: LLM model name
        """
        self.indexer = indexer
        self.retriever = retriever or HybridRetriever(indexer)
        self.ollama_url = ollama_url
        self.model = model
        self.artifacts_config = get_artifacts_config()
    
    def _get_artifact_config(self, artifact_type: str) -> Dict:
        """Get artifact configuration from config file."""
        artifacts = self.artifacts_config.get('artifacts', [])
        for artifact in artifacts:
            if artifact.get('id') == artifact_type or artifact.get('name') == artifact_type:
                return artifact
        
        # Return default if not found
        return {
            "id": "default",
            "name": artifact_type,
            "description": "Generic artifact",
            "systemPrompt": "You are a helpful assistant.",
            "instructionTemplate": "Analyze and synthesize the documents.",
            "defaultTone": "Professional"
        }
    
    def generate_with_rag(
        self,
        query: str,
        artifact_type: str = "executive_summary",
        tone: str = "Professional",
        additional_instructions: str = "",
        top_k: int = 5,
        filters: Optional[Dict] = None,
        system_persona: Optional[str] = None,
        model: Optional[str] = None
    ) -> Dict:
        """
        Generate content using RAG.
        
        Args:
            query: Query or topic for generation
            artifact_type: Type of artifact to generate (id or name)
            tone: Tone/voice for generation
            additional_instructions: Additional instructions
            top_k: Number of chunks to retrieve
            filters: Optional metadata filters
            system_persona: Optional system persona override
            model: Optional model override
            
        Returns:
            Dictionary with generated content and sources
        """
        # Retrieve relevant chunks
        logger.info(f"Retrieving top {top_k} chunks for query: {query}")
        chunks = self.retriever.retrieve(query, top_k=top_k, filters=filters)
        
        if not chunks:
            return {
                "content": "No relevant documents found for the query.",
                "sources": [],
                "chunks_used": 0
            }
        
        # Build context from chunks
        context = self._build_context(chunks)
        
        # Get artifact config
        artifact_config = self._get_artifact_config(artifact_type)
        
        # Generate prompt
        artifact_key = artifact_config.get('id') or artifact_type
        source_filenames = sorted({c.source_file for c in chunks if getattr(c, "source_file", None)})
        prompt = self._create_prompt(
            query=query,
            context=context,
            artifact_type=artifact_config.get('name', artifact_type),
            artifact_key=artifact_key,
            source_filenames=source_filenames,
            instruction_template=artifact_config.get('instructionTemplate', ''),
            tone=tone,
            additional_instructions=additional_instructions,
            system_persona=system_persona or artifact_config.get('systemPrompt', 'You are a helpful assistant.')
        )
        
        # Generate with LLM
        logger.info(f"Generating {artifact_type} with {len(chunks)} chunks using model {model or self.model}")
        generated_text = self._call_ollama(prompt, model=model)
        
        # Build source citations
        sources = []
        chunks_for_metadata = []  # Full chunk text for outline metadata (First Draft citations)
        for chunk in chunks:
            source = {
                "file": chunk.source_file,
                "relevance": round(chunk.relevance_score, 2),
                "preview": chunk.text[:200] + "..." if len(chunk.text) > 200 else chunk.text
            }
            try:
                metadata = json.loads(chunk.metadata) if hasattr(chunk, 'metadata') and chunk.metadata else {}
                source.update(metadata)
            except:
                pass
            sources.append(source)
            # Save full chunk for outline metadata so First Draft can cite specific passages
            chunks_for_metadata.append({
                "source_file": chunk.source_file,
                "text": chunk.text,
                "relevance": round(chunk.relevance_score, 2),
            })
        
        out = {
            "content": generated_text,
            "sources": sources,
            "chunks_used": len(chunks),
            "query": query,
            "artifact_type": artifact_type
        }
        if chunks_for_metadata:
            out["chunks"] = chunks_for_metadata
        return out
    
    def chat_with_rag(
        self,
        message: str,
        history: List[Dict] = None,
        system_persona: Optional[str] = None,
        top_k: int = 5,
        filters: Optional[Dict] = None,
        model: Optional[str] = None
    ) -> Dict:
        """
        Chat with the RAG agent.
        
        Args:
            message: User message
            history: List of past messages [{'role': 'user', 'content': '...'}, ...]
            system_persona: Optional persona override
            top_k: Chunks to retrieve
            filters: Metadata filters
            
        Returns:
            Dictionary with answer and sources
        """
        history = history or []
        
        # 1. Retrieve relevant context based on current message
        logger.info(f"Chat retrieval for: {message}")
        chunks = self.retriever.retrieve(message, top_k=top_k, filters=filters)
        
        # 2. Build context
        context = self._build_context(chunks) if chunks else "No relevant document chunks found."
        
        # 3. Create chat prompt
        default_persona = system_persona or "You are a helpful assistant that answers questions based on provided documents."
        source_filenames = sorted({c.source_file for c in chunks if getattr(c, "source_file", None)}) if chunks else []
        prompt = self._create_chat_prompt(
            message=message,
            history=history,
            context=context,
            source_filenames=source_filenames,
            system_persona=default_persona
        )
        
        # 4. Generate answer
        answer = self._call_ollama(prompt, model=model)
        
        # 5. Format sources
        sources = []
        for chunk in chunks:
            source = {
                "file": chunk.source_file,
                "relevance": round(chunk.relevance_score, 2),
                "text": chunk.text
            }
            
            # Add metadata if available
            try:
                metadata = json.loads(chunk.metadata) if hasattr(chunk, 'metadata') and chunk.metadata else {}
                source.update(metadata)
            except:
                pass
            
            sources.append(source)
        
        return {
            "answer": answer,
            "sources": sources,
            "chunks_used": len(chunks)
        }

    def chat_with_rag_stream(
        self,
        message: str,
        history: List[Dict] = None,
        system_persona: Optional[str] = None,
        top_k: int = 5,
        filters: Optional[Dict] = None,
        model: Optional[str] = None
    ):
        """
        Generator that yields chat response chunks. Yields {"chunk": "text"} for each token,
        then {"done": True, "sources": [...]} when complete.
        """
        history = history or []
        chunks = self.retriever.retrieve(message, top_k=top_k, filters=filters)
        context = self._build_context(chunks) if chunks else "No relevant document chunks found."
        default_persona = system_persona or "You are a helpful assistant that answers questions based on provided documents."
        source_filenames = sorted({c.source_file for c in chunks if getattr(c, "source_file", None)}) if chunks else []
        prompt_data = self._create_chat_prompt(
            message=message,
            history=history,
            context=context,
            source_filenames=source_filenames,
            system_persona=default_persona
        )
        sources = []
        for chunk in chunks:
            src = {"file": chunk.source_file, "relevance": round(chunk.relevance_score, 2), "text": chunk.text}
            try:
                metadata = json.loads(chunk.metadata) if hasattr(chunk, 'metadata') and chunk.metadata else {}
                src.update(metadata)
            except Exception:
                pass
            sources.append(src)
        options = {'temperature': 0.7}
        if isinstance(prompt_data.get('options'), dict):
            options.update(prompt_data['options'])
        api_payload = {
            'model': model or self.model,
            'prompt': prompt_data['prompt'],
            'system': prompt_data['system'],
            'stream': True,
            'options': options
        }
        try:
            r = requests.post(f'{self.ollama_url}/api/generate', json=api_payload, timeout=180, stream=True)
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get('response'):
                    yield {"chunk": obj['response']}
                if obj.get('done'):
                    yield {"done": True, "sources": sources}
                    return
        except requests.exceptions.Timeout:
            yield {"chunk": "Error: Generation timed out. Try a smaller model."}
            yield {"done": True, "sources": []}
        except requests.exceptions.ConnectionError:
            yield {"chunk": "Error: Could not connect to Ollama. Make sure it's running."}
            yield {"done": True, "sources": []}
        except Exception as e:
            yield {"chunk": f"Error: {str(e)}"}
            yield {"done": True, "sources": []}
    
    def _build_context(self, chunks: List[ChunkRecord]) -> str:
        """Build context string from retrieved chunks."""
        context_parts = []
        
        for i, chunk in enumerate(chunks, 1):
            context_parts.append(f"═══ SOURCE {i} ═══")
            context_parts.append(f"File: {chunk.source_file}")
            
            # Add metadata if available
            try:
                metadata = json.loads(chunk.metadata) if hasattr(chunk, 'metadata') and chunk.metadata else {}
                for key, value in metadata.items():
                    if value:
                        context_parts.append(f"{key.capitalize()}: {value}")
            except:
                pass
            
            if hasattr(chunk, 'date') and chunk.date:
                context_parts.append(f"Date: {chunk.date}")
            
            context_parts.append(f"Relevance: {chunk.relevance_score:.1f}%")
            context_parts.append("")
            context_parts.append(chunk.text)
            context_parts.append("")
        
        return "\n".join(context_parts)
    
    def _create_prompt(
        self,
        query: str,
        context: str,
        artifact_type: str,
        artifact_key: str,
        source_filenames: List[str],
        instruction_template: str,
        tone: str,
        additional_instructions: str,
        system_persona: str
    ) -> Dict[str, Any]:
        """Create the generation prompt and system instruction (system + user + options)."""
        
        merged_rules = merge_prompt_rules(artifact_key)
        directives = render_user_directives(merged_rules).strip()
        structured = (merged_rules or {}).get("structured") or {}

        # Check if we have an outline to follow (indicated by "USE THIS EXACT OUTLINE" in additional_instructions)
        has_outline = additional_instructions and "USE THIS EXACT OUTLINE" in additional_instructions
        
        if has_outline:
            # OUTLINE PATH: Outline and selected sources are law—no other subjects or sources.
            system_rules_base = f"""You are writing a full document. CRITICAL RULES:
1. The OUTLINE defines the ONLY subject and structure. Write ONLY about the person/topic in the outline. Do not introduce or write about any other person or topic, even if the context mentions others.
2. Use ONLY the retrieved document context below to fill each section. Do not add facts, people, or events from outside that context.
3. Your output MUST have the same section headings and order as the outline. Do not add or remove sections.
4. Write in flowing prose; cite sources by article title where natural. Start with: # {artifact_type}. No intro or meta-commentary."""
            system_rules = system_rules_base.strip() + "\n"
        else:
            # Standard rules for non-outline generation (Mission Two: document the research only)
            is_outline_artifact = (artifact_type or "").lower() in ("outline", "structure")
            subject_lock = ""
            if is_outline_artifact and (query or "").strip():
                subject_lock = """
SUBJECT LOCK (critical for outlines and summaries):
- The Topic/Query specifies the EXACT person or subject requested (e.g. a full name like "Katharine Van Buren").
- Write ONLY about that exact person or subject. Do NOT substitute a different person with a similar name or theme (e.g. do not write about Katharine Dexter McCormick if the query asks for Katharine Van Buren).
- If the retrieved context is mostly about someone else, do not use it to write about that other person. Use only passages that clearly refer to the requested subject, or state that the sources do not contain enough material about them.
"""
            system_rules_base = f"""{system_persona}

{MISSION_TWO_PREAMBLE}
{subject_lock}
RAG GROUNDING (balanced):
- Ground the artifact in the retrieved document context: facts and main ideas from the sources, with natural flow and voice.
- Avoid inventing facts or long generic filler. If the context is thin on a topic, write briefly from what is there.
- Prefer the research for substance; keep the writing readable and engaging.

CRITICAL RULES:
- OUTPUT ONLY the requested artifact in Markdown.
- NO introductory chatter (e.g., "I've created...")
- NO concluding disclaimers or summary notes.
- DO NOT mention being an AI.
- Start directly with: # {artifact_type}
- Use details from the sources; cite by article TITLE where it fits naturally.

CITATIONS:
- When referencing sources, use article TITLE (e.g. According to "[Title]"...). Keep citations natural; do not use "SOURCE 1" or "SOURCE 2".
"""
            system_rules = render_system_rules(system_rules_base, merged_rules, artifact_name=artifact_type)

        # Citations (academic) based on retrieved source filenames.
        citation_block = ""
        try:
            citations_cfg = structured.get("citations") if isinstance(structured.get("citations"), dict) else {}
            if citations_cfg and citations_cfg.get("mode") == "academic":
                from backend_core.citations import docs_by_filename_from_library, build_citation_sources_block

                style = citations_cfg.get("style") or "apa"
                output = citations_cfg.get("output") or "in_text_and_refs"
                docs_by_filename = docs_by_filename_from_library(list(dict.fromkeys(source_filenames)))
                citation_block = build_citation_sources_block(docs_by_filename, style=style, output=output)
        except Exception as e:
            logger.warning(f"Citation block error: {e}")

        # USER PROMPT: The 'Specific Task'
        if has_outline:
            # Outline first; lock subject so model cannot drift to other people/topics in the context.
            user_prompt = f"""Write the full document. The outline below defines the ONLY subject of this article. Write ONLY about that subject. Use ONLY the retrieved context below—do not use information about other people or topics that may appear in the context.

--- OUTLINE (follow this structure exactly; this is the ONLY subject of the article) ---
{additional_instructions}
--- END OUTLINE ---

Subject/Topic (write ONLY about this): {query}
Tone: {tone}

--- RETRIEVED DOCUMENT CONTEXT (use ONLY this to write each section; ignore any other people or topics in it) ---
{context}
--- END CONTEXT ---

Write the full document now. Same sections and headings as the outline, in the same order. Use only the context above. Do not write about anyone other than the subject named in the outline."""
        else:
            # Standard prompt for non-outline generation (stick to outline/RAG only)
            is_outline_artifact = (artifact_type or "").lower() in ("outline", "structure")
            subject_reminder = ""
            if is_outline_artifact and (query or "").strip():
                subject_reminder = f"\nCRITICAL: The requested subject is exactly: \"{query.strip()}\". Do not write about a different person or topic. If the context below is mostly about someone else, write only from passages that refer to \"{query.strip()}\", or note that the sources do not cover this subject.\n"
            user_prompt = f"""Generate: {artifact_type}
Topic/Query: {query}
Tone: {tone}
{subject_reminder}
{f'Special Instructions: {additional_instructions}' if additional_instructions else ''}

{directives if directives else ''}
{citation_block if citation_block else ''}
Output Goal: {instruction_template}

RETRIEVED DOCUMENT CONTEXT (ground your content in this research):
{context}

REMINDER: Ground the artifact in the context above; write with natural flow. Avoid invented facts or long generic filler.
Begin generating the artifact now:"""

        options: Dict[str, Any] = {}
        if isinstance(structured.get("ollama_options"), dict):
            options = structured["ollama_options"]

        return {"system": system_rules, "prompt": user_prompt, "options": options}
    
    def _create_chat_prompt(
        self,
        message: str,
        history: List[Dict],
        context: str,
        source_filenames: List[str],
        system_persona: str
    ) -> Dict[str, Any]:
        """Create a prompt for chat-based interaction (system + user + options)."""

        merged_rules = merge_prompt_rules("chat")
        directives = render_user_directives(merged_rules).strip()
        structured = (merged_rules or {}).get("structured") or {}

        # Citations (academic) for chat, based on retrieved sources.
        citation_block = ""
        try:
            citations_cfg = structured.get("citations") if isinstance(structured.get("citations"), dict) else {}
            if citations_cfg and citations_cfg.get("mode") == "academic":
                from backend_core.citations import docs_by_filename_from_library, build_citation_sources_block

                style = citations_cfg.get("style") or "apa"
                output = citations_cfg.get("output") or "in_text_and_refs"
                docs_by_filename = docs_by_filename_from_library(list(dict.fromkeys(source_filenames)))
                citation_block = build_citation_sources_block(docs_by_filename, style=style, output=output)
        except Exception as e:
            logger.warning(f"Citation block error: {e}")

        system_rules_base = f"""{system_persona}

You are a document intelligence assistant. 
Use the provided document context to answer questions.
- Answer ONLY about the exact person or topic the user asked about. Do NOT substitute a different person with a similar name or theme (e.g. if they ask about "Katharine Van Buren", do not write about Katharine Dexter McCormick or anyone else).
- If the context is mostly about someone else, say so and use only passages that clearly refer to the requested person/topic, or state that the sources do not contain information about them.
- If the answer is not in the documents, say so, but offer analysis based on general knowledge if relevant.
- Be objective, professional, and concise.
- NO conversational filler at the start.
- DO NOT mention instructions.
"""
        system_rules = render_system_rules(system_rules_base, merged_rules, artifact_name="")

        # Format history
        history_str = ""
        for msg in history[-5:]: # Keep last 5 messages
            role = "User" if msg['role'] == 'user' else "Assistant"
            history_str += f"{role}: {msg['content']}\n"

        directive_block = (directives + "\n") if directives else ""
        citation_block = (citation_block + "\n") if citation_block else ""
        user_prompt = f"""{directive_block}{citation_block}RELEVANT DOCUMENT CONTEXT:
{context}

CONVERSATION HISTORY:
{history_str}
User: {message}

Assistant:"""

        options: Dict[str, Any] = {}
        if isinstance(structured.get("ollama_options"), dict):
            options = structured["ollama_options"]

        return {"system": system_rules, "prompt": user_prompt, "options": options}
    
    def _call_ollama(self, prompt_data: Dict[str, Any], model: Optional[str] = None) -> str:
        """Call Ollama API for generation with system/user separation."""
        try:
            options = {'temperature': 0.7}
            if isinstance(prompt_data.get('options'), dict):
                options.update(prompt_data['options'])

            api_payload = {
                'model': model or self.model,
                'prompt': prompt_data['prompt'],
                'system': prompt_data['system'],
                'stream': False,
                'options': options
            }
            
            response = requests.post(
                f'{self.ollama_url}/api/generate',
                json=api_payload,
                timeout=180
            )
            
            if response.status_code == 200:
                return response.json().get('response', '').strip()
            else:
                return f"Error: Ollama returned status {response.status_code}"
                
        except requests.exceptions.Timeout:
            return "Error: Generation timed out. Try a smaller model."
        except requests.exceptions.ConnectionError:
            return "Error: Could not connect to Ollama. Make sure it's running."
        except Exception as e:
            return f"Error: {str(e)}"
    
    def search_documents(
        self,
        query: str,
        top_k: int = 10,
        filters: Optional[Dict] = None
    ) -> List[Dict]:
        """
        Search for relevant document chunks.
        
        Args:
            query: Search query
            top_k: Number of results
            filters: Optional metadata filters
            
        Returns:
            List of chunk dictionaries with metadata
        """
        chunks = self.retriever.retrieve(query, top_k=top_k, filters=filters)
        
        results = []
        for chunk in chunks:
            result = {
                "id": chunk.id,
                "text": chunk.text,
                "file": chunk.source_file,
                "relevance": round(chunk.relevance_score, 2),
                "chunk_index": chunk.chunk_index,
                "total_chunks": chunk.total_chunks
            }
            
            # Add metadata if available
            try:
                metadata = json.loads(chunk.metadata) if hasattr(chunk, 'metadata') and chunk.metadata else {}
                result.update(metadata)
            except:
                pass
            
            results.append(result)
        
        return results


# Alias for backward compatibility
GenericRAGAgent = RAGAgent
