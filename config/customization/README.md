# Customization Hooks

This directory contains customization hooks for extending the template.

## Metadata Extractors

Create `metadata_extractors.py` to add custom metadata extraction:

```python
def extract_custom_metadata(text: str, filename: str) -> dict:
    """Extract domain-specific metadata."""
    metadata = {}
    # Your extraction logic
    return metadata
```

Then import and use in `rag/chunker.py`.

## Prompt Templates

Create `prompt_templates.py` for custom prompt templates:

```python
CUSTOM_TEMPLATES = {
    "my_artifact": {
        "system": "You are an expert...",
        "instruction": "Create a...",
    }
}
```

## Usage

These hooks are optional. The template works with just JSON configs, but these Python hooks allow for more complex customization.
