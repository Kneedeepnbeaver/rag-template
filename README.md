# RAG Desktop App Template

A customizable, production-ready template for building RAG (Retrieval-Augmented Generation) desktop applications using Electron, React, and Python.

## 🎯 Overview

This template provides a solid foundation for building custom RAG desktop applications. It includes:

- **Electron + React Frontend**: Modern, responsive UI with TypeScript
- **Python Flask Backend**: RESTful API with RAG capabilities
- **Hybrid Retrieval System**: Keyword + semantic search
- **Configurable Architecture**: Easy customization through JSON configs
- **Production Ready**: Build scripts, packaging, and deployment support

## ✨ Features

- 📄 **Document Management**: Import, index, and search documents
- 🔍 **Hybrid Search**: Keyword and semantic search combined
- 💬 **AI Chat**: RAG-powered chat interface
- 📊 **Analysis Tools**: Generate summaries and analysis from documents
- 🎨 **Customizable**: Branding, themes, and feature toggles
- 🔒 **Local-First**: All processing happens locally (with Ollama)

## 🚀 Quick Start

### Prerequisites

- Node.js 18+ and npm
- Python 3.8+
- Ollama (for local LLM) - [Install Ollama](https://ollama.ai)

### Installation

1. **Clone or copy this template:**
   ```bash
   cd "RAG Template"
   ```

2. **Install Python dependencies:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **Install Node.js dependencies:**
   ```bash
   cd electron-app
   npm install
   ```

4. **Customize your app:**
   - Edit `config/app.json` - App name, branding, colors
   - Edit `config/artifacts.json` - Artifact types and prompts
   - Edit `config/metadata_patterns.json` - Metadata extraction patterns

5. **Start development:**
   ```bash
   # Terminal 1: Start Python backend
   cd electron-app/api
   python server_rag.py
   
   # Terminal 2: Start Electron app
   cd electron-app
   npm run dev
   ```

## 📁 Project Structure

```
RAG Template/
├── electron-app/          # Electron + React frontend
│   ├── src/              # React source code
│   ├── electron/         # Electron main process
│   ├── api/              # Python Flask backend
│   └── build/            # Build scripts
├── backend_core/         # Core backend utilities
├── rag/                  # RAG system components
├── config/               # Configuration files
├── scripts/              # Utility scripts
├── docs/                 # Documentation
└── examples/             # Example customizations
```

## ⚙️ Configuration

### App Configuration (`config/app.json`)

```json
{
  "appName": "Your RAG App",
  "appId": "com.yourcompany.ragapp",
  "branding": {
    "primaryColor": "#6366f1",
    "accentColor": "#8b5cf6",
    "logo": "resources/icon.png"
  }
}
```

### Artifact Types (`config/artifacts.json`)

Define custom artifact types with prompts:

```json
{
  "artifacts": [
    {
      "id": "executive_summary",
      "name": "Executive Summary",
      "systemPrompt": "You are a senior analyst...",
      "instructionTemplate": "Create a professional summary..."
    }
  ]
}
```

### Metadata Patterns (`config/metadata_patterns.json`)

Configure metadata extraction patterns:

```json
{
  "patterns": {
    "date": ["\\d{4}-\\d{2}-\\d{2}"],
    "identifier": ["\\b[A-Z]{2,}\\s*\\d+\\b"]
  }
}
```

## 📚 Documentation

- **[GETTING_STARTED.md](docs/GETTING_STARTED.md)** - Quick start guide
- **[CUSTOMIZATION.md](docs/CUSTOMIZATION.md)** - How to customize the template
- **[ARCHITECTURE.md](docs/ARCHITECTURE.md)** - System architecture
- **[API.md](docs/API.md)** - API documentation

## 🛠️ Development

### Building for Production

```bash
cd electron-app
npm run build          # Build React app
npm run build:python   # Build Python backend
npm run make           # Package for distribution
```

### Testing

```bash
# Run tests (when implemented)
npm test
```

## 🎨 Customization Guide

See [CUSTOMIZATION.md](docs/CUSTOMIZATION.md) for detailed customization instructions:

- Changing app name and branding
- Adding custom artifact types
- Customizing metadata extraction
- Adding custom views
- Theming and UI customization

## 📦 Building & Distribution

The template uses Electron Forge for packaging:

- **macOS**: DMG installer
- **Windows**: NSIS installer
- **Linux**: AppImage

```bash
npm run make
```

Outputs are in `electron-app/release/`

## 🔧 Requirements

### Python Dependencies
- Flask, Flask-CORS
- tiktoken (for token counting)
- sentence-transformers (optional, for semantic search)
- pdfplumber (for PDF support)
- python-docx (for DOCX support)

### Node.js Dependencies
- Electron ~33.3.0
- React 19.2.0
- TypeScript 5.9.3
- Vite 7.2.4
- Tailwind CSS 4.1.18

## 🤝 Contributing

This is a template project. Fork it, customize it, and make it your own!

## 📄 License

MIT License - feel free to use this template for any purpose.

## 🙏 Credits

Built on top of a proven RAG architecture, generalized for broader use cases.

---

**Need Help?** Check the [documentation](docs/) or open an issue.
