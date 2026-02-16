#!/bin/bash
# Setup script for creating a new project from RAG Template

set -e

echo "🚀 RAG Template - New Project Setup"
echo "===================================="
echo ""

# Get project name
read -p "Enter your project name: " PROJECT_NAME
if [ -z "$PROJECT_NAME" ]; then
    echo "❌ Project name is required"
    exit 1
fi

# Sanitize project name
PROJECT_NAME=$(echo "$PROJECT_NAME" | tr '[:upper:]' '[:lower:]' | tr ' ' '-' | tr -cd '[:alnum:]-')

echo ""
echo "📝 Setting up project: $PROJECT_NAME"
echo ""

# Update package.json
if [ -f "electron-app/package.json" ]; then
    echo "Updating package.json..."
    sed -i.bak "s/\"name\": \"rag-desktop-app\"/\"name\": \"$PROJECT_NAME\"/" electron-app/package.json
    sed -i.bak "s/\"appId\": \"com.yourcompany.ragapp\"/\"appId\": \"com.yourcompany.$PROJECT_NAME\"/" electron-app/package.json
    rm electron-app/package.json.bak
fi

# Update config/app.json
if [ -f "config/app.json" ]; then
    echo "Updating app.json..."
    # Use a simple sed or python script to update JSON
    python3 << EOF
import json
import sys

with open('config/app.json', 'r') as f:
    config = json.load(f)

config['appName'] = "$PROJECT_NAME"
config['appId'] = "com.yourcompany.$PROJECT_NAME"
config['productName'] = "$PROJECT_NAME"

with open('config/app.json', 'w') as f:
    json.dump(config, f, indent=2)
EOF
fi

echo ""
echo "✅ Project setup complete!"
echo ""
echo "Next steps:"
echo "1. Edit config/app.json to customize branding"
echo "2. Edit config/artifacts.json to add your artifact types"
echo "3. Run: cd electron-app && npm install"
echo "4. Run: python3 -m venv venv && source venv/bin/activate"
echo "5. Run: pip install -r rag/requirements.txt"
echo "6. Run: npm run dev"
echo ""
