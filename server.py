"""Local J.A.R.V.I.S. AI Assistant HTTP + SSE server (pure Python stdlib)."""

from __future__ import annotations

import datetime as dt
import json
import mimetypes
import os
import queue
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from config import (
    LOGS_FILE,
    REPORTS_DIR,
    WEB_DIR,
    get_desktop_dir,
    load_settings,
    public_settings,
    save_settings,
)
from llm import ask_llm, get_provider_status
from telemetry import get_snapshot, list_printers
from tools import (
    add_schedule_item,
    delete_schedule_item,
    download_youtube,
    list_reports,
    load_schedule,
    open_app_or_url,
    print_pdf_file,
    resolve_report_path,
    run_flight_report,
    run_research_report,
    toggle_schedule_item,
)
from tts import HAS_EDGE_TTS, TTS_CACHE_DIR, synthesize
from weather import get_weather

HOST = "127.0.0.1"
PORT = int(os.environ.get("JARVIS_PORT", "8765"))

# ---------------------------------------------------------------------------
# In-memory event bus (SSE broadcast to Main HUD + Mission Control)
# ---------------------------------------------------------------------------
_state_lock = threading.Lock()
_subscribers: list[queue.Queue[str]] = []
_logs: list[dict[str, str]] = []
_agents: list[dict[str, Any]] = []
_last_report: dict[str, Any] | None = None
_assistant_state: str = "ONLINE"
_subtitle: str = "명령을 기다리고 있습니다. '헤이 자비스'라고 불러 보세요."


def _load_initial_state() -> None:
    global _logs, _last_report
    if LOGS_FILE.exists():
        try:
            loaded = json.loads(LOGS_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                _logs = loaded[-40:]
        except Exception:
            pass
    reports = list_reports(limit=1)
    if reports:
        _last_report = reports[0]


def broadcast(event_type: str, payload: dict[str, Any]) -> None:
    msg = f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
    with _state_lock:
        dead: list[queue.Queue[str]] = []
        for q in _subscribers:
            try:
                q.put_nowait(msg)
            except Exception:
                dead.append(q)
        for q in dead:
            if q in _subscribers:
                _subscribers.remove(q)


def add_log(message: str, level: str = "info") -> dict[str, str]:
    entry = {"time": time.strftime("%H:%M:%S"), "level": level, "message": message}
    with _state_lock:
        _logs.append(entry)
        if len(_logs) > 80:
            del _logs[:-80]
        try:
            LOGS_FILE.write_text(json.dumps(_logs[-40:], ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    broadcast("log", entry)
    return entry


def set_status(state: str, subtitle: str | None = None) -> None:
    global _assistant_state, _subtitle
    with _state_lock:
        _assistant_state = state
        if subtitle is not None:
            _subtitle = subtitle
    broadcast("status", {"state": state, "subtitle": _subtitle})


def upsert_agent(agent_id: str, name: str, status: str, detail: str, progress: int = 0) -> dict[str, Any]:
    item = {
        "id": agent_id,
        "name": name,
        "status": status,  # running | done | error
        "detail": detail,
        "progress": progress,
        "updated_at": time.strftime("%H:%M:%S"),
    }
    with _state_lock:
        found = False
        for i, a in enumerate(_agents):
            if a["id"] == agent_id:
                _agents[i] = item
                found = True
                break
        if not found:
            _agents.insert(0, item)
            if len(_agents) > 8:
                del _agents[8:]
    broadcast("agents", {"agents": list(_agents)})
    return item


# ---------------------------------------------------------------------------
# Command Router & Task Runner
# ---------------------------------------------------------------------------
def _speak_payload(text: str) -> dict[str, Any]:
    cfg = load_settings()
    if not cfg.get("voice_enabled", True):
        return {"ok": False, "fallback": "muted"}
    return synthesize(text)


def _extract_schedule_text(text: str) -> tuple[str, str]:
    time_str = ""
    tm = re.search(r"(오전|오후)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분?)?", text)
    if tm:
        meridiem = tm.group(1) or ""
        hour = int(tm.group(2))
        minute = int(tm.group(3) or 0)
        if meridiem == "오후" and hour < 12:
            hour += 12
        elif meridiem == "오전" and hour == 12:
            hour = 0
        time_str = f"{hour:02d}:{minute:02d}"

    cleaned = re.sub(r"(오늘|내일|일정에|일정|추가해\s*줘?|등록해\s*줘?|넣어\s*줘?|기억해\s*줘?)", "", text)
    if tm:
        cleaned = cleaned.replace(tm.group(0), "")
    cleaned = re.sub(r"^\s*(에|은|는|이|가)\s*", "", cleaned.strip())
    return cleaned.strip() or text.strip(), time_str


def handle_command_async(command_text: str, confirmed_print: bool = False) -> None:
    global _last_report
    text = (command_text or "").strip()
    if not text:
        return

    task_id = f"task-{int(time.time() * 1000)}"
    add_log(f"명령 수신: {text}", "user")
    set_status("THINKING", f"요청을 분석 중입니다: {text}")
    lower = text.lower()

    def emit(kind: str, message: str) -> None:
        if kind == "log":
            add_log(message, "info")
        elif kind == "agent":
            add_log(message, "agent")
            upsert_agent(task_id, "task-runner", "running", message, 55)
        broadcast("task_progress", {"task_id": task_id, "message": message})

    try:
        # 1. Print latest / generated PDF
        if any(k in lower for k in ["프린터", "프린트", "뽑아", "인쇄", "출력"]) and (
            "pdf" in lower or "보고서" in lower or "방금" in lower or "인쇄" in lower or "뽑아" in lower
        ):
            target = _last_report
            if not target:
                reps = list_reports(limit=1)
                target = reps[0] if reps else None
            if not target:
                reply = "출력할 PDF 보고서가 아직 없습니다. 먼저 항공권이나 리서치 PDF를 만들어 주세요."
                add_log(reply, "warn")
                set_status("SPEAKING", reply)
                broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
                return

            cfg = load_settings()
            if cfg.get("confirm_before_print", True) and not confirmed_print:
                printers = list_printers()
                reply = f"방금 만든 {target['filename']} 파일을 인쇄할까요? 화면에서 프린터를 확인하고 인쇄 버튼을 눌러 주세요."
                add_log(f"인쇄 확인 대기: {target['filename']}", "warn")
                set_status("WAITING_CONFIRM", reply)
                broadcast(
                    "print_confirm",
                    {
                        "filename": target["filename"],
                        "path": target.get("pdf_path") or target.get("path"),
                        "preview_url": target.get("preview_url"),
                        "printers": printers,
                        "default_printer": cfg.get("default_printer") or "",
                    },
                )
                broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
                return

            upsert_agent(task_id, "printer-spool", "running", f"인쇄 전송: {target['filename']}", 40)
            set_status("WORKING", f"방금 만든 PDF({target['filename']})를 프린터로 보내는 중입니다.")
            res = print_pdf_file(target.get("pdf_path") or target.get("path"))
            if res.get("ok"):
                reply = f"방금 만든 {target['filename']} 파일을 {res['printer']}로 출력 요청했어요."
                upsert_agent(task_id, "printer-spool", "done", f"출력 요청 완료 ({res['printer']})", 100)
                add_log(reply, "success")
            else:
                reply = res.get("error", "인쇄에 실패했습니다.")
                upsert_agent(task_id, "printer-spool", "error", reply[:60], 100)
                add_log(reply, "error")
            set_status("SPEAKING", reply)
            broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
            return

        # 2. YouTube Shorts / Video download via yt-dlp + ffmpeg
        yt_match = re.search(r"(https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/\S+)", text)
        if yt_match and any(k in lower for k in ["다운", "저장", "받아", "download"]):
            url = yt_match.group(1)
            upsert_agent(task_id, "media-dl", "running", "유튜브 영상 다운로드 중...", 30)
            set_status("WORKING", "yt-dlp로 유튜브 영상을 다운로드 중입니다.")
            res = download_youtube(url, emit)
            upsert_agent(task_id, "media-dl", "done" if res["ok"] else "error", res["speech"][:60], 100)
            add_log(res["speech"], "success" if res["ok"] else "error")
            set_status("SPEAKING", res["speech"])
            broadcast("speech", {"text": res["speech"], "tts": _speak_payload(res["speech"])})
            return

        # 3. Flight search + PDF report (hero flow from the reference Shorts!)
        if any(k in lower for k in ["항공권", "비행기표", "비행기", "flight", "최저가"]) and any(
            k in lower for k in ["알아봐", "찾아", "검색", "비교", "pdf", "도쿄", "오사카", "제주", "후쿠오카", "방콕", "다낭", "여행", "왕복", "항공"]
        ):
            upsert_agent(task_id, "flight-research", "running", "항공권 조회 및 PDF 작성 중...", 20)
            set_status("WORKING", "항공권 정보를 조회하고 PDF 보고서를 준비하고 있습니다.")
            res = run_flight_report(text, emit, llm_fn=ask_llm)
            if res.get("pdf", {}).get("ok"):
                _last_report = res["pdf"]
                broadcast("report_ready", {"pdf": res["pdf"], "links": res.get("links", []), "title": text})
                upsert_agent(task_id, "flight-research", "done", f"PDF 저장 완료: {res['pdf']['filename']}", 100)
                add_log(f"PDF 저장 완료 → {res['pdf']['display_path']}", "success")
            else:
                upsert_agent(task_id, "flight-research", "error", "PDF 생성 실패", 100)
                add_log(res.get("pdf", {}).get("error", "PDF 생성 실패"), "error")
            set_status("SPEAKING", res["speech"])
            broadcast("speech", {"text": res["speech"], "tts": _speak_payload(res["speech"])})
            return

        # 4. General Web Research -> PDF
        if any(k in lower for k in ["pdf", "보고서"]) or (
            any(k in lower for k in ["알아봐", "조사해", "정리해", "비교해"]) and len(text) >= 6
        ):
            upsert_agent(task_id, "web-research", "running", f"웹 검색 및 보고서 생성 중...", 25)
            set_status("WORKING", f"'{text}' 관련 자료를 찾아 PDF로 정리하고 있습니다.")
            res = run_research_report(text, emit, llm_fn=ask_llm)
            if res.get("pdf", {}).get("ok"):
                _last_report = res["pdf"]
                broadcast("report_ready", {"pdf": res["pdf"], "links": res.get("links", []), "title": text})
                upsert_agent(task_id, "web-research", "done", f"PDF 저장 완료: {res['pdf']['filename']}", 100)
                add_log(f"PDF 저장 완료 → {res['pdf']['display_path']}", "success")
            else:
                upsert_agent(task_id, "web-research", "error", "PDF 생성 실패", 100)
                add_log(res.get("pdf", {}).get("error", "PDF 생성 실패"), "error")
            set_status("SPEAKING", res["speech"])
            broadcast("speech", {"text": res["speech"], "tts": _speak_payload(res["speech"])})
            return

        # 5. Schedule add / read
        if "일정" in lower and any(k in lower for k in ["추가", "등록", "넣어", "기억"]):
            title, t_str = _extract_schedule_text(text)
            date_str = (dt.date.today() + dt.timedelta(days=1)).isoformat() if "내일" in lower else dt.date.today().isoformat()
            item = add_schedule_item(title, t_str, date_str)
            broadcast("schedule", {"items": load_schedule()})
            when = f"{item['time']} " if item["time"] else ""
            reply = f"{'내일' if '내일' in lower else '오늘'} 일정에 {when}{item['title']} 항목을 추가했어요."
            add_log(reply, "success")
            set_status("SPEAKING", reply)
            broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
            return

        if "일정" in lower and any(k in lower for k in ["알려", "보여", "뭐", "있어"]):
            items = load_schedule()
            today_iso = dt.date.today().isoformat()
            todays = [i for i in items if i.get("date") == today_iso and not i.get("done")]
            if not todays:
                reply = "오늘 등록된 일정은 없습니다."
            else:
                summary = ", ".join((f"{i['time']} " if i.get("time") else "") + i["title"] for i in todays[:4])
                reply = f"오늘 일정은 총 {len(todays)}건입니다. {summary} 입니다."
            add_log(reply, "info")
            set_status("SPEAKING", reply)
            broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
            return

        # 6. Weather briefing
        if any(k in lower for k in ["날씨", "기온", "비 와", "비와", "미세먼지"]):
            w = get_weather()
            if w.get("ok"):
                reply = (
                    f"현재 {w['city']} 날씨는 {w['condition']}, 기온은 {w['temp']}도입니다. "
                    f"최저 {w['min_temp']}도, 최고 {w['max_temp']}도이며 습도는 {w['humidity']}퍼센트예요."
                )
            else:
                reply = "현재 날씨 서버에 연결하지 못했습니다."
            add_log(reply, "info")
            set_status("SPEAKING", reply)
            broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
            return

        # 7. System status
        if any(k in lower for k in ["시스템", "cpu", "메모리", "배터리", "컴퓨터 상태"]):
            snap = get_snapshot()
            reply = (
                f"현재 CPU 사용률은 {snap['cpu_percent']}퍼센트, "
                f"메모리 사용률은 {snap['memory']['percent']}퍼센트, "
                f"디스크 사용률은 {snap['disk']['percent']}퍼센트입니다."
            )
            add_log(reply, "info")
            set_status("SPEAKING", reply)
            broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
            return

        # 8. Open known sites / apps / desktop report
        if any(k in lower for k in ["열어", "실행"]):
            opened = None
            if "네이버 항공권" in lower:
                opened = open_app_or_url("https://flight.naver.com")
                reply = "네이버 항공권을 열었습니다."
            elif "유튜브" in lower:
                opened = open_app_or_url("https://www.youtube.com")
                reply = "유튜브를 열었습니다."
            elif "pdf" in lower or "보고서" in lower:
                if _last_report and _last_report.get("pdf_path") and os.name == "nt":
                    os.startfile(_last_report["pdf_path"])
                    reply = f"{_last_report['filename']} 보고서를 열었습니다."
                else:
                    reply = "열 수 있는 최근 보고서가 없습니다."
            elif "데스크탑" in lower or "바탕화면" in lower:
                if os.name == "nt":
                    os.startfile(str(get_desktop_dir()))
                reply = "바탕화면 폴더를 열었습니다."
            else:
                for k in ["메모장", "계산기", "탐색기", "작업 관리자"]:
                    if k in lower:
                        opened = open_app_or_url(k)
                        reply = f"{k}를 실행했습니다."
                        break
                else:
                    reply = "어떤 앱이나 사이트를 열지 구체적으로 말씀해 주세요."
            add_log(reply, "info" if opened or "열었습니다" in reply else "warn")
            set_status("SPEAKING", reply)
            broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})
            return

        # 9. General AI Q&A (Ollama / Gemini / OpenAI / Anthropic / builtin)
        upsert_agent(task_id, "ai-brain", "running", "답변 생성 중...", 40)
        answer, provider = ask_llm(text)
        if answer:
            reply = answer
            upsert_agent(task_id, "ai-brain", "done", f"응답 완료 ({provider})", 100)
        else:
            reply = (
                "명령을 들었습니다. 현재 연결된 LLM(Ollama 또는 API 키)이 없어 기본 기능으로 안내해 드려요. "
                "항공권 PDF 조사, 웹 리서치 PDF, 프린터 인쇄, 일정 추가, 날씨, 시스템 상태, 유튜브 다운로드를 바로 실행할 수 있습니다."
            )
            upsert_agent(task_id, "ai-brain", "done", "내장 라우터 안내", 100)
        add_log(f"응답 ({provider}): {reply[:80]}", "info")
        set_status("SPEAKING", reply)
        broadcast("speech", {"text": reply, "tts": _speak_payload(reply)})

    except Exception as exc:
        err = f"작업 처리 중 오류가 발생했습니다: {str(exc)[:120]}"
        upsert_agent(task_id, "task-runner", "error", err[:60], 100)
        add_log(err, "error")
        set_status("SPEAKING", err)
        broadcast("speech", {"text": err, "tts": _speak_payload(err)})


# ---------------------------------------------------------------------------
# HTTP Request Handler
# ---------------------------------------------------------------------------
class JarvisHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep terminal clean

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str | None = None, cache: bool = False) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(404, "Not found")
            return
        data = path.read_bytes()
        ctype = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=300" if cache else "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 1024 * 1024))
        try:
            obj = json.loads(raw.decode("utf-8"))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            self._send_file(WEB_DIR / "index.html", "text/html")
            return
        if path in ("/mission", "/mission.html"):
            self._send_file(WEB_DIR / "mission.html", "text/html")
            return
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            target = (WEB_DIR / Path(rel).name).resolve()
            try:
                target.relative_to(WEB_DIR.resolve())
                self._send_file(target)
                return
            except ValueError:
                pass
            self.send_error(404)
            return
        if path.startswith("/reports/"):
            fname = urllib.parse.unquote(path[len("/reports/") :])
            target = resolve_report_path(fname)
            if target:
                self._send_file(target, "application/pdf" if target.suffix == ".pdf" else "text/html")
                return
            self.send_error(404)
            return
        if path.startswith("/tts/"):
            fname = Path(urllib.parse.unquote(path[len("/tts/") :])).name
            target = (TTS_CACHE_DIR / fname).resolve()
            if str(target).startswith(str(TTS_CACHE_DIR.resolve())) and target.exists():
                self._send_file(target, "audio/mpeg", cache=True)
                return
            self.send_error(404)
            return

        if path == "/api/state":
            qs = urllib.parse.parse_qs(parsed.query)
            fast = qs.get("fast", ["0"])[0] == "1"
            with _state_lock:
                state_data = {
                    "assistant_state": _assistant_state,
                    "subtitle": _subtitle,
                    "logs": list(_logs[-30:]),
                    "agents": list(_agents),
                    "last_report": _last_report,
                }
            state_data["system"] = get_snapshot()
            state_data["weather"] = get_weather(cache_only=fast)
            state_data["schedule"] = load_schedule()
            state_data["reports"] = list_reports(12)
            state_data["settings"] = public_settings()
            state_data["llm"] = {"preferred": state_data["settings"].get("llm_provider", "auto"), "active": "checking"} if fast else get_provider_status()
            state_data["edge_tts"] = HAS_EDGE_TTS
            self._send_json(state_data)
            return

        if path == "/api/system":
            self._send_json(get_snapshot())
            return
        if path == "/api/weather":
            qs = urllib.parse.parse_qs(parsed.query)
            city = qs.get("city", [None])[0]
            self._send_json(get_weather(city))
            return
        if path == "/api/schedule":
            self._send_json({"items": load_schedule()})
            return
        if path == "/api/reports":
            self._send_json({"reports": list_reports(20), "last_report": _last_report})
            return
        if path == "/api/printers":
            self._send_json({"printers": list_printers()})
            return
        if path == "/api/settings":
            self._send_json({"settings": public_settings(), "llm": get_provider_status(), "edge_tts": HAS_EDGE_TTS})
            return
        if path == "/api/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q: queue.Queue[str] = queue.Queue(maxsize=64)
            with _state_lock:
                _subscribers.append(q)
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while True:
                    try:
                        msg = q.get(timeout=15)
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
            except Exception:
                pass
            finally:
                with _state_lock:
                    if q in _subscribers:
                        _subscribers.remove(q)
            return

        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json()

        if path == "/api/command":
            text = str(body.get("text", "")).strip()
            confirmed = bool(body.get("confirmed_print", False))
            if not text:
                self._send_json({"ok": False, "error": "empty command"}, 400)
                return
            t = threading.Thread(target=handle_command_async, args=(text, confirmed), daemon=True)
            t.start()
            self._send_json({"ok": True, "queued": text})
            return

        if path == "/api/greet":
            hour = dt.datetime.now().hour
            if 5 <= hour < 12:
                greeting = "Good morning, sir. 오늘도 준비되었습니다."
            elif 12 <= hour < 18:
                greeting = "Good afternoon, sir. 무엇을 도와드릴까요?"
            else:
                greeting = "Good evening, sir. 자비스 온라인 상태입니다."
            add_log("자비스 웨이크업 완료", "success")
            set_status("SPEAKING", greeting)
            tts_res = _speak_payload(greeting)
            broadcast("speech", {"text": greeting, "tts": tts_res})
            self._send_json({"ok": True, "text": greeting, "tts": tts_res})
            return

        if path == "/api/tts":
            text = str(body.get("text", "")).strip()
            self._send_json(synthesize(text))
            return

        if path == "/api/print":
            fname = str(body.get("filename", "")).strip()
            printer = str(body.get("printer", "")).strip() or None
            target = resolve_report_path(fname) if fname else None
            if not target and _last_report:
                p = _last_report.get("pdf_path") or _last_report.get("path")
                target = Path(p) if p else None
            if not target:
                self._send_json({"ok": False, "error": "인쇄할 PDF를 찾지 못했습니다."}, 404)
                return
            res = print_pdf_file(target, printer_name=printer)
            msg = (
                f"인쇄 요청 완료: {target.name} → {res.get('printer')}"
                if res.get("ok")
                else res.get("error", "인쇄 실패")
            )
            add_log(msg, "success" if res.get("ok") else "error")
            set_status("SPEAKING", msg)
            broadcast("speech", {"text": msg, "tts": _speak_payload(msg)})
            self._send_json(res)
            return

        if path == "/api/reports/open":
            fname = str(body.get("filename", "")).strip()
            target = resolve_report_path(fname)
            if not target:
                self._send_json({"ok": False, "error": "파일을 찾을 수 없습니다."}, 404)
                return
            if os.name == "nt":
                os.startfile(str(target))
            self._send_json({"ok": True, "path": str(target)})
            return

        if path == "/api/open":
            target = str(body.get("target", "")).strip()
            self._send_json(open_app_or_url(target))
            return

        if path == "/api/schedule":
            title = str(body.get("title", "")).strip()
            if not title:
                self._send_json({"ok": False, "error": "empty title"}, 400)
                return
            item = add_schedule_item(title, str(body.get("time", "")), body.get("date"))
            items = load_schedule()
            broadcast("schedule", {"items": items})
            self._send_json({"ok": True, "item": item, "items": items})
            return

        if path == "/api/schedule/toggle":
            items = toggle_schedule_item(str(body.get("id", "")))
            broadcast("schedule", {"items": items})
            self._send_json({"ok": True, "items": items})
            return

        if path == "/api/schedule/delete":
            items = delete_schedule_item(str(body.get("id", "")))
            broadcast("schedule", {"items": items})
            self._send_json({"ok": True, "items": items})
            return

        if path == "/api/settings":
            updated = save_settings(body)
            self._send_json({"ok": True, "settings": public_settings(updated), "llm": get_provider_status()})
            return

        self.send_error(404)


def run_server() -> None:
    _load_initial_state()
    add_log("J.A.R.V.I.S. 코어 서버 온라인", "success")
    server = ThreadingHTTPServer((HOST, PORT), JarvisHandler)
    print(f"J.A.R.V.I.S. HUD Server running at http://{HOST}:{PORT}")
    print(f"Mission Control (2nd Monitor): http://{HOST}:{PORT}/mission")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down J.A.R.V.I.S. server...")
        server.server_close()


if __name__ == "__main__":
    run_server()
