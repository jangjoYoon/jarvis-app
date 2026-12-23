"""Configuration management for local J.A.R.V.I.S. assistant."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
REPORTS_DIR = DATA_DIR / "reports"
WEB_DIR = BASE_DIR / "web"
SETTINGS_FILE = DATA_DIR / "settings.json"
SCHEDULE_FILE = DATA_DIR / "schedule.json"
LOGS_FILE = DATA_DIR / "logs.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

def _detect_ffmpeg_dir() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return str(Path(found).resolve().parent)
    local_base = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ffmpeg"
    if local_base.exists():
        for exe in local_base.rglob("ffmpeg.exe"):
            return str(exe.parent)
    return ""


DEFAULT_SETTINGS: dict[str, Any] = {
    "assistant_name": "J.A.R.V.I.S.",
    "user_title": "님",
    "city": "Seoul",
    "city_label": "서울",
    "latitude": 37.5665,
    "longitude": 126.9780,
    "wake_words": [
        "헤이 자비스", "헤이자비스", "해이 자비스", "에이 자비스", "페이 자비스",
        "헤이 쟈비스", "헤이 잡스", "헤이 서비스", "자비스", "쟈비스", "잡이스",
        "hey jarvis", "hey javis", "hey jarvice", "ok jarvis", "hi jarvis",
        "jarvis", "javis", "jarvies", "harvis", "jarvice",
    ],
    "stt_lang": "ko-KR",
    "clap_wake": False,
    "voice_enabled": True,
    "tts_voice": "ko-KR-InJoonNeural",
    "tts_rate": "+4%",
    "llm_provider": "auto",  # auto | ollama | gemini | openai | anthropic | builtin
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen2.5",
    "gemini_model": "gemini-2.5-flash",
    "openai_model": "gpt-4o-mini",
    "anthropic_model": "claude-3-5-sonnet-latest",
    "gemini_api_key": "",
    "openai_api_key": "",
    "anthropic_api_key": "",
    "save_to_desktop": True,
    "auto_open_pdf": True,
    "confirm_before_print": True,
    "default_printer": "",
    "ffmpeg_dir": _detect_ffmpeg_dir(),
}


def load_settings() -> dict[str, Any]:
    merged = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            stored = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                merged.update(stored)
        except Exception:
            pass
    # Environment variables take precedence if not explicitly stored
    if not merged.get("gemini_api_key"):
        merged["gemini_api_key"] = os.environ.get("GEMINI_API_KEY", "")
    if not merged.get("openai_api_key"):
        merged["openai_api_key"] = os.environ.get("OPENAI_API_KEY", "")
    if not merged.get("anthropic_api_key"):
        merged["anthropic_api_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
    return merged


def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    current = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            stored = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                current.update(stored)
        except Exception:
            pass

    secret_keys = {"gemini_api_key", "openai_api_key", "anthropic_api_key"}
    for key, value in updates.items():
        if key not in DEFAULT_SETTINGS:
            continue
        # Keep existing secret if masked placeholder or empty omission is sent
        if key in secret_keys and isinstance(value, str) and value == "__KEEP__":
            continue
        current[key] = value

    SETTINGS_FILE.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return load_settings()


def public_settings(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = settings if settings is not None else load_settings()
    out = dict(cfg)
    out["has_gemini_key"] = bool(out.pop("gemini_api_key", ""))
    out["has_openai_key"] = bool(out.pop("openai_api_key", ""))
    out["has_anthropic_key"] = bool(out.pop("anthropic_api_key", ""))
    return out


def find_browser_binary() -> str | None:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    return None


def get_desktop_dir() -> Path:
    desktop = Path.home() / "Desktop"
    if desktop.exists():
        return desktop
    return REPORTS_DIR
