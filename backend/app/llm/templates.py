"""Loads versioned prompt templates from app/llm/prompts/*.md (file stem = version id)."""

from dataclasses import dataclass
from functools import cache
from pathlib import Path

PROMPT_DIR = Path(__file__).with_name("prompts")


@dataclass(frozen=True, slots=True)
class Prompt:
    version: str  # e.g. "sentiment.v1" — stored with every result it produced
    text: str


@cache
def load_prompt(version: str) -> Prompt:
    text = (PROMPT_DIR / f"{version}.md").read_text(encoding="utf-8").strip()
    return Prompt(version=version, text=text)
