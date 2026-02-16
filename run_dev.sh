#!/bin/bash

# Activate Python virtual environment if it exists
if [ -d "venv" ]; then
    source venv/bin/activate
    echo "Check if Activated venv"
fi

# Navigate to electron-app and run dev server
cd electron-app
npm run dev
