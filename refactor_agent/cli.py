"""
CLI entry point for Refactor Agent.

Commands:
  analyze   — structural analysis of a file/directory
  refactor  — full 3-agent pipeline → patch
  diff      — unified diff between two files
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click


def _make_llm(api_key, model, dry_run):
    from refactor_agent.llm.client import LLMClient, LLMError
    try:
        return LLMClient(api_key=api_key, model=model, dry_run=dry_run)
    except LLMError as e:
        click.echo(click.style(f"LLM init failed: {e}", fg="red"))
        sys.exit(1)


def _make_repo(path: str):
    from refactor_agent.tools.git_tools import GitRepo
    try:
        return GitRepo(path)
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────────────

@click.group()
@click.version_option("1.0.0", prog_name="refactor-agent")
def cli():
    """
    \b
    ┌─────────────────────────────────────────┐
    │  Refactor Agent — Multi-Agent LLM Tool  │
    │  Analyzer → Planner → Reviewer pipeline │
    └─────────────────────────────────────────┘

    Analyze Python code and propose safe, structured refactorings.
    """


# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("target", type=click.Path(exists=True))
@click.option("--api-key", envvar="OPENAI_API_KEY")
@click.option("--model", default="gpt-4o-mini", envvar="REFACTOR_MODEL", show_default=True)
@click.option("--dry-run", is_flag=True, help="Skip LLM calls")
@click.option("--json-output", is_flag=True)
@click.option("--verbose", "-v", is_flag=True)
def analyze(target, api_key, model, dry_run, json_output, verbose):
    """Analyze a Python file or directory and display a structured report."""
    from refactor_agent.agents.analyzer import CodeAnalyzerAgent
    from refactor_agent.tools.ast_parser import scan_directory

    llm = _make_llm(api_key, model, dry_run)
    # suppress agent chatter when machine-readable output is requested
    agent = CodeAnalyzerAgent(llm=llm, verbose=(verbose and not json_output))
    files = [target] if Path(target).is_file() else scan_directory(target)

    if not files:
        click.echo(click.style("No Python files found.", fg="red"))
        sys.exit(1)

    for fp in files:
        try:
            report = agent.run(fp)
        except Exception as e:
            click.echo(click.style(f"Analysis failed for {fp}: {e}", fg="red"))
            continue

        if json_output:
            click.echo(report.to_json())
            continue

        sa = report.static_analysis
        click.echo()
        click.echo(click.style(f"── {fp} ──", bold=True, fg="blue"))
        click.echo(
            f"  Lines: {sa.total_lines} | "
            f"Complexity: {click.style(sa.complexity_level.value, fg='yellow')} | "
            f"Avg CC: {sa.avg_function_complexity}"
        )
        click.echo(
            f"  Type hints: {'✓' if sa.has_type_hints else '✗'} | "
            f"Docstrings: {'✓' if sa.has_docstrings else '✗'}"
        )

        if sa.functions:
            click.echo(click.style("\n  Functions:", bold=True))
            for f in sa.functions:
                cc = f.cyclomatic_complexity
                cc_color = "green" if cc <= 3 else ("yellow" if cc <= 7 else "red")
                click.echo(
                    f"    {f.name}()  lines {f.lineno}-{f.end_lineno}  "
                    f"CC={click.style(str(cc), fg=cc_color)}  LOC={f.loc}"
                    + ("  [async]" if f.is_async else "")
                )

        if sa.classes:
            click.echo(click.style("\n  Classes:", bold=True))
            for c in sa.classes:
                click.echo(f"    {c.name} — {len(c.methods)} methods (line {c.lineno})")

        unused = [i for i in sa.imports if not i.is_used]
        if unused:
            click.echo(click.style(f"\n  Unused imports ({len(unused)}):", fg="yellow"))
            for i in unused:
                click.echo(f"    - {i.module} (line {i.lineno})")

        if report.code_smells:
            click.echo(click.style(f"\n  Code smells ({len(report.code_smells)}):", bold=True))
            colors = {"high": "red", "medium": "yellow", "low": "white"}
            for s in report.code_smells:
                click.echo(
                    f"    [{click.style(s.severity, fg=colors.get(s.severity,'white'))}] "
                    f"{s.category.value} @ {s.location}: {s.description[:70]}"
                )

        if report.summary:
            click.echo(click.style("\n  Summary:", bold=True))
            click.echo(f"    {report.summary}")
        click.echo()


# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("target", type=click.Path(exists=True))
@click.option("--patch", "patch_path", default=None, help="Write patch file here")
@click.option("--apply", "apply_changes", is_flag=True,
              help="Write refactored source back to file")
@click.option("--output-dir", default=None, help="For directory mode, write patches here")
@click.option("--api-key", envvar="OPENAI_API_KEY")
@click.option("--model", default="gpt-4o-mini", envvar="REFACTOR_MODEL", show_default=True)
@click.option("--dry-run", is_flag=True, help="Mock LLM responses")
@click.option("--json-output", is_flag=True)
@click.option("--show-diff", is_flag=True, help="Print unified diff to stdout")
@click.option("--verbose", "-v", is_flag=True)
def refactor(target, patch_path, apply_changes, output_dir,
             api_key, model, dry_run, json_output, show_diff, verbose):
    """
    Run the full 3-agent refactoring pipeline.

    \b
    Pipeline:
      1. CodeAnalyzer  — AST parsing + LLM smell detection
      2. RefactorPlanner — proposals + rewritten source
      3. Reviewer       — validates, amends if needed → patch

    \b
    Examples:
      refactor-agent refactor myfile.py --patch out.patch
      refactor-agent refactor myfile.py --apply --show-diff
      refactor-agent refactor src/ --output-dir patches/
      refactor-agent refactor myfile.py --dry-run --json-output
    """
    from refactor_agent.orchestrator import Orchestrator

    llm = _make_llm(api_key, model, dry_run)
    repo = _make_repo(target)
    orch = Orchestrator(llm=llm, repo=repo, verbose=verbose)

    if Path(target).is_dir():
        results = orch.run_directory(target, output_dir=output_dir, apply_changes=apply_changes)
        ok = sum(1 for r in results if r.success)
        click.echo(f"\nDone: {ok}/{len(results)} files processed successfully.")
        if json_output:
            click.echo(json.dumps([r.to_dict() for r in results], indent=2))
        sys.exit(0 if ok == len(results) else 1)

    result = orch.run(target, output_patch=patch_path, apply_changes=apply_changes)

    if not result.success:
        click.echo(click.style(f"Pipeline failed: {result.error}", fg="red"))
        sys.exit(1)

    if show_diff and result.patch_content:
        click.echo()
        click.echo(click.style("── Unified Diff ─────────────────────────────", bold=True))
        for line in result.patch_content.splitlines():
            if line.startswith("+++") or line.startswith("---"):
                click.echo(click.style(line, bold=True))
            elif line.startswith("+"):
                click.echo(click.style(line, fg="green"))
            elif line.startswith("-"):
                click.echo(click.style(line, fg="red"))
            elif line.startswith("@@"):
                click.echo(click.style(line, fg="cyan"))
            else:
                click.echo(line)

    if json_output:
        click.echo(result.to_json())


# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("original", type=click.Path(exists=True))
@click.argument("revised", type=click.Path(exists=True))
@click.option("--context", default=3, show_default=True)
def diff(original, revised, context):
    """Show unified diff between two files."""
    from refactor_agent.tools.git_tools import generate_unified_diff
    orig = Path(original).read_text(encoding="utf-8")
    rev = Path(revised).read_text(encoding="utf-8")
    patch = generate_unified_diff(orig, rev, original, revised, context)

    if not patch:
        click.echo(click.style("Files are identical.", fg="green"))
        return

    for line in patch.splitlines():
        if line.startswith(("+++", "---")):
            click.echo(click.style(line, bold=True))
        elif line.startswith("+"):
            click.echo(click.style(line, fg="green"))
        elif line.startswith("-"):
            click.echo(click.style(line, fg="red"))
        elif line.startswith("@@"):
            click.echo(click.style(line, fg="cyan"))
        else:
            click.echo(line)


# ─────────────────────────────────────────────────────────────────────────────

def main():
    cli()


if __name__ == "__main__":
    main()
