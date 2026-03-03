# Refactor Agent 🤖

A multi-agent LLM CLI tool that analyzes Python files, proposes safe refactoring improvements, and generates patch files. Three-agent pipeline: **Analyzer → Planner → Reviewer**.

---

## Quick Start (3 steps)

### 1. Setup
```bash
git clone https://github.com/yourname/refactor-agent.git
cd refactor-agent
bash setup.sh
```
The setup script creates a virtual environment, installs dependencies, and prompts you for your API key (saved to `.env`).

### 2. Activate
```bash
source .venv/bin/activate
```

### 3. Run
```bash
# Analyze a file
refactor-agent analyze examples/sample_bad_code.py

# Full refactor pipeline with diff output
refactor-agent refactor examples/sample_bad_code.py --show-diff

# Save a patch file
refactor-agent refactor examples/sample_bad_code.py --patch my.patch
```

> **No API key yet?** Every command supports `--dry-run` to test the full pipeline without making any API calls.

---

## No-install Option

If you don't want to run `bash setup.sh`, you can use `run.py` directly from the project root — it loads `.env` and runs the CLI with no install step:

```bash
# Copy and fill in your API key
cp .env.example .env
# Edit .env and set OPENAI_API_KEY=sk-...

# Run directly
python3 run.py analyze examples/sample_bad_code.py
python3 run.py refactor examples/sample_bad_code.py --show-diff
python3 run.py refactor examples/sample_bad_code.py --dry-run
```

---

## Makefile Commands

```bash
make setup        # Full first-time setup (venv + deps + .env)
make refactor-dry # Run pipeline on sample file, no API key needed
make refactor     # Run pipeline on sample file (requires API key)
make analyze      # Just the analysis stage
make test         # Run all 52 tests
make patch        # Generate output.patch from sample file
make check        # Verify setup is working
make clean        # Remove caches and generated files
make help         # List all commands
```

---

## Configuration

All settings live in `.env` (created during setup from `.env.example`):

```bash
# Required
OPENAI_API_KEY=sk-...

# Optional — these all have sensible defaults
REFACTOR_MODEL=gpt-4o-mini       # or gpt-4o, gpt-4-turbo
REFACTOR_TEMPERATURE=0.2

# Use a local model (Ollama, LM Studio, etc.)
# OPENAI_BASE_URL=http://localhost:11434/v1
# REFACTOR_MODEL=codellama:13b
```

`.env` is in `.gitignore` — your API key will never be committed.

---

## All CLI Commands

```bash
# Analyze a file or directory
refactor-agent analyze src/utils.py
refactor-agent analyze src/utils.py --json-output   # machine-readable JSON
refactor-agent analyze src/                          # whole directory

# Full refactoring pipeline
refactor-agent refactor src/utils.py                           # summary only
refactor-agent refactor src/utils.py --show-diff               # print diff
refactor-agent refactor src/utils.py --patch utils.patch       # save patch
refactor-agent refactor src/utils.py --apply                   # write changes to file
refactor-agent refactor src/utils.py --model gpt-4o            # use a specific model
refactor-agent refactor src/utils.py --dry-run                 # no API calls
refactor-agent refactor src/ --output-dir patches/             # whole directory

# Diff two files
refactor-agent diff original.py refactored.py
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          CLI  (refactor_agent/cli.py)                       │
│   refactor-agent analyze / refactor / diff                                   │
└────────────────────────────┬────────────────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    Orchestrator (orchestrator.py)                            │
│   Sequential controller — wires agents, generates patch, handles errors     │
└────┬──────────────────────┬──────────────────────────┬───────────────────── ┘
     │                      │                          │
     ▼                      ▼                          ▼
┌──────────────┐   ┌─────────────────┐   ┌────────────────────────────┐
│ Agent 1      │   │ Agent 2         │   │ Agent 3                    │
│ CodeAnalyzer │──▶│ RefactorPlanner │──▶│ Reviewer                   │
│              │   │                 │   │                            │
│ • ASTParser  │   │ • proposals     │   │ • per-proposal verdicts    │
│ • complexity │   │ • full rewrite  │   │ • amendment loop (2 rounds)│
│ • LLM smells │   │ • confidence    │   │ • final safe source        │
└──────────────┘   └─────────────────┘   └────────────────────────────┘
     │                                                │
     ▼                                                ▼
┌──────────────────────────┐            ┌────────────────────────────┐
│  tools/ast_parser.py     │            │  tools/git_tools.py        │
│  • cyclomatic complexity │            │  • unified diff            │
│  • unused import scan    │            │  • patch file writing      │
│  • type hint detection   │            │  • GitRepo wrapper         │
└──────────────────────────┘            └────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  models/schemas.py — Typed inter-agent contracts (Python dataclasses)       │
│  StaticAnalysis → AnalysisReport → RefactorPlan → ReviewReport              │
└─────────────────────────────────────────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  llm/client.py — OpenAI-compatible HTTP client (urllib, stdlib only)        │
│  • Auto-loads .env  • Retry + backoff  • Token tracking  • Dry-run mode    │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Project Structure

```
refactor-agent/
├── run.py                        ← zero-install entry point
├── setup.sh                      ← one-command setup
├── Makefile                      ← common tasks
├── .env.example                  ← copy to .env and add your key
├── .gitignore
├── pyproject.toml
├── requirements.txt
├── examples/
│   └── sample_bad_code.py        ← demo file with intentional issues
├── refactor_agent/
│   ├── cli.py                    ← 3 CLI commands (analyze/refactor/diff)
│   ├── orchestrator.py           ← pipeline controller
│   ├── agents/
│   │   ├── base_agent.py         ← shared LLM utilities
│   │   ├── analyzer.py           ← Agent 1
│   │   ├── planner.py            ← Agent 2
│   │   └── reviewer.py           ← Agent 3 + amendment loop
│   ├── llm/
│   │   └── client.py             ← urllib HTTP client, .env loader, dry-run
│   ├── models/
│   │   └── schemas.py            ← typed inter-agent dataclasses
│   └── tools/
│       ├── ast_parser.py         ← Python AST analysis
│       └── git_tools.py          ← git repo, diff, patch
└── tests/
    └── test_refactor_agent.py    ← 52 tests, zero network required
```

---

## Running Tests

```bash
# No API key needed — all tests use dry-run mode
python3 -m unittest discover -s tests -v

# Or via make
make test
```

---

## Applying a Patch

```bash
# Generate the patch
refactor-agent refactor src/utils.py --patch utils.patch

# Review it
cat utils.patch

# Apply it (standard Unix patch tool)
patch -p0 < utils.patch

# Or via git
git apply utils.patch
```

---

## Stretch Goals

### Auto-branch + PR
```bash
# Already scaffolded in tools/git_tools.py:
repo = GitRepo(".")
repo.create_branch("refactor/auto-cleanup")
repo.add_file("src/utils.py")
repo.commit("refactor: automated cleanup via refactor-agent")
```

### Test guard (run tests before and after)
```bash
pytest tests/ -q && \
  refactor-agent refactor src/utils.py --apply && \
  pytest tests/ -q || git checkout src/utils.py
```

### Local models (no API cost)
```env
# In .env:
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_API_KEY=ollama
REFACTOR_MODEL=codellama:13b
```

---

## License

MIT
