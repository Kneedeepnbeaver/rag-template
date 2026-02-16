"""
Configuration management for RAG Template
Handles paths, directories, and utility functions
"""
import sys
import json
from pathlib import Path

# --- CONFIGURATION ---
if getattr(sys, 'frozen', False):
    # PyInstaller creates a temp folder and stores path in _MEIPASS
    # For persistent data, use the directory of the executable
    BASE_DIR = Path(sys.executable).parent

    # On macOS, the executable is deep inside the .app bundle (Contents/MacOS)
    # If the data folders aren't copied into the bundle, we need to look up the tree
    # to find the project root (where 'library' and 'data' live).
    if sys.platform == 'darwin' and 'Contents/MacOS' in str(BASE_DIR):
        if not (BASE_DIR / "library").exists():
            # Walk up looking for the library folder (e.g. from out/... to project root)
            candidate = BASE_DIR
            for _ in range(6): # Check up to 6 levels up
                candidate = candidate.parent
                if (candidate / "library").exists() and (candidate / "data").exists():
                    BASE_DIR = candidate
                    break
else:
    # In development, use project root
    BASE_DIR = Path(__file__).parent.parent.resolve()

# Load app configuration
CONFIG_DIR = BASE_DIR / "config"
APP_CONFIG = CONFIG_DIR / "app.json"
FEATURES_CONFIG = CONFIG_DIR / "features.json"
ARTIFACTS_CONFIG = CONFIG_DIR / "artifacts.json"
METADATA_PATTERNS_CONFIG = CONFIG_DIR / "metadata_patterns.json"
PROMPT_RULES_CONFIG = CONFIG_DIR / "prompt_rules.json"

# Default directories (generic)
DOCUMENTS_DIR = BASE_DIR / "library"  # Internal storage for source documents
OUTPUT_DIR = BASE_DIR / "generated_content"
METADATA_JSON = BASE_DIR / "data" / "document_metadata.json"  # Document metadata
METADATA_CSV = BASE_DIR / "data" / "document_metadata.csv"  # Document metadata CSV

# Default model
DEFAULT_MODEL = "llama3.2:latest"

# Ensure directories exist
DOCUMENTS_DIR.mkdir(exist_ok=True, parents=True)
METADATA_JSON.parent.mkdir(exist_ok=True, parents=True)
OUTPUT_DIR.mkdir(exist_ok=True, parents=True)
CONFIG_DIR.mkdir(exist_ok=True, parents=True)


def load_config(config_path: Path) -> dict:
    """Load a JSON configuration file."""
    if config_path.exists():
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading config {config_path}: {e}")
    return {}


def get_app_config() -> dict:
    """Get app configuration."""
    return load_config(APP_CONFIG)


def get_features_config() -> dict:
    """Get features configuration."""
    return load_config(FEATURES_CONFIG)


def get_artifacts_config() -> dict:
    """Get artifacts configuration."""
    return load_config(ARTIFACTS_CONFIG)


def get_metadata_patterns_config() -> dict:
    """Get metadata patterns configuration."""
    return load_config(METADATA_PATTERNS_CONFIG)


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge override into base (returns new dict)."""
    if not isinstance(base, dict):
        base = {}
    if not isinstance(override, dict):
        override = {}

    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def get_prompt_rules_config() -> dict:
    """
    Load prompt rules configuration from config/prompt_rules.json.
    Returns safe defaults if the file is missing/invalid.
    """
    defaults = {
        "version": 1,
        "global": {
            "structured": {
                "persona": "You are a helpful assistant.",
                "audience": "",
                "tone": "Professional",
                "format": {"type": "markdown", "required_headings": []},
                "length": {"style": "balanced", "max_words": None},
                "grounding": {"mode": "docs_only"},
                "citations": {"mode": "none", "style": "apa", "output": "in_text_and_refs"},
                "dos": [],
                "donts": [],
                "ollama_options": {"temperature": 0.7},
            },
            "freeform": "",
        },
        "artifacts": {},
    }

    loaded = load_config(PROMPT_RULES_CONFIG)
    if not loaded:
        return defaults
    return _deep_merge(defaults, loaded)


def save_prompt_rules_config(new_config: dict) -> dict:
    """
    Validate and persist the prompt rules config.
    Returns the normalized config that was saved.
    """
    if not isinstance(new_config, dict):
        raise ValueError("prompt rules config must be a JSON object")

    # Basic shape normalization.
    version = int(new_config.get("version", 1))
    global_cfg = new_config.get("global") if isinstance(new_config.get("global"), dict) else {}
    artifacts = new_config.get("artifacts") if isinstance(new_config.get("artifacts"), dict) else {}

    structured = global_cfg.get("structured") if isinstance(global_cfg.get("structured"), dict) else {}
    freeform = global_cfg.get("freeform") if isinstance(global_cfg.get("freeform"), str) else ""

    # Limit freeform size to avoid runaway prompts.
    if len(freeform) > 8000:
        raise ValueError("global.freeform too large (max 8000 chars)")

    normalized = {
        "version": version,
        "global": {
            "structured": structured,
            "freeform": freeform,
        },
        "artifacts": {},
    }

    # Normalize per-artifact entries (only keep dict entries).
    for key, val in artifacts.items():
        if not isinstance(key, str):
            continue
        if not isinstance(val, dict):
            continue
        art_structured = val.get("structured") if isinstance(val.get("structured"), dict) else {}
        art_freeform = val.get("freeform") if isinstance(val.get("freeform"), str) else ""
        if len(art_freeform) > 8000:
            raise ValueError(f"artifacts.{key}.freeform too large (max 8000 chars)")
        normalized["artifacts"][key] = {"structured": art_structured, "freeform": art_freeform}

    # Merge with defaults to ensure stable keys.
    normalized = _deep_merge(get_prompt_rules_config(), normalized)

    PROMPT_RULES_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with open(PROMPT_RULES_CONFIG, "w", encoding="utf-8") as f:
        json.dump(normalized, f, indent=2, ensure_ascii=False)
    return normalized


def merge_prompt_rules(artifact_type: str = "", request_overrides: dict = None) -> dict:
    """
    Merge prompt rules in deterministic order:
    global structured -> global freeform -> artifact structured -> artifact freeform -> request overrides.
    """
    cfg = get_prompt_rules_config()

    merged = {
        "structured": cfg.get("global", {}).get("structured", {}) or {},
        "freeform": cfg.get("global", {}).get("freeform", "") or "",
    }

    if artifact_type:
        art = (cfg.get("artifacts") or {}).get(artifact_type) or {}
        merged["structured"] = _deep_merge(merged["structured"], art.get("structured") or {})
        # Append artifact freeform below global freeform.
        art_freeform = art.get("freeform") or ""
        if art_freeform.strip():
            merged["freeform"] = (merged["freeform"].rstrip() + "\n" + art_freeform.lstrip()).strip()

    if request_overrides and isinstance(request_overrides, dict):
        if isinstance(request_overrides.get("structured"), dict):
            merged["structured"] = _deep_merge(merged["structured"], request_overrides["structured"])
        if isinstance(request_overrides.get("freeform"), str) and request_overrides["freeform"].strip():
            merged["freeform"] = (merged["freeform"].rstrip() + "\n" + request_overrides["freeform"].lstrip()).strip()

    return merged


def render_system_rules(base_persona: str, merged_rules: dict, artifact_name: str = "") -> str:
    """
    Render a system message from base persona + merged structured/freeform rules.
    Keeps output readable and resilient to missing keys.
    """
    structured = (merged_rules or {}).get("structured") or {}
    freeform = (merged_rules or {}).get("freeform") or ""

    persona = structured.get("persona") or base_persona or "You are a helpful assistant."
    audience = structured.get("audience") or ""
    tone = structured.get("tone") or ""
    grounding_mode = (structured.get("grounding") or {}).get("mode") or ""
    citations_cfg = (structured.get("citations") or {})
    citations_mode = citations_cfg.get("mode") or ""
    citations_style = citations_cfg.get("style") or ""
    citations_output = citations_cfg.get("output") or ""
    dos = structured.get("dos") if isinstance(structured.get("dos"), list) else []
    donts = structured.get("donts") if isinstance(structured.get("donts"), list) else []

    lines = [persona.strip()]
    if audience:
        lines.append(f"Audience: {audience}".strip())
    if tone:
        lines.append(f"Tone: {tone}".strip())

    rules = []
    if grounding_mode == "docs_only":
        rules.append("Use ONLY the provided documents as authoritative sources. If something isn't in the documents, say so.")
    elif grounding_mode == "allow_general":
        rules.append("Prefer the provided documents, but you may use general knowledge when helpful. Clearly distinguish what comes from documents vs general knowledge.")

    if citations_mode == "basic":
        rules.append("When making a claim from the documents, cite the source filename when possible.")
    elif citations_mode == "academic":
        if citations_style:
            rules.append(f"Use academic citations in {citations_style} style.")
        if citations_output:
            rules.append(f"Citation output mode: {citations_output}.")
        rules.append("Use ONLY the provided SOURCES list for citations and references.")

    for d in dos:
        if isinstance(d, str) and d.strip():
            rules.append(f"DO: {d.strip()}")
    for d in donts:
        if isinstance(d, str) and d.strip():
            rules.append(f"DON'T: {d.strip()}")

    if artifact_name:
        rules.append(f"Start directly with: # {artifact_name}")

    # Freeform: treat as literal bullet-like rules.
    if freeform.strip():
        for line in freeform.splitlines():
            ln = line.strip()
            if ln:
                rules.append(ln)

    if rules:
        lines.append("")
        lines.append("RULES:")
        for r in rules:
            lines.append(f"- {r}")

    return "\n".join(lines).strip() + "\n"


def render_user_directives(merged_rules: dict) -> str:
    """Render lightweight user-prompt directives (format/length)."""
    structured = (merged_rules or {}).get("structured") or {}
    fmt = structured.get("format") or {}
    length = structured.get("length") or {}

    directives = []
    fmt_type = fmt.get("type")
    if fmt_type:
        directives.append(f"Output format: {fmt_type}")
    required_headings = fmt.get("required_headings")
    if isinstance(required_headings, list) and required_headings:
        directives.append("Required headings: " + ", ".join([h for h in required_headings if isinstance(h, str) and h.strip()]))
    max_words = length.get("max_words")
    if isinstance(max_words, int) and max_words > 0:
        directives.append(f"Max words: {max_words}")
    style = length.get("style")
    if style:
        directives.append(f"Verbosity: {style}")

    if not directives:
        return ""
    return "OUTPUT DIRECTIVES:\n" + "\n".join([f"- {d}" for d in directives]) + "\n"


def list_ollama_models():
    """
    Returns a list of installed Ollama model names.

    Prefer Ollama's local HTTP API (works even if `ollama` isn't on PATH),
    then fall back to the CLI (`ollama list`) for older setups.
    """
    # 1) Prefer HTTP API.
    try:
        import requests

        res = requests.get("http://127.0.0.1:11434/api/tags", timeout=2)
        if res.status_code == 200:
            payload = res.json() or {}
            models = payload.get("models") or []
            names = []
            for m in models:
                name = m.get("name")
                if name:
                    names.append(name)
            return names
    except Exception:
        # fall through to CLI method
        pass

    # 2) Fallback to CLI.
    import subprocess

    # Packaged apps on macOS don't inherit the user's PATH
    # Try common installation locations
    ollama_paths = ["ollama", "/usr/local/bin/ollama", "/opt/homebrew/bin/ollama"]

    for cmd in ollama_paths:
        try:
            result = subprocess.run(
                [cmd, "list"],
                capture_output=True,
                text=True
            )
            if result.returncode == 0:
                lines = result.stdout.strip().split("\n")
                if len(lines) <= 1:
                    return []
                return [line.split()[0] for line in lines[1:] if line.strip()]
        except FileNotFoundError:
            continue
        except Exception as e:
            print(f"Error checking ollama at {cmd}: {e}")
            continue

    return []


def _safe_resolve_under_base(base: Path, filename: str) -> Path | None:
    """Resolve filename under base; return None if path would escape base."""
    if not filename or not isinstance(filename, str):
        return None
    name = filename.strip()
    
    # Allow resolving paths (including subdirectories)
    try:
        base_resolved = base.resolve()
        
        # If filename might be absolute or relative, join carefully
        # But generally we expect a filename or relative path from front-end
        target_path = (base_resolved / name).resolve()
        
        # Verify it is still inside base
        target_path.relative_to(base_resolved)
        
        return target_path if target_path.exists() else None
    except (ValueError, OSError, RuntimeError):
        return None


def get_full_text(filename):
    """Reads the full text of a document from the documents directory."""
    import pdfplumber
    path = _safe_resolve_under_base(DOCUMENTS_DIR, filename)
    if path is None or not path.exists():
        return ""
        
    try:
        suffix = path.suffix.lower()
        if suffix == '.pdf':
            text = ""
            try:
                with pdfplumber.open(path) as pdf:
                    for page in pdf.pages:
                        extracted = page.extract_text()
                        if extracted:
                            text += extracted + "\n"
                return text
            except Exception as e:
                return f"[Error reading PDF: {e}]"
        
        elif suffix == '.docx':
            try:
                from docx import Document
                doc = Document(path)
                return "\n".join([para.text for para in doc.paragraphs])
            except Exception as e:
                return f"[Error reading DOCX: {e}]"
        
        else:
            # Text/Markdown/VTT etc
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    return f.read()
            except UnicodeDecodeError:
                with open(path, 'r', encoding='latin-1') as f:
                    return f.read()
    except Exception as e:
        return f"[Error reading file: {e}]"


def search_documents(query):
    """
    Searches for the query string in the full text of all documents.
    Returns a list of matching filenames.
    """
    query = query.lower()
    results = []
    
    if not DOCUMENTS_DIR.exists():
        return []
        
    # Recursively search all files in subdirectories
    for file_path in DOCUMENTS_DIR.rglob('*'):
        if file_path.is_file() and file_path.name != '.DS_Store':
            rel = str(file_path.relative_to(DOCUMENTS_DIR)).replace('\\', '/')
            text = get_full_text(rel)
            if query in text.lower():
                results.append(rel)
                
    return results


def call_ollama(prompt, model=None, system: str = None, options: dict = None):
    """
    Call Ollama via HTTP API (avoids subprocess deadlock issues).

    Backward compatible: callers can still pass only `prompt`.
    """
    import requests
    
    target_model = model if model else DEFAULT_MODEL
    try:
        payload = {
            'model': target_model,
            'prompt': prompt,
            'stream': False
        }
        if system:
            payload['system'] = system
        if options and isinstance(options, dict):
            payload['options'] = options

        response = requests.post(
            'http://127.0.0.1:11434/api/generate',
            json=payload,
            timeout=180  # 3 minutes
        )
        
        if response.status_code == 200:
            return response.json().get('response', '')
        else:
            return f"Error: Ollama returned status {response.status_code}"
            
    except requests.exceptions.Timeout:
        return "Error: Generation timed out. Try a smaller model for faster results."
    except requests.exceptions.ConnectionError:
        return "Error: Could not connect to Ollama. Make sure it's running."


def export_to_file(content, format_type, style_name="Professional", filename_prefix="generated", artifact_type="other"):
    """
    Exports content to a file in organized subfolders.
    format_type: 'markdown', 'html', 'docx', 'txt'
    Returns the absolute path of the created file or None if error.
    """
    from datetime import datetime
    import markdown
    from docx import Document
    import json

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Determine subfolder based on artifact type or filename
    subfolder = "other"
    lower_prefix = filename_prefix.lower()
    lower_type = artifact_type.lower()
    
    if "outline" in lower_prefix or "outline" in lower_type:
        subfolder = "outlines"
    elif "blog" in lower_prefix or "post" in lower_type or "article" in lower_type:
        subfolder = "articles"
        
    target_dir = OUTPUT_DIR / subfolder
    target_dir.mkdir(parents=True, exist_ok=True)
    
    saved_path = None
    
    if format_type.lower() in ["markdown", "md"]:
        filename = f"{filename_prefix}_{timestamp}.md"
        filepath = target_dir / filename
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
        saved_path = str(filepath)
        
    elif format_type.lower() == "txt":
        filename = f"{filename_prefix}_{timestamp}.txt"
        filepath = target_dir / filename
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
        saved_path = str(filepath)
        
    elif format_type.lower() == "html":
        filename = f"{filename_prefix}_{timestamp}.html"
        filepath = target_dir / filename
        
        # Convert MD to HTML
        html_body = markdown.markdown(content)
        css = HTML_STYLES.get(style_name, HTML_STYLES["Professional"])
        
        full_html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <style>{css}</style>
</head>
<body>
    {html_body}
</body>
</html>"""
        
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(full_html)
        saved_path = str(filepath)
        
    elif format_type.lower() == "docx":
        filename = f"{filename_prefix}_{timestamp}.docx"
        filepath = target_dir / filename
        
        doc = Document()
        # Simple Markdown parsing
        lines = content.split('\n')
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line.startswith('# '):
                doc.add_heading(line[2:], level=1)
            elif line.startswith('## '):
                doc.add_heading(line[3:], level=2)
            elif line.startswith('### '):
                doc.add_heading(line[4:], level=3)
            elif line.startswith('- ') or line.startswith('* '):
                doc.add_paragraph(line[2:], style='List Bullet')
            else:
                doc.add_paragraph(line)
        
        doc.save(filepath)
        saved_path = str(filepath)

    # --- LOG TO MASTER JSON ---
    if saved_path:
        try:
            log_file = OUTPUT_DIR / "content_log.json"
            log_entry = {
                "timestamp": datetime.now().isoformat(),
                "filename": Path(saved_path).name,
                "filepath": saved_path,
                "type": subfolder,
                "format": format_type,
                "artifact_type": artifact_type,
                "content_preview": content[:200] if content else ""
            }
            
            # Read existing log or create new
            log_data = []
            if log_file.exists():
                try:
                    with open(log_file, 'r', encoding='utf-8') as f:
                        log_data = json.load(f)
                        if not isinstance(log_data, list):
                            log_data = []
                except:
                    log_data = []
                
            log_data.append(log_entry)
            
            with open(log_file, 'w', encoding='utf-8') as f:
                json.dump(log_data, f, indent=2)
                
        except Exception as e:
            print(f"Error writing to content log: {e}")

    return saved_path


HTML_STYLES = {
    "Professional": """
        body { font-family: 'Helvetica Neue', Arial, sans-serif; line-height: 1.6; max-width: 800px; margin: 40px auto; padding: 20px; color: #333; }
        h1 { color: #2c3e50; border-bottom: 2px solid #2c3e50; padding-bottom: 10px; }
        h2 { color: #34495e; margin-top: 30px; }
        ul { margin-bottom: 20px; }
        li { margin-bottom: 5px; }
    """,
    "Academic": """
        body { font-family: 'Georgia', serif; line-height: 1.8; max-width: 800px; margin: 40px auto; padding: 20px; color: #111; }
        h1 { font-family: 'Arial', sans-serif; text-align: center; }
        h2 { font-style: italic; border-bottom: 1px solid #ccc; }
    """,
    "Draft": """
        body { font-family: 'Courier New', monospace; line-height: 1.4; max-width: 800px; margin: 40px auto; padding: 20px; color: #555; }
    """
}
