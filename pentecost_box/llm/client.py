"""General local language model, used for summaries, sermon packs, quality checks and Forge.

Talks to llama.cpp's OpenAI-compatible /v1/chat/completions or Ollama's /api/chat. Never online.
Qwen3 models think out loud by default; we send "/no_think" and strip any <think> block.
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Dict, List, Optional

import httpx

THINK = re.compile(r"<think>.*?</think>", re.S)


class Llm:
    name = "none"
    model = ""

    async def chat(self, messages: List[Dict[str, str]], max_tokens: int = 512,
                   temperature: float = 0.2, json_mode: bool = False) -> str:
        raise RuntimeError("no local language model configured")

    async def health(self) -> bool:
        return False

    async def usable(self) -> "Optional[Llm]":
        """This model if it can answer, else a model that is already on the box, else None."""
        return self if await self.health() else None

    async def chat_json(self, messages, max_tokens=512) -> Any:
        out = await self.chat(messages, max_tokens=max_tokens, temperature=0.0, json_mode=True)
        # prefer the whole object; never pick an inner list out of an object whose closing brace was cut off
        m = re.search(r"\{.*\}", out, re.S)
        if not m and "{" in out:
            raise ValueError("model JSON was cut off (raise max_tokens)")
        m = m or re.search(r"\[.*\]", out, re.S)
        if not m:
            raise ValueError("model did not return JSON")
        return json.loads(m.group(0))


def _prep(messages: List[Dict[str, str]], model: str) -> List[Dict[str, str]]:
    if "qwen3" in model.lower() and messages and messages[0]["role"] == "system":
        messages = [dict(messages[0], content=messages[0]["content"] + " /no_think")] + messages[1:]
    return messages


class LlamaCppLlm(Llm):
    name = "llamacpp"

    def __init__(self, url: str, model: str, timeout_s: float = 120.0):
        self.url = url.rstrip("/")
        self.model = model
        self.client = httpx.AsyncClient(timeout=timeout_s)

    async def chat(self, messages, max_tokens=512, temperature=0.2, json_mode=False) -> str:
        body: Dict[str, Any] = {"model": self.model, "messages": _prep(messages, self.model),
                                "max_tokens": max_tokens, "temperature": temperature}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = await self.client.post(self.url + "/v1/chat/completions", json=body)
        r.raise_for_status()
        return THINK.sub("", r.json()["choices"][0]["message"]["content"]).strip()

    async def health(self) -> bool:
        try:
            return (await self.client.get(self.url + "/health", timeout=2.0)).status_code == 200
        except httpx.HTTPError:
            return False


# chat models that make a fair sermon summary; embedding, vision, coder and translation-only models do not
_CHAT_OK = re.compile(r"qwen|gemma|llama|mistral|phi", re.I)
_CHAT_NO = re.compile(r"embed|vision|vl(?![a-z])|coder|translategemma|phoenix|nomic", re.I)


class OllamaLlm(Llm):
    name = "ollama"

    def __init__(self, url: str, model: str, timeout_s: float = 120.0):
        self.url = url.rstrip("/")
        self.model = model
        self.client = httpx.AsyncClient(timeout=timeout_s)

    async def chat(self, messages, max_tokens=512, temperature=0.2, json_mode=False) -> str:
        body: Dict[str, Any] = {"model": self.model, "messages": _prep(messages, self.model), "stream": False,
                                "keep_alive": "24h",
                                "options": {"temperature": temperature, "num_predict": max_tokens}}
        if json_mode:
            body["format"] = "json"
        r = await self.client.post(self.url + "/api/chat", json=body)
        r.raise_for_status()
        return THINK.sub("", r.json()["message"]["content"]).strip()

    async def health(self) -> bool:
        try:
            return (await self.client.get(self.url + "/api/tags", timeout=2.0)).status_code == 200
        except httpx.HTTPError:
            return False

    async def usable(self) -> Optional[Llm]:
        """The configured model if Ollama has it. If not, the smallest general chat model Ollama already
        has (no download, nothing new installed). None when Ollama is down or has no such model."""
        try:
            r = await self.client.get(self.url + "/api/tags", timeout=3.0)
            r.raise_for_status()
            models = r.json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return None
        names = {m["name"] for m in models}
        if self.model in names or f"{self.model}:latest" in names:
            return self
        ok = [m for m in models if _CHAT_OK.search(m["name"]) and not _CHAT_NO.search(m["name"])]
        if not ok:
            return None
        pick = min(ok, key=lambda m: m.get("size", 0))["name"]
        alt = OllamaLlm(self.url, pick, self.client.timeout.read or 120.0)
        alt.client = self.client
        return alt


class MockLlm(Llm):
    """Canned, clearly-labelled output so the UI and agents can be exercised without a model."""
    name = "mock"
    model = "mock"

    def __init__(self, reply: Optional[str] = None):
        self.reply = reply
        self.calls: List[List[Dict[str, str]]] = []

    async def chat(self, messages, max_tokens=512, temperature=0.2, json_mode=False) -> str:
        self.calls.append(messages)
        await asyncio.sleep(0)
        if self.reply is not None:
            return self.reply
        if json_mode:
            return json.dumps({"summary": "(test summary: no language model loaded)",
                               "key_points": [], "questions": [], "prayer": []})
        return "(test reply: no language model loaded)"

    async def health(self) -> bool:
        return True


def make_llm(s) -> Llm:
    c = s.llm
    if c.backend == "llamacpp":
        return LlamaCppLlm(c.url, c.model, c.timeout_s)
    if c.backend == "ollama":
        return OllamaLlm(c.url, c.model, c.timeout_s)
    if c.backend == "mock":
        return MockLlm()
    return Llm()
