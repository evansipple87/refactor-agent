"""
Git repository tools.
Handles repo validation, file reading, and diff/patch generation.
No LLM involvement — pure subprocess + difflib.
"""
from __future__ import annotations

import difflib
import os
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple


class GitError(Exception):
    pass


class GitRepo:
    """Thin wrapper around a local git repository."""

    def __init__(self, path: str) -> None:
        self.root = self._find_repo_root(path)

    # ── Repo discovery ────────────────────────────────────────────────────────

    @staticmethod
    def _find_repo_root(start: str) -> str:
        p = Path(start).resolve()
        for candidate in [p, *p.parents]:
            if (candidate / ".git").exists():
                return str(candidate)
        raise GitError(f"No git repository found at or above: {start}")

    # ── Basic queries ─────────────────────────────────────────────────────────

    def is_tracked(self, filepath: str) -> bool:
        """Return True if the file is tracked by git."""
        rel = self._rel(filepath)
        result = self._run(["git", "ls-files", "--error-unmatch", rel], check=False)
        return result.returncode == 0

    def current_branch(self) -> str:
        return self._run(["git", "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()

    def status(self) -> str:
        return self._run(["git", "status", "--short"]).stdout

    def staged_diff(self) -> str:
        return self._run(["git", "diff", "--cached"]).stdout

    def file_at_head(self, filepath: str) -> Optional[str]:
        """Return file content at HEAD, or None if not committed."""
        rel = self._rel(filepath)
        result = self._run(["git", "show", f"HEAD:{rel}"], check=False)
        return result.stdout if result.returncode == 0 else None

    # ── Branch operations (stretch goal support) ──────────────────────────────

    def create_branch(self, branch_name: str) -> None:
        self._run(["git", "checkout", "-b", branch_name])

    def checkout(self, branch_name: str) -> None:
        self._run(["git", "checkout", branch_name])

    def add_file(self, filepath: str) -> None:
        self._run(["git", "add", self._rel(filepath)])

    def commit(self, message: str) -> None:
        self._run(["git", "commit", "-m", message])

    # ── Utilities ─────────────────────────────────────────────────────────────

    def _rel(self, filepath: str) -> str:
        return str(Path(filepath).resolve().relative_to(self.root))

    def _run(
        self,
        cmd: List[str],
        check: bool = True,
        capture_output: bool = True,
    ) -> subprocess.CompletedProcess:
        result = subprocess.run(
            cmd,
            cwd=self.root,
            capture_output=capture_output,
            text=True,
        )
        if check and result.returncode != 0:
            raise GitError(
                f"Command {' '.join(cmd)} failed:\n{result.stderr}"
            )
        return result


# ── Patch / diff generation ───────────────────────────────────────────────────

def generate_unified_diff(
    original: str,
    revised: str,
    fromfile: str = "original",
    tofile: str = "refactored",
    context_lines: int = 3,
) -> str:
    """Return a unified diff string between two source texts."""
    original_lines = original.splitlines(keepends=True)
    revised_lines = revised.splitlines(keepends=True)

    diff = difflib.unified_diff(
        original_lines,
        revised_lines,
        fromfile=f"a/{fromfile}",
        tofile=f"b/{tofile}",
        n=context_lines,
    )
    return "".join(diff)


def write_patch_file(
    patch_content: str,
    output_path: str,
) -> str:
    """Write patch content to file and return the path."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(patch_content, encoding="utf-8")
    return output_path


def apply_patch_preview(original: str, proposed: str) -> List[Tuple[str, str, str]]:
    """
    Return a list of (tag, original_lines, proposed_lines) hunks for display.
    tag: 'equal' | 'replace' | 'insert' | 'delete'
    """
    matcher = difflib.SequenceMatcher(None, original.splitlines(), proposed.splitlines())
    hunks = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            orig_chunk = "\n".join(original.splitlines()[i1:i2])
            prop_chunk = "\n".join(proposed.splitlines()[j1:j2])
            hunks.append((tag, orig_chunk, prop_chunk))
    return hunks
