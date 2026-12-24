"""Talks to a model that runs on your own computer with Ollama. No paid service, no key.

Set MODEL_URL (for example http://localhost:11434) to use it. Without it, BillMil
follows fixed steps and writes from templates.
"""
from __future__ import annotations

import os

import httpx


class LocalModel:
    def __init__(self, url: str, name: str = "qwen2.5:1.5b", timeout: float = 120):
        self.name = name
        self.http = httpx.Client(base_url=url, timeout=timeout)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """Returns the reply: {"content": str, "tool_calls": [...]}."""
        body = {"model": self.name, "messages": messages, "stream": False, "options": {"temperature": 0, "num_ctx": 4096}}
        if tools:
            body["tools"] = tools
        r = self.http.post("/api/chat", json=body)
        r.raise_for_status()
        return r.json()["message"]


def from_environment() -> LocalModel | None:
    url = os.environ.get("MODEL_URL")
    return LocalModel(url, os.environ.get("MODEL_NAME", "qwen2.5:1.5b")) if url else None
