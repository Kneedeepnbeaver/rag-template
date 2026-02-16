# Getting Started with RAG Template

This guide will help you set up and customize the RAG Template for your needs.

## Prerequisites

- **Node.js** 18+ and npm
- **Python** 3.8+
- **Ollama** (for local LLM) - [Install Ollama](https://ollama.ai)

## Step 1: Initial Setup

### 1.1 Install Python Dependencies

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install core dependencies
pip install -r rag/requirements.txt

# Install additional dependencies
pip install flask flask-cors pdfplumber python-docx markdown requests pyinstaller
```

### 1.2 Install Node.js Dependencies

```bash
cd electron-app
npm install
```

## Step 2: Customize Your App

### 2.1 Update App Identity

Edit `config/app.json`:

```json
{
  "appName": "My Custom RAG App",
  "appId": "com.mycompany.myapp",
  "productName": "My Custom RAG App",
  "description": "A custom RAG application for my domain",
  "author": "Your Name",
  "branding": {
    "primaryColor": "#your-color",
    "accentColor": "#your-color",
    "logo": "resources/icon.png"
  }
}
```

### 2.2 Configure Artifact Types

Edit `config/artifacts.json` to define your custom artifact types:

```json
{
  "artifacts": [
    {
      "id": "my_custom_artifact",
      "name": "My Custom Artifact",
      "description": "Description of what this artifact does",
      "systemPrompt": "You are an expert in...",
      "instructionTemplate": "Create a...",
      "defaultTone": "Professional"
    }
  ]
}
```

### 2.3 Configure Metadata Extraction

Edit `config/metadata_patterns.json` to add domain-specific patterns:

```json
{
  "patterns": {
    "identifier": [
      "\\b[A-Z]{2,}\\s*\\d+\\b"
    ]
  },
  "extraction": {
    "extractDates": true,
    "extractIdentifiers": true
  }
}
```

## Step 3: Run in Development

### 3.1 Start the Development Server

```bash
cd electron-app
npm run dev
```

This will:
- Start Vite dev server for React
- Start Electron window
- Start Python Flask backend

### 3.2 Test the Application

1. Open the app window
2. Go to **Import** and add some test documents
3. Go to **Library** to see your documents
4. Try **Chat** to test RAG functionality
5. Use **Analysis** to generate artifacts

## Step 4: Customize Views (Optional)

The React views are in `electron-app/src/views/`:

- `Library.tsx` - Document library view
- `Chat.tsx` - RAG chat interface
- `Analysis.tsx` - Artifact generation
- `Import.tsx` - Document import
- `Settings.tsx` - App settings
- `Welcome.tsx` - Welcome screen

Modify these to match your domain needs.

## Step 5: Build for Distribution

### 5.1 Build Python Backend

```bash
cd electron-app
npm run build:python
```

### 5.2 Build Frontend

```bash
npm run build
```

### 5.3 Create Distribution

```bash
npm run make
```

This creates platform-specific installers in `electron-app/release/`.

## Next Steps

- Read [CUSTOMIZATION.md](CUSTOMIZATION.md) for advanced customization
- Check [ARCHITECTURE.md](ARCHITECTURE.md) to understand the system
- Review [API.md](API.md) for API endpoints

## Troubleshooting

### Backend Not Starting

- Check Python virtual environment is activated
- Verify Flask and dependencies are installed
- Check port 5001 is not in use

### RAG Not Working

- Ensure Ollama is running: `ollama serve`
- Check semantic search dependencies: `pip install sentence-transformers`
- Verify documents are indexed: Check `/rag/stats` endpoint

### Build Errors

- Ensure all dependencies are installed
- Check Node.js and Python versions
- Review build logs for specific errors
