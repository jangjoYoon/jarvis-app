/* Dual-Monitor Mission Control Controller */

(function () {
  "use strict";

  new window.JarvisVisualizer(document.getElementById("bg-canvas"), null, null);

  const mClock = document.getElementById("m-clock");
  const mReportName = document.getElementById("m-report-name");
  const mPdfFrame = document.getElementById("m-pdf-frame");
  const mEmpty = document.getElementById("m-empty");
  const mAgents = document.getElementById("m-agents");
  const mAgentCount = document.getElementById("m-agent-count");
  const mReports = document.getElementById("m-reports");
  const mReportCount = document.getElementById("m-report-count");
  const mPrinters = document.getElementById("m-printers");
  const mOpenBtn = document.getElementById("m-open-btn");
  const mPrintBtn = document.getElementById("m-print-btn");

  let activeFile = null;

  function updateClock() {
    const d = new Date();
    mClock.textContent = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:${String(d.getSeconds()).padStart(2, "0")}`;
  }
  updateClock();
  setInterval(updateClock, 1000);

  function showPdf(report) {
    if (!report || !report.preview_url) return;
    activeFile = report.filename;
    mReportName.textContent = report.filename;
    mEmpty.style.display = "none";
    mPdfFrame.style.display = "block";
    mPdfFrame.src = `${report.preview_url}?t=${Date.now()}`;
  }

  function renderAgents(list) {
    const items = list || [];
    const running = items.filter((a) => a.status === "running").length;
    mAgentCount.textContent = `${running} ACTIVE`;
    mAgents.innerHTML = "";
    if (!items.length) {
      mAgents.textContent = "대기 중";
      return;
    }
    items.forEach((a) => {
      const div = document.createElement("div");
      div.className = `agent-item ${a.status || ""}`;
      div.innerHTML = "";
      const top = document.createElement("div");
      top.className = "agent-top";
      const icon = a.status === "done" ? "✓ " : a.status === "error" ? "✕ " : "● ";
      top.textContent = `${icon}${a.name} (${a.updated_at || ""})`;
      const det = document.createElement("div");
      det.className = "agent-detail";
      det.textContent = a.detail || "";
      const bar = document.createElement("div");
      bar.className = "agent-bar";
      const fill = document.createElement("div");
      fill.style.width = `${Math.max(8, a.progress || 20)}%`;
      bar.appendChild(fill);
      div.append(top, det, bar);
      mAgents.appendChild(div);
    });
  }

  function renderReports(reports) {
    const list = reports || [];
    mReportCount.textContent = `${list.length} PDF`;
    mReports.innerHTML = "";
    if (!list.length) {
      const empty = document.createElement("div");
      empty.style.fontSize = "11px";
      empty.style.color = "var(--text-muted)";
      empty.textContent = "저장된 보고서 없음";
      mReports.appendChild(empty);
      return;
    }
    list.forEach((rep) => {
      const row = document.createElement("div");
      row.className = "sched-item";
      row.style.cursor = "pointer";
      const name = document.createElement("span");
      name.className = "sched-title";
      name.textContent = rep.filename;
      const dt = document.createElement("span");
      dt.className = "sched-time";
      dt.textContent = rep.created_at || "";
      row.append(name, dt);
      row.addEventListener("click", () => showPdf(rep));
      mReports.appendChild(row);
    });
  }

  async function refresh() {
    try {
      const stRes = await fetch("/api/state?fast=1");
      const st = await stRes.json();
      renderAgents(st.agents);
      renderReports(st.reports);
      if (st.last_report) showPdf(st.last_report);
    } catch (_) {}

    try {
      const prRes = await fetch("/api/printers");
      const pr = await prRes.json();
      const plist = pr.printers || [];
      mPrinters.textContent = plist.length
        ? plist.map((p) => `${p.default ? "★ " : "• "}${p.name} [${p.status}]`).join("  |  ")
        : "감지된 프린터가 없습니다.";
    } catch (_) {
      mPrinters.textContent = "프린터 정보를 불러오지 못했습니다.";
    }
  }

  mOpenBtn.addEventListener("click", () => {
    if (!activeFile) return;
    fetch("/api/reports/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: activeFile }),
    });
  });

  mPrintBtn.addEventListener("click", () => {
    if (!activeFile) return;
    fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: "방금 만든 PDF 프린터로 뽑아 줘" }),
    });
  });

  const es = new EventSource("/api/events");
  es.addEventListener("agents", (ev) => renderAgents(JSON.parse(ev.data).agents));
  es.addEventListener("report_ready", (ev) => {
    showPdf(JSON.parse(ev.data).pdf);
    refresh();
  });

  refresh();
})();
