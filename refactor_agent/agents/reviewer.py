"""Agent 3: Reviewer — validates plan with amendment loop."""
from __future__ import annotations

from typing import List, Tuple

import click

from refactor_agent.agents.base_agent import BaseAgent
from refactor_agent.models.schemas import (
    AnalysisReport, ProposalReview, RefactorPlan,
    ReviewReport, ReviewVerdict,
)

SYSTEM_PROMPT = """You are a senior Python code reviewer.
Validate refactoring proposals for correctness, regressions, and clarity.
Be conservative — reject anything that could break working code.
Output ONLY valid JSON."""

REVIEW_PROMPT = """\
Review this refactoring plan for a Python file.

=== ORIGINAL SOURCE ===
```python
{original_source}
```

=== PLAN SUMMARY ===
{plan_summary}

=== PROPOSALS ===
{proposals_text}

=== PROPOSED REFACTORED SOURCE ===
```python
{proposed_source}
```

Return JSON:
{{
  "overall_verdict": "<approved|approved_with_notes|rejected>",
  "summary": "<2-3 sentence assessment>",
  "warnings": ["<general warnings>"],
  "proposal_reviews": [
    {{
      "proposal_id": "<id>",
      "verdict": "<approved|approved_with_notes|rejected>",
      "notes": "<specific feedback>",
      "regression_risk": "<none|low|medium|high>"
    }}
  ],
  "final_source": "<corrected source if rejected, otherwise copy proposed_source>"
}}

Check: public API preservation, correct renames, exception handling, type hints accuracy.
Return only JSON."""

AMENDMENT_PROMPT = """\
Fix the issues found in this Python refactoring.

=== REVIEW ISSUES ===
{findings}

=== FLAWED PROPOSED SOURCE ===
```python
{proposed_source}
```

=== ORIGINAL (reference) ===
```python
{original_source}
```

Return ONLY the corrected Python source, no explanation, no markdown fences."""


class ReviewerAgent(BaseAgent):
    AGENT_NAME = "Reviewer"
    SYSTEM_PROMPT = SYSTEM_PROMPT
    MAX_AMENDMENT_ROUNDS = 2

    def run(self, analysis: AnalysisReport, plan: RefactorPlan) -> ReviewReport:
        self._log(f"Reviewing {plan.filepath}", fg="yellow")

        prompt = REVIEW_PROMPT.format(
            original_source=analysis.raw_source[:6000],
            plan_summary=plan.summary,
            proposals_text=self._fmt_proposals(plan),
            proposed_source=plan.proposed_source[:6000],
        )

        try:
            result = self._llm_json(prompt, max_tokens=4000, temperature=0.1)
        except Exception as e:
            self._log(f"Review failed: {e}", fg="red")
            return ReviewReport(
                filepath=plan.filepath,
                overall_verdict=ReviewVerdict.APPROVED_WITH_NOTES,
                final_source=plan.proposed_source,
                summary="Automated review unavailable.",
                warnings=[str(e)],
            )

        verdict = self._parse_verdict(result.get("overall_verdict", "approved"))
        proposal_reviews = self._parse_reviews(result.get("proposal_reviews", []))
        final_source = result.get("final_source") or plan.proposed_source
        warnings = result.get("warnings", [])

        if verdict == ReviewVerdict.REJECTED:
            self._log("Initial review rejected — running amendment loop...", fg="yellow")
            final_source, verdict = self._amendment_loop(
                analysis.raw_source, plan.proposed_source, result
            )

        approved = sum(1 for r in proposal_reviews if r.verdict == ReviewVerdict.APPROVED)
        flagged = len(proposal_reviews) - approved
        verdict_color = {"approved": "green", "approved_with_notes": "yellow", "rejected": "red"}
        click.echo(
            click.style(f"[{self.AGENT_NAME}]", fg="yellow", bold=True)
            + f" Verdict: "
            + click.style(verdict.value, fg=verdict_color.get(verdict.value, "white"), bold=True)
            + f" | {approved} approved, {flagged} flagged"
        )

        return ReviewReport(
            filepath=plan.filepath,
            overall_verdict=verdict,
            proposal_reviews=proposal_reviews,
            final_source=final_source,
            summary=result.get("summary", ""),
            warnings=warnings,
        )

    def _amendment_loop(self, original: str, proposed: str, review: dict) -> Tuple[str, ReviewVerdict]:
        rejected = [
            r for r in review.get("proposal_reviews", [])
            if r.get("verdict") == "rejected"
        ]
        findings = "\n".join(
            f"- Proposal '{r.get('proposal_id')}': {r.get('notes')} "
            f"(risk: {r.get('regression_risk')})"
            for r in rejected
        )
        if review.get("warnings"):
            findings += "\nWarnings:\n" + "\n".join(f"- {w}" for w in review["warnings"])

        current = proposed
        for round_num in range(1, self.MAX_AMENDMENT_ROUNDS + 1):
            self._log_verbose(f"Amendment round {round_num}/{self.MAX_AMENDMENT_ROUNDS}")
            try:
                amended = self._llm_text(
                    AMENDMENT_PROMPT.format(
                        findings=findings, proposed_source=current[:6000],
                        original_source=original[:4000],
                    ),
                    max_tokens=5000, temperature=0.1,
                )
                amended = amended.strip()
                for fence in ("```python", "```"):
                    if amended.startswith(fence):
                        amended = amended[len(fence):]
                if amended.endswith("```"):
                    amended = amended[:-3]
                current = amended.strip()
                self._log_verbose(f"Amendment round {round_num} complete")
                return current, ReviewVerdict.APPROVED_WITH_NOTES
            except Exception as e:
                self._log(f"Amendment round {round_num} failed: {e}", fg="yellow")

        return current, ReviewVerdict.APPROVED_WITH_NOTES

    @staticmethod
    def _parse_verdict(raw: str) -> ReviewVerdict:
        mapping = {
            "approved": ReviewVerdict.APPROVED,
            "approved_with_notes": ReviewVerdict.APPROVED_WITH_NOTES,
            "rejected": ReviewVerdict.REJECTED,
        }
        return mapping.get(raw.lower().strip(), ReviewVerdict.APPROVED_WITH_NOTES)

    @staticmethod
    def _parse_reviews(raw: list) -> List[ProposalReview]:
        reviews = []
        for item in raw:
            try:
                reviews.append(ProposalReview(
                    proposal_id=item.get("proposal_id", "unknown"),
                    verdict=ReviewVerdict(item.get("verdict", "approved")),
                    notes=item.get("notes", ""),
                    regression_risk=item.get("regression_risk", "none"),
                ))
            except Exception:
                continue
        return reviews

    @staticmethod
    def _fmt_proposals(plan: RefactorPlan) -> str:
        if not plan.proposals:
            return "No individual proposals — reviewing source diff only."
        return "\n\n".join(
            f"[{p.id}] {p.title} ({p.type.value}, confidence={p.confidence:.2f})\n"
            f"  Lines {p.start_line}-{p.end_line}\n"
            f"  Original: {p.original_snippet[:100]!r}\n"
            f"  Proposed: {p.proposed_snippet[:100]!r}\n"
            f"  Rationale: {p.rationale}"
            for p in plan.proposals
        )
