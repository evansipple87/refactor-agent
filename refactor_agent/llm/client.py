"""
LLM client using only urllib (stdlib) + json.
Supports OpenAI-compatible APIs and dry-run mode.
Automatically loads .env from the project root if present.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional


def _load_env_file() -> None:
    """
    Load .env from the project root (searches upward from this file).
    Only sets keys that aren't already in the real environment,
    so real env vars always win over .env.
    """
    # Walk up from this file's directory until we find .env or hit the filesystem root
    current = Path(__file__).resolve().parent
    for _ in range(6):  # max 6 levels up
        env_path = current / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and value and key not in os.environ:
                    os.environ[key] = value
            return
        parent = current.parent
        if parent == current:
            break
        current = parent


_load_env_file()

DEFAULT_MODEL = os.getenv("REFACTOR_MODEL", "gpt-4o-mini")
DEFAULT_TEMPERATURE = float(os.getenv("REFACTOR_TEMPERATURE", "0.2"))
MAX_RETRIES = 3
RETRY_DELAY = 2.0


class LLMError(Exception):
    pass


class LLMClient:
    """OpenAI-compatible chat client using urllib (no openai package required)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        dry_run: bool = False,
    ) -> None:
        self.model = model or DEFAULT_MODEL
        self.dry_run = dry_run
        self.total_input_tokens = 0
        self.total_output_tokens = 0

        if not dry_run:
            self.api_key = api_key or os.getenv("OPENAI_API_KEY")
            if not self.api_key:
                raise LLMError(
                    "No OpenAI API key found.\n\n"
                    "  Fix one of these ways:\n"
                    "  1. Add OPENAI_API_KEY=sk-... to your .env file\n"
                    "  2. Run: export OPENAI_API_KEY=sk-...\n"
                    "  3. Pass: --api-key sk-...\n"
                    "  4. Test without a key: --dry-run\n\n"
                    "  Get a key at: https://platform.openai.com/api-keys"
                )
            self.base_url = (
                os.getenv("OPENAI_BASE_URL", "https://api.openai.com").rstrip("/")
            )

    def chat(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        json_mode: bool = False,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = 4096,
    ) -> str:
        if self.dry_run:
            return self._mock_response(messages, json_mode)

        full_messages = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": full_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        last_error: Optional[Exception] = None
        for attempt in range(MAX_RETRIES):
            try:
                response_data = self._post(payload)
                usage = response_data.get("usage", {})
                self.total_input_tokens += usage.get("prompt_tokens", 0)
                self.total_output_tokens += usage.get("completion_tokens", 0)
                return response_data["choices"][0]["message"]["content"] or ""
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")
                if e.code == 429:
                    wait = RETRY_DELAY * (2 ** attempt)
                    print(f"  [rate limit] waiting {wait:.0f}s...")
                    time.sleep(wait)
                    last_error = e
                elif e.code in (500, 502, 503):
                    time.sleep(RETRY_DELAY)
                    last_error = e
                else:
                    raise LLMError(f"API error {e.code}: {body}") from e
            except Exception as e:
                last_error = e
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY)

        raise LLMError(f"LLM request failed after {MAX_RETRIES} attempts: {last_error}")

    def chat_json(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        raw = self.chat(messages, system_prompt=system_prompt, json_mode=True, **kwargs)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            import re
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except json.JSONDecodeError:
                    pass
            raise LLMError(f"Could not parse JSON: {e}\nRaw:\n{raw[:500]}")

    def token_usage(self) -> Dict[str, int]:
        return {
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
        }

    def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @staticmethod
    def _mock_response(messages: List[Dict[str, str]], json_mode: bool) -> str:
        last = messages[-1]["content"][:60] if messages else ""
        if json_mode:
            return json.dumps({
                "summary": f"[DRY RUN] Mock analysis for: {last}",
                "code_smells": [],
                "proposals": [],
                "proposed_source": "# [DRY RUN] original source preserved",
                "estimated_impact": "N/A (dry run)",
                "overall_verdict": "approved",
                "proposal_reviews": [],
                "final_source": "# [DRY RUN] original source preserved",
                "warnings": ["Dry run mode — no real LLM calls were made."],
            })
        return f"[DRY RUN] Mock response for: {last}"
