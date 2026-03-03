"""Agent 2: Refactor Planner — generates proposals + rewritten source."""
from __future__ import annotations

import uuid
from typing import List

from refactor_agent.agents.base_agent import BaseAgent
from refactor_agent.models.schemas import (
    AnalysisReport, RefactorPlan, RefactoringProposal, RefactorType,
)

SYSTEM_PROMPT = """You are an expert Python refactoring engineer.
Produce concrete, safe refactoring proposals with exact snippets.
Output ONLY valid JSON — no markdown, no prose outside JSON."""

PLAN_PROMPT = """\
Produce a refactoring plan for this Python file.

=== ANALYSIS ===
{analysis_summary}

=== CODE SMELLS ===
{code_smells}

=== SOURCE ===
```python
{source}
```

Return JSON:
{{
  "summary": "<approach in 1-2 sentences>",
  "estimated_impact": "<e.g. 'reduces avg complexity from 7 to 3, adds type hints'>",
  "proposals": [
    {{
      "id": "<unique-slug>",
      "type": "<naming|modularization|dead_code|design_pattern|simplification|documentation|error_handling|performance>",
      "title": "<short title>",
      "description": "<what and why>",
      "original_snippet": "<exact original>",
      "proposed_snippet": "<exact replacement>",
      "start_line": <int>,
      "end_line": <int>,
      "confidence": <0.0-1.0>,
      "rationale": "<brief justification>"
    }}
  ],
  "proposed_source": "<COMPLETE rewritten file as single string with \\n newlines>"
}}

Rules:
- Top 3-6 highest-impact improvements only
- proposed_source must be complete and runnable
- Preserve all existing functionality
- Apply PEP 8, add obvious type hints, remove unused imports
- Confidence >0.9 = safe; 0.5-0.9 = minor risk; <0.5 = note risks

Return only JSON."""


class RefactorPlannerAgent(BaseAgent):
    AGENT_NAME = "RefactorPlanner"
    SYSTEM_PROMPT = SYSTEM_PROMPT

    def run(self, analysis: AnalysisReport) -> RefactorPlan:
        self._log(f"Planning refactors for {analysis.filepath}", fg="magenta")

        prompt = PLAN_PROMPT.format(
            analysis_summary=self._fmt_analysis(analysis),
            code_smells=self._fmt_smells(analysis),
            source=analysis.raw_source[:9000],
        )

        try:
            result = self._llm_json(prompt, max_tokens=6000, temperature=0.15)
        except Exception as e:
            self._log(f"LLM planning failed: {e}", fg="red")
            return RefactorPlan(
                filepath=analysis.filepath,
                proposed_source=analysis.raw_source,
                summary="Refactoring plan could not be generated.",
            )

        proposals = self._parse_proposals(result.get("proposals", []))
        self._log(
            f"Generated {len(proposals)} proposal(s) — "
            f"{result.get('estimated_impact', 'impact unknown')}"
        )

        return RefactorPlan(
            filepath=analysis.filepath,
            proposals=proposals,
            proposed_source=result.get("proposed_source", analysis.raw_source),
            summary=result.get("summary", ""),
            estimated_impact=result.get("estimated_impact", ""),
        )

    @staticmethod
    def _fmt_analysis(a: AnalysisReport) -> str:
        sa = a.static_analysis
        return (
            f"File: {a.filepath}\n"
            f"Summary: {a.summary}\n"
            f"Lines: {sa.total_lines}, Complexity: {sa.complexity_level.value} "
            f"(avg {sa.avg_function_complexity})\n"
            f"Type hints: {sa.has_type_hints}, Docstrings: {sa.has_docstrings}\n"
            f"Functions: {[f.name for f in sa.functions]}\n"
            f"Classes: {[c.name for c in sa.classes]}"
        )

    @staticmethod
    def _fmt_smells(a: AnalysisReport) -> str:
        if not a.code_smells:
            return "No smells detected."
        return "\n".join(
            f"- [{s.severity.upper()}] {s.category.value} at {s.location}: {s.description}"
            for s in a.code_smells
        )

    @staticmethod
    def _parse_proposals(raw: list) -> List[RefactoringProposal]:
        proposals = []
        for item in raw:
            try:
                proposals.append(RefactoringProposal(
                    id=item.get("id") or str(uuid.uuid4())[:8],
                    type=RefactorType(item.get("type", "simplification")),
                    title=item.get("title", "Untitled"),
                    description=item.get("description", ""),
                    original_snippet=item.get("original_snippet", ""),
                    proposed_snippet=item.get("proposed_snippet", ""),
                    start_line=int(item.get("start_line", 0)),
                    end_line=int(item.get("end_line", 0)),
                    confidence=float(item.get("confidence", 0.7)),
                    rationale=item.get("rationale", ""),
                ))
            except Exception:
                continue
        return proposals
