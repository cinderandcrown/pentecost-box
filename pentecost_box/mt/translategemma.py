"""Translation with TranslateGemma through llama.cpp's llama-server or Ollama.

The prompt is rendered *exactly* as TranslateGemma's own chat template renders it (copied from the
template published with the model, Dec 2026), and sent raw. That avoids depending on how each
runtime interprets the model's unusual Jinja template.

If the output breaks the church glossary, we retry once with an extended instruction that lists
the required terms. Google calls prompts beyond its template "not officially supported", so the
retry is measured on the Bench before it is trusted for a language.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

import httpx

from .glossary import Glossary

# Names exactly as TranslateGemma's template maps these codes.
TG_NAMES = {
    "en": "English", "es": "Spanish", "es-MX": "Spanish", "es-ES": "Spanish", "pt": "Portuguese",
    "pt-BR": "Portuguese", "pt-PT": "Portuguese", "fr": "French", "fr-FR": "French", "de": "German",
    "de-DE": "German", "it-IT": "Italian", "ru-RU": "Russian", "uk-UA": "Ukrainian", "pl-PL": "Polish",
    "ro-RO": "Romanian", "nl-NL": "Dutch", "ar": "Arabic", "fa-IR": "Persian", "he-IL": "Hebrew",
    "tr-TR": "Turkish", "zh": "Chinese", "zh-Hans": "Chinese", "zh-Hant": "Chinese", "zh-TW": "Chinese",
    "ja-JP": "Japanese", "ko-KR": "Korean", "vi-VN": "Vietnamese", "th-TH": "Thai", "id-ID": "Indonesian",
    "ms": "Malay", "tl": "Tagalog", "hi-IN": "Hindi", "ur-PK": "Urdu", "bn": "Bengali", "ta-IN": "Tamil",
    "te-IN": "Telugu", "ne": "Nepali", "my": "Burmese", "km": "Central Khmer", "sw-KE": "Swahili",
    "sw": "Swahili", "am": "Amharic", "ha": "Hausa", "yo": "Yoruba", "so": "Somali", "ps": "Pashto",
    "ku": "Kurdish", "ht": "Haitian", "qu": "Quechua",
}

STOP = ["<end_of_turn>", "<start_of_turn>"]


def render_prompt(text: str, src: str, tgt: str, extra_instruction: str = "") -> str:
    S, T = TG_NAMES[src], TG_NAMES[tgt]
    body = (f"You are a professional {S} ({src}) to {T} ({tgt}) translator. Your goal is to accurately "
            f"convey the meaning and nuances of the original {S} text while adhering to {T} grammar, "
            f"vocabulary, and cultural sensitivities.\n")
    if extra_instruction:
        body += extra_instruction.rstrip() + "\n"
    body += (f"Produce only the {T} translation, without any additional explanations or commentary. "
             f"Please translate the following {S} text into {T}:\n\n\n{text.strip()}")
    return f"<start_of_turn>user\n{body}<end_of_turn>\n<start_of_turn>model\n"


def glossary_instruction(terms: Dict[str, List[str]], tgt_name: str) -> str:
    pairs = "; ".join(f'"{k}" = "{v[0]}"' for k, v in terms.items())
    return f"Use exactly these approved {tgt_name} church terms: {pairs}."


def clean(out: str) -> str:
    out = out.strip()
    for s in STOP:
        out = out.split(s)[0]
    out = re.sub(r"^(translation|traducción)\s*:\s*", "", out, flags=re.I)
    return out.strip().strip('"').strip()


@dataclass
class MtResult:
    text: str
    seconds: float
    retried: bool = False
    violations: int = 0
    model: str = ""


class MtBackend:
    name = "base"
    model = ""

    async def complete(self, prompt: str, max_tokens: int) -> str:
        raise NotImplementedError

    async def health(self) -> bool:
        return True

    async def close(self) -> None:
        pass

    async def translate(self, text: str, src: str, tgt: str, glossary: Optional[Glossary] = None,
                        max_tokens: int = 256, retry_on_glossary: bool = True) -> MtResult:
        t0 = time.perf_counter()
        # the language's one-line register instruction (e.g. Spanish: usted) rides in the same slot the
        # glossary retry uses; the template around it is untouched
        style = glossary.style if glossary else ""
        out = clean(await self.complete(render_prompt(text, src, tgt, style), max_tokens))
        if glossary:
            out = glossary.repair(text, out)
        retried = False
        viol = glossary.check(text, out) if glossary else []
        rv = glossary.check_rules(text, out) if glossary else []
        if (viol or rv) and retry_on_glossary and glossary:
            parts = [style] if style else []
            if viol:
                parts.append(glossary_instruction({v.term: v.expected for v in viol}, TG_NAMES[tgt]))
            parts += [r.note for r in rv]
            out2 = clean(await self.complete(render_prompt(text, src, tgt, " ".join(parts)), max_tokens))
            out2 = glossary.repair(text, out2)
            viol2 = glossary.check(text, out2)
            rv2 = glossary.check_rules(text, out2)
            if len(viol2) + len(rv2) < len(viol) + len(rv):
                out, viol, rv = out2, viol2, rv2
            retried = True
        return MtResult(out, time.perf_counter() - t0, retried, len(viol) + len(rv), self.model)


class LlamaCppMt(MtBackend):
    name = "llamacpp"

    def __init__(self, url: str, model: str = "", timeout_s: float = 15.0, temperature: float = 0.0):
        self.url = url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.client = httpx.AsyncClient(timeout=timeout_s)

    async def complete(self, prompt: str, max_tokens: int) -> str:
        r = await self.client.post(self.url + "/completion", json={
            "prompt": prompt, "n_predict": max_tokens, "temperature": self.temperature,
            "stop": STOP, "cache_prompt": True})
        r.raise_for_status()
        return r.json().get("content", "")

    async def health(self) -> bool:
        try:
            r = await self.client.get(self.url + "/health", timeout=2.0)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def close(self) -> None:
        await self.client.aclose()


class OllamaMt(MtBackend):
    name = "ollama"

    def __init__(self, url: str, model: str, timeout_s: float = 15.0, temperature: float = 0.0):
        self.url = url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.client = httpx.AsyncClient(timeout=timeout_s)

    async def complete(self, prompt: str, max_tokens: int) -> str:
        r = await self.client.post(self.url + "/api/generate", json={
            "model": self.model, "prompt": prompt, "raw": True, "stream": False,
            "keep_alive": "24h",
            "options": {"temperature": self.temperature, "num_predict": max_tokens, "stop": STOP}})
        r.raise_for_status()
        return r.json().get("response", "")

    async def health(self) -> bool:
        try:
            r = await self.client.get(self.url + "/api/tags", timeout=2.0)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def close(self) -> None:
        await self.client.aclose()


class MockMt(MtBackend):
    """Deterministic stand-in: tags the text with the target code and applies the glossary.

    Lets every downstream stage (Scripture cards, glossary checks, phones, audio) be tested
    without a model. It does not translate.
    """
    name = "mock"
    model = "mock"

    def __init__(self, delay_s: float = 0.05, glossaries: Optional[Dict[str, Glossary]] = None):
        self.delay = delay_s
        self.glossaries = glossaries or {}
        self.healthy = True
        self.calls = 0

    async def complete(self, prompt: str, max_tokens: int) -> str:
        self.calls += 1
        await asyncio.sleep(self.delay)
        m = re.search(r"\) to (.+?) \(([^)]+)\) translator", prompt)
        tgt = m.group(2) if m else "xx"
        text = prompt.split("\n\n\n", 1)[1].split("<end_of_turn>")[0]
        if "approved" in prompt:   # glossary retry: pretend the model obeyed
            for src, dst in re.findall(r'"([^"]+)" = "([^"]+)"', prompt):
                text = re.sub(re.escape(src), dst, text, flags=re.I)
        return f"[{tgt}] {text}"

    async def health(self) -> bool:
        return self.healthy


def make_mt(s, which: str = "primary") -> MtBackend:
    m = s.mt
    url = m.url if which == "primary" else (m.fallback_url or m.url)
    model = m.model if which == "primary" else (m.fallback_model or m.model)
    if m.backend == "llamacpp":
        return LlamaCppMt(url, model, m.timeout_s, m.temperature)
    if m.backend == "ollama":
        return OllamaMt(url, model, m.timeout_s, m.temperature)
    return MockMt()
