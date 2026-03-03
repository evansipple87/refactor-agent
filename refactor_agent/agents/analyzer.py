"""Agent 1: Code Analyzer — AST parsing + LLM smell detection."""
from __future__ import annotations

from refactor_agent.agents.base_agent import BaseAgent
from refactor_agent.llm.client import LLMClient
from refactor_agent.models.schemas import (
    AnalysisReport, CodeSmell, RefactorType, StaticAnalysis,
)
from refactor_agent.tools.ast_parser import ASTParser


SYSTEM_PROMPT = """You are a senior software engineer specializing in code quality analysis.
Analyze Python source code and identify concrete code quality issues.
Output ONLY valid JSON — no prose, no markdown fences."""

ANALYSIS_PROMPT = """\
Analyze the following Python source file.

=== STATIC ANALYSIS (AST) ===
{static_summary}

=== SOURCE CODE ===
```python
{source}
```

Return a JSON object:
{{
  "summary": "<2-3 sentence plain-English overview of the code and its quality issues>",
  "code_smells": [
    {{
      "description": "<specific issue>",
      "location": "<e.g. 'line 42' or 'function foo()'>",
      "severity": "<low|medium|high>",
      "category": "<naming|modularization|dead_code|design_pattern|simplification|documentation|error_handling|performance>"
    }}
  ]
}}

Focus on: naming conventions, overly complex functions, dead code, missing error handling,
missing type hints/docstrings, DRY violations, and design improvements.
Return ONLY JSON."""


class CodeAnalyzerAgent(BaseAgent):
    AGENT_NAME = "CodeAnalyzer"
    SYSTEM_PROMPT = SYSTEM_PROMPT

    def run(self, filepath: str) -> AnalysisReport:
        self._log(f"Analyzing {filepath}", fg="blue")

        parser = ASTParser(filepath)
        static: StaticAnalysis = parser.analyze()
        source = parser.source

        self._log_verbose(
            f"AST: {len(static.functions)} functions, {len(static.classes)} classes, "
            f"complexity={static.complexity_level.value}"
        )

        prompt = ANALYSIS_PROMPT.format(
            static_summary=self._fmt_static(static),
            source=source[:8000],
        )

        try:
            llm_result = self._llm_json(prompt, max_tokens=3000)
        except Exception as e:
            self._log(f"LLM unavailable ({e}), using AST-only results", fg="yellow")
            llm_result = {"summary": "LLM analysis unavailable.", "code_smells": []}

        code_smells = []
        for s in llm_result.get("code_smells", []):
            try:
                code_smells.append(CodeSmell(
                    description=s.get("description", ""),
                    location=s.get("location", "unknown"),
                    severity=s.get("severity", "medium"),
                    category=RefactorType(s.get("category", "simplification")),
                ))
            except Exception:
                continue

        self._log(
            f"Found {len(code_smells)} code smell(s), "
            f"complexity={static.complexity_level.value}"
        )

        return AnalysisReport(
            filepath=filepath,
            static_analysis=static,
            code_smells=code_smells,
            summary=llm_result.get("summary", ""),
            raw_source=source,
        )

    @staticmethod
    def _fmt_static(s: StaticAnalysis) -> str:
        lines = [
            f"Total lines: {s.total_lines}",
            f"Complexity: {s.complexity_level.value} (avg CC: {s.avg_function_complexity})",
            f"Type hints: {s.has_type_hints} | Docstrings: {s.has_docstrings}",
            "Functions:",
        ]
        for f in s.functions:
            lines.append(
                f"  {f.name}() lines {f.lineno}-{f.end_lineno}, "
                f"CC={f.cyclomatic_complexity}, LOC={f.loc}"
                + (" [async]" if f.is_async else "")
            )
        for c in s.classes:
            lines.append(f"  class {c.name} — {len(c.methods)} methods (line {c.lineno})")
        unused = [i for i in s.imports if not i.is_used]
        if unused:
            lines.append(f"Unused imports ({len(unused)}):")
            for i in unused:
                lines.append(f"  - {i.module} (line {i.lineno})")
        return "\n".join(lines)
