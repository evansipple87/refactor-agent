"""
AST-based static code analysis tool.
Extracts structural information from Python source files without LLM involvement.
Computes cyclomatic complexity, detects dead imports, and identifies code smells.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from refactor_agent.models.schemas import (
    ClassInfo,
    ComplexityLevel,
    FunctionInfo,
    ImportInfo,
    StaticAnalysis,
)


# ── Cyclomatic complexity visitor ─────────────────────────────────────────────

class ComplexityVisitor(ast.NodeVisitor):
    """Counts decision points to approximate cyclomatic complexity."""

    BRANCH_NODES = (
        ast.If, ast.For, ast.While, ast.ExceptHandler,
        ast.With, ast.Assert, ast.comprehension,
    )

    def __init__(self) -> None:
        self.complexity = 1  # baseline

    def visit_If(self, node: ast.If) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        # Each `and`/`or` adds a branch
        self.complexity += len(node.values) - 1
        self.generic_visit(node)

    def visit_comprehension(self, node: ast.comprehension) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_Assert(self, node: ast.Assert) -> None:
        self.complexity += 1
        self.generic_visit(node)

    def visit_Match(self, node: ast.Match) -> None:  # Python 3.10+
        self.complexity += len(node.cases)
        self.generic_visit(node)


def _compute_complexity(node: ast.AST) -> int:
    v = ComplexityVisitor()
    v.visit(node)
    return v.complexity


# ── Name usage scanner ────────────────────────────────────────────────────────

class NameUsageVisitor(ast.NodeVisitor):
    """Collects all Name and Attribute references in a subtree."""

    def __init__(self) -> None:
        self.used: Set[str] = set()

    def visit_Name(self, node: ast.Name) -> None:
        self.used.add(node.id)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        # capture root name of attribute chains
        root = node
        while isinstance(root, ast.Attribute):
            root = root.value
        if isinstance(root, ast.Name):
            self.used.add(root.id)
        self.generic_visit(node)


# ── Main parser ───────────────────────────────────────────────────────────────

class ASTParser:
    """Parse a Python source file and return a StaticAnalysis object."""

    def __init__(self, filepath: str) -> None:
        self.filepath = filepath
        self.source = Path(filepath).read_text(encoding="utf-8")
        self.lines = self.source.splitlines()
        try:
            self.tree = ast.parse(self.source, filename=filepath)
        except SyntaxError as e:
            raise ValueError(f"Syntax error in {filepath}: {e}") from e

    # ── Public API ────────────────────────────────────────────────────────────

    def analyze(self) -> StaticAnalysis:
        functions = self._extract_module_functions()
        classes = self._extract_classes()
        imports = self._extract_imports()
        global_vars = self._extract_global_vars()
        has_type_hints = self._check_type_hints()
        has_docstrings = self._check_docstrings()

        all_complexities = [f.cyclomatic_complexity for f in functions]
        for cls in classes:
            all_complexities.extend(m.cyclomatic_complexity for m in cls.methods)

        avg_complexity = (
            sum(all_complexities) / len(all_complexities) if all_complexities else 0.0
        )
        complexity_level = self._classify_complexity(avg_complexity, len(self.lines))

        # Mark unused imports
        used_names = self._collect_used_names()
        for imp in imports:
            imp.is_used = self._is_import_used(imp, used_names)

        return StaticAnalysis(
            filepath=self.filepath,
            total_lines=len(self.lines),
            functions=functions,
            classes=classes,
            imports=imports,
            global_variables=global_vars,
            complexity_level=complexity_level,
            avg_function_complexity=round(avg_complexity, 2),
            has_type_hints=has_type_hints,
            has_docstrings=has_docstrings,
        )

    # ── Extraction helpers ────────────────────────────────────────────────────

    def _extract_module_functions(self) -> List[FunctionInfo]:
        """Extract top-level functions (not methods)."""
        results = []
        for node in ast.iter_child_nodes(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                results.append(self._function_info(node))
        return results

    def _extract_classes(self) -> List[ClassInfo]:
        results = []
        for node in ast.iter_child_nodes(self.tree):
            if isinstance(node, ast.ClassDef):
                results.append(self._class_info(node))
        return results

    def _function_info(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> FunctionInfo:
        args = [arg.arg for arg in node.args.args]
        decorators = []
        for d in node.decorator_list:
            if isinstance(d, ast.Name):
                decorators.append(d.id)
            elif isinstance(d, ast.Attribute):
                decorators.append(f"{ast.unparse(d)}")
            else:
                decorators.append(ast.unparse(d))

        docstring = ast.get_docstring(node)
        complexity = _compute_complexity(node)
        end_lineno = getattr(node, "end_lineno", node.lineno)
        loc = end_lineno - node.lineno + 1

        return FunctionInfo(
            name=node.name,
            lineno=node.lineno,
            end_lineno=end_lineno,
            args=args,
            decorators=decorators,
            is_async=isinstance(node, ast.AsyncFunctionDef),
            docstring=docstring,
            cyclomatic_complexity=complexity,
            loc=loc,
        )

    def _class_info(self, node: ast.ClassDef) -> ClassInfo:
        bases = []
        for b in node.bases:
            try:
                bases.append(ast.unparse(b))
            except Exception:
                bases.append(str(b))

        methods = []
        class_vars = []
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append(self._function_info(child))
            elif isinstance(child, ast.Assign):
                for target in child.targets:
                    if isinstance(target, ast.Name):
                        class_vars.append(target.id)
            elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
                class_vars.append(child.target.id)

        return ClassInfo(
            name=node.name,
            lineno=node.lineno,
            end_lineno=getattr(node, "end_lineno", node.lineno),
            bases=bases,
            methods=methods,
            class_variables=class_vars,
            docstring=ast.get_docstring(node),
        )

    def _extract_imports(self) -> List[ImportInfo]:
        imports = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(
                        ImportInfo(
                            module=alias.name,
                            alias=alias.asname,
                            lineno=node.lineno,
                        )
                    )
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                names = [alias.name for alias in node.names]
                imports.append(
                    ImportInfo(
                        module=module,
                        names=names,
                        lineno=node.lineno,
                    )
                )
        return imports

    def _extract_global_vars(self) -> List[str]:
        vars_ = []
        for node in ast.iter_child_nodes(self.tree):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        vars_.append(t.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                vars_.append(node.target.id)
        return vars_

    def _collect_used_names(self) -> Set[str]:
        v = NameUsageVisitor()
        v.visit(self.tree)
        return v.used

    def _is_import_used(self, imp: ImportInfo, used_names: Set[str]) -> bool:
        if imp.alias:
            return imp.alias in used_names
        if imp.names:
            return any(n in used_names for n in imp.names)
        # bare `import foo` — check module root
        root = imp.module.split(".")[0]
        return root in used_names

    def _check_type_hints(self) -> bool:
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.returns or any(a.annotation for a in node.args.args):
                    return True
        return False

    def _check_docstrings(self) -> bool:
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if ast.get_docstring(node):
                    return True
        return False

    @staticmethod
    def _classify_complexity(avg: float, total_lines: int) -> ComplexityLevel:
        if avg <= 2 and total_lines < 100:
            return ComplexityLevel.LOW
        elif avg <= 5 and total_lines < 300:
            return ComplexityLevel.MEDIUM
        elif avg <= 10 and total_lines < 600:
            return ComplexityLevel.HIGH
        else:
            return ComplexityLevel.VERY_HIGH


# ── Directory scanner ─────────────────────────────────────────────────────────

def scan_directory(dirpath: str, extensions: Tuple[str, ...] = (".py",)) -> List[str]:
    """Return all matching source files under dirpath, skipping venv/cache dirs."""
    SKIP_DIRS = {"__pycache__", ".git", "venv", ".venv", "node_modules", ".mypy_cache"}
    files = []
    for root, dirs, filenames in os.walk(dirpath):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in filenames:
            if any(fname.endswith(ext) for ext in extensions):
                files.append(os.path.join(root, fname))
    return sorted(files)
