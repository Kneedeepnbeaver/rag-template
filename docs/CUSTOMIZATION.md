# Customization Guide

This guide explains how to customize the RAG Template for your specific domain and requirements.

## App Branding

### Change App Name and Identity

Edit `config/app.json`:

```json
{
  "appName": "Your App Name",
  "appId": "com.yourcompany.yourapp",
  "productName": "Your Product Name",
  "description": "Your app description",
  "author": "Your Name",
  "branding": {
    "primaryColor": "#6366f1",
    "accentColor": "#8b5cf6",
    "logo": "resources/icon.png"
  }
}
```

The app name will appear in:
- Window title
- Sidebar header
- Menu bar (macOS)
- About dialog

### Update Colors

Change `primaryColor` and `accentColor` in `config/app.json`. These colors are used throughout the UI via CSS variables.

### Add Custom Logo

1. Place your logo at `electron-app/resources/icon.png`
2. Update the path in `config/app.json` if different
3. For production builds, update `electron-app/forge.config.js`

## Artifact Types

### Add Custom Artifact Types

Edit `config/artifacts.json`:

```json
{
  "artifacts": [
    {
      "id": "my_artifact",
      "name": "My Custom Artifact",
      "description": "What this artifact generates",
      "systemPrompt": "You are an expert in [your domain]...",
      "instructionTemplate": "Create a [artifact type] that includes:\n1. Section one\n2. Section two\n3. Section three",
      "defaultTone": "Professional"
    }
  ]
}
```

The `instructionTemplate` supports Markdown formatting and will be used by the RAG agent to generate content.

### Customize System Prompts

Modify the `systemPrompt` field to change the AI's persona. This affects how the AI interprets and generates content.

## Metadata Extraction

### Configure Metadata Patterns

Edit `config/metadata_patterns.json`:

```json
{
  "patterns": {
    "date": [
      "\\d{4}-\\d{2}-\\d{2}",
      "\\d{1,2}/\\d{1,2}/\\d{4}"
    ],
    "identifier": [
      "\\b[A-Z]{2,}\\s*\\d+\\b",
      "\\bID[\\s:]+[A-Z0-9-]+\\b"
    ]
  },
  "extraction": {
    "enabled": true,
    "extractDates": true,
    "extractIdentifiers": true,
    "extractEmails": false,
    "extractPhones": false
  }
}
```

### Add Custom Patterns

Add regex patterns to match your domain-specific identifiers:

```json
{
  "patterns": {
    "custom_id": [
      "\\bCUSTOM-[A-Z0-9]+\\b"
    ]
  }
}
```

Then update the chunker to extract these patterns (see `rag/chunker.py`).

## Feature Toggles

### Enable/Disable Features

Edit `config/features.json`:

```json
{
  "views": {
    "library": true,
    "chat": true,
    "analysis": true,
    "import": true,
    "settings": true,
    "help": false
  },
  "rag": {
    "semanticSearch": true,
    "hybridRetrieval": true
  }
}
```

## Custom Views

### Add a New View

1. Create a new component in `electron-app/src/views/MyView.tsx`:

```tsx
export function MyView() {
  return (
    <div className="p-6">
      <h1>My Custom View</h1>
    </div>
  );
}
```

2. Add to `electron-app/src/App.tsx`:

```tsx
import { MyView } from './views/MyView'

// In the render:
{currentView === 'myview' && <MyView />}
```

3. Add to sidebar in `electron-app/src/components/Sidebar.tsx`:

```tsx
const navItems = [
  // ... existing items
  { id: 'myview', label: 'My View', icon: MyIcon },
];
```

## Custom Metadata Extraction

### Create Custom Extractor

1. Create `config/customization/metadata_extractors.py`:

```python
def extract_custom_metadata(text: str, filename: str) -> dict:
    """Extract domain-specific metadata."""
    metadata = {}
    
    # Your extraction logic here
    import re
    pattern = r'YOUR_PATTERN'
    match = re.search(pattern, text)
    if match:
        metadata['custom_field'] = match.group(1)
    
    return metadata
```

2. Update `rag/chunker.py` to use your extractor:

```python
from config.customization.metadata_extractors import extract_custom_metadata

# In chunk_document method:
custom_metadata = extract_custom_metadata(text, filename)
metadata.update(custom_metadata)
```

## Custom Prompt Templates

### Create Custom Templates

1. Create `config/customization/prompt_templates.py`:

```python
CUSTOM_TEMPLATES = {
    "my_artifact": {
        "system": "You are an expert in...",
        "instruction": "Create a...",
    }
}
```

2. Update `rag/agent.py` to load from your templates.

## Chunking Strategy

### Adjust Chunk Size

Edit `rag/chunker.py` or pass parameters:

```python
chunker = GenericChunker(
    chunk_size=1500,  # Larger chunks
    overlap=300       # More overlap
)
```

### Custom Chunking Logic

Override the `chunk_text` method in `rag/chunker.py` for domain-specific chunking.

## Advanced Customization

### Custom Backend Logic

Modify `electron-app/api/server_rag.py` to add custom endpoints or modify existing ones.

### Custom Frontend Components

All React components are in `electron-app/src/`. Modify or extend them as needed.

### Custom Build Configuration

Edit `electron-app/forge.config.js` for build customization.

## Examples

See `examples/legislative/` for a complete example of customizing the template for legislative analysis.
