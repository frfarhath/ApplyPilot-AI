# \backend\app\services\ollama.py

# backend/app/services/ollama.py
import json
import logging
import re
import time
from functools import lru_cache
from typing import Any

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)


class OllamaError(RuntimeError):
    """Ollama is unreachable or returned unusable output."""


def _parse_json(content: str) -> dict[str, Any]:
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    return data


class OllamaClient:
    """Thin synchronous client. Ollama is the only LLM provider in ApplyPilot."""

    def __init__(self, base_url=None, model=None, embed_model=None, timeout=None):
        s = get_settings()
        self.base_url = (base_url or s.ollama_base_url).rstrip("/")
        self.model = model or s.ollama_model
        self.embed_model = embed_model or s.ollama_embed_model
        self.timeout = timeout or s.ollama_timeout_seconds

    def _post(self, path: str, payload: dict) -> dict:
        started = time.perf_counter()
        try:
            r = httpx.post(f"{self.base_url}{path}", json=payload, timeout=self.timeout)
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise OllamaError(f"Ollama request to {path} failed: {exc}") from exc
        finally:
            elapsed = time.perf_counter() - started
            log.warning("Ollama %s request took %.1f seconds", path, elapsed)

    def chat_json(self, system: str, user: str, schema: dict | None = None) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "stream": False,
            "format": schema or "json",
            "options": {"temperature": 0.1, "num_ctx": 8192},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        last: Exception | None = None
        for _ in range(2):  # one retry on malformed JSON
            data = self._post("/api/chat", payload)
            try:
                return _parse_json(data.get("message", {}).get("content", ""))
            except ValueError as exc:
                last = exc
        raise OllamaError(f"Model returned invalid JSON: {last}")

    def embed(self, text: str) -> list[float]:
        data = self._post("/api/embed", {"model": self.embed_model, "input": text[:6000]})
        try:
            return data["embeddings"][0]
        except (KeyError, IndexError) as exc:
            raise OllamaError("Unexpected embedding response") from exc

    def health(self) -> dict[str, Any]:
        try:
            r = httpx.get(f"{self.base_url}/api/tags", timeout=5)
            r.raise_for_status()
            names = [m.get("name", "") for m in r.json().get("models", [])]
        except (httpx.HTTPError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

        def has(model: str) -> bool:
            base = model.split(":")[0]
            return any(n == model or (":" not in model and n.split(":")[0] == base) for n in names)

        return {
            "ok": True,
            "chat_model": self.model,
            "chat_model_available": has(self.model),
            "embed_model": self.embed_model,
            "embed_model_available": has(self.embed_model),
        }


@lru_cache
def get_ollama() -> OllamaClient:
    return OllamaClient()
