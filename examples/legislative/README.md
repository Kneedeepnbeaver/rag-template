# Legislative Analysis Example

This example shows how to customize the RAG Template for legislative document analysis.

## Customizations Applied

### 1. App Configuration

**`config/app.json`**:
```json
{
  "appName": "C.A.P.I.T.O.L.",
  "appId": "com.artsdylan.legislative-analysis",
  "productName": "C.A.P.I.T.O.L.",
  "description": "Civic Artificial Programming & Intelligence for Tracking, Organizing & Lawmaking",
  "branding": {
    "primaryColor": "#d97706",
    "accentColor": "#9333ea",
    "logo": "resources/icon.png"
  }
}
```

### 2. Artifact Types

**`config/artifacts.json`** includes legislative-specific artifacts:
- Executive Summary
- Talking Points (Pro/Con)
- Vote Recommendation
- Coalition Letter
- Opposition Research
- Policy Analysis
- Press Release
- Social Media Suite
- Committee Briefing

### 3. Metadata Patterns

**`config/metadata_patterns.json`** includes:
- Bill number patterns (AB, SB, HR, etc.)
- Legislative acronyms (DHS, DMV, CalEPA, etc.)
- Date patterns for legislative documents

### 4. Custom Metadata Extraction

The chunker extracts:
- Bill numbers (AB 123, SB 456)
- Sender/Organization
- Position (Support/Oppose/Neutral)
- Document dates

### 5. UI Customization

- Sidebar labels: "The Vault", "Minerva's Forge", "The Oracle"
- Welcome screen with legislative context
- Custom color scheme (amber + purple)

## How to Use This Example

1. Copy files from this directory to the template root
2. Review the customizations
3. Adapt patterns for your domain
4. Test with legislative documents

## Key Learnings

- Use descriptive artifact names for your domain
- Configure metadata patterns to match your document structure
- Customize UI labels to match domain terminology
- Add domain-specific acronyms to normalizer
