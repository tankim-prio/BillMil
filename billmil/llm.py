"""Talks to a model that runs on your own computer with Ollama. No paid service, no key.

Set MODEL_URL (for example http://localhost:11434) to use it. Without it, BillMil
follows fixed steps and writes from templates.
"""
from __future__ import annotations

import os

import httpx


class LocalModel:
    def __init__(self, url: str, name: str = "qwen2.5:3b", embedder: str = "bge-m3", timeout: float = 120):
        self.name, self.embedder = name, embedder
        self.http = httpx.Client(base_url=url, timeout=timeout)

    def chat(self, messages: list[dict], tools: list[dict] | None = None, form: dict | None = None) -> dict:
        """Returns the reply: {"content": str, "tool_calls": [...]}. With form (a JSON schema) the reply always has that shape."""
        body = {"model": self.name, "messages": messages, "stream": False, "think": False, "options": {"temperature": 0, "num_ctx": 4096}}
        if tools:
            body["tools"] = tools
        if form:
            body["format"] = form
        r = self.http.post("/api/chat", json=body)
        r.raise_for_status()
        return r.json()["message"]

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Meaning vectors of length 1, from a separate multilingual model."""
        r = self.http.post("/api/embed", json={"model": self.embedder, "input": texts})
        r.raise_for_status()
        return r.json()["embeddings"]


def from_environment() -> LocalModel | None:
    url = os.environ.get("MODEL_URL")
    return LocalModel(url, os.environ.get("MODEL_NAME", "qwen2.5:3b")) if url else None
