# Deployment Guide

Guide for building and distributing your RAG application.

## Prerequisites

- Node.js 18+ and npm
- Python 3.8+
- PyInstaller (for Python bundling)
- Electron Forge (included in dependencies)

## Development Build

### 1. Start Development Server

```bash
# Terminal 1: Python backend
cd electron-app/api
python server_rag.py

# Terminal 2: Electron app
cd electron-app
npm run dev
```

This starts:
- Vite dev server (React) on port 5173
- Electron window
- Python Flask backend on port 5001

## Production Build

### Step 1: Build Python Backend

```bash
cd electron-app
npm run build:python
```

This:
- Uses PyInstaller to bundle Python backend
- Includes all dependencies (rag, backend_core, Flask, etc.)
- Creates executable at `electron-app/dist-python/server_rag`

### Step 2: Build React Frontend

```bash
npm run build
```

This:
- Compiles TypeScript
- Bundles React app with Vite
- Outputs to `electron-app/dist/`

### Step 3: Package Application

```bash
npm run make
```

This creates platform-specific installers:
- **macOS**: DMG in `electron-app/release/`
- **Windows**: NSIS installer in `electron-app/release/`
- **Linux**: AppImage in `electron-app/release/`

## Platform-Specific Notes

### macOS

**Requirements:**
- Xcode Command Line Tools
- Code signing (optional, for distribution)

**Build:**
```bash
npm run make
```

**Output:** `electron-app/release/YourApp-1.0.0.dmg`

**Distribution:**
- DMG can be distributed directly
- Users may need to unquarantine: `xattr -d com.apple.quarantine YourApp.dmg`

### Windows

**Requirements:**
- Visual Studio Build Tools
- Windows SDK

**Build:**
```bash
npm run make
```

**Output:** `electron-app/release/YourApp Setup 1.0.0.exe`

**Distribution:**
- NSIS installer can be distributed directly
- Consider code signing for Windows Defender

### Linux

**Requirements:**
- Standard build tools (gcc, make, etc.)

**Build:**
```bash
npm run make
```

**Output:** `electron-app/release/YourApp-1.0.0.AppImage`

**Distribution:**
- AppImage is portable (no installation needed)
- Make executable: `chmod +x YourApp.AppImage`

## CI/CD Build

### GitHub Actions Example

Create `.github/workflows/build.yml`:

```yaml
name: Build

on:
  push:
    tags:
      - 'v*'

jobs:
  build:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        os: [macos-latest, windows-latest, ubuntu-latest]
    
    steps:
      - uses: actions/checkout@v3
      
      - name: Setup Node.js
        uses: actions/setup-node@v3
        with:
          node-version: '18'
      
      - name: Setup Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.10'
      
      - name: Install Python dependencies
        run: |
          pip install -r rag/requirements.txt
          pip install flask flask-cors pdfplumber python-docx requests pyinstaller
      
      - name: Install Node dependencies
        run: |
          cd electron-app
          npm install
      
      - name: Build
        run: |
          cd electron-app
          npm run build
          npm run build:python:ci
          npm run make:ci
      
      - name: Upload artifacts
        uses: actions/upload-artifact@v3
        with:
          name: ${{ matrix.os }}
          path: electron-app/release/
```

## Code Signing

### macOS

1. Get Apple Developer certificate
2. Update `electron-app/forge.config.js`:
```js
packagerConfig: {
  osxSign: {
    identity: "Developer ID Application: Your Name"
  }
}
```

### Windows

1. Get code signing certificate
2. Update `electron-app/forge.config.js`:
```js
packagerConfig: {
  win: {
    certificateFile: "path/to/cert.pfx",
    certificatePassword: "password"
  }
}
```

## Distribution

### GitHub Releases

1. Create release tag: `git tag v1.0.0`
2. Push tag: `git push origin v1.0.0`
3. GitHub Actions will build and upload artifacts
4. Create release on GitHub and attach artifacts

### Direct Distribution

1. Build for target platform
2. Upload installer to your website/CDN
3. Provide download links
4. Include installation instructions

## Installation Instructions for Users

### macOS

1. Download DMG file
2. Open DMG
3. Drag app to Applications folder
4. If blocked, run: `xattr -d com.apple.quarantine /Applications/YourApp.app`

### Windows

1. Download installer
2. Run installer
3. Follow installation wizard
4. Launch from Start Menu

### Linux

1. Download AppImage
2. Make executable: `chmod +x YourApp.AppImage`
3. Run: `./YourApp.AppImage`

## Updating

### Auto-Updates (Future)

Consider implementing auto-updates using:
- `electron-updater` package
- GitHub Releases API
- Update server

### Manual Updates

Users download and install new version manually.

## Troubleshooting

### Build Fails

- Check Node.js and Python versions
- Verify all dependencies installed
- Review build logs for errors

### Executable Not Found

- Ensure `npm run build:python` completed
- Check `electron-app/dist-python/server_rag` exists
- Verify PyInstaller bundled correctly

### App Won't Start

- Check Python backend is bundled
- Verify paths in `electron/main.js`
- Review console logs for errors

## Security Considerations

- Code sign applications for distribution
- Validate all user inputs
- Use HTTPS for any network requests
- Keep dependencies updated
- Review Electron security best practices
