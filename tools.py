"""Executable local tools for J.A.R.V.I.S.: flights, web research, PDF, print, yt-dlp, schedule."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

from config import REPORTS_DIR, SCHEDULE_FILE, find_browser_binary, load_settings
from pdf_report import build_report_html, compile_html_to_pdf
from telemetry import list_printers

# Airport mapping (Korean city/alias -> (airport_code, korean_name, english_name, is_domestic))
CITY_AIRPORTS: dict[str, tuple[str, str, str, bool]] = {
    "도쿄": ("NRT", "도쿄(나리타)", "Tokyo", False),
    "나리타": ("NRT", "도쿄(나리타)", "Tokyo", False),
    "하네다": ("HND", "도쿄(하네다)", "Tokyo", False),
    "오사카": ("KIX", "오사카(간사이)", "Osaka", False),
    "후쿠오카": ("FUK", "후쿠오카", "Fukuoka", False),
    "삿포로": ("CTS", "삿포로", "Sapporo", False),
    "나고야": ("NGO", "나고야", "Nagoya", False),
    "오키나와": ("OKA", "오키나와", "Okinawa", False),
    "방콕": ("BKK", "방콕", "Bangkok", False),
    "치앙마이": ("CNX", "치앙마이", "Chiang Mai", False),
    "다낭": ("DAD", "다낭", "Da Nang", False),
    "나트랑": ("CXR", "나트랑", "Nha Trang", False),
    "푸꾸옥": ("PQC", "푸꾸옥", "Phu Quoc", False),
    "하노이": ("HAN", "하노이", "Hanoi", False),
    "호치민": ("SGN", "호치민", "Ho Chi Minh City", False),
    "타이베이": ("TPE", "타이베이", "Taipei", False),
    "대만": ("TPE", "타이베이", "Taipei", False),
    "홍콩": ("HKG", "홍콩", "Hong Kong", False),
    "싱가포르": ("SIN", "싱가포르", "Singapore", False),
    "세부": ("CEB", "세부", "Cebu", False),
    "마닐라": ("MNL", "마닐라", "Manila", False),
    "괌": ("GUM", "괌", "Guam", False),
    "사이판": ("SPN", "사이판", "Saipan", False),
    "제주": ("CJU", "제주", "Jeju", True),
    "제주도": ("CJU", "제주", "Jeju", True),
    "부산": ("PUS", "부산", "Busan", True),
    "런던": ("LHR", "런던", "London", False),
    "파리": ("CDG", "파리", "Paris", False),
    "로마": ("FCO", "로마", "Rome", False),
    "바르셀로나": ("BCN", "바르셀로나", "Barcelona", False),
    "뉴욕": ("JFK", "뉴욕", "New York", False),
    "로스앤젤레스": ("LAX", "LA", "Los Angeles", False),
    "la": ("LAX", "LA", "Los Angeles", False),
    "하와이": ("HNL", "하와이(호놀룰루)", "Honolulu", False),
    "호놀룰루": ("HNL", "하와이(호놀룰루)", "Honolulu", False),
    "시드니": ("SYD", "시드니", "Sydney", False),
}


# ---------------------------------------------------------------------------
# Schedule persistence
# ---------------------------------------------------------------------------
def load_schedule() -> list[dict[str, Any]]:
    if not SCHEDULE_FILE.exists():
        return []
    try:
        data = json.loads(SCHEDULE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_schedule(items: list[dict[str, Any]]) -> None:
    SCHEDULE_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def add_schedule_item(title: str, time_str: str = "", date_str: str | None = None) -> dict[str, Any]:
    items = load_schedule()
    item = {
        "id": uuid.uuid4().hex[:8],
        "title": title.strip()[:120],
        "time": time_str.strip()[:20],
        "date": date_str or dt.date.today().isoformat(),
        "done": False,
        "created_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    items.append(item)
    items.sort(key=lambda x: (x.get("date", ""), x.get("time", "99:99")))
    save_schedule(items)
    return item


def toggle_schedule_item(item_id: str) -> list[dict[str, Any]]:
    items = load_schedule()
    for it in items:
        if it.get("id") == item_id:
            it["done"] = not bool(it.get("done"))
    save_schedule(items)
    return items


def delete_schedule_item(item_id: str) -> list[dict[str, Any]]:
    items = [it for it in load_schedule() if it.get("id") != item_id]
    save_schedule(items)
    return items


# ---------------------------------------------------------------------------
# Web Search (DuckDuckGo HTML, pure stdlib)
# ---------------------------------------------------------------------------
class _DDGParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self._in_title = False
        self._in_snippet = False
        self._cur_title: list[str] = []
        self._cur_snippet: list[str] = []
        self._cur_url = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls = attr_map.get("class") or ""
        if tag == "a" and "result__a" in cls:
            self._in_title = True
            self._cur_title = []
            raw_href = attr_map.get("href") or ""
            self._cur_url = _unwrap_ddg_url(raw_href)
        elif tag in ("a", "div") and "result__snippet" in cls:
            self._in_snippet = True
            self._cur_snippet = []

    def handle_endtag(self, tag: str) -> None:
        if self._in_title and tag == "a":
            self._in_title = False
        elif self._in_snippet and tag in ("a", "div"):
            self._in_snippet = False
            title = html.unescape("".join(self._cur_title)).strip()
            snippet = html.unescape("".join(self._cur_snippet)).strip()
            if title and self._cur_url:
                self.results.append(
                    {
                        "title": re.sub(r"\s+", " ", title),
                        "snippet": re.sub(r"\s+", " ", snippet),
                        "url": self._cur_url,
                    }
                )
            self._cur_title = []
            self._cur_snippet = []
            self._cur_url = ""

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._cur_title.append(data)
        elif self._in_snippet:
            self._cur_snippet.append(data)


def _unwrap_ddg_url(raw: str) -> str:
    if raw.startswith("//"):
        raw = "https:" + raw
    parsed = urllib.parse.urlparse(raw)
    qs = urllib.parse.parse_qs(parsed.query)
    if "uddg" in qs and qs["uddg"]:
        return qs["uddg"][0]
    if raw.startswith(("http://", "https://")):
        return raw
    return ""


def web_search(query: str, max_results: int = 6) -> list[dict[str, str]]:
    try:
        url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query, "kl": "kr-kr"})
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
                ),
                "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            page = resp.read().decode("utf-8", errors="replace")
        parser = _DDGParser()
        parser.feed(page)
        out = parser.results[:max_results]
        if out:
            return out
    except Exception:
        pass

    # Fallback: Korean Wikipedia search API
    try:
        wiki_url = (
            "https://ko.wikipedia.org/w/api.php?"
            + urllib.parse.urlencode(
                {
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "format": "json",
                    "srlimit": min(max_results, 5),
                }
            )
        )
        req = urllib.request.Request(wiki_url, headers={"User-Agent": "JARVIS-LocalHUD/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        out = []
        for row in data.get("query", {}).get("search", []):
            title = str(row.get("title", ""))
            snip = re.sub(r"<[^>]+>", "", str(row.get("snippet", "")))
            out.append(
                {
                    "title": title,
                    "snippet": html.unescape(snip),
                    "url": "https://ko.wikipedia.org/wiki/" + urllib.parse.quote(title),
                }
            )
        return out
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Flight parsing & report generation
# ---------------------------------------------------------------------------
def _resolve_date(month: int, day: int, base: dt.date | None = None) -> dt.date:
    today = base or dt.date.today()
    year = today.year
    try:
        cand = dt.date(year, month, day)
    except ValueError:
        cand = today + dt.timedelta(days=7)
    if cand < today:
        try:
            cand = dt.date(year + 1, month, day)
        except ValueError:
            pass
    return cand


def parse_flight_request(text: str) -> dict[str, Any]:
    lower = text.lower()
    today = dt.date.today()

    dest_info = ("NRT", "도쿄(나리타)", "Tokyo", False)
    for key, info in CITY_AIRPORTS.items():
        if key in lower:
            dest_info = info
            break

    origin_code = "GMP" if dest_info[3] else "ICN"
    origin_label = "김포" if dest_info[3] else "인천(서울)"
    origin_en = "Seoul"

    dep_date: dt.date | None = None
    ret_date: dt.date | None = None

    # Pattern 1: "12월 25일부터 29일까지" / "12월 25일 ~ 12월 29일"
    m = re.search(
        r"(\d{1,2})\s*월\s*(\d{1,2})\s*일[^\d]{0,12}(?:(\d{1,2})\s*월\s*)?(\d{1,2})\s*일",
        text,
    )
    if m:
        m1, d1 = int(m.group(1)), int(m.group(2))
        m2 = int(m.group(3)) if m.group(3) else m1
        d2 = int(m.group(4))
        dep_date = _resolve_date(m1, d1, today)
        ret_date = _resolve_date(m2, d2, dep_date)
    else:
        # Pattern 2: "12/25~12/29" or "12/25-29"
        m2 = re.search(r"(\d{1,2})/(\d{1,2})\s*[~\-–]\s*(?:(\d{1,2})/)?(\d{1,2})", text)
        if m2:
            mm1, dd1 = int(m2.group(1)), int(m2.group(2))
            mm2 = int(m2.group(3)) if m2.group(3) else mm1
            dd2 = int(m2.group(4))
            dep_date = _resolve_date(mm1, dd1, today)
            ret_date = _resolve_date(mm2, dd2, dep_date)
        else:
            # Pattern 3: single departure + "N박 M일"
            ms = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", text)
            mn = re.search(r"(\d+)\s*박", text)
            if ms:
                dep_date = _resolve_date(int(ms.group(1)), int(ms.group(2)), today)
            else:
                dep_date = today + dt.timedelta(days=14)
            nights = int(mn.group(1)) if mn else 3
            ret_date = dep_date + dt.timedelta(days=nights)

    nights = max(1, (ret_date - dep_date).days)
    days = nights + 1

    dep_ymd = dep_date.strftime("%Y%m%d")
    ret_ymd = ret_date.strftime("%Y%m%d")
    dep_iso = dep_date.isoformat()
    ret_iso = ret_date.isoformat()
    dest_code, dest_label, dest_en, is_dom = dest_info

    if is_dom:
        naver_url = (
            f"https://flight.naver.com/flights/domestic/"
            f"{origin_code}-{dest_code}-{dep_ymd}/{dest_code}-{origin_code}-{ret_ymd}?adult=1&fareType=Y"
        )
    else:
        naver_url = (
            f"https://flight.naver.com/flights/international/"
            f"{origin_code}-{dest_code}-{dep_ymd}/{dest_code}-{origin_code}-{ret_ymd}?adult=1&fareType=Y"
        )

    google_url = (
        "https://www.google.com/travel/flights?"
        + urllib.parse.urlencode({"q": f"Flights to {dest_en} from {origin_en} on {dep_iso} through {ret_iso}", "hl": "ko", "curr": "KRW"})
    )
    skyscanner_url = (
        f"https://www.skyscanner.co.kr/transport/flights/{origin_code.lower()}/{dest_code.lower()}/"
        f"{dep_date.strftime('%y%m%d')}/{ret_date.strftime('%y%m%d')}/"
    )

    return {
        "origin_code": origin_code,
        "origin_label": origin_label,
        "dest_code": dest_code,
        "dest_label": dest_label,
        "dest_en": dest_en,
        "is_domestic": is_dom,
        "dep_date": dep_iso,
        "ret_date": ret_iso,
        "dep_ymd": dep_ymd,
        "ret_ymd": ret_ymd,
        "nights": nights,
        "days": days,
        "naver_url": naver_url,
        "google_url": google_url,
        "skyscanner_url": skyscanner_url,
    }


def run_flight_report(text: str, emit: Callable[[str, str], None], llm_fn: Any = None) -> dict[str, Any]:
    info = parse_flight_request(text)
    emit(
        "agent",
        f"노선 확인: {info['origin_label']}({info['origin_code']}) ↔ {info['dest_label']}({info['dest_code']}), "
        f"{info['dep_date']} ~ {info['ret_date']} ({info['nights']}박 {info['days']}일)",
    )
    query = f"{info['dest_label']} 항공권 최저가 {info['dep_date'][:7]} 왕복 항공사"
    emit("log", f"웹 검색 중: {query}")
    results = web_search(query, max_results=6)
    emit("log", f"검색 결과 {len(results)}건 확보")

    summary_lines = [
        f"일정: {info['dep_date']} 출발 ~ {info['ret_date']} 귀국 ({info['nights']}박 {info['days']}일, 성인 1인 이코노미)",
        f"구간: {info['origin_label']}({info['origin_code']}) ↔ {info['dest_label']}({info['dest_code']})",
        "실시간 좌석·카드할인 운임은 네이버 항공권 등 예약 플랫폼의 동적 검색 결과에 따라 수시로 변동되므로, 아래 원문 링크에서 실시간 최저가를 최종 확정하실 수 있습니다.",
    ]

    if llm_fn and results:
        emit("log", "AI로 검색 결과 요약 정리 중...")
        snippet_text = "\n".join(f"- {r['title']}: {r['snippet']}" for r in results[:5])
        ai_sum, _ = llm_fn(
            f"다음은 '{query}' 웹 검색 결과입니다. 항공권 예매 시 참고할 핵심 포인트만 2~3문장으로 한국어로 요약하세요. "
            f"검색 결과에 없는 임의의 항공권 가격을 지어내지 마세요.\n\n{snippet_text}"
        )
        if ai_sum:
            summary_lines.append(ai_sum)

    route_rows = [
        ["출발지", f"{info['origin_label']} ({info['origin_code']})", "가는 날", info["dep_date"]],
        ["도착지", f"{info['dest_label']} ({info['dest_code']})", "오는 날", info["ret_date"]],
        ["여행 기간", f"{info['nights']}박 {info['days']}일", "검색 기준", "성인 1인 · 왕복 · 일반석"],
    ]

    sections: list[dict[str, Any]] = [
        {
            "title": "1. 조회 조건 요약",
            "headers": ["항목", "내용", "항목", "내용"],
            "rows": route_rows,
            "highlight_first": False,
        },
        {
            "title": "2. 실시간 최저가 직접 조회 링크",
            "description": "아래 링크를 클릭하면 날짜와 공항이 미리 입력된 실시간 검색 화면이 열립니다.",
            "items": [
                {
                    "title": "네이버 항공권 (실시간 카드할인·직항 필터)",
                    "meta": "추천",
                    "body": f"{info['origin_code']} ↔ {info['dest_code']} · {info['dep_date']} ~ {info['ret_date']}",
                    "url": info["naver_url"],
                },
                {
                    "title": "Google Flights (날짜별 최저가 달력 비교)",
                    "meta": "비교",
                    "body": "인근 날짜(+/- 2일) 최저가 추이 및 항공사별 총 소요시간 비교에 유용합니다.",
                    "url": info["google_url"],
                },
                {
                    "title": "Skyscanner (여행사별 총액 비교)",
                    "meta": "보조",
                    "body": "LCC(저비용 항공사) 편도 조합 및 위탁수하물 포함 옵션 비교용입니다.",
                    "url": info["skyscanner_url"],
                },
            ],
        },
    ]

    if results:
        sections.append(
            {
                "title": "3. 실시간 웹 검색 참고 자료",
                "description": "검색 엔진에서 수집된 실제 웹 문서 요약입니다. 정확한 운임은 본문/예약 링크에서 확인하세요.",
                "items": [
                    {
                        "title": r["title"],
                        "meta": urllib.parse.urlparse(r["url"]).netloc,
                        "body": r["snippet"] or "요약 정보 없음",
                        "url": r["url"],
                    }
                    for r in results
                ],
            }
        )
    else:
        sections.append(
            {
                "title": "3. 실시간 웹 검색 참고 자료",
                "paragraphs": [
                    "현재 네트워크 또는 검색 응답 제한으로 추가 웹 스니펫을 수집하지 못했습니다. 위 실시간 조회 링크(네이버 항공권 / Google Flights / Skyscanner)를 직접 열어 최저가를 확인하세요."
                ],
            }
        )

    notes = [
        "저비용 항공사(LCC) 최저가 운임은 위탁 수하물 미포함 조건인 경우가 많으므로, 결제 전 15kg 이상 수하물 추가 비용을 합산해 비교하세요.",
        "네이버 항공권은 특정 제휴 카드 결제 시 추가 할인이 적용되므로, 보유 카드 조건과 다른 카드 기준 운임을 함께 확인하세요.",
        "밤/심야 도착 항공편은 공항철도·리무진 막차 시각을 반드시 먼저 확인한 뒤 예약하세요.",
        "본 보고서는 실시간 예약 API 대신 공개 검색 결과와 직통 조회 링크를 정리한 자료이며, 좌석 마감에 따라 가격이 수시로 바뀔 수 있습니다.",
    ]

    emit("log", "A4 PDF 보고서 렌더링 중...")
    report_html = build_report_html(
        title=f"{info['origin_label'].split('(')[0]}-{info['dest_label'].split('(')[0]} 왕복 항공권 조회 보고서",
        subtitle=f"{info['dep_date']} ~ {info['ret_date']} · {info['nights']}박 {info['days']}일 · 성인 1인 왕복 기준",
        summary_title="요약 브리핑",
        summary_body="\n".join(summary_lines),
        sections=sections,
        notes=notes,
        links=[
            {"label": "네이버 항공권 열기", "url": info["naver_url"]},
            {"label": "Google Flights 열기", "url": info["google_url"]},
            {"label": "Skyscanner 열기", "url": info["skyscanner_url"]},
        ],
        badge="J.A.R.V.I.S. · FLIGHT REPORT",
    )

    stem = f"{info['origin_label'].split('(')[0]}-{info['dest_label'].split('(')[0]}_항공권_비교"
    pdf_res = compile_html_to_pdf(report_html, stem)

    if pdf_res.get("ok"):
        where = "데스크탑" if pdf_res.get("desktop_path") else "보고서 폴더"
        speech = (
            f"{where}에 {info['dest_label'].split('(')[0]} 항공권 비교 PDF를 저장해서 열어 뒀어요. "
            f"실시간 최저가는 보고서 안의 네이버 항공권 링크에서 바로 확인하실 수 있습니다."
        )
    else:
        speech = (
            f"항공권 조회 링크와 자료를 정리했지만 PDF 변환에 실패했어요. "
            f"{pdf_res.get('error', '')}"
        )

    return {
        "ok": bool(pdf_res.get("ok")),
        "speech": speech,
        "pdf": pdf_res,
        "links": [
            {"label": "네이버 항공권", "url": info["naver_url"]},
            {"label": "Google Flights", "url": info["google_url"]},
            {"label": "Skyscanner", "url": info["skyscanner_url"]},
        ],
        "meta": info,
    }


# ---------------------------------------------------------------------------
# General Web Research PDF Report
# ---------------------------------------------------------------------------
def run_research_report(query: str, emit: Callable[[str, str], None], llm_fn: Any = None) -> dict[str, Any]:
    clean_q = re.sub(
        r"(pdf\s*로?\s*(뽑아|만들어|저장해|정리해|보고해)?\s*줘?|보고서로?\s*(만들어|정리해)?\s*줘?|알아봐\s*줘?|조사해\s*줘?|검색해\s*줘?|정리해\s*줘?)",
        "",
        query,
        flags=re.IGNORECASE,
    ).strip()
    if len(clean_q) < 2:
        clean_q = query.strip()

    emit("log", f"웹 리서치 실행: {clean_q}")
    results = web_search(clean_q, max_results=7)
    emit("log", f"자료 {len(results)}건 수집 완료")

    summary_text = f"'{clean_q}' 키워드로 웹 검색을 수행해 총 {len(results)}건의 참고 자료를 수집했습니다."
    ai_insights = ""
    if llm_fn and results:
        emit("log", "AI가 수집된 자료를 요약 분석 중...")
        ctx = "\n".join(f"- {r['title']}: {r['snippet']}" for r in results[:6])
        ai_out, _ = llm_fn(
            f"주제: {clean_q}\n아래 실제 웹 검색 결과를 바탕으로 핵심 내용을 3~4문장으로 깔끔하게 한국어로 요약해 주세요. "
            f"검색 결과에 없는 사실이나 숫자는 지어내지 마세요.\n\n{ctx}"
        )
        if ai_out:
            ai_insights = ai_out
            summary_text = ai_out

    sections: list[dict[str, Any]] = []
    if results:
        sections.append(
            {
                "title": "수집된 주요 자료",
                "items": [
                    {
                        "title": r["title"],
                        "meta": urllib.parse.urlparse(r["url"]).netloc,
                        "body": r["snippet"] or "요약 없음",
                        "url": r["url"],
                    }
                    for r in results
                ],
            }
        )
    else:
        sections.append(
            {
                "title": "검색 안내",
                "paragraphs": [
                    "현재 네트워크 또는 검색 응답 제한으로 웹 결과를 가져오지 못했습니다. 아래 링크에서 직접 검색을 이어가세요."
                ],
            }
        )

    google_q = "https://www.google.com/search?" + urllib.parse.urlencode({"q": clean_q})
    naver_q = "https://search.naver.com/search.naver?" + urllib.parse.urlencode({"query": clean_q})

    emit("log", "A4 PDF 보고서 생성 중...")
    report_html = build_report_html(
        title=f"{clean_q} 리서치 보고서",
        subtitle=f"자동 웹 검색 및 요약 리포트 · 수집 자료 {len(results)}건",
        summary_title="핵심 요약",
        summary_body=summary_text,
        sections=sections,
        notes=["출처 링크를 열어 최신 정보와 원문 맥락을 함께 확인하세요."],
        links=[
            {"label": "네이버 검색 열기", "url": naver_q},
            {"label": "Google 검색 열기", "url": google_q},
        ],
        badge="J.A.R.V.I.S. · RESEARCH",
    )

    pdf_res = compile_html_to_pdf(report_html, f"리서치_{clean_q[:24]}")
    if pdf_res.get("ok"):
        speech = ai_insights[:140] if ai_insights else f"{clean_q} 조사 결과를 PDF로 저장해서 열어 뒀어요."
    else:
        speech = f"리서치 PDF 생성 중 오류가 발생했습니다. {pdf_res.get('error', '')}"

    return {
        "ok": bool(pdf_res.get("ok")),
        "speech": speech,
        "pdf": pdf_res,
        "links": [
            {"label": "네이버 검색", "url": naver_q},
            {"label": "Google 검색", "url": google_q},
        ],
    }


# ---------------------------------------------------------------------------
# Report listing & Real Windows printing
# ---------------------------------------------------------------------------
def list_reports(limit: int = 20) -> list[dict[str, Any]]:
    pdfs = sorted(REPORTS_DIR.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in pdfs[:limit]:
        stat = p.stat()
        out.append(
            {
                "filename": p.name,
                "path": str(p),
                "preview_url": f"/reports/{p.name}",
                "size_bytes": stat.st_size,
                "created_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
            }
        )
    return out


def resolve_report_path(filename: str) -> Path | None:
    if not filename:
        return None
    cand = (REPORTS_DIR / Path(filename).name).resolve()
    try:
        cand.relative_to(REPORTS_DIR.resolve())
    except ValueError:
        return None
    return cand if cand.exists() else None


def print_pdf_file(pdf_path: str | Path, printer_name: str | None = None) -> dict[str, Any]:
    path = Path(pdf_path).resolve()
    if not path.exists():
        return {"ok": False, "error": "인쇄할 PDF 파일을 찾을 수 없습니다."}

    printers = list_printers()
    target_printer = printer_name or load_settings().get("default_printer") or ""
    if not target_printer:
        defaults = [p["name"] for p in printers if p.get("default")]
        if defaults:
            target_printer = defaults[0]
        elif printers:
            target_printer = printers[0]["name"]

    if os.name != "nt":
        return {"ok": False, "error": "현재 OS에서는 자동 인쇄를 지원하지 않습니다."}

    # Try ShellExecute PrintTo / Print first
    safe_path = str(path).replace("'", "''")
    safe_printer = target_printer.replace("'", "''")
    if target_printer:
        ps_cmd = (
            f"try {{ Start-Process -FilePath '{safe_path}' -Verb PrintTo -ArgumentList '\"{safe_printer}\"' "
            f"-PassThru | Out-Null; 'PRINTED_TO:{safe_printer}' }} "
            f"catch {{ Start-Process -FilePath '{safe_path}' -Verb Print | Out-Null; 'PRINTED_DEFAULT' }}"
        )
    else:
        ps_cmd = f"Start-Process -FilePath '{safe_path}' -Verb Print | Out-Null; 'PRINTED_DEFAULT'"

    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return {
                "ok": True,
                "printer": target_printer or "기본 프린터",
                "filename": path.name,
                "detail": (proc.stdout or "").strip(),
                "printers": printers,
            }
        # Fallback: open PDF so user can press Ctrl+P immediately
        try:
            os.startfile(str(path))
        except Exception:
            pass
        return {
            "ok": False,
            "error": f"PDF 직접 출력 연결 프로그램이 없어 파일을 열었습니다. Ctrl+P로 인쇄해 주세요. ({(proc.stderr or '')[:120]})",
            "filename": path.name,
            "printers": printers,
        }
    except Exception as exc:
        try:
            os.startfile(str(path))
        except Exception:
            pass
        return {
            "ok": False,
            "error": f"인쇄 명령 실행 실패: {str(exc)[:120]}",
            "filename": path.name,
            "printers": printers,
        }


# ---------------------------------------------------------------------------
# YouTube download tool (uses installed yt-dlp + ffmpeg)
# ---------------------------------------------------------------------------
def download_youtube(url: str, emit: Callable[[str, str], None]) -> dict[str, Any]:
    cfg = load_settings()
    downloads = Path.home() / "Downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    ffmpeg_dir = str(cfg.get("ffmpeg_dir") or "")

    cmd = [sys.executable, "-m", "yt_dlp"]
    if ffmpeg_dir and Path(ffmpeg_dir).exists():
        cmd.extend(["--ffmpeg-location", ffmpeg_dir])
    cmd.extend(
        [
            "-f",
            "bv*+ba/b",
            "--merge-output-format",
            "mp4",
            "--no-playlist",
            "-o",
            str(downloads / "%(title).80s.%(ext)s"),
            url,
        ]
    )
    emit("log", f"yt-dlp 다운로드 시작: {url}")
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            emit("log", f"다운로드 완료 → {downloads}")
            return {
                "ok": True,
                "folder": str(downloads),
                "speech": "영상 다운로드를 완료해서 다운로드 폴더에 저장했어요.",
                "output": (proc.stdout or "")[-300:],
            }
        return {
            "ok": False,
            "speech": "영상 다운로드 중 오류가 발생했어요. 링크를 확인해 주세요.",
            "error": (proc.stderr or proc.stdout or "")[-250:],
        }
    except Exception as exc:
        return {"ok": False, "speech": "영상 다운로드 실행에 실패했습니다.", "error": str(exc)[:160]}


# ---------------------------------------------------------------------------
# Safe App / URL launching
# ---------------------------------------------------------------------------
SAFE_APPS = {
    "메모장": "notepad.exe",
    "notepad": "notepad.exe",
    "계산기": "calc.exe",
    "calc": "calc.exe",
    "탐색기": "explorer.exe",
    "파일 탐색기": "explorer.exe",
    "작업 관리자": "taskmgr.exe",
}


def open_app_or_url(target: str) -> dict[str, Any]:
    if target.startswith(("http://", "https://")):
        browser = find_browser_binary()
        if browser:
            subprocess.Popen([browser, target])
        else:
            os.startfile(target)
        return {"ok": True, "opened": target}

    exe = SAFE_APPS.get(target.lower())
    if exe:
        subprocess.Popen([exe])
        return {"ok": True, "opened": exe}

    return {"ok": False, "error": f"지원하지 않는 앱/대상입니다: {target}"}
