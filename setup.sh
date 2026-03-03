#!/usr/bin/env bash
# setup.sh — one-command setup for refactor-agent
# Usage: bash setup.sh

set -e

BOLD="\033[1m"
GREEN="\033[0;32m"
YELLOW="\033[0;33m"
CYAN="\033[0;36m"
RED="\033[0;31m"
RESET="\033[0m"

echo ""
echo -e "${BOLD}┌─────────────────────────────────────────┐${RESET}"
echo -e "${BOLD}│     Refactor Agent — Setup Script       │${RESET}"
echo -e "${BOLD}└─────────────────────────────────────────┘${RESET}"
echo ""

# ── 1. Check Python ───────────────────────────────────────────────────────────
if ! command -v python3 &>/dev/null; then
    echo -e "${RED}✗ Python 3 not found. Please install Python 3.10+${RESET}"
    exit 1
fi

PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PYTHON_MAJOR=$(python3 -c "import sys; print(sys.version_info.major)")
PYTHON_MINOR=$(python3 -c "import sys; print(sys.version_info.minor)")

if [ "$PYTHON_MAJOR" -lt 3 ] || ([ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 10 ]); then
    echo -e "${RED}✗ Python $PYTHON_VERSION found, but 3.10+ is required.${RESET}"
    exit 1
fi

echo -e "${GREEN}✓${RESET} Python $PYTHON_VERSION found"

# ── 2. Create virtual environment ─────────────────────────────────────────────
if [ ! -d ".venv" ]; then
    echo -e "${CYAN}→${RESET} Creating virtual environment..."
    python3 -m venv .venv
    echo -e "${GREEN}✓${RESET} Virtual environment created at .venv/"
else
    echo -e "${GREEN}✓${RESET} Virtual environment already exists"
fi

# Activate
source .venv/bin/activate

# ── 3. Install dependencies ────────────────────────────────────────────────────
echo -e "${CYAN}→${RESET} Installing dependencies..."
pip install --quiet --upgrade pip
pip install --quiet click openai
echo -e "${GREEN}✓${RESET} Dependencies installed (click, openai)"

# ── 4. Install package in editable mode ───────────────────────────────────────
echo -e "${CYAN}→${RESET} Installing refactor-agent..."
pip install --quiet -e .
echo -e "${GREEN}✓${RESET} refactor-agent installed"

# ── 5. Set up .env file ────────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo ""
    echo -e "${YELLOW}━━━ API Key Setup ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
    echo -e "Your OpenAI API key is needed to run the full pipeline."
    echo -e "Get one at: ${CYAN}https://platform.openai.com/api-keys${RESET}"
    echo ""
    read -p "  Enter your OpenAI API key (or press Enter to skip): " API_KEY
    if [ -n "$API_KEY" ]; then
        # Works on both macOS and Linux
        if sed --version &>/dev/null 2>&1; then
            sed -i "s|OPENAI_API_KEY=.*|OPENAI_API_KEY=$API_KEY|" .env
        else
            sed -i '' "s|OPENAI_API_KEY=.*|OPENAI_API_KEY=$API_KEY|" .env
        fi
        echo -e "${GREEN}✓${RESET} API key saved to .env"
    else
        echo -e "${YELLOW}⚠${RESET}  Skipped — add it to .env later"
    fi
else
    echo -e "${GREEN}✓${RESET} .env already exists"
fi

# ── 6. Smoke test ──────────────────────────────────────────────────────────────
echo ""
echo -e "${CYAN}→${RESET} Running smoke test (dry-run, no API key needed)..."
python3 run.py refactor examples/sample_bad_code.py --dry-run > /dev/null 2>&1 \
    && echo -e "${GREEN}✓${RESET} Smoke test passed" \
    || echo -e "${YELLOW}⚠${RESET}  Smoke test had warnings (check manually)"

# ── Done ───────────────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}${GREEN}━━━ Setup complete! ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
echo ""
echo -e "  ${BOLD}Quick start:${RESET}"
echo ""
echo -e "  ${CYAN}# Activate the virtual environment:${RESET}"
echo -e "  source .venv/bin/activate"
echo ""
echo -e "  ${CYAN}# Analyze a file:${RESET}"
echo -e "  refactor-agent analyze examples/sample_bad_code.py"
echo ""
echo -e "  ${CYAN}# Full refactor pipeline:${RESET}"
echo -e "  refactor-agent refactor examples/sample_bad_code.py --show-diff"
echo ""
echo -e "  ${CYAN}# Or without activating the venv:${RESET}"
echo -e "  python3 run.py analyze examples/sample_bad_code.py"
echo ""
echo -e "  ${CYAN}# Test without an API key:${RESET}"
echo -e "  python3 run.py refactor examples/sample_bad_code.py --dry-run"
echo ""
