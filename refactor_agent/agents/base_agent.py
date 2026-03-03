"""Base agent class with shared LLM calling utilities."""
from __future__ import annotations

import textwrap
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

import click

from refactor_agent.llm.client import LLMClient


class BaseAgent(ABC):
    AGENT_NAME: str = "BaseAgent"
    SYSTEM_PROMPT: str = "You are a helpful AI assistant."

    def __init__(self, llm: LLMClient, verbose: bool = False) -> None:
        self.llm = llm
        self.verbose = verbose

    @abstractmethod
    def run(self, *args, **kwargs) -> Any:
        ...

    def _llm_json(self, user_prompt: str, system_override: Optional[str] = None,
                  max_tokens: int = 4096, temperature: float = 0.2) -> Dict[str, Any]:
        return self.llm.chat_json(
            [{"role": "user", "content": user_prompt}],
            system_prompt=system_override or self.SYSTEM_PROMPT,
            max_tokens=max_tokens, temperature=temperature,
        )

    def _llm_text(self, user_prompt: str, system_override: Optional[str] = None,
                  max_tokens: int = 2048, temperature: float = 0.3) -> str:
        return self.llm.chat(
            [{"role": "user", "content": user_prompt}],
            system_prompt=system_override or self.SYSTEM_PROMPT,
            max_tokens=max_tokens, temperature=temperature,
        )

    def _log(self, msg: str, fg: str = "cyan") -> None:
        click.echo(
            click.style(f"[{self.AGENT_NAME}]", fg=fg, bold=True) + f" {msg}",
            err=True,
        )

    def _log_verbose(self, msg: str) -> None:
        if self.verbose:
            click.echo(click.style(f"  [verbose] {msg}", dim=True), err=True)
