# Makefile for refactor-agent
# Run `make help` to see all commands.

PYTHON     := python3
VENV       := .venv
VENV_BIN   := $(VENV)/bin
PIP        := $(VENV_BIN)/pip
AGENT      := $(VENV_BIN)/refactor-agent
SAMPLE     := examples/sample_bad_code.py

.DEFAULT_GOAL := help

# ── Setup ─────────────────────────────────────────────────────────────────────

.PHONY: setup
setup:  ## Full setup: create venv, install deps, configure .env
	@bash setup.sh

.PHONY: install
install:  ## Install dependencies into existing venv (or system Python)
	@$(PYTHON) -m pip install --quiet click openai
	@$(PYTHON) -m pip install --quiet -e .
	@echo "✓ Installed"

.PHONY: venv
venv:  ## Create virtual environment only
	@$(PYTHON) -m venv $(VENV)
	@echo "✓ Virtual environment created — activate with: source $(VENV)/bin/activate"

# ── Running the tool ──────────────────────────────────────────────────────────

.PHONY: analyze
analyze:  ## Analyze the sample file (no API key needed with --dry-run)
	@$(PYTHON) run.py analyze $(SAMPLE)

.PHONY: analyze-dry
analyze-dry:  ## Analyze the sample file without making any API calls
	@$(PYTHON) run.py analyze $(SAMPLE) --dry-run

.PHONY: refactor
refactor:  ## Run full pipeline on sample file
	@$(PYTHON) run.py refactor $(SAMPLE) --show-diff

.PHONY: refactor-dry
refactor-dry:  ## Run full pipeline on sample file (dry-run, no API key needed)
	@$(PYTHON) run.py refactor $(SAMPLE) --dry-run --show-diff

.PHONY: patch
patch:  ## Run pipeline and save a patch file
	@$(PYTHON) run.py refactor $(SAMPLE) --patch output.patch --show-diff
	@echo "Patch saved to output.patch"

# ── Testing ───────────────────────────────────────────────────────────────────

.PHONY: test
test:  ## Run all 52 tests (no API key needed)
	@$(PYTHON) -m unittest discover -s tests -v

.PHONY: test-quick
test-quick:  ## Run tests silently, just show pass/fail count
	@$(PYTHON) -m unittest discover -s tests -q

# ── Development ───────────────────────────────────────────────────────────────

.PHONY: check
check:  ## Verify the setup is working correctly
	@echo "Checking Python version..."
	@$(PYTHON) --version
	@echo "Checking imports..."
	@$(PYTHON) -c "from refactor_agent.cli import main; print('✓ Imports OK')"
	@echo "Checking dry-run pipeline..."
	@$(PYTHON) run.py refactor $(SAMPLE) --dry-run > /dev/null 2>&1 && echo "✓ Pipeline OK" || echo "✗ Pipeline failed"

.PHONY: clean
clean:  ## Remove generated files and caches
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@rm -f output.patch
	@echo "✓ Cleaned"

.PHONY: clean-all
clean-all: clean  ## Remove venv and .env too (full reset)
	@rm -rf $(VENV)
	@rm -f .env
	@echo "✓ Full reset done — run 'make setup' to start fresh"

# ── Help ──────────────────────────────────────────────────────────────────────

.PHONY: help
help:  ## Show this help
	@echo ""
	@echo "  refactor-agent — available commands"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  Example workflow:"
	@echo "    make setup          # first time only"
	@echo "    make refactor-dry   # test without an API key"
	@echo "    make refactor       # real run (requires OPENAI_API_KEY in .env)"
	@echo "    make test           # run all 52 tests"
	@echo ""
