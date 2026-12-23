"""High-quality Korean A4 PDF report generator using headless Edge/Chrome."""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from config import REPORTS_DIR, find_browser_binary, get_desktop_dir, load_settings


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned[:80] or "jarvis_report"


def build_report_html(
    title: str,
    subtitle: str,
    summary_title: str,
    summary_body: str,
    sections: list[dict[str, Any]],
    notes: list[str] | None = None,
    links: list[dict[str, str]] | None = None,
    badge: str = "J.A.R.V.I.S. REPORT",
) -> str:
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    sections_html = []
    for sec in sections:
        sec_title = html.escape(str(sec.get("title", "")))
        sec_desc = html.escape(str(sec.get("description", "")))
        block = [f'<section class="section"><h2>{sec_title}</h2>']
        if sec_desc:
            block.append(f'<p class="sec-desc">{sec_desc}</p>')

        if sec.get("headers") and sec.get("rows"):
            headers = "".join(f"<th>{html.escape(str(h))}</th>" for h in sec["headers"])
            rows_html = []
            for idx, row in enumerate(sec["rows"]):
                cls = ' class="highlight"' if idx == 0 and sec.get("highlight_first") else ""
                tds = "".join(f"<td>{html.escape(str(cell))}</td>" for cell in row)
                rows_html.append(f"<tr{cls}>{tds}</tr>")
            block.append(f'<table><thead><tr>{headers}</tr></thead><tbody>{"".join(rows_html)}</tbody></table>')

        if sec.get("items"):
            items_html = []
            for item in sec["items"]:
                item_title = html.escape(str(item.get("title", "")))
                item_body = html.escape(str(item.get("body", "")))
                item_meta = html.escape(str(item.get("meta", "")))
                item_url = str(item.get("url", ""))
                link_html = ""
                if item_url.startswith(("http://", "https://")):
                    esc_url = html.escape(item_url, quote=True)
                    link_html = f'<div class="item-url"><a href="{esc_url}">{esc_url}</a></div>'
                meta_html = f'<span class="item-meta">{item_meta}</span>' if item_meta else ""
                items_html.append(
                    f'<div class="item"><div class="item-head"><strong>{item_title}</strong>{meta_html}</div>'
                    f'<p>{item_body}</p>{link_html}</div>'
                )
            block.append(f'<div class="item-list">{"".join(items_html)}</div>')

        if sec.get("paragraphs"):
            for p in sec["paragraphs"]:
                block.append(f"<p class=\"body-p\">{html.escape(str(p))}</p>")

        block.append("</section>")
        sections_html.append("\n".join(block))

    notes_html = ""
    if notes:
        lis = "".join(f"<li>{html.escape(str(n))}</li>" for n in notes)
        notes_html = f'<section class="notes"><h2>그외 주의할 점 / 확인 사항</h2><ul>{lis}</ul></section>'

    links_html = ""
    if links:
        btns = []
        for lk in links:
            href = str(lk.get("url", ""))
            if not href.startswith(("http://", "https://")):
                continue
            label = html.escape(str(lk.get("label", href)))
            esc_href = html.escape(href, quote=True)
            btns.append(f'<a class="link-chip" href="{esc_href}">{label} ↗</a>')
        if btns:
            links_html = f'<div class="link-row">{"".join(btns)}</div>'

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<title>{html.escape(title)}</title>
<style>
  @page {{
    size: A4;
    margin: 18mm 15mm 16mm 15mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", sans-serif;
    color: #0f172a;
    background: #ffffff;
    margin: 0;
    line-height: 1.55;
    font-size: 10pt;
  }}
  .header {{
    border-bottom: 2.5px solid #0e4a67;
    padding-bottom: 12px;
    margin-bottom: 16px;
  }}
  .badge {{
    display: inline-block;
    font-size: 7.5pt;
    letter-spacing: 0.14em;
    font-weight: 700;
    color: #0284c7;
    background: #e0f2fe;
    padding: 3px 8px;
    border-radius: 3px;
    margin-bottom: 8px;
  }}
  h1 {{
    margin: 0 0 6px 0;
    font-size: 19pt;
    letter-spacing: -0.02em;
    color: #0b2538;
  }}
  .subtitle {{
    margin: 0;
    font-size: 9.5pt;
    color: #475569;
  }}
  .summary-card {{
    background: linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%);
    border-left: 4px solid #0284c7;
    border-radius: 6px;
    padding: 13px 16px;
    margin-bottom: 16px;
  }}
  .summary-card h3 {{
    margin: 0 0 6px 0;
    font-size: 11.5pt;
    color: #0c4a6e;
  }}
  .summary-card p {{
    margin: 0;
    font-size: 9.8pt;
    color: #1e293b;
    white-space: pre-line;
  }}
  .link-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 18px;
  }}
  .link-chip {{
    display: inline-block;
    font-size: 8.8pt;
    font-weight: 600;
    color: #0369a1;
    border: 1px solid #7dd3fc;
    background: #f8fafc;
    padding: 5px 10px;
    border-radius: 999px;
    text-decoration: none;
  }}
  .section {{
    margin-bottom: 18px;
  }}
  h2 {{
    font-size: 12pt;
    color: #0f3a52;
    margin: 0 0 8px 0;
    padding-bottom: 4px;
    border-bottom: 1px solid #cbd5e1;
  }}
  .sec-desc {{
    margin: 0 0 8px 0;
    color: #475569;
    font-size: 9pt;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 8.8pt;
    margin-top: 6px;
  }}
  th {{
    background: #0e4a67;
    color: #ffffff;
    font-weight: 700;
    text-align: left;
    padding: 7px 8px;
    border: 1px solid #0e4a67;
  }}
  td {{
    padding: 6.5px 8px;
    border: 1px solid #cbd5e1;
    vertical-align: top;
  }}
  tbody tr:nth-child(even) {{
    background: #f8fafc;
  }}
  tbody tr.highlight {{
    background: #fef9c3;
    font-weight: 600;
  }}
  .item-list {{
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .item {{
    border: 1px solid #dbe4ee;
    border-radius: 5px;
    padding: 9px 12px;
    background: #fcfdff;
  }}
  .item-head {{
    display: flex;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 4px;
    font-size: 9.6pt;
    color: #0f172a;
  }}
  .item-meta {{
    font-size: 8pt;
    color: #0369a1;
    white-space: nowrap;
  }}
  .item p {{
    margin: 0;
    font-size: 8.9pt;
    color: #334155;
  }}
  .item-url {{
    margin-top: 4px;
    font-size: 7.8pt;
    word-break: break-all;
  }}
  .item-url a {{
    color: #0284c7;
    text-decoration: none;
  }}
  .body-p {{
    margin: 0 0 8px 0;
    font-size: 9.5pt;
    color: #1e293b;
  }}
  .notes {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 12px 15px;
    margin-top: 14px;
  }}
  .notes ul {{
    margin: 6px 0 0 0;
    padding-left: 18px;
    font-size: 9pt;
    color: #334155;
  }}
  .notes li {{
    margin-bottom: 4px;
  }}
  .footer {{
    margin-top: 22px;
    padding-top: 8px;
    border-top: 1px solid #e2e8f0;
    font-size: 7.8pt;
    color: #64748b;
    display: flex;
    justify-content: space-between;
  }}
</style>
</head>
<body>
  <header class="header">
    <div class="badge">{html.escape(badge)}</div>
    <h1>{html.escape(title)}</h1>
    <p class="subtitle">{html.escape(subtitle)} · 생성 시각: {now_str}</p>
  </header>

  <div class="summary-card">
    <h3>{html.escape(summary_title)}</h3>
    <p>{html.escape(summary_body)}</p>
  </div>

  {links_html}

  {"".join(sections_html)}

  {notes_html}

  <footer class="footer">
    <span>Generated by Local J.A.R.V.I.S. Assistant</span>
    <span>실시간 요금·재고는 원문 링크에서 최종 확인해 주세요</span>
  </footer>
</body>
</html>
"""


def compile_html_to_pdf(
    report_html: str,
    filename_stem: str,
    copy_to_desktop: bool | None = None,
    auto_open: bool | None = None,
) -> dict[str, Any]:
    cfg = load_settings()
    if copy_to_desktop is None:
        copy_to_desktop = bool(cfg.get("save_to_desktop", True))
    if auto_open is None:
        auto_open = bool(cfg.get("auto_open_pdf", True))

    stamp = time.strftime("%Y%m%d_%H%M%S")
    safe_stem = f"{_safe_filename(filename_stem)}_{stamp}"
    html_path = REPORTS_DIR / f"{safe_stem}.html"
    pdf_path = REPORTS_DIR / f"{safe_stem}.pdf"
    html_path.write_text(report_html, encoding="utf-8")

    browser = find_browser_binary()
    if not browser:
        return {
            "ok": False,
            "error": "Chrome 또는 Edge 브라우저를 찾을 수 없어 PDF로 변환하지 못했습니다.",
            "html_path": str(html_path),
            "pdf_path": None,
            "filename": html_path.name,
        }

    file_uri = html_path.resolve().as_uri()
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path.resolve()}",
        file_uri,
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        # Retry with legacy --headless flag if --headless=new fails
        cmd[1] = "--headless"
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        return {
            "ok": False,
            "error": f"PDF 생성 실패 (code={proc.returncode}): {(proc.stderr or '')[:200]}",
            "html_path": str(html_path),
            "pdf_path": None,
            "filename": html_path.name,
        }

    desktop_path: Path | None = None
    if copy_to_desktop:
        desktop = get_desktop_dir()
        if desktop != REPORTS_DIR:
            try:
                target = desktop / pdf_path.name
                shutil.copy2(pdf_path, target)
                desktop_path = target
            except Exception:
                desktop_path = None

    final_path = desktop_path or pdf_path
    if auto_open and os.name == "nt":
        try:
            os.startfile(str(final_path))
        except Exception:
            pass

    return {
        "ok": True,
        "filename": pdf_path.name,
        "pdf_path": str(pdf_path),
        "desktop_path": str(desktop_path) if desktop_path else None,
        "display_path": str(final_path),
        "preview_url": f"/reports/{pdf_path.name}",
        "html_url": f"/reports/{html_path.name}",
        "size_bytes": pdf_path.stat().st_size,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
