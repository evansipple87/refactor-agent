#!/usr/bin/env python3
"""
run.py — zero-install entry point for refactor-agent.

Loads .env automatically, then delegates to the CLI.
Works without `pip install -e .` as long as you're in the project root.

Usage:
    python3 run.py analyze examples/sample_bad_code.py
    python3 run.py refactor myfile.py --show-diff
    python3 run.py refactor myfile.py --dry-run
    python3 run.py diff original.py revised.py
    python3 run.py --help
"""
import os
import sys
from pathlib import Path

# ── Make the package importable from the project root ─────────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

# ── Load .env file (if present) before importing anything else ────────────────
def _load_env(path: Path) -> None:
    """Minimal .env loader — no external packages required."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        # Only set if not already set by the real environment
        if key and value and key not in os.environ:
            os.environ[key] = value

_load_env(ROOT / ".env")

# ── Delegate to CLI ───────────────────────────────────────────────────────────
from refactor_agent.cli import main

if __name__ == "__main__":
    main()
