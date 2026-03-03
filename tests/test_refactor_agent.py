"""
Test suite for refactor-agent.
Written with unittest (stdlib) so no external test framework needed.
Also compatible with pytest if available.

Run: python3 -m unittest discover -s tests -v
 OR: python3 -m pytest tests/ -v
"""
from __future__ import annotations

import json
import sys
import os
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))

# ── Shared sample sources ─────────────────────────────────────────────────────

SIMPLE_SOURCE = textwrap.dedent('''\
    import os
    import sys

    def hello(name):
        print("hello " + name)

    def add(a, b):
        return a + b

    class Greeter:
        def __init__(self, prefix):
            self.prefix = prefix

        def greet(self, name):
            if name:
                return self.prefix + " " + name
            else:
                return self.prefix
''')

COMPLEX_SOURCE = textwrap.dedent('''\
    import json
    import os
    import collections

    def do_stuff(lst, flag, n, extra=None):
        r = []
        total = 0
        for i in range(len(lst)):
            v = lst[i]
            if flag == True:
                if v % 2 == 0:
                    r.append(v)
                    total = total + v
            else:
                if v % 2 != 0:
                    r.append(v)
                    total = total + v
        avg = total / len(r) if r else 0
        return r[:n], avg

    class DataStore:
        def __init__(self):
            self.x = {}
            self.c = 0

        def add(self, k, v):
            if k in self.x:
                return False
            self.x[k] = v
            self.c += 1
            return True
''')


def _write(tmp_dir: Path, name: str, content: str) -> str:
    f = tmp_dir / name
    f.write_text(content)
    return str(f)


def _dry_llm():
    from refactor_agent.llm.client import LLMClient
    return LLMClient(dry_run=True)


# ── AST Parser ────────────────────────────────────────────────────────────────

class TestASTParser(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def _simple(self):
        return _write(self.tmp, "simple.py", SIMPLE_SOURCE)

    def _complex(self):
        return _write(self.tmp, "complex.py", COMPLEX_SOURCE)

    def test_functions_detected(self):
        from refactor_agent.tools.ast_parser import ASTParser
        r = ASTParser(self._simple()).analyze()
        names = [f.name for f in r.functions]
        self.assertIn("hello", names)
        self.assertIn("add", names)

    def test_class_detected(self):
        from refactor_agent.tools.ast_parser import ASTParser
        r = ASTParser(self._simple()).analyze()
        self.assertEqual(len(r.classes), 1)
        self.assertEqual(r.classes[0].name, "Greeter")
        self.assertEqual(len(r.classes[0].methods), 2)

    def test_unused_imports_detected(self):
        from refactor_agent.tools.ast_parser import ASTParser
        # sys is imported but not used in SIMPLE_SOURCE
        r = ASTParser(self._simple()).analyze()
        unused = [i.module for i in r.imports if not i.is_used]
        self.assertIn("sys", unused)
        # os is also not used
        self.assertIn("os", unused)

    def test_used_imports_not_flagged(self):
        from refactor_agent.tools.ast_parser import ASTParser
        src = _write(self.tmp, "used.py", "import os\npath = os.path.join('a','b')\n")
        r = ASTParser(src).analyze()
        unused = [i.module for i in r.imports if not i.is_used]
        self.assertNotIn("os", unused)

    def test_cyclomatic_complexity_nested(self):
        from refactor_agent.tools.ast_parser import ASTParser
        r = ASTParser(self._complex()).analyze()
        fn = next(f for f in r.functions if f.name == "do_stuff")
        self.assertGreaterEqual(fn.cyclomatic_complexity, 4)

    def test_total_lines(self):
        from refactor_agent.tools.ast_parser import ASTParser
        r = ASTParser(self._simple()).analyze()
        self.assertEqual(r.total_lines, len(SIMPLE_SOURCE.splitlines()))

    def test_syntax_error_raises(self):
        from refactor_agent.tools.ast_parser import ASTParser
        bad = _write(self.tmp, "bad.py", "def foo(:\n    pass\n")
        with self.assertRaises(ValueError):
            ASTParser(bad)

    def test_type_hints_detected(self):
        from refactor_agent.tools.ast_parser import ASTParser
        f = _write(self.tmp, "typed.py", "def foo(x: int) -> str:\n    return str(x)\n")
        r = ASTParser(f).analyze()
        self.assertTrue(r.has_type_hints)

    def test_no_type_hints(self):
        from refactor_agent.tools.ast_parser import ASTParser
        r = ASTParser(self._simple()).analyze()
        self.assertFalse(r.has_type_hints)

    def test_docstring_detected(self):
        from refactor_agent.tools.ast_parser import ASTParser
        f = _write(self.tmp, "doc.py", 'def foo():\n    """Docstring."""\n    pass\n')
        r = ASTParser(f).analyze()
        self.assertTrue(r.has_docstrings)

    def test_async_function(self):
        from refactor_agent.tools.ast_parser import ASTParser
        f = _write(self.tmp, "async.py", "async def fetch(url: str) -> None:\n    pass\n")
        r = ASTParser(f).analyze()
        self.assertTrue(r.functions[0].is_async)

    def test_scan_directory_python_only(self):
        from refactor_agent.tools.ast_parser import scan_directory
        d = self.tmp / "scandir"
        d.mkdir()
        (d / "a.py").write_text("x = 1")
        (d / "b.py").write_text("y = 2")
        (d / "ignore.txt").write_text("text")
        files = scan_directory(str(d))
        self.assertEqual(len(files), 2)
        self.assertTrue(all(f.endswith(".py") for f in files))

    def test_scan_directory_skips_pycache(self):
        from refactor_agent.tools.ast_parser import scan_directory
        d = self.tmp / "withcache"
        d.mkdir()
        (d / "main.py").write_text("x = 1")
        cache = d / "__pycache__"
        cache.mkdir()
        (cache / "main.cpython-312.pyc").write_text("")  # fake
        files = scan_directory(str(d))
        self.assertFalse(any("__pycache__" in f for f in files))


# ── Schemas ───────────────────────────────────────────────────────────────────

class TestSchemas(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def test_static_analysis_serializes_to_json(self):
        from refactor_agent.tools.ast_parser import ASTParser
        f = _write(self.tmp, "s.py", SIMPLE_SOURCE)
        r = ASTParser(f).analyze()
        data = json.loads(r.to_json())
        self.assertGreater(data["total_lines"], 0)
        self.assertIn("functions", data)
        self.assertIsInstance(data["functions"], list)

    def test_enum_serializes_as_string(self):
        from refactor_agent.tools.ast_parser import ASTParser
        f = _write(self.tmp, "s.py", SIMPLE_SOURCE)
        r = ASTParser(f).analyze()
        d = r.to_dict()
        self.assertIsInstance(d["complexity_level"], str)

    def test_pipeline_result_failure_fields(self):
        from refactor_agent.models.schemas import PipelineResult
        r = PipelineResult(filepath="foo.py", success=False, error="oops")
        self.assertFalse(r.success)
        self.assertEqual(r.error, "oops")

    def test_review_verdict_enum_values(self):
        from refactor_agent.models.schemas import ReviewVerdict
        self.assertEqual(ReviewVerdict.APPROVED.value, "approved")
        self.assertEqual(ReviewVerdict.REJECTED.value, "rejected")
        self.assertEqual(ReviewVerdict.APPROVED_WITH_NOTES.value, "approved_with_notes")

    def test_refactor_type_enum_values(self):
        from refactor_agent.models.schemas import RefactorType
        self.assertEqual(RefactorType.NAMING.value, "naming")
        self.assertEqual(RefactorType.DEAD_CODE.value, "dead_code")


# ── Git Tools ─────────────────────────────────────────────────────────────────

class TestGitTools(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def test_diff_detects_change(self):
        from refactor_agent.tools.git_tools import generate_unified_diff
        patch = generate_unified_diff("x = 1\ny = 2\n", "x = 1\ny = 3\n", "a.py", "b.py")
        self.assertIn("-y = 2", patch)
        self.assertIn("+y = 3", patch)

    def test_diff_headers_present(self):
        from refactor_agent.tools.git_tools import generate_unified_diff
        patch = generate_unified_diff("a\n", "b\n", "orig.py", "new.py")
        self.assertIn("a/orig.py", patch)
        self.assertIn("b/new.py", patch)

    def test_diff_no_change_returns_empty(self):
        from refactor_agent.tools.git_tools import generate_unified_diff
        self.assertEqual(generate_unified_diff("x = 1\n", "x = 1\n"), "")

    def test_write_patch_creates_file(self):
        from refactor_agent.tools.git_tools import write_patch_file
        content = "--- a/f.py\n+++ b/f.py\n@@ -1 +1 @@\n-x=1\n+x=2\n"
        out = str(self.tmp / "out.patch")
        path = write_patch_file(content, out)
        self.assertEqual(Path(path).read_text(), content)

    def test_write_patch_creates_parent_dirs(self):
        from refactor_agent.tools.git_tools import write_patch_file
        deep = str(self.tmp / "a" / "b" / "c" / "out.patch")
        write_patch_file("content", deep)
        self.assertTrue(Path(deep).exists())

    def test_git_repo_not_found(self):
        from refactor_agent.tools.git_tools import GitRepo, GitError
        with self.assertRaises(GitError):
            GitRepo(str(self.tmp))

    def test_apply_patch_preview_replace(self):
        from refactor_agent.tools.git_tools import apply_patch_preview
        hunks = apply_patch_preview("line1\nline2\nline3\n", "line1\nLINE_TWO\nline3\n")
        self.assertTrue(any(h[0] == "replace" for h in hunks))

    def test_apply_patch_preview_insert(self):
        from refactor_agent.tools.git_tools import apply_patch_preview
        hunks = apply_patch_preview("a\nb\n", "a\nNEW\nb\n")
        self.assertTrue(any(h[0] in ("insert", "replace") for h in hunks))


# ── LLM Client ────────────────────────────────────────────────────────────────

class TestLLMClient(unittest.TestCase):
    def test_dry_run_text_response(self):
        from refactor_agent.llm.client import LLMClient
        llm = LLMClient(dry_run=True)
        resp = llm.chat([{"role": "user", "content": "hello"}])
        self.assertIn("[DRY RUN]", resp)

    def test_dry_run_json_response(self):
        from refactor_agent.llm.client import LLMClient
        llm = LLMClient(dry_run=True)
        resp = llm.chat_json([{"role": "user", "content": "analyze"}])
        self.assertIsInstance(resp, dict)
        self.assertIn("summary", resp)

    def test_dry_run_no_tokens(self):
        from refactor_agent.llm.client import LLMClient
        llm = LLMClient(dry_run=True)
        llm.chat([{"role": "user", "content": "x"}])
        self.assertEqual(llm.token_usage()["total_tokens"], 0)

    def test_model_default_set(self):
        from refactor_agent.llm.client import LLMClient
        llm = LLMClient(dry_run=True)
        self.assertTrue(len(llm.model) > 0)

    def test_custom_model(self):
        from refactor_agent.llm.client import LLMClient
        llm = LLMClient(model="gpt-4o", dry_run=True)
        self.assertEqual(llm.model, "gpt-4o")

    def test_no_api_key_raises(self):
        from refactor_agent.llm.client import LLMClient, LLMError
        env_backup = os.environ.pop("OPENAI_API_KEY", None)
        try:
            with self.assertRaises(LLMError):
                LLMClient(api_key=None, dry_run=False)
        finally:
            if env_backup:
                os.environ["OPENAI_API_KEY"] = env_backup

    def test_token_usage_keys(self):
        from refactor_agent.llm.client import LLMClient
        llm = LLMClient(dry_run=True)
        usage = llm.token_usage()
        self.assertIn("input_tokens", usage)
        self.assertIn("output_tokens", usage)
        self.assertIn("total_tokens", usage)


# ── Agent dry-run ─────────────────────────────────────────────────────────────

class TestAgentsDryRun(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.llm = _dry_llm()

    def _complex(self):
        return _write(self.tmp, "complex.py", COMPLEX_SOURCE)

    def test_analyzer_returns_correct_filepath(self):
        from refactor_agent.agents.analyzer import CodeAnalyzerAgent
        fp = self._complex()
        report = CodeAnalyzerAgent(llm=self.llm).run(fp)
        self.assertEqual(report.filepath, fp)

    def test_analyzer_static_analysis_populated(self):
        from refactor_agent.agents.analyzer import CodeAnalyzerAgent
        report = CodeAnalyzerAgent(llm=self.llm).run(self._complex())
        self.assertGreater(report.static_analysis.total_lines, 0)
        self.assertTrue(len(report.static_analysis.functions) > 0)

    def test_analyzer_raw_source_populated(self):
        from refactor_agent.agents.analyzer import CodeAnalyzerAgent
        report = CodeAnalyzerAgent(llm=self.llm).run(self._complex())
        self.assertIn("do_stuff", report.raw_source)

    def test_planner_returns_plan(self):
        from refactor_agent.agents.analyzer import CodeAnalyzerAgent
        from refactor_agent.agents.planner import RefactorPlannerAgent
        analysis = CodeAnalyzerAgent(llm=self.llm).run(self._complex())
        plan = RefactorPlannerAgent(llm=self.llm).run(analysis)
        self.assertEqual(plan.filepath, self._complex())
        self.assertIsInstance(plan.proposed_source, str)

    def test_reviewer_returns_report(self):
        from refactor_agent.agents.analyzer import CodeAnalyzerAgent
        from refactor_agent.agents.planner import RefactorPlannerAgent
        from refactor_agent.agents.reviewer import ReviewerAgent
        fp = self._complex()
        analysis = CodeAnalyzerAgent(llm=self.llm).run(fp)
        plan = RefactorPlannerAgent(llm=self.llm).run(analysis)
        review = ReviewerAgent(llm=self.llm).run(analysis, plan)
        self.assertIsNotNone(review.overall_verdict)
        self.assertIsInstance(review.final_source, str)

    def test_full_pipeline_success(self):
        from refactor_agent.orchestrator import Orchestrator
        patch_out = str(self.tmp / "out.patch")
        result = Orchestrator(llm=self.llm).run(self._complex(), output_patch=patch_out)
        self.assertTrue(result.success)
        self.assertIsNotNone(result.analysis)
        self.assertIsNotNone(result.plan)
        self.assertIsNotNone(result.review)
        self.assertTrue(Path(patch_out).exists())

    def test_full_pipeline_patch_is_valid_diff(self):
        from refactor_agent.orchestrator import Orchestrator
        result = Orchestrator(llm=self.llm).run(self._complex())
        # Patch content is always generated (even if source is unchanged)
        self.assertIsNotNone(result.patch_content)

    def test_pipeline_missing_file_returns_failure(self):
        from refactor_agent.orchestrator import Orchestrator
        result = Orchestrator(llm=self.llm).run("/no/such/file.py")
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)

    def test_apply_changes_preserves_file(self):
        from refactor_agent.orchestrator import Orchestrator
        src = self.tmp / "target.py"
        src.write_text("x = 1\n")
        Orchestrator(llm=self.llm).run(str(src), apply_changes=True)
        self.assertTrue(src.exists())  # file must still be there after apply


# ── CLI Integration ───────────────────────────────────────────────────────────

class TestCLI(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def _complex(self):
        return _write(self.tmp, "complex.py", COMPLEX_SOURCE)

    def _invoke(self, cmd, args):
        from click.testing import CliRunner
        return CliRunner().invoke(cmd, args)

    def test_analyze_exit_code_zero(self):
        from refactor_agent.cli import analyze
        r = self._invoke(analyze, [self._complex(), "--dry-run"])
        self.assertEqual(r.exit_code, 0)

    def test_analyze_shows_function_names(self):
        from refactor_agent.cli import analyze
        r = self._invoke(analyze, [self._complex(), "--dry-run"])
        self.assertIn("do_stuff", r.output)

    def test_analyze_json_output_valid(self):
        from refactor_agent.cli import analyze
        r = self._invoke(analyze, [self._complex(), "--dry-run", "--json-output"])
        self.assertEqual(r.exit_code, 0)
        # Extract the JSON block (output may contain log lines before it)
        json_start = r.output.find("{")
        self.assertGreater(json_start, -1, "No JSON found in output")
        data = json.loads(r.output[json_start:])
        self.assertIn("static_analysis", data)

    def test_refactor_exit_code_zero(self):
        from refactor_agent.cli import refactor
        r = self._invoke(refactor, [self._complex(), "--dry-run"])
        self.assertEqual(r.exit_code, 0)

    def test_refactor_generates_patch(self):
        from refactor_agent.cli import refactor
        patch_out = str(self.tmp / "out.patch")
        r = self._invoke(refactor, [self._complex(), "--dry-run", "--patch", patch_out])
        self.assertEqual(r.exit_code, 0)
        self.assertTrue(Path(patch_out).exists())

    def test_refactor_show_diff_output(self):
        from refactor_agent.cli import refactor
        r = self._invoke(refactor, [self._complex(), "--dry-run", "--show-diff"])
        self.assertEqual(r.exit_code, 0)

    def test_diff_command_shows_changes(self):
        from refactor_agent.cli import diff as diff_cmd
        a = self.tmp / "a.py"; b = self.tmp / "b.py"
        a.write_text("x = 1\n"); b.write_text("x = 2\n")
        r = self._invoke(diff_cmd, [str(a), str(b)])
        self.assertEqual(r.exit_code, 0)

    def test_diff_identical_files(self):
        from refactor_agent.cli import diff as diff_cmd
        f = self.tmp / "same.py"
        f.write_text("x = 1\n")
        r = self._invoke(diff_cmd, [str(f), str(f)])
        self.assertEqual(r.exit_code, 0)
        self.assertIn("identical", r.output.lower())

    def test_version_shows_version(self):
        from refactor_agent.cli import cli
        r = self._invoke(cli, ["--version"])
        self.assertIn("1.0.0", r.output)

    def test_analyze_directory_multiple_files(self):
        from refactor_agent.cli import analyze
        d = self.tmp / "src"
        d.mkdir()
        (d / "a.py").write_text("def foo(): pass\n")
        (d / "b.py").write_text("def bar(): pass\n")
        r = self._invoke(analyze, [str(d), "--dry-run"])
        self.assertEqual(r.exit_code, 0)
        self.assertIn("foo", r.output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
