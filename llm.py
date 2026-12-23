"""Pluggable LLM brain supporting local Ollama, Gemini, OpenAI, Anthropic, and built-in fallback."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from config import load_settings

SYSTEM_PROMPT = (
    "당신은 사용자의 Windows PC에서 실행되는 한국어 AI 비서 J.A.R.V.I.S.(자비스)입니다. "
    "음성으로 읽어주기 좋도록 간결하고 정중하며 자연스러운 한국어 구어체(1~3문장)로 답변하세요. "
    "마크다운 기호(*, #, `)를 사용하지 말고 평문으로 답하세요. "
    "실시간 가격·사실 등 직접 확인하지 못한 수치는 지어내지 마세요."
)


def detect_ollama(url: str | None = None) -> dict[str, Any]:
    cfg = load_settings()
    base = (url or cfg.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
    try:
        req = urllib.request.Request(f"{base}/api/tags", headers={"User-Agent": "JARVIS-LocalHUD/1.0"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        return {"running": True, "url": base, "models": models}
    except Exception:
        return {"running": False, "url": base, "models": []}


def get_provider_status() -> dict[str, Any]:
    cfg = load_settings()
    ollama = detect_ollama(cfg.get("ollama_url"))
    preferred = cfg.get("llm_provider", "auto")
    has_gemini = bool(cfg.get("gemini_api_key"))
    has_openai = bool(cfg.get("openai_api_key"))
    has_anthropic = bool(cfg.get("anthropic_api_key"))

    active = "builtin"
    if preferred == "ollama" and ollama["running"]:
        active = "ollama"
    elif preferred == "gemini" and has_gemini:
        active = "gemini"
    elif preferred == "openai" and has_openai:
        active = "openai"
    elif preferred == "anthropic" and has_anthropic:
        active = "anthropic"
    elif preferred == "auto":
        if ollama["running"] and ollama["models"]:
            active = "ollama"
        elif has_gemini:
            active = "gemini"
        elif has_openai:
            active = "openai"
        elif has_anthropic:
            active = "anthropic"

    return {
        "preferred": preferred,
        "active": active,
        "ollama": ollama,
        "gemini_configured": has_gemini,
        "openai_configured": has_openai,
        "anthropic_configured": has_anthropic,
    }


def _call_ollama(prompt: str, cfg: dict[str, Any], system: str, timeout: int = 35) -> str:
    ollama_info = detect_ollama(cfg.get("ollama_url"))
    base = ollama_info["url"]
    model = str(cfg.get("ollama_model") or "qwen2.5")
    if ollama_info["models"]:
        exact = [m for m in ollama_info["models"] if m == model or m.startswith(model + ":")]
        model = exact[0] if exact else ollama_info["models"][0]
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    }
    req = urllib.request.Request(
        f"{base}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("message", {}).get("content", "")).strip()


def _call_gemini(prompt: str, cfg: dict[str, Any], system: str, timeout: int = 25) -> str:
    key = str(cfg.get("gemini_api_key") or "")
    model = str(cfg.get("gemini_model") or "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 512},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return "".join(str(p.get("text", "")) for p in parts).strip()


def _call_openai(prompt: str, cfg: dict[str, Any], system: str, timeout: int = 25) -> str:
    key = str(cfg.get("openai_api_key") or "")
    model = str(cfg.get("openai_model") or "gpt-4o-mini")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 512,
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("choices", [{}])[0].get("message", {}).get("content", "")).strip()


def _call_anthropic(prompt: str, cfg: dict[str, Any], system: str, timeout: int = 25) -> str:
    key = str(cfg.get("anthropic_api_key") or "")
    model = str(cfg.get("anthropic_model") or "claude-3-5-sonnet-latest")
    payload = {
        "model": model,
        "max_tokens": 512,
        "system": system,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    blocks = data.get("content", [])
    return "".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text").strip()


def ask_llm(prompt: str, system: str = SYSTEM_PROMPT, timeout: int = 30) -> tuple[str | None, str]:
    cfg = load_settings()
    status = get_provider_status()
    active = status["active"]
    try:
        if active == "ollama":
            return _call_ollama(prompt, cfg, system, timeout=timeout), "ollama"
        if active == "gemini":
            return _call_gemini(prompt, cfg, system, timeout=timeout), "gemini"
        if active == "openai":
            return _call_openai(prompt, cfg, system, timeout=timeout), "openai"
        if active == "anthropic":
            return _call_anthropic(prompt, cfg, system, timeout=timeout), "anthropic"
    except Exception:
        return None, active
    return None, "builtin"
