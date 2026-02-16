# RAG Template Renaming Summary

I have generalized the RAG Template to remove specific "Blog Post Writer" and "Legislative" branding.

## Changes

1.  **Configuration (`backend_core/config.py`)**
    *   Renamed `master_blog_metadata.json` -> `document_metadata.json`.
    *   Renamed `master_blog_metadata.csv` -> `document_metadata.csv`.
    *   Changed default export folder from `blog_posts` -> `articles`.
    *   Updated comments to refer to "source documents" instead of "blog source articles".

2.  **RAG Agent (`rag/agent.py`)**
    *   Renamed "Mission Two (Writer)" -> "Mission Two (Content Generation)".
    *   Updated Mission Two preamble to "Content Writer".
    *   Replaced prompts referencing "blog post" with generic "document" or "article".

3.  **Frontend Templates (`electron-app/src/views/`)**
    *   **Analysis.tsx**: Replaced legislative artifact types (e.g., "Policy Analysis") with generic types (e.g., "Executive Summary", "Key Takeaways", "Research Report").
    *   **Import.tsx**: Renamed "Paste Legislative Text" -> "Paste Document Text".
    *   **Settings.tsx**: Updated default branding (App Name: "RAG Template"), placeholders, and examples to be generic (e.g., "Executive Team" instead of "Policy Staffer").
    *   **Welcome.tsx**: Updated "Statecraft & Strategy Suite" -> "Knowledge Base & Analysis Suite".
    *   **Chat.tsx**: Replaced "Forge" terminology with "Draft Artifact" and updated user prompt placeholders.

4.  **Documentation (`README.md`, `docs/`)**
    *   Removed references to "Legislative Analysis Tool".
    *   Ensured generic instructions and examples throughout.

## Verification
The template logic is now content-agnostic and ready for general-purpose RAG applications. The backend core, RAG systems, and frontend UI are fully aligned with the improved architecture but use generic terminology.
