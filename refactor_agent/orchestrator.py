"""
Orchestrator: Deterministic multi-agent pipeline controller.

Flow: CodeAnalyzer → RefactorPlanner → Reviewer → patch generation
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import List, Optional

import click

from refactor_agent.agents.analyzer import CodeAnalyzerAgent
from refactor_agent.agents.planner import RefactorPlannerAgent
from refactor_agent.agents.reviewer import ReviewerAgent
from refactor_agent.llm.client import LLMClient
from refactor_agent.models.schemas import (
    AnalysisReport, PipelineResult, RefactorPlan,
    ReviewReport, ReviewVerdict,
)
from refactor_agent.tools.git_tools import (
    GitRepo, generate_unified_diff, write_patch_file,
)


def _hr(title: str = "", char: str = "─", width: int = 60) -> None:
    if title:
        pad = max(0, width - len(title) - 2)
        left = pad // 2
        right = pad - left
        click.echo(click.style(char * left + f" {title} " + char * right, fg="bright_black"), err=True)
    else:
        click.echo(click.style(char * width, fg="bright_black"), err=True)


class Orchestrator:
    def __init__(self, llm: LLMClient, repo: Optional[GitRepo] = None,
                 verbose: bool = False) -> None:
        self.llm = llm
        self.repo = repo
        self.verbose = verbose
        self.analyzer = CodeAnalyzerAgent(llm=llm, verbose=verbose)
        self.planner = RefactorPlannerAgent(llm=llm, verbose=verbose)
        self.reviewer = ReviewerAgent(llm=llm, verbose=verbose)

    def run(
        self,
        filepath: str,
        output_patch: Optional[str] = None,
        apply_changes: bool = False,
    ) -> PipelineResult:
        start = time.time()
        filepath = str(Path(filepath).resolve())

        click.echo("", err=True)
        _hr("Refactor Agent Pipeline")
        click.echo(f"  Target: {click.style(filepath, bold=True)}", err=True)
        click.echo(f"  Model:  {self.llm.model}", err=True)
        _hr()
        click.echo("", err=True)

        if not Path(filepath).exists():
            click.echo(click.style(f"File not found: {filepath}", fg="red"), err=True)
            return PipelineResult(filepath=filepath, success=False,
                                  error=f"File not found: {filepath}")

        # ── Stage 1 ──────────────────────────────────────────────────────────
        click.echo(click.style("Stage 1/3: Code Analysis", fg="blue", bold=True), err=True)
        try:
            analysis: AnalysisReport = self.analyzer.run(filepath)
        except Exception as e:
            return self._error(filepath, f"Analysis failed: {e}")

        # ── Stage 2 ──────────────────────────────────────────────────────────
        click.echo("", err=True)
        click.echo(click.style("Stage 2/3: Refactor Planning", fg="magenta", bold=True), err=True)
        try:
            plan: RefactorPlan = self.planner.run(analysis)
        except Exception as e:
            return self._error(filepath, f"Planning failed: {e}", analysis=analysis)

        # ── Stage 3 ──────────────────────────────────────────────────────────
        click.echo("", err=True)
        click.echo(click.style("Stage 3/3: Review & Validation", fg="yellow", bold=True), err=True)
        try:
            review: ReviewReport = self.reviewer.run(analysis, plan)
        except Exception as e:
            click.echo(click.style(f"Review error ({e}), using unreviewed plan", fg="yellow"), err=True)
            review = ReviewReport(
                filepath=filepath,
                overall_verdict=ReviewVerdict.APPROVED_WITH_NOTES,
                final_source=plan.proposed_source,
                summary="Review step skipped.",
                warnings=[str(e)],
            )

        # ── Patch ─────────────────────────────────────────────────────────────
        patch_content = generate_unified_diff(
            original=analysis.raw_source,
            revised=review.final_source,
            fromfile=filepath, tofile=filepath,
        )

        patch_path = None
        if output_patch and patch_content:
            patch_path = write_patch_file(patch_content, output_patch)
            click.echo(click.style(f"\n✓ Patch written → {patch_path}", fg="green"), err=True)

        if apply_changes and review.final_source:
            Path(filepath).write_text(review.final_source, encoding="utf-8")
            click.echo(click.style(f"✓ Refactored source written → {filepath}", fg="green"), err=True)

        elapsed = time.time() - start
        self._print_summary(analysis, plan, review, elapsed, self.llm.token_usage())

        return PipelineResult(
            filepath=filepath, analysis=analysis, plan=plan, review=review,
            patch_path=patch_path, patch_content=patch_content, success=True,
        )

    def run_directory(self, dirpath: str, output_dir: Optional[str] = None,
                      apply_changes: bool = False) -> List[PipelineResult]:
        from refactor_agent.tools.ast_parser import scan_directory
        files = scan_directory(dirpath)
        if not files:
            click.echo(click.style(f"No Python files found in {dirpath}", fg="yellow"), err=True)
            return []

        click.echo(f"\nFound {len(files)} Python file(s) in {dirpath}\n", err=True)
        results = []
        for i, fp in enumerate(files, 1):
            _hr(f"File {i}/{len(files)}")
            patch_out = None
            if output_dir:
                rel = Path(fp).relative_to(dirpath)
                patch_out = str(Path(output_dir) / rel.with_suffix(".patch"))
            results.append(self.run(fp, output_patch=patch_out, apply_changes=apply_changes))
        return results

    @staticmethod
    def _print_summary(analysis, plan, review, elapsed, tokens):
        click.echo("", err=True)
        _hr("Pipeline Complete")

        if plan.proposals:
            verdict_map = {r.proposal_id: r for r in review.proposal_reviews}
            header = f"  {'ID':<26} {'Type':<16} {'Conf':>6}  {'Review'}"
            click.echo(click.style(header, bold=True), err=True)
            click.echo("  " + "─" * 62, err=True)
            verdict_colors = {
                "approved": "green",
                "approved_with_notes": "yellow",
                "rejected": "red",
            }
            for p in plan.proposals:
                rev = verdict_map.get(p.id)
                verdict_str = ""
                if rev:
                    vc = verdict_colors.get(rev.verdict.value, "white")
                    verdict_str = click.style(rev.verdict.value, fg=vc)
                click.echo(
                    f"  {p.id[:24]:<26} {p.type.value:<16} {p.confidence:>5.0%}  {verdict_str}",
                    err=True,
                )

        click.echo("", err=True)
        vc = {"approved": "green", "approved_with_notes": "yellow", "rejected": "red"}
        overall_color = vc.get(review.overall_verdict.value, "white")
        click.echo(
            "  Verdict:  "
            + click.style(review.overall_verdict.value, fg=overall_color, bold=True),
            err=True,
        )
        if plan.estimated_impact:
            click.echo(f"  Impact:   {plan.estimated_impact}", err=True)
        if review.summary:
            click.echo(f"  Review:   {review.summary[:100]}", err=True)
        for w in review.warnings[:2]:
            click.echo(click.style(f"  ⚠  {w}", fg="yellow"), err=True)
        click.echo(
            click.style(
                f"\n  ⏱  {elapsed:.1f}s | "
                f"🔢 {tokens['total_tokens']} tokens "
                f"({tokens['input_tokens']} in / {tokens['output_tokens']} out)",
                dim=True,
            ),
            err=True,
        )
        _hr()

    @staticmethod
    def _error(filepath, error, analysis=None, plan=None):
        click.echo(click.style(f"✗ Pipeline error: {error}", fg="red"), err=True)
        return PipelineResult(filepath=filepath, analysis=analysis, plan=plan,
                              success=False, error=error)
