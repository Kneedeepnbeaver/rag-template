# Minimal Customization Example

This example shows the minimal changes needed to customize the template.

## Minimal Setup

### 1. Update App Identity

Edit `config/app.json`:
```json
{
  "appName": "My RAG App",
  "appId": "com.mycompany.myapp",
  "productName": "My RAG App"
}
```

### 2. Add One Artifact Type

Edit `config/artifacts.json`:
```json
{
  "artifacts": [
    {
      "id": "summary",
      "name": "Summary",
      "description": "A simple summary",
      "systemPrompt": "You are a helpful assistant.",
      "instructionTemplate": "Create a concise summary of the documents.",
      "defaultTone": "Professional"
    }
  ]
}
```

### 3. Run

```bash
cd electron-app
npm install
npm run dev
```

That's it! The template works with minimal configuration.

## What You Get

- Document import and management
- RAG-powered search
- Chat interface
- Basic artifact generation
- All core features enabled

## Next Steps

- Add more artifact types as needed
- Customize colors in `config/app.json`
- Add domain-specific metadata patterns
- Modify views for your use case
