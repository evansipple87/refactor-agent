"""
Structured schemas for inter-agent communication.
Uses Python dataclasses (stdlib only — no external dependencies).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional


class ComplexityLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very_high"


class RefactorType(str, Enum):
    NAMING = "naming"
    MODULARIZATION = "modularization"
    DEAD_CODE = "dead_code"
    DESIGN_PATTERN = "design_pattern"
    SIMPLIFICATION = "simplification"
    DOCUMENTATION = "documentation"
    ERROR_HANDLING = "error_handling"
    PERFORMANCE = "performance"


class ReviewVerdict(str, Enum):
    APPROVED = "approved"
    APPROVED_WITH_NOTES = "approved_with_notes"
    REJECTED = "rejected"


class Serializable:
    def to_dict(self) -> Dict[str, Any]:
        def _convert(obj):
            if isinstance(obj, Enum):
                return obj.value
            if isinstance(obj, list):
                return [_convert(i) for i in obj]
            if isinstance(obj, dict):
                return {k: _convert(v) for k, v in obj.items()}
            if hasattr(obj, "__dataclass_fields__"):
                return {k: _convert(getattr(obj, k)) for k in obj.__dataclass_fields__}
            return obj
        return {k: _convert(getattr(self, k)) for k in self.__dataclass_fields__}

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)


@dataclass
class FunctionInfo(Serializable):
    name: str
    lineno: int
    end_lineno: int
    args: List[str] = field(default_factory=list)
    decorators: List[str] = field(default_factory=list)
    is_async: bool = False
    docstring: Optional[str] = None
    cyclomatic_complexity: int = 1
    loc: int = 0


@dataclass
class ClassInfo(Serializable):
    name: str
    lineno: int
    end_lineno: int
    bases: List[str] = field(default_factory=list)
    methods: List[FunctionInfo] = field(default_factory=list)
    class_variables: List[str] = field(default_factory=list)
    docstring: Optional[str] = None


@dataclass
class ImportInfo(Serializable):
    module: str
    names: List[str] = field(default_factory=list)
    alias: Optional[str] = None
    lineno: int = 0
    is_used: bool = True


@dataclass
class StaticAnalysis(Serializable):
    filepath: str
    language: str = "python"
    total_lines: int = 0
    functions: List[FunctionInfo] = field(default_factory=list)
    classes: List[ClassInfo] = field(default_factory=list)
    imports: List[ImportInfo] = field(default_factory=list)
    global_variables: List[str] = field(default_factory=list)
    complexity_level: ComplexityLevel = ComplexityLevel.LOW
    avg_function_complexity: float = 0.0
    has_type_hints: bool = False
    has_docstrings: bool = False


@dataclass
class CodeSmell(Serializable):
    description: str
    location: str
    severity: str
    category: RefactorType


@dataclass
class AnalysisReport(Serializable):
    filepath: str
    static_analysis: StaticAnalysis
    code_smells: List[CodeSmell] = field(default_factory=list)
    summary: str = ""
    raw_source: str = ""


@dataclass
class RefactoringProposal(Serializable):
    id: str
    type: RefactorType
    title: str
    description: str
    original_snippet: str
    proposed_snippet: str
    start_line: int
    end_line: int
    confidence: float
    rationale: str


@dataclass
class RefactorPlan(Serializable):
    filepath: str
    proposals: List[RefactoringProposal] = field(default_factory=list)
    proposed_source: str = ""
    summary: str = ""
    estimated_impact: str = ""


@dataclass
class ProposalReview(Serializable):
    proposal_id: str
    verdict: ReviewVerdict
    notes: str
    regression_risk: str


@dataclass
class ReviewReport(Serializable):
    filepath: str
    overall_verdict: ReviewVerdict = ReviewVerdict.APPROVED_WITH_NOTES
    proposal_reviews: List[ProposalReview] = field(default_factory=list)
    final_source: str = ""
    summary: str = ""
    warnings: List[str] = field(default_factory=list)


@dataclass
class PipelineResult(Serializable):
    filepath: str
    analysis: Optional[AnalysisReport] = None
    plan: Optional[RefactorPlan] = None
    review: Optional[ReviewReport] = None
    patch_path: Optional[str] = None
    patch_content: Optional[str] = None
    success: bool = True
    error: Optional[str] = None
