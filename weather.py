"""Live weather provider using Open-Meteo (free, no API key required)."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Any

from config import load_settings

_CACHE: dict[str, Any] = {"ts": 0.0, "key": "", "data": None}
_CACHE_TTL = 600.0  # 10 minutes

WMO_KO = {
    0: "맑음",
    1: "대체로 맑음",
    2: "구름 조금",
    3: "흐림",
    45: "안개",
    48: "짙은 안개",
    51: "약한 이슬비",
    53: "이슬비",
    55: "강한 이슬비",
    61: "약한 비",
    63: "비",
    65: "강한 비",
    66: "어는 비",
    67: "강한 어는 비",
    71: "약한 눈",
    73: "눈",
    75: "강한 눈",
    77: "싸락눈",
    80: "약한 소나기",
    81: "소나기",
    82: "강한 소나기",
    85: "약한 눈보라",
    86: "눈보라",
    95: "뇌우",
    96: "우박 뇌우",
    99: "강한 우박 뇌우",
}


def get_weather(city_override: str | None = None, cache_only: bool = False) -> dict[str, Any]:
    cfg = load_settings()
    city_label = (city_override or cfg.get("city_label") or cfg.get("city") or "서울").strip()
    lat = float(cfg.get("latitude", 37.5665))
    lon = float(cfg.get("longitude", 126.9780))

    cache_key = f"{city_label}:{lat:.3f}:{lon:.3f}"
    now = time.time()
    if _CACHE["data"] and _CACHE["key"] == cache_key and (cache_only or (now - _CACHE["ts"]) < _CACHE_TTL):
        return _CACHE["data"]
    if cache_only:
        return {
            "ok": False,
            "city": city_label,
            "temp": None,
            "condition": "불러오는 중",
            "code": -1,
            "humidity": None,
            "wind_kmh": None,
            "min_temp": None,
            "max_temp": None,
            "precip_prob": None,
            "updated_at": time.strftime("%H:%M"),
        }

    try:
        if city_override:
            geo_url = (
                "https://geocoding-api.open-meteo.com/v1/search?"
                + urllib.parse.urlencode({"name": city_override, "count": 1, "language": "ko"})
            )
            with urllib.request.urlopen(geo_url, timeout=5) as resp:
                geo = json.loads(resp.read().decode("utf-8"))
            if geo.get("results"):
                r = geo["results"][0]
                lat = float(r["latitude"])
                lon = float(r["longitude"])
                city_label = r.get("name", city_label)

        params = {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "Asia/Seoul",
            "forecast_days": 1,
        }
        url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-LocalHUD/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = json.loads(resp.read().decode("utf-8"))

        cur = raw.get("current", {})
        daily = raw.get("daily", {})
        code = int(cur.get("weather_code", 0))
        data = {
            "ok": True,
            "city": city_label,
            "temp": round(float(cur.get("temperature_2m", 0.0))),
            "condition": WMO_KO.get(code, "기상 정보"),
            "code": code,
            "humidity": int(cur.get("relative_humidity_2m", 0)),
            "wind_kmh": round(float(cur.get("wind_speed_10m", 0.0)), 1),
            "min_temp": round(float((daily.get("temperature_2m_min") or [0])[0])),
            "max_temp": round(float((daily.get("temperature_2m_max") or [0])[0])),
            "precip_prob": int((daily.get("precipitation_probability_max") or [0])[0] or 0),
            "updated_at": time.strftime("%H:%M"),
        }
        _CACHE["ts"] = now
        _CACHE["key"] = cache_key
        _CACHE["data"] = data
        return data
    except Exception as exc:
        return {
            "ok": False,
            "city": city_label,
            "temp": None,
            "condition": "오프라인",
            "code": -1,
            "humidity": None,
            "wind_kmh": None,
            "min_temp": None,
            "max_temp": None,
            "precip_prob": None,
            "updated_at": time.strftime("%H:%M"),
            "error": str(exc)[:120],
        }
