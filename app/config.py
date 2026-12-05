from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def setting(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def project_path(name: str, default: str) -> Path:
    path = Path(setting(name, default))
    return path if path.is_absolute() else ROOT / path


def get_llm():
    from crewai import LLM

    provider = setting("LLM_PROVIDER", "ollama").lower()
    model = setting("LLM_MODEL", "ollama/qwen2.5-coder:3b")
    if provider == "openai":
        api_key = setting("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("Set OPENAI_API_KEY in .env or use Ollama.")
        return LLM(model=model, api_key=api_key, temperature=0.1, max_tokens=192, timeout=120)
    if provider == "ollama":
        if not model.startswith("ollama/"):
            model = f"ollama/{model}"
        return LLM(
            model=model,
            base_url=setting("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=0.1,
            max_tokens=192,
            timeout=120,
        )
    raise RuntimeError("LLM_PROVIDER must be 'ollama' or 'openai'.")
