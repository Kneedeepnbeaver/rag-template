#!/usr/bin/env python3
"""
Migrate configuration files between template versions
"""

import json
import sys
from pathlib import Path
from typing import Dict, Any

def migrate_app_config(config: Dict[str, Any], from_version: str, to_version: str) -> Dict[str, Any]:
    """Migrate app.json between versions."""
    # Add migration logic here as template evolves
    if from_version == "1.0.0" and to_version == "1.1.0":
        # Example: Add new field
        if "features" not in config:
            config["features"] = {
                "welcomeScreen": True,
                "chatEnabled": True,
                "analysisEnabled": True
            }
    
    return config

def migrate_artifacts_config(config: Dict[str, Any], from_version: str, to_version: str) -> Dict[str, Any]:
    """Migrate artifacts.json between versions."""
    # Add migration logic here
    return config

def main():
    """Main migration function."""
    if len(sys.argv) < 3:
        print("Usage: migrate_config.py <from_version> <to_version>")
        print("Example: migrate_config.py 1.0.0 1.1.0")
        sys.exit(1)
    
    from_version = sys.argv[1]
    to_version = sys.argv[2]
    
    project_root = Path(__file__).parent.parent
    config_dir = project_root / "config"
    
    print(f"Migrating configuration from {from_version} to {to_version}...")
    
    # Migrate app.json
    app_config_path = config_dir / "app.json"
    if app_config_path.exists():
        with open(app_config_path, 'r') as f:
            app_config = json.load(f)
        
        migrated = migrate_app_config(app_config, from_version, to_version)
        
        # Backup original
        backup_path = app_config_path.with_suffix('.json.bak')
        with open(backup_path, 'w') as f:
            json.dump(app_config, f, indent=2)
        
        # Write migrated
        with open(app_config_path, 'w') as f:
            json.dump(migrated, f, indent=2)
        
        print(f"✅ Migrated app.json (backup: {backup_path.name})")
    
    # Migrate artifacts.json
    artifacts_config_path = config_dir / "artifacts.json"
    if artifacts_config_path.exists():
        with open(artifacts_config_path, 'r') as f:
            artifacts_config = json.load(f)
        
        migrated = migrate_artifacts_config(artifacts_config, from_version, to_version)
        
        # Backup original
        backup_path = artifacts_config_path.with_suffix('.json.bak')
        with open(backup_path, 'w') as f:
            json.dump(artifacts_config, f, indent=2)
        
        # Write migrated
        with open(artifacts_config_path, 'w') as f:
            json.dump(migrated, f, indent=2)
        
        print(f"✅ Migrated artifacts.json (backup: {backup_path.name})")
    
    print("\n✅ Migration complete!")
    print("Review the changes and delete .bak files if everything looks good.")

if __name__ == "__main__":
    main()
