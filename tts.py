"""Neural TTS synthesis via edge-tts with automatic graceful fallback."""

from __future__ import annotations

import asyncio
import hashlib
import time
from pathlib import Path
from typing import Any

from config import DATA_DIR, load_settings

TTS_CACHE_DIR = DATA_DIR / "tts_cache"
TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

try:
    import edge_tts  # type: ignore

    HAS_EDGE_TTS = True
except Exception:
    edge_tts = None
    HAS_EDGE_TTS = False


def _cleanup_cache(max_files: int = 30) -> None:
    files = sorted(TTS_CACHE_DIR.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[max_files:]:
        try:
            old.unlink()
        except Exception:
            pass


def synthesize(text: str, voice_override: str | None = None, rate_override: str | None = None) -> dict[str, Any]:
    clean = " ".join((text or "").strip().split())
    if not clean:
        return {"ok": False, "error": "empty text", "fallback": "none"}
    if not HAS_EDGE_TTS:
        return {"ok": False, "error": "edge-tts not installed", "fallback": "browser"}

    cfg = load_settings()
    voice = voice_override or str(cfg.get("tts_voice", "ko-KR-InJoonNeural"))
    rate = rate_override or str(cfg.get("tts_rate", "+4%"))
    key = hashlib.sha256(f"{voice}|{rate}|{clean}".encode("utf-8")).hexdigest()[:20]
    out_file = TTS_CACHE_DIR / f"{key}.mp3"

    if out_file.exists() and out_file.stat().st_size > 256:
        return {
            "ok": True,
            "audio_url": f"/tts/{out_file.name}",
            "voice": voice,
            "cached": True,
        }

    async def _run() -> None:
        comm = edge_tts.Communicate(clean, voice=voice, rate=rate)
        await comm.save(str(out_file))

    try:
        asyncio.run(_run())
        _cleanup_cache()
        if out_file.exists() and out_file.stat().st_size > 256:
            return {
                "ok": True,
                "audio_url": f"/tts/{out_file.name}",
                "voice": voice,
                "cached": False,
                "ts": time.time(),
            }
        return {"ok": False, "error": "empty audio output", "fallback": "browser"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:140], "fallback": "browser"}
