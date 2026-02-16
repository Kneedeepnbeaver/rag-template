#!/usr/bin/env python3
"""
Validate configuration files for RAG Template
"""

import json
import sys
from pathlib import Path

def validate_json_file(filepath: Path, description: str) -> tuple[bool, list[str]]:
    """Validate a JSON file."""
    errors = []
    
    if not filepath.exists():
        errors.append(f"{description} not found: {filepath}")
        return False, errors
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Basic structure validation
        if not isinstance(data, dict):
            errors.append(f"{description} must be a JSON object")
            return False, errors
        
        return True, errors
    
    except json.JSONDecodeError as e:
        errors.append(f"{description} has invalid JSON: {e}")
        return False, errors
    except Exception as e:
        errors.append(f"Error reading {description}: {e}")
        return False, errors

def validate_app_config(config: dict) -> list[str]:
    """Validate app.json structure."""
    errors = []
    required_fields = ['appName', 'appId', 'version']
    
    for field in required_fields:
        if field not in config:
            errors.append(f"Missing required field: {field}")
    
    if 'branding' in config:
        branding = config['branding']
        if 'primaryColor' in branding and not branding['primaryColor'].startswith('#'):
            errors.append("primaryColor must be a hex color (e.g., #6366f1)")
        if 'accentColor' in branding and not branding['accentColor'].startswith('#'):
            errors.append("accentColor must be a hex color (e.g., #8b5cf6)")
    
    return errors

def validate_artifacts_config(config: dict) -> list[str]:
    """Validate artifacts.json structure."""
    errors = []
    
    if 'artifacts' not in config:
        errors.append("Missing 'artifacts' array")
        return errors
    
    artifacts = config['artifacts']
    if not isinstance(artifacts, list):
        errors.append("'artifacts' must be an array")
        return errors
    
    for i, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict):
            errors.append(f"Artifact {i} must be an object")
            continue
        
        required = ['id', 'name', 'systemPrompt', 'instructionTemplate']
        for field in required:
            if field not in artifact:
                errors.append(f"Artifact {i} missing required field: {field}")
    
    return errors

def main():
    """Main validation function."""
    project_root = Path(__file__).parent.parent
    config_dir = project_root / "config"
    
    print("Validating RAG Template configuration...")
    print(f"Config directory: {config_dir}\n")
    
    all_errors = []
    
    # Validate app.json
    app_config_path = config_dir / "app.json"
    valid, errors = validate_json_file(app_config_path, "app.json")
    if not valid:
        all_errors.extend(errors)
    else:
        with open(app_config_path, 'r') as f:
            app_config = json.load(f)
        errors = validate_app_config(app_config)
        all_errors.extend(errors)
        if not errors:
            print("✅ app.json is valid")
    
    # Validate artifacts.json
    artifacts_config_path = config_dir / "artifacts.json"
    valid, errors = validate_json_file(artifacts_config_path, "artifacts.json")
    if not valid:
        all_errors.extend(errors)
    else:
        with open(artifacts_config_path, 'r') as f:
            artifacts_config = json.load(f)
        errors = validate_artifacts_config(artifacts_config)
        all_errors.extend(errors)
        if not errors:
            print("✅ artifacts.json is valid")
    
    # Validate features.json
    features_config_path = config_dir / "features.json"
    valid, errors = validate_json_file(features_config_path, "features.json")
    if not valid:
        all_errors.extend(errors)
    else:
        print("✅ features.json is valid")
    
    # Validate metadata_patterns.json
    metadata_config_path = config_dir / "metadata_patterns.json"
    valid, errors = validate_json_file(metadata_config_path, "metadata_patterns.json")
    if not valid:
        all_errors.extend(errors)
    else:
        print("✅ metadata_patterns.json is valid")
    
    # Report results
    print()
    if all_errors:
        print("❌ Validation failed with errors:")
        for error in all_errors:
            print(f"  - {error}")
        sys.exit(1)
    else:
        print("✅ All configuration files are valid!")
        sys.exit(0)

if __name__ == "__main__":
    main()
