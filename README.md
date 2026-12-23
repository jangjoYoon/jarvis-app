# J.A.R.V.I.S. Local AI HUD

쇼츠 영상(`https://www.youtube.com/shorts/pmx9Tc0Zzmk`)의 **음성 호출 → 웹/항공권 조사 → A4 PDF 자동 생성·오픈 → 프린터 출력** 흐름과 홀로그램 HUD 인터페이스를 Windows 로컬 앱으로 구현했습니다.

## 설치 및 실행 방법

### 1. 최초 설치
```powershell
git clone <저장소_URL>
cd jarvis-app
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
```
*(선택: 유튜브 다운로드 기능 사용 시 `yt-dlp`, `ffmpeg` 설치 필요 / AI 대화·요약 사용 시 Ollama 또는 API 키 설정)*

### 2. 실행
- **기본 실행 (단일 창 앱 모드)**: `run.bat` 더블 클릭
- **듀얼 모니터 실행 (메인 HUD + 미션 컨트롤)**: `launch_dual.bat` 더블 클릭
- **직접 실행**:
  ```powershell
  .venv\Scripts\python.exe server.py
  ```
  브라우저에서 `http://127.0.0.1:8765` (보조 모니터용: `http://127.0.0.1:8765/mission`) 열기

## 주요 기능

1. **호출어 & 음성 입출력**
   - `INITIALIZE SYSTEM` 클릭 후 **"헤이 자비스"** / **"자비스"** 호출 (Chrome/Edge Web Speech API)
   - `SETTINGS`에서 **박수 두 번으로 깨우기** 활성화 가능
   - `edge-tts` 기반 한국어 신경망 음성 (`ko-KR-InJoonNeural`) + Web Audio 실시간 원형 오디오 비주얼라이저 (오프라인 시 브라우저 TTS 자동 대체)
   - 마이크가 없는 환경에서는 하단 입력창 / `Space` / 빠른 버튼으로 즉시 명령 가능

2. **항공권·웹 리서치 → A4 PDF 자동 생성**
   - 예: `"12월 25일부터 29일까지 3박 4일 도쿄 가는 항공권 알아봐 줘"`
   - 날짜/공항 코드를 자동 파싱해 **네이버 항공권 · Google Flights · Skyscanner** 직통 링크와 실시간 웹 검색 결과를 정리
   - Chrome/Edge 헤드리스 `--print-to-pdf`로 **한글이 깨지지 않는 A4 PDF**를 생성해 바탕화면(`Desktop`)과 `data/reports/`에 저장 후 자동 실행 및 HUD 우측 미리보기 카드 표시

3. **프린터 인쇄**
   - 예: `"방금 만든 PDF 프린터로 뽑아 줘"`
   - 실제 Windows 프린터 목록을 조회하며, 기본 설정상 용지 낭비를 막기 위해 **출력 전 확인 창**을 표시합니다.

4. **실시간 PC 모니터링 & 위젯**
   - 순수 Windows API(`ctypes`) 기반 CPU / RAM / 디스크 사용률 게이지
   - Open-Meteo 무료 API 기반 실시간 날씨(도시 변경 가능)
   - `ORCA · AGENTS` 작업 파이프라인, `SYSTEM LOG · LIVE`, `TODAY · SCHEDULE` 일정 관리

5. **AI 두뇌(LLM) 연결**
   - `auto` 모드에서 **로컬 Ollama(`qwen2.5` 등) → Gemini → OpenAI → Anthropic → 내장 라우터** 순으로 자동 감지
   - 설치된 Ollama를 켜두면 API 키 없이 무료로 대화·검색 요약이 동작합니다.

6. **유튜브 쇼츠/영상 다운로드 연동**
   - 예: `"https://www.youtube.com/shorts/... 다운받아 줘"` → `yt-dlp` + `ffmpeg`로 `Downloads` 폴더에 MP4 저장

## 참고 사항
- 실시간 항공권 좌석/카드할인 가격은 예약 플랫폼 정책상 수시로 바뀌므로, 보고서에 거짓 가격을 지어내지 않고 **직통 조회 링크와 실제 웹 검색 결과**만 수록합니다.
- 설정(`data/settings.json`)에 입력한 API 키는 로컬에만 저장되며 `.gitignore`로 제외됩니다.
