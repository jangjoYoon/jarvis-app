/* J.A.R.V.I.S. Main HUD Client Controller */

(function () {
  "use strict";

  const CIRCUMFERENCE = 238.76; // 2 * pi * 38
  const DAY_NAMES = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];

  const el = {
    bootOverlay: document.getElementById("boot-overlay"),
    bootBtn: document.getElementById("boot-btn"),
    statusDot: document.getElementById("status-dot"),
    statusBadge: document.getElementById("status-badge"),
    orbState: document.getElementById("orb-state"),
    orbTrigger: document.getElementById("orb-trigger"),
    clockTime: document.getElementById("clock-time"),
    clockDate: document.getElementById("clock-date"),
    gaugeCpu: document.getElementById("gauge-cpu"),
    valCpu: document.getElementById("val-cpu"),
    subCpu: document.getElementById("sub-cpu"),
    gaugeRam: document.getElementById("gauge-ram"),
    valRam: document.getElementById("val-ram"),
    subRam: document.getElementById("sub-ram"),
    llmTag: document.getElementById("llm-tag"),
    weatherCity: document.getElementById("weather-city"),
    weatherTemp: document.getElementById("weather-temp"),
    weatherCond: document.getElementById("weather-cond"),
    weatherMinMax: document.getElementById("weather-minmax"),
    weatherHum: document.getElementById("weather-hum"),
    weatherRain: document.getElementById("weather-rain"),
    weatherWind: document.getElementById("weather-wind"),
    logList: document.getElementById("log-list"),
    agentList: document.getElementById("agent-list"),
    agentCount: document.getElementById("agent-count"),
    scheduleList: document.getElementById("schedule-list"),
    scheduleForm: document.getElementById("schedule-form"),
    schedTime: document.getElementById("sched-time"),
    schedTitle: document.getElementById("sched-title"),
    subtitle: document.getElementById("subtitle"),
    micBtn: document.getElementById("mic-btn"),
    micBadge: document.getElementById("mic-badge"),
    cmdInput: document.getElementById("cmd-input"),
    sendBtn: document.getElementById("send-btn"),
    taskOverlay: document.getElementById("task-overlay"),
    taskBody: document.getElementById("task-body"),
    closeTask: document.getElementById("close-task"),
    reportOverlay: document.getElementById("report-overlay"),
    reportTitle: document.getElementById("report-title"),
    pdfFrame: document.getElementById("pdf-frame"),
    reportLinks: document.getElementById("report-links"),
    closeReport: document.getElementById("close-report"),
    btnOpenPdf: document.getElementById("btn-open-pdf"),
    btnPrintPdf: document.getElementById("btn-print-pdf"),
    btnDownloadPdf: document.getElementById("btn-download-pdf"),
    btnReports: document.getElementById("btn-reports"),
    btnSettings: document.getElementById("btn-settings"),
    printModal: document.getElementById("print-modal"),
    printDesc: document.getElementById("print-desc"),
    printerSelect: document.getElementById("printer-select"),
    printConfirm: document.getElementById("print-confirm"),
    printCancel: document.getElementById("print-cancel"),
    printCancelX: document.getElementById("print-cancel-x"),
    settingsModal: document.getElementById("settings-modal"),
    settingsForm: document.getElementById("settings-form"),
    settingsClose: document.getElementById("settings-close"),
    settingsCancel: document.getElementById("settings-cancel"),
    llmDiag: document.getElementById("llm-diag"),
  };

  const viz = new window.JarvisVisualizer(
    document.getElementById("bg-canvas"),
    document.getElementById("orb-canvas"),
    document.getElementById("ekg-canvas")
  );

  let currentSettings = {};
  let edgeTtsAvailable = false;
  let currentReport = null;
  let pendingPrintFile = null;
  let recognition = null;
  let micListening = false;
  let awakeWindowUntil = 0;
  let ttsAudio = null;
  let ttsAnalyser = null;
  let ttsSource = null;
  let micAnalyser = null;
  let micStream = null;
  let clapLastAt = 0;
  let clapCount = 0;
  let lastWakeAt = 0;
  let lastLoggedTranscript = "";
  let lastLogAt = 0;
  let isRestartingMic = false;
  let lastTypedAt = 0;
  let cmdClearTimer = null;
  let freqBuf = new Uint8Array(128);

  function showInCommandBox(text, autoClearMs = 0, flash = false) {
    if (!el.cmdInput) return;
    if (Date.now() - lastTypedAt < 1500) return;
    if (cmdClearTimer) {
      clearTimeout(cmdClearTimer);
      cmdClearTimer = null;
    }
    el.cmdInput.value = text;
    if (flash) {
      el.cmdInput.classList.remove("cmd-voice-flash");
      void el.cmdInput.offsetWidth;
      el.cmdInput.classList.add("cmd-voice-flash");
    }
    if (autoClearMs > 0) {
      const shown = text;
      cmdClearTimer = setTimeout(() => {
        if (el.cmdInput.value === shown && Date.now() - lastTypedAt >= 1500) {
          el.cmdInput.value = "";
          el.cmdInput.classList.remove("cmd-voice-flash");
        }
      }, autoClearMs);
    }
  }

  // ---------------------------------------------------------------------------
  // Clock
  // ---------------------------------------------------------------------------
  function updateClock() {
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    const ss = String(now.getSeconds()).padStart(2, "0");
    el.clockTime.textContent = `${hh}:${mm}:${ss}`;
    const yyyy = now.getFullYear();
    const mo = String(now.getMonth() + 1).padStart(2, "0");
    const dd = String(now.getDate()).padStart(2, "0");
    el.clockDate.textContent = `${yyyy}.${mo}.${dd} · ${DAY_NAMES[now.getDay()]}`;
  }
  updateClock();
  setInterval(updateClock, 1000);

  // ---------------------------------------------------------------------------
  // UI Renderers
  // ---------------------------------------------------------------------------
  function setStatus(state, subtitleText) {
    const st = (state || "ONLINE").toUpperCase();
    el.statusBadge.textContent = st;
    el.orbState.textContent = st;
    viz.setState(st);
    el.statusDot.className = "status-dot";
    if (st === "THINKING" || st === "WORKING" || st === "WAITING_CONFIRM") el.statusDot.classList.add("thinking");
    if (st === "LISTENING") el.statusDot.classList.add("listening");
    if (subtitleText !== undefined && subtitleText !== null) {
      el.subtitle.textContent = subtitleText;
    }
  }

  function setGauge(circleEl, textEl, pct, forceAmber) {
    const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
    const offset = CIRCUMFERENCE * (1 - clamped / 100);
    circleEl.style.strokeDashoffset = offset.toFixed(1);
    textEl.textContent = Math.round(clamped);
    if (forceAmber || clamped >= 75) circleEl.classList.add("amber");
    else circleEl.classList.remove("amber");
  }

  function renderSystem(sys) {
    if (!sys) return;
    setGauge(el.gaugeCpu, el.valCpu, sys.cpu_percent, false);
    el.subCpu.textContent = `${sys.hostname || "PC"} · DISK ${sys.disk ? sys.disk.percent : 0}%`;
    if (sys.memory) {
      setGauge(el.gaugeRam, el.valRam, sys.memory.percent, true);
      el.subRam.textContent = `${sys.memory.used_gb} / ${sys.memory.total_gb} GB`;
    }
  }

  function renderWeather(w) {
    if (!w) return;
    el.weatherCity.textContent = w.city || "서울";
    if (w.ok) {
      el.weatherTemp.textContent = `${w.temp}°`;
      el.weatherCond.textContent = w.condition || "";
      el.weatherMinMax.textContent = `${w.min_temp}°/${w.max_temp}°`;
      el.weatherHum.textContent = `${w.humidity}%`;
      el.weatherRain.textContent = `${w.precip_prob}%`;
      el.weatherWind.textContent = `${w.wind_kmh}km/h`;
    } else {
      el.weatherTemp.textContent = "--°";
      el.weatherCond.textContent = "오프라인";
    }
  }

  function appendLog(entry) {
    if (!entry) return;
    const div = document.createElement("div");
    div.className = `log-item ${entry.level || "info"}`;
    const tSpan = document.createElement("span");
    tSpan.className = "t";
    tSpan.textContent = entry.time || "";
    div.appendChild(tSpan);
    div.appendChild(document.createTextNode(entry.message || ""));
    el.logList.appendChild(div);
    while (el.logList.children.length > 45) {
      el.logList.removeChild(el.logList.firstChild);
    }
    el.logList.scrollTop = el.logList.scrollHeight;
  }

  function renderAgents(agents) {
    const list = agents || [];
    const activeCount = list.filter((a) => a.status === "running").length;
    el.agentCount.textContent = `${activeCount} ACTIVE`;
    el.agentCount.className = activeCount > 0 ? "panel-tag amber" : "panel-tag";
    el.agentList.innerHTML = "";
    if (!list.length) {
      const empty = document.createElement("div");
      empty.className = "agent-detail";
      empty.textContent = "대기 중인 에이전트가 없습니다.";
      el.agentList.appendChild(empty);
      return;
    }
    list.forEach((a) => {
      const card = document.createElement("div");
      card.className = `agent-item ${a.status || ""}`;
      const top = document.createElement("div");
      top.className = "agent-top";
      const icon = a.status === "done" ? "✓ " : a.status === "error" ? "✕ " : "● ";
      const name = document.createElement("span");
      name.textContent = `${icon}${a.name}`;
      const tm = document.createElement("span");
      tm.style.opacity = "0.65";
      tm.textContent = a.updated_at || "";
      top.append(name, tm);

      const detail = document.createElement("div");
      detail.className = "agent-detail";
      detail.textContent = a.detail || "";

      const bar = document.createElement("div");
      bar.className = "agent-bar";
      const inner = document.createElement("div");
      inner.style.width = `${Math.max(8, Math.min(100, a.progress || 20))}%`;
      bar.appendChild(inner);

      card.append(top, detail, bar);
      el.agentList.appendChild(card);
    });
  }

  function renderSchedule(items) {
    const list = items || [];
    el.scheduleList.innerHTML = "";
    if (!list.length) {
      const empty = document.createElement("div");
      empty.style.fontSize = "11px";
      empty.style.color = "var(--text-muted)";
      empty.textContent = "오늘 일정 없음";
      el.scheduleList.appendChild(empty);
      return;
    }
    list.forEach((it) => {
      const row = document.createElement("div");
      row.className = `sched-item ${it.done ? "done" : ""}`;
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = !!it.done;
      cb.addEventListener("change", () =>
        fetch("/api/schedule/toggle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: it.id }),
        })
      );
      const timeSpan = document.createElement("span");
      timeSpan.className = "sched-time";
      timeSpan.textContent = it.time || "--:--";
      const titleSpan = document.createElement("span");
      titleSpan.className = "sched-title";
      titleSpan.textContent = it.title || "";
      const delBtn = document.createElement("button");
      delBtn.className = "sched-del";
      delBtn.textContent = "✕";
      delBtn.addEventListener("click", () =>
        fetch("/api/schedule/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: it.id }),
        })
      );
      row.append(cb, timeSpan, titleSpan, delBtn);
      el.scheduleList.appendChild(row);
    });
  }

  function showReportOverlay(pdf, links) {
    if (!pdf || !pdf.preview_url) return;
    currentReport = pdf;
    el.reportTitle.textContent = pdf.filename || "PDF REPORT";
    el.pdfFrame.src = `${pdf.preview_url}?t=${Date.now()}`;
    el.btnDownloadPdf.href = pdf.preview_url;
    el.reportLinks.innerHTML = "";
    (links || []).forEach((lk) => {
      if (!lk.url || !/^https?:\/\//.test(lk.url)) return;
      const a = document.createElement("a");
      a.className = "hud-chip";
      a.href = lk.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = `${lk.label} ↗`;
      el.reportLinks.appendChild(a);
    });
    el.reportOverlay.classList.remove("hidden");
  }

  function pushTaskProgress(msg) {
    el.taskOverlay.classList.remove("hidden");
    const line = document.createElement("div");
    line.style.marginBottom = "4px";
    line.textContent = `> ${msg}`;
    el.taskBody.appendChild(line);
    while (el.taskBody.children.length > 20) el.taskBody.removeChild(el.taskBody.firstChild);
    el.taskBody.scrollTop = el.taskBody.scrollHeight;
  }

  // ---------------------------------------------------------------------------
  // Audio Analyser & Speech Playback (TTS)
  // ---------------------------------------------------------------------------
  function pollAudioLoop() {
    if (ttsAnalyser && ttsAudio && !ttsAudio.paused) {
      ttsAnalyser.getByteFrequencyData(freqBuf);
      viz.setAudioBins(freqBuf);
    } else if (micAnalyser && micListening) {
      micAnalyser.getByteFrequencyData(freqBuf);
      viz.setAudioBins(freqBuf);
      detectClap(freqBuf);
    }
    requestAnimationFrame(pollAudioLoop);
  }
  requestAnimationFrame(pollAudioLoop);

  function detectClap(buf) {
    if (!currentSettings.clap_wake) return;
    let sum = 0;
    for (let i = 0; i < buf.length; i++) sum += buf[i];
    const avg = sum / buf.length;
    if (avg > 96) {
      const now = Date.now();
      if (now - clapLastAt > 180) {
        if (now - clapLastAt < 900) clapCount++;
        else clapCount = 1;
        clapLastAt = now;
        if (clapCount >= 2) {
          clapCount = 0;
          triggerWake();
        }
      }
    }
  }

  function setMicBadge(label, mode) {
    if (!el.micBadge) return;
    el.micBadge.textContent = label;
    el.micBadge.style.borderColor =
      mode === "on" ? "var(--emerald)" : mode === "err" ? "var(--danger)" : "var(--cyan-dim)";
    el.micBadge.style.color =
      mode === "on" ? "var(--emerald)" : mode === "err" ? "var(--danger)" : "var(--cyan-soft)";
  }

  async function initMicAnalyser() {
    if (micStream || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
    try {
      micStream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      const ctx = window.JarvisSFX.ensure();
      if (ctx) {
        const src = ctx.createMediaStreamSource(micStream);
        micAnalyser = ctx.createAnalyser();
        micAnalyser.fftSize = 256;
        src.connect(micAnalyser);
      }
      appendLog({ time: nowTime(), level: "success", message: "마이크 입력 장치 연결 완료" });
    } catch (err) {
      const msg = err && err.name === "NotAllowedError"
        ? "마이크 권한이 거부되었습니다. 브라우저 설정에서 마이크를 허용해 주세요."
        : err && err.name === "NotFoundError"
          ? "연결된 마이크를 찾을 수 없습니다."
          : `마이크 초기화 참고: ${(err && err.message) || "권한/장치 확인 필요"}`;
      appendLog({ time: nowTime(), level: "warn", message: msg });
      setMicBadge("MIC ERR", "err");
    }
  }

  function speakText(text, ttsMeta) {
    if (!text) return;
    if (currentSettings.voice_enabled === false) {
      setTimeout(() => setStatus("ONLINE"), 1200);
      return;
    }

    if (ttsMeta && ttsMeta.ok && ttsMeta.audio_url) {
      try {
        if (!ttsAudio) {
          ttsAudio = new Audio();
          ttsAudio.crossOrigin = "anonymous";
        }
        ttsAudio.src = ttsMeta.audio_url;
        const ctx = window.JarvisSFX.ensure();
        if (ctx && !ttsSource) {
          ttsSource = ctx.createMediaElementSource(ttsAudio);
          ttsAnalyser = ctx.createAnalyser();
          ttsAnalyser.fftSize = 256;
          ttsSource.connect(ttsAnalyser);
          ttsAnalyser.connect(ctx.destination);
        }
        setStatus("SPEAKING", text);
        ttsAudio.onended = () => setStatus("ONLINE");
        ttsAudio.onerror = () => speakBrowserFallback(text);
        ttsAudio.play().catch(() => speakBrowserFallback(text));
        return;
      } catch (_) {
        // Fallback below
      }
    }
    speakBrowserFallback(text);
  }

  function speakBrowserFallback(text) {
    if (!("speechSynthesis" in window)) {
      setTimeout(() => setStatus("ONLINE"), 1600);
      return;
    }
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = "ko-KR";
    utter.rate = 1.05;
    utter.onstart = () => {
      setStatus("SPEAKING", text);
      viz.setSyntheticEnergy(0.65);
    };
    utter.onend = () => setStatus("ONLINE");
    utter.onerror = () => setStatus("ONLINE");
    window.speechSynthesis.speak(utter);
  }

  // ---------------------------------------------------------------------------
  // Voice Recognition (Korean + English Wake Word + Continuous STT)
  // ---------------------------------------------------------------------------
  const DEFAULT_WAKE_WORDS = [
    "헤이 자비스", "헤이자비스", "해이 자비스", "에이 자비스", "페이 자비스",
    "헤이 쟈비스", "헤이 잡스", "헤이 서비스", "자비스", "쟈비스", "잡이스",
    "hey jarvis", "hey javis", "hey jarvice", "ok jarvis", "hi jarvis",
    "jarvis", "javis", "jarvies", "harvis", "jarvice",
  ];

  function normalizeForWake(str) {
    return (str || "")
      .toLowerCase()
      .replace(/[\s,.!?~·'"\-_:;()\[\]{}]/g, "");
  }

  function findWakeMatch(rawText) {
    const normText = normalizeForWake(rawText);
    if (!normText) return null;
    const configured = Array.isArray(currentSettings.wake_words) ? currentSettings.wake_words : [];
    const candidates = Array.from(new Set([...configured, ...DEFAULT_WAKE_WORDS]));
    // Prefer longer wake phrases first so "hey jarvis" matches before "jarvis"
    candidates.sort((a, b) => normalizeForWake(b).length - normalizeForWake(a).length);

    for (const w of candidates) {
      const normW = normalizeForWake(w);
      if (normW.length >= 2 && normText.includes(normW)) {
        // Best-effort strip of the wake phrase from original text
        const escaped = w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "[\\s,.!?~]*");
        const re = new RegExp(escaped, "i");
        const m = rawText.match(re);
        let remainder = "";
        if (m && typeof m.index === "number") {
          remainder = rawText.slice(m.index + m[0].length).replace(/^[\s,.!?~]+/, "").trim();
        }
        return { word: w, remainder };
      }
    }
    return null;
  }

  function setupSpeechRecognition() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setMicBadge("NO STT", "err");
      appendLog({
        time: nowTime(),
        level: "warn",
        message: "이 브라우저는 음성 인식을 지원하지 않습니다. Chrome 또는 Edge로 실행하세요.",
      });
      return;
    }
    recognition = new SR();
    recognition.lang = currentSettings.stt_lang || "ko-KR";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 3;

    recognition.onstart = () => {
      isRestartingMic = false;
      setMicBadge(`MIC ON · ${recognition.lang}`, "on");
      appendLog({
        time: nowTime(),
        level: "success",
        message: `음성 인식 대기 중 (${recognition.lang}) — '헤이 자비스' / 'Hey Jarvis'`,
      });
    };

    recognition.onresult = (event) => {
      // Ignore STT echo while TTS audio is actively speaking
      if (ttsAudio && !ttsAudio.paused) return;

      let interim = "";
      let finalTxt = "";
      let allAlts = [];
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i];
        const primary = res[0].transcript.trim();
        for (let k = 0; k < res.length; k++) {
          if (res[k] && res[k].transcript) allAlts.push(res[k].transcript.trim());
        }
        if (res.isFinal) finalTxt += primary + " ";
        else interim += primary + " ";
      }
      interim = interim.trim();
      finalTxt = finalTxt.trim();

      if (interim) {
        el.subtitle.textContent = `들리는 중: ${interim}`;
        showInCommandBox(interim, 0, false);
      }

      const now = Date.now();
      // Check wake word against interim + final + alternatives (handles "Hey, Jarvis." / "에이 자비스"!)
      const checkList = finalTxt ? [finalTxt, ...allAlts] : [interim, ...allAlts];
      for (const cand of checkList) {
        if (!cand) continue;
        const hit = findWakeMatch(cand);
        if (hit) {
          if (finalTxt && hit.remainder.length >= 2) {
            lastWakeAt = now;
            showInCommandBox(finalTxt, 2200, true);
            appendLog({ time: nowTime(), level: "user", message: `호출+명령 인식: "${finalTxt}"` });
            triggerWake(false);
            sendCommand(hit.remainder);
            return;
          }
          if (now - lastWakeAt > 2500) {
            lastWakeAt = now;
            showInCommandBox(cand, 1800, true);
            appendLog({ time: nowTime(), level: "user", message: `호출어 감지: "${cand}"` });
            triggerWake(true);
            return;
          }
          if (!finalTxt) return;
        }
      }

      if (!finalTxt) return;

      // Avoid duplicate logging of the same phrase within 1.5s
      if (finalTxt !== lastLoggedTranscript || now - lastLogAt > 1500) {
        lastLoggedTranscript = finalTxt;
        lastLogAt = now;
        appendLog({ time: nowTime(), level: "info", message: `음성 인식됨: "${finalTxt}"` });
      }

      if (now < awakeWindowUntil) {
        awakeWindowUntil = 0;
        showInCommandBox(finalTxt, 2200, true);
        sendCommand(finalTxt);
      } else {
        showInCommandBox(finalTxt, 0, true);
      }
    };

    recognition.onerror = (ev) => {
      const code = ev.error || "unknown";
      if (code === "no-speech" || code === "aborted") return;
      if (code === "not-allowed" || code === "service-not-allowed") {
        micListening = false;
        el.micBtn.classList.remove("active");
        setMicBadge("BLOCKED", "err");
        appendLog({
          time: nowTime(),
          level: "error",
          message: "마이크 권한이 차단되었습니다. 브라우저 마이크 허용 후 🎤 버튼을 다시 눌러 주세요.",
        });
      } else if (code === "audio-capture") {
        micListening = false;
        el.micBtn.classList.remove("active");
        setMicBadge("NO MIC", "err");
        appendLog({
          time: nowTime(),
          level: "error",
          message: "마이크 장치를 감지하지 못했습니다. Windows 사운드 입력 장치를 확인하세요.",
        });
      } else if (code === "network") {
        setMicBadge("NET ERR", "err");
        appendLog({
          time: nowTime(),
          level: "error",
          message: "브라우저 음성 인식 서버 연결 오류(network). Chrome 사용 및 인터넷 상태를 확인하세요.",
        });
      } else {
        appendLog({ time: nowTime(), level: "warn", message: `음성 인식 오류: ${code}` });
      }
    };

    recognition.onend = () => {
      if (micListening && !isRestartingMic) {
        isRestartingMic = true;
        setTimeout(() => {
          isRestartingMic = false;
          if (!micListening) return;
          try {
            recognition.start();
          } catch (_) {}
        }, 350);
      } else if (!micListening) {
        setMicBadge("MIC OFF", "off");
      }
    };
  }

  function startMic() {
    if (!recognition) setupSpeechRecognition();
    if (!recognition) return;
    recognition.lang = currentSettings.stt_lang || "ko-KR";
    micListening = true;
    el.micBtn.classList.add("active");
    setMicBadge("MIC STARTING", "on");
    try {
      recognition.start();
    } catch (_) {
      // Already running
      setMicBadge(`MIC ON · ${recognition.lang}`, "on");
    }
    // Start visualizer mic analyser slightly after SpeechRecognition to avoid device contention
    setTimeout(() => initMicAnalyser(), 450);
  }

  function stopMic() {
    micListening = false;
    el.micBtn.classList.remove("active");
    setMicBadge("MIC OFF", "off");
    try {
      if (recognition) recognition.stop();
    } catch (_) {}
  }

  function triggerWake(shouldGreet = true) {
    window.JarvisSFX.playWake();
    awakeWindowUntil = Date.now() + 12000;
    setStatus("LISTENING", "듣고 있습니다. 명령을 말씀해 주세요.");
    if (shouldGreet) {
      fetch("/api/greet", { method: "POST" }).catch(() => {});
    }
  }

  // ---------------------------------------------------------------------------
  // Backend Communication (REST + SSE)
  // ---------------------------------------------------------------------------
  function nowTime() {
    const d = new Date();
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:${String(d.getSeconds()).padStart(2, "0")}`;
  }

  async function sendCommand(text, confirmedPrint = false) {
    const clean = (text || "").trim();
    if (!clean) return;
    el.taskBody.innerHTML = "";
    pushTaskProgress(`요청: ${clean}`);
    setStatus("THINKING", `요청을 처리하고 있습니다: ${clean}`);
    try {
      await fetch("/api/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clean, confirmed_print: confirmedPrint }),
      });
    } catch (err) {
      setStatus("ONLINE", "서버 연결 오류가 발생했습니다.");
    }
  }

  function showPrintModal(payload) {
    pendingPrintFile = payload.filename;
    el.printDesc.textContent = `파일: ${payload.filename}\n실제 프린터로 종이가 출력됩니다. 아래에서 프린터를 선택하고 확인해 주세요.`;
    el.printerSelect.innerHTML = "";
    const printers = payload.printers || [];
    if (!printers.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "감지된 프린터 없음 (Windows 기본 연결 시도)";
      el.printerSelect.appendChild(opt);
    } else {
      printers.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = p.name;
        opt.textContent = `${p.name}${p.default ? " (기본)" : ""}`;
        if (p.default || p.name === payload.default_printer) opt.selected = true;
        el.printerSelect.appendChild(opt);
      });
    }
    el.printModal.classList.remove("hidden");
  }

  function connectSSE() {
    const es = new EventSource("/api/events");
    es.addEventListener("log", (ev) => appendLog(JSON.parse(ev.data)));
    es.addEventListener("status", (ev) => {
      const d = JSON.parse(ev.data);
      setStatus(d.state, d.subtitle);
    });
    es.addEventListener("agents", (ev) => {
      const d = JSON.parse(ev.data);
      renderAgents(d.agents);
    });
    es.addEventListener("task_progress", (ev) => {
      const d = JSON.parse(ev.data);
      pushTaskProgress(d.message);
    });
    es.addEventListener("schedule", (ev) => {
      const d = JSON.parse(ev.data);
      renderSchedule(d.items);
    });
    es.addEventListener("report_ready", (ev) => {
      const d = JSON.parse(ev.data);
      window.JarvisSFX.playDone();
      showReportOverlay(d.pdf, d.links);
    });
    es.addEventListener("print_confirm", (ev) => {
      showPrintModal(JSON.parse(ev.data));
    });
    es.addEventListener("speech", (ev) => {
      const d = JSON.parse(ev.data);
      speakText(d.text, d.tts);
    });
    es.onerror = () => {
      setTimeout(connectSSE, 3000);
      es.close();
    };
  }

  function updateLlmDiag(llm, edgeTts) {
    if (!llm) return;
    if (typeof edgeTts === "boolean") edgeTtsAvailable = edgeTts;
    const tag = llm.active ? llm.active.toUpperCase() : "BUILTIN";
    el.llmTag.textContent = tag;
    const ollamaStr = llm.ollama && llm.ollama.running ? `실행 중 (${llm.ollama.models.join(", ") || "모델 없음"})` : "중지됨";
    el.llmDiag.textContent = `활성 엔진: ${tag} | Ollama: ${ollamaStr} | Gemini: ${llm.gemini_configured ? "설정됨" : "미설정"} | OpenAI: ${llm.openai_configured ? "설정됨" : "미설정"} | Neural TTS: ${edgeTtsAvailable ? "사용 가능" : "브라우저 대체"}`;
  }

  async function loadInitialState() {
    try {
      const res = await fetch("/api/state?fast=1");
      const data = await res.json();
      currentSettings = data.settings || {};
      setStatus(data.assistant_state || "ONLINE", data.subtitle);
      renderSystem(data.system);
      renderWeather(data.weather);
      renderAgents(data.agents);
      renderSchedule(data.schedule);
      if (typeof data.edge_tts === "boolean") edgeTtsAvailable = data.edge_tts;
      el.logList.innerHTML = "";
      (data.logs || []).forEach(appendLog);
      if (data.last_report) currentReport = data.last_report;
    } catch (_) {
      appendLog({ time: nowTime(), level: "error", message: "서버 초기 상태를 불러오지 못했습니다." });
    }

    // Non-blocking async refresh for live weather and LLM provider status
    fetch("/api/weather")
      .then((r) => r.json())
      .then(renderWeather)
      .catch(() => {});
    fetch("/api/settings")
      .then((r) => r.json())
      .then((d) => updateLlmDiag(d.llm, d.edge_tts))
      .catch(() => {});
  }

  // Periodic real PC telemetry + weather refresh
  setInterval(async () => {
    try {
      const r = await fetch("/api/system");
      renderSystem(await r.json());
    } catch (_) {}
  }, 2500);

  setInterval(async () => {
    try {
      const r = await fetch("/api/weather");
      renderWeather(await r.json());
    } catch (_) {}
  }, 300000);

  // ---------------------------------------------------------------------------
  // Event Wiring
  // ---------------------------------------------------------------------------
  el.bootBtn.addEventListener("click", () => {
    el.bootOverlay.classList.add("hidden");
    window.JarvisSFX.playBoot();
    startMic();
    fetch("/api/greet", { method: "POST" }).catch(() => {});
  });

  el.orbTrigger.addEventListener("click", () => triggerWake(true));
  el.micBtn.addEventListener("click", () => (micListening ? stopMic() : startMic()));

  el.sendBtn.addEventListener("click", () => {
    const val = el.cmdInput.value;
    el.cmdInput.value = "";
    sendCommand(val);
  });

  el.cmdInput.addEventListener("input", () => {
    lastTypedAt = Date.now();
    el.cmdInput.classList.remove("cmd-voice-flash");
  });

  el.cmdInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      lastTypedAt = 0;
      const val = el.cmdInput.value;
      el.cmdInput.value = "";
      el.cmdInput.classList.remove("cmd-voice-flash");
      sendCommand(val);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "SELECT") {
      e.preventDefault();
      triggerWake(false);
      startMic();
    }
  });

  document.querySelectorAll(".quick-btn").forEach((btn) => {
    btn.addEventListener("click", () => sendCommand(btn.dataset.cmd));
  });

  el.scheduleForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = el.schedTitle.value.trim();
    if (!title) return;
    await fetch("/api/schedule", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, time: el.schedTime.value || "" }),
    });
    el.schedTitle.value = "";
    el.schedTime.value = "";
  });

  el.closeTask.addEventListener("click", () => el.taskOverlay.classList.add("hidden"));
  el.closeReport.addEventListener("click", () => el.reportOverlay.classList.add("hidden"));

  el.btnReports.addEventListener("click", async () => {
    const r = await fetch("/api/reports");
    const d = await r.json();
    if (d.last_report) showReportOverlay(d.last_report, []);
    else if (d.reports && d.reports.length) showReportOverlay(d.reports[0], []);
    else appendLog({ time: nowTime(), level: "warn", message: "아직 생성된 PDF 보고서가 없습니다." });
  });

  el.btnOpenPdf.addEventListener("click", async () => {
    if (!currentReport || !currentReport.filename) return;
    await fetch("/api/reports/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: currentReport.filename }),
    });
  });

  el.btnPrintPdf.addEventListener("click", () => {
    if (!currentReport || !currentReport.filename) return;
    sendCommand("방금 만든 PDF 프린터로 뽑아 줘", false);
  });

  const hidePrint = () => {
    el.printModal.classList.add("hidden");
    setStatus("ONLINE");
  };
  el.printCancel.addEventListener("click", hidePrint);
  el.printCancelX.addEventListener("click", hidePrint);
  el.printConfirm.addEventListener("click", async () => {
    const printer = el.printerSelect.value;
    el.printModal.classList.add("hidden");
    setStatus("WORKING", "프린터로 출력 작업을 전송 중입니다...");
    await fetch("/api/print", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: pendingPrintFile || (currentReport && currentReport.filename), printer }),
    });
  });

  // Settings Modal
  async function openSettings() {
    const r = await fetch("/api/settings");
    const d = await r.json();
    const s = d.settings || {};
    currentSettings = s;
    document.getElementById("set-stt-lang").value = s.stt_lang || "ko-KR";
    document.getElementById("set-city").value = s.city_label || "서울";
    document.getElementById("set-voice").value = s.tts_voice || "ko-KR-InJoonNeural";
    document.getElementById("set-llm").value = s.llm_provider || "auto";
    document.getElementById("set-ollama-model").value = s.ollama_model || "qwen2.5";
    document.getElementById("set-gemini-key").value = "";
    document.getElementById("set-openai-key").value = "";
    document.getElementById("set-anthropic-key").value = "";
    document.getElementById("set-voice-enabled").checked = s.voice_enabled !== false;
    document.getElementById("set-clap-wake").checked = !!s.clap_wake;
    document.getElementById("set-auto-open").checked = s.auto_open_pdf !== false;
    document.getElementById("set-confirm-print").checked = s.confirm_before_print !== false;
    updateLlmDiag(d.llm, d.edge_tts);
    el.settingsModal.classList.remove("hidden");
  }

  el.btnSettings.addEventListener("click", openSettings);
  el.settingsClose.addEventListener("click", () => el.settingsModal.classList.add("hidden"));
  el.settingsCancel.addEventListener("click", () => el.settingsModal.classList.add("hidden"));
  el.settingsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      stt_lang: document.getElementById("set-stt-lang").value || "ko-KR",
      city_label: document.getElementById("set-city").value.trim() || "서울",
      tts_voice: document.getElementById("set-voice").value,
      llm_provider: document.getElementById("set-llm").value,
      ollama_model: document.getElementById("set-ollama-model").value.trim() || "qwen2.5",
      voice_enabled: document.getElementById("set-voice-enabled").checked,
      clap_wake: document.getElementById("set-clap-wake").checked,
      auto_open_pdf: document.getElementById("set-auto-open").checked,
      confirm_before_print: document.getElementById("set-confirm-print").checked,
      gemini_api_key: document.getElementById("set-gemini-key").value.trim() || "__KEEP__",
      openai_api_key: document.getElementById("set-openai-key").value.trim() || "__KEEP__",
      anthropic_api_key: document.getElementById("set-anthropic-key").value.trim() || "__KEEP__",
    };
    const r = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    currentSettings = d.settings || currentSettings;
    if (recognition && recognition.lang !== (currentSettings.stt_lang || "ko-KR")) {
      recognition.lang = currentSettings.stt_lang || "ko-KR";
      if (micListening) {
        try {
          recognition.stop();
        } catch (_) {}
      }
    }
    updateLlmDiag(d.llm, edgeTtsAvailable);
    el.settingsModal.classList.add("hidden");
    appendLog({ time: nowTime(), level: "success", message: "설정이 저장되었습니다." });
  });

  // Boot
  if (new URLSearchParams(window.location.search).get("noboot") === "1") {
    el.bootOverlay.classList.add("hidden");
  }
  loadInitialState();
  connectSSE();
})();
