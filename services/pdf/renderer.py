"""HTML + KaTeX + Chromium Headless PDF and Multi-Format Document Exporter."""

from __future__ import annotations

import base64
import html
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from pypdf import PdfReader

from services.api.app.core.config import BASE_DIR, get_settings
from services.api.app.core.security import sanitize_html


@dataclass
class ExportResult:
    file_path: str
    page_count: int
    export_format: str


def _fmt_ts(sec: float) -> str:
    total = max(0, int(round(sec)))
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _img_to_data_uri(path_str: Optional[str]) -> Optional[str]:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.exists():
        return None
    raw = p.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _find_chromium_executable() -> Optional[str]:
    settings = get_settings()
    if settings.CHROMIUM_EXECUTABLE_PATH and Path(settings.CHROMIUM_EXECUTABLE_PATH).exists():
        return settings.CHROMIUM_EXECUTABLE_PATH
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return None


def _load_local_katex_assets() -> tuple[str, str]:
    """Load local KaTeX CSS and JS from apps/web/node_modules if available for offline PDF rendering."""
    dist_dir = BASE_DIR / "apps" / "web" / "node_modules" / "katex" / "dist"
    css_path = dist_dir / "katex.min.css"
    js_path = dist_dir / "katex.min.js"
    auto_render_path = dist_dir / "contrib" / "auto-render.min.js"
    if css_path.exists() and js_path.exists():
        css = css_path.read_text(encoding="utf-8")
        # Rewrite relative font urls to file:// absolute paths so headless Chromium loads KaTeX fonts offline
        fonts_uri = (dist_dir / "fonts").as_uri()
        css = css.replace("url(fonts/", f"url({fonts_uri}/")
        js = js_path.read_text(encoding="utf-8")
        if auto_render_path.exists():
            js += "\n" + auto_render_path.read_text(encoding="utf-8")
        return css, js
    return "", ""


class DocumentExporter:
    """Renders verified lecture notes into PDF, DOCX, Markdown, Plain Text, and JSON."""

    def render(
        self,
        document: Any,
        lecture: Any,
        blocks: List[Any],
        frames: List[Any],
        diagrams_by_block: Dict[str, Any],
        output_dir: Path,
        export_format: str = "pdf",
        template_name: str = "academic_notes",
        page_size: str = "A4",
        layout_style: str = "single_column",
        include_source_images: bool = False,
        include_timestamps: bool = True,
        include_toc: bool = True,
        preview_only: bool = False,
    ) -> ExportResult:
        output_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in (document.title or "lecture"))[:64] or "lecture"

        if export_format == "markdown":
            out_path = output_dir / f"{safe_stem}.md"
            md = self._build_markdown(document, lecture, blocks, include_timestamps, preview_only)
            out_path.write_text(md, encoding="utf-8")
            return ExportResult(str(out_path), 1, "markdown")

        if export_format == "txt":
            out_path = output_dir / f"{safe_stem}.txt"
            txt = self._build_plain_text(document, lecture, blocks, include_timestamps, preview_only)
            out_path.write_text(txt, encoding="utf-8")
            return ExportResult(str(out_path), 1, "txt")

        if export_format == "json":
            out_path = output_dir / f"{safe_stem}.json"
            payload = {
                "title": document.title,
                "subject": lecture.subject if lecture else "General",
                "extraction_mode": document.extraction_mode,
                "preview_only": preview_only,
                "quality_metrics": document.quality_metrics_json,
                "blocks": [
                    {
                        "block_id": b.block_id,
                        "block_type": b.block_type,
                        "original_text": b.original_text,
                        "latex": b.latex,
                        "language": b.language,
                        "timestamp_start": b.timestamp_start,
                        "timestamp_end": b.timestamp_end,
                        "confidence": b.confidence,
                        "verification_status": b.verification_status,
                    }
                    for b in blocks
                ],
            }
            out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return ExportResult(str(out_path), 1, "json")

        if export_format == "docx":
            out_path = output_dir / f"{safe_stem}.docx"
            self._build_docx(out_path, document, lecture, blocks, diagrams_by_block, include_timestamps, preview_only)
            return ExportResult(str(out_path), max(1, (len(blocks) // 12) + 1), "docx")

        # PDF export via HTML + KaTeX + Chromium headless (with Playwright/Chrome)
        out_path = output_dir / f"{safe_stem}.pdf"
        html_doc = self._build_html(
            document=document,
            lecture=lecture,
            blocks=blocks,
            frames=frames,
            diagrams_by_block=diagrams_by_block,
            template_name=template_name,
            page_size=page_size,
            layout_style=layout_style,
            include_source_images=include_source_images,
            include_timestamps=include_timestamps,
            include_toc=include_toc,
            preview_only=preview_only,
        )
        html_path = output_dir / f"{safe_stem}_render.html"
        html_path.write_text(html_doc, encoding="utf-8")

        rendered = self._render_pdf_with_playwright_or_chrome(html_path, out_path, page_size)
        if not rendered:
            self._render_pdf_reportlab_fallback(out_path, document, lecture, blocks, include_timestamps, preview_only)

        try:
            page_count = len(PdfReader(str(out_path)).pages)
        except Exception:
            page_count = 1

        return ExportResult(str(out_path), max(1, page_count), "pdf")

    def _build_markdown(self, document, lecture, blocks, include_timestamps: bool, preview_only: bool) -> str:
        lines = [f"# {document.title}", ""]
        lines.append(f"- **Subject**: {lecture.subject if lecture else 'General'}")
        lines.append(f"- **Extraction Mode**: {document.extraction_mode}")
        if lecture and lecture.source and lecture.source.channel_name:
            lines.append(f"- **Teacher / Channel**: {lecture.source.channel_name}")
        if lecture and lecture.source and lecture.source.source_url:
            lines.append(f"- **Source URL**: {lecture.source.source_url}")
        if preview_only:
            lines.append("\n> **Preview Mode**: Unlock the full document to export all extracted board steps.\n")
        lines.append("")

        for b in blocks:
            ts = f" `[{_fmt_ts(b.timestamp_start)}]`" if include_timestamps else ""
            if b.block_type == "heading":
                lines.append(f"## {b.original_text}{ts}")
            elif b.block_type in {"equation", "solution_step"} and b.latex:
                lines.append(f"$$\n{b.latex}\n$${ts}")
            elif b.block_type == "question":
                lines.append(f"**Question:** {b.original_text}{ts}")
            elif b.block_type == "correction":
                lines.append(f"> **Correction:** {b.original_text}{ts}")
            else:
                lines.append(f"{b.original_text}{ts}")
            lines.append("")
        return "\n".join(lines)

    def _build_plain_text(self, document, lecture, blocks, include_timestamps: bool, preview_only: bool) -> str:
        lines = [document.title, "=" * len(document.title), ""]
        if preview_only:
            lines.append("[PREVIEW MODE — Unlock full document for complete notes]")
            lines.append("")
        for b in blocks:
            ts = f"[{_fmt_ts(b.timestamp_start)}] " if include_timestamps else ""
            lines.append(f"{ts}{b.original_text}")
        return "\n".join(lines)

    def _build_docx(self, out_path: Path, document, lecture, blocks, diagrams_by_block, include_timestamps: bool, preview_only: bool) -> None:
        from docx import Document as DocxDocument
        from docx.shared import Inches

        docx = DocxDocument()
        docx.add_heading(document.title, level=0)
        meta = f"Subject: {lecture.subject if lecture else 'General'} | Mode: {document.extraction_mode}"
        docx.add_paragraph(meta)
        if preview_only:
            docx.add_paragraph("PREVIEW MODE — Unlock full document to view remaining extracted steps.")

        for b in blocks:
            ts = f" [{_fmt_ts(b.timestamp_start)}]" if include_timestamps else ""
            if b.block_type == "heading":
                docx.add_heading(f"{b.original_text}{ts}", level=2)
            else:
                p = docx.add_paragraph(f"{b.original_text}{ts}")
                if b.latex:
                    p.add_run(f"\nLaTeX: {b.latex}")
            diag = diagrams_by_block.get(b.id)
            if diag and diag.crop_image_path and Path(diag.crop_image_path).exists():
                docx.add_picture(diag.crop_image_path, width=Inches(4.5))
        docx.save(str(out_path))

    def _build_html(
        self,
        document,
        lecture,
        blocks,
        frames,
        diagrams_by_block,
        template_name: str,
        page_size: str,
        layout_style: str,
        include_source_images: bool,
        include_timestamps: bool,
        include_toc: bool,
        preview_only: bool,
    ) -> str:
        katex_css, katex_js = _load_local_katex_assets()
        is_landscape = page_size == "A4_landscape"
        css_page = "A4 landscape" if is_landscape else ("Letter" if page_size == "Letter" else "A4")
        two_col = layout_style == "two_column" or template_name == "compact_revision"

        headings = [b for b in blocks if b.block_type in {"heading", "question"}]
        toc_html = ""
        if include_toc and headings and template_name != "original_board_snapshots":
            items = "".join(
                f'<li><span>{html.escape(h.original_text[:90])}</span><span class="ts">{_fmt_ts(h.timestamp_start)}</span></li>'
                for h in headings[:24]
            )
            toc_html = f'<section class="toc"><h3>Contents</h3><ul>{items}</ul></section>'

        # Snapshot mode renders deduplicated chronological board images cleanly
        body_parts: List[str] = []
        if template_name == "original_board_snapshots" or document.extraction_mode == "original_board_snapshots":
            for idx, f in enumerate(frames):
                uri = _img_to_data_uri(f.rectified_image_path or f.raw_image_path)
                if not uri:
                    continue
                body_parts.append(
                    f'<article class="snapshot-card">'
                    f'<div class="snapshot-meta">Board Snapshot #{idx + 1} · Timestamp {_fmt_ts(f.timestamp_sec)} · Quality {int(f.overall_quality_score * 100)}%</div>'
                    f'<img src="{uri}" alt="Board frame {_fmt_ts(f.timestamp_sec)}" />'
                    f"</article>"
                )
        else:
            # Group consecutive solution steps together inside a non-breaking math card
            frame_map = {f.id: f for f in frames}
            i = 0
            while i < len(blocks):
                b = blocks[i]
                if b.block_type in {"equation", "solution_step"}:
                    group = [b]
                    while i + 1 < len(blocks) and blocks[i + 1].block_type in {"equation", "solution_step"} and len(group) < 10:
                        i += 1
                        group.append(blocks[i])
                    step_items = []
                    for sb in group:
                        ts_badge = f'<span class="ts">{_fmt_ts(sb.timestamp_start)}</span>' if include_timestamps else ""
                        unclear_cls = " unclear" if ("[UNCLEAR" in sb.original_text or sb.is_low_confidence) else ""
                        if sb.latex:
                            math_html = f'<div class="math-expr">\\[{html.escape(sb.latex)}\\]</div>'
                        else:
                            math_html = f'<div class="math-raw">{html.escape(sb.original_text)}</div>'
                        raw_sub = f'<div class="raw-caption">{html.escape(sb.original_text)}</div>' if sb.latex else ""
                        step_items.append(f'<div class="step-row{unclear_cls}">{ts_badge}{math_html}{raw_sub}</div>')
                    body_parts.append(f'<div class="math-group">{"".join(step_items)}</div>')
                else:
                    ts_badge = f'<span class="ts">{_fmt_ts(b.timestamp_start)}</span>' if include_timestamps else ""
                    safe_txt = html.escape(b.original_text)
                    if b.block_type == "heading":
                        body_parts.append(f'<h2 class="sec-heading">{safe_txt} {ts_badge}</h2>')
                    elif b.block_type == "question":
                        body_parts.append(f'<div class="question-box"><div class="label">Question {ts_badge}</div><p>{safe_txt}</p></div>')
                    elif b.block_type == "correction":
                        body_parts.append(f'<div class="correction-box"><div class="label">Teacher Correction {ts_badge}</div><p>{safe_txt}</p></div>')
                    elif b.block_type == "diagram":
                        diag = diagrams_by_block.get(b.id)
                        crop_uri = _img_to_data_uri(diag.crop_image_path) if diag else None
                        svg_part = sanitize_html(diag.svg_markup) if (diag and diag.svg_markup) else ""
                        img_part = f'<img src="{crop_uri}" alt="Board diagram" />' if crop_uri else ""
                        body_parts.append(
                            f'<figure class="diagram-card"><figcaption>Diagram {ts_badge}</figcaption>{img_part}{svg_part}</figure>'
                        )
                    else:
                        unclear_cls = " unclear" if ("[UNCLEAR" in b.original_text or b.is_low_confidence) else ""
                        body_parts.append(f'<p class="note-block{unclear_cls}">{ts_badge}{safe_txt}</p>')

                    if (include_source_images or template_name == "hybrid_verification") and b.source_frame_id in frame_map:
                        f_obj = frame_map[b.source_frame_id]
                        uri = _img_to_data_uri(f_obj.rectified_image_path or f_obj.raw_image_path)
                        if uri:
                            body_parts.append(
                                f'<div class="hybrid-ref"><img src="{uri}" alt="Source board" /><span>Source frame at {_fmt_ts(f_obj.timestamp_sec)}</span></div>'
                            )
                i += 1

        preview_banner = (
            '<div class="preview-banner">Preview Export — Unlock full document to render all extracted board pages.</div>'
            if preview_only
            else ""
        )
        channel = (lecture.source.channel_name if (lecture and lecture.source and lecture.source.channel_name) else "Authorized Lecture")
        src_url = (lecture.source.source_url if (lecture and lecture.source and lecture.source.source_url) else "Local Lecture Recording")
        subject = lecture.subject if lecture else "General"

        font_face = ""
        nirmala = Path(r"C:\Windows\Fonts\Nirmala.ttc")
        if nirmala.exists():
            font_face = f"""
            @font-face {{
              font-family: 'BoardVerseDevanagari';
              src: url('{nirmala.as_uri()}');
            }}
            """

        col_css = "column-count: 2; column-gap: 22px;" if two_col else ""

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(document.title)}</title>
  <style>
    {font_face}
    {katex_css}
    @page {{
      size: {css_page};
      margin: 18mm 14mm 18mm 14mm;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: 'Inter', 'BoardVerseDevanagari', 'Noto Sans Devanagari', 'Nirmala UI', 'Mangal', sans-serif;
      color: #111A15;
      background: #FFFFFF;
      line-height: 1.55;
      font-size: 10.5pt;
      margin: 0;
    }}
    .doc-header {{
      border-bottom: 2px solid #0F5132;
      padding-bottom: 10px;
      margin-bottom: 16px;
    }}
    .brand-pill {{
      display: inline-block;
      font-size: 8pt;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: #0F5132;
      background: #D1FAE5;
      padding: 2px 8px;
      border-radius: 999px;
      margin-bottom: 6px;
    }}
    h1 {{
      margin: 0 0 6px 0;
      font-size: 18pt;
      color: #0B3D26;
    }}
    .meta-grid {{
      display: flex;
      flex-wrap: wrap;
      gap: 14px;
      font-size: 8.5pt;
      color: #526058;
    }}
    .preview-banner {{
      background: #FEF3C7;
      border: 1px solid #F59E0B;
      color: #92400E;
      padding: 8px 12px;
      border-radius: 6px;
      margin-bottom: 14px;
      font-weight: 600;
    }}
    .toc {{
      background: #FAF9F5;
      border: 1px solid #E4E0D8;
      border-radius: 8px;
      padding: 10px 14px;
      margin-bottom: 16px;
      break-inside: avoid;
    }}
    .toc h3 {{ margin: 0 0 6px 0; font-size: 10pt; color: #0F5132; }}
    .toc ul {{ list-style: none; padding: 0; margin: 0; }}
    .toc li {{ display: flex; justify-content: space-between; font-size: 8.8pt; padding: 2px 0; border-bottom: 1px dashed #E4E0D8; }}
    .content-flow {{ {col_css} }}
    .sec-heading {{
      font-size: 13pt;
      color: #0F5132;
      border-left: 3px solid #10B981;
      padding-left: 8px;
      margin: 14px 0 8px 0;
      break-after: avoid;
    }}
    .question-box {{
      background: #ECFDF5;
      border: 1px solid #A7F3D0;
      border-radius: 8px;
      padding: 10px 12px;
      margin: 10px 0;
      break-inside: avoid;
    }}
    .correction-box {{
      background: #FFFBEB;
      border: 1px solid #FCD34D;
      border-radius: 8px;
      padding: 10px 12px;
      margin: 10px 0;
      break-inside: avoid;
    }}
    .label {{
      font-size: 8pt;
      font-weight: 700;
      text-transform: uppercase;
      color: #0F5132;
      margin-bottom: 4px;
    }}
    .math-group {{
      background: #FAF9F5;
      border: 1px solid #E4E0D8;
      border-radius: 8px;
      padding: 10px 14px;
      margin: 10px 0;
      break-inside: avoid;
    }}
    .step-row {{
      padding: 4px 0;
      border-bottom: 1px solid #EFECE4;
    }}
    .step-row:last-child {{ border-bottom: none; }}
    .math-expr {{ font-size: 11pt; overflow-x: auto; }}
    .math-raw {{ font-family: 'Cambria Math', 'Consolas', monospace; font-size: 10.5pt; }}
    .raw-caption {{ font-size: 8pt; color: #6B7280; margin-top: 2px; }}
    .note-block {{ margin: 6px 0; }}
    .unclear {{
      background: #FEF2F2;
      border-left: 3px solid #EF4444;
      padding: 4px 8px;
    }}
    .ts {{
      display: inline-block;
      font-size: 7.5pt;
      color: #0F5132;
      background: #E6F4EE;
      padding: 1px 6px;
      border-radius: 4px;
      margin-right: 6px;
      font-family: monospace;
    }}
    .diagram-card, .snapshot-card {{
      border: 1px solid #E4E0D8;
      border-radius: 8px;
      padding: 8px;
      margin: 10px 0;
      break-inside: avoid;
      text-align: center;
    }}
    .diagram-card img, .snapshot-card img, .hybrid-ref img {{
      max-width: 100%;
      max-height: 280px;
      object-fit: contain;
      border-radius: 4px;
    }}
    .bv-diagram-svg {{ max-width: 320px; max-height: 200px; margin-top: 6px; }}
    .snapshot-meta {{ font-size: 8.5pt; color: #526058; margin-bottom: 6px; text-align: left; }}
    .hybrid-ref {{
      margin: 4px 0 12px 0;
      padding: 6px;
      background: #F9FAFB;
      border: 1px solid #E5E7EB;
      border-radius: 6px;
      font-size: 8pt;
      color: #6B7280;
      break-inside: avoid;
    }}
  </style>
</head>
<body>
  <header class="doc-header">
    <div class="brand-pill">BoardVerse AI · Visual Board Extraction ({html.escape(document.extraction_mode.replace('_', ' ').title())})</div>
    <h1>{html.escape(document.title)}</h1>
    <div class="meta-grid">
      <span><strong>Subject:</strong> {html.escape(subject)}</span>
      <span><strong>Instructor / Source:</strong> {html.escape(str(channel))}</span>
      <span><strong>Origin:</strong> {html.escape(str(src_url)[:80])}</span>
    </div>
  </header>
  {preview_banner}
  {toc_html}
  <main class="content-flow">
    {"".join(body_parts)}
  </main>
  <script>
    {katex_js}
    if (typeof renderMathInElement === 'function') {{
      renderMathInElement(document.body, {{
        delimiters: [
          {{left: '\\\\[', right: '\\\\]', display: true}},
          {{left: '\\\\(', right: '\\\\)', display: false}}
        ],
        throwOnError: false
      }});
    }}
  </script>
</body>
</html>"""

    def _render_pdf_with_playwright_or_chrome(self, html_path: Path, pdf_path: Path, page_size: str) -> bool:
        """Render real searchable PDF using isolated Chrome/Playwright subprocess with strict timeout."""
        exe = _find_chromium_executable()
        is_landscape = page_size == "A4_landscape"
        fmt = "Letter" if page_size == "Letter" else "A4"

        # Fast, loop-safe Playwright worker executed in an isolated python subprocess
        helper_code = (
            "import sys; from playwright.sync_api import sync_playwright; "
            "uri, out, fmt, land, exe = sys.argv[1:6]; "
            "kw = {'headless': True, 'args': ['--no-sandbox', '--disable-gpu']}; "
            "kw.update({'executable_path': exe} if exe else {}); "
            "p = sync_playwright().start(); "
            "b = p.chromium.launch(**kw); "
            "pg = b.new_page(); pg.goto(uri, wait_until='load'); pg.wait_for_timeout(250); "
            "pg.pdf(path=out, format=fmt, landscape=(land=='1'), print_background=True, "
            "display_header_footer=True, "
            "header_template='<div style=\"font-size:8px;color:#526058;width:100%;padding:0 14mm;\">BoardVerse AI — Every Lecture. Every Step. Perfectly Preserved.</div>', "
            "footer_template='<div style=\"font-size:8px;color:#526058;width:100%;text-align:right;padding:0 14mm;\">Page <span class=\"pageNumber\"></span> of <span class=\"totalPages\"></span></div>', "
            "margin={'top':'18mm','bottom':'18mm','left':'14mm','right':'14mm'}); "
            "b.close(); p.stop()"
        )
        try:
            import sys as _sys

            proc = subprocess.run(
                [
                    _sys.executable,
                    "-c",
                    helper_code,
                    html_path.resolve().as_uri(),
                    str(pdf_path),
                    fmt,
                    "1" if is_landscape else "0",
                    exe or "",
                ],
                capture_output=True,
                timeout=25,
                check=False,
            )
            if proc.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size > 200:
                return True
        except Exception:
            pass

        if exe:
            try:
                proc = subprocess.run(
                    [
                        exe,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        f"--print-to-pdf={pdf_path}",
                        html_path.resolve().as_uri(),
                    ],
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
                if proc.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size > 200:
                    return True
            except Exception:
                pass
        return False

    def _render_pdf_reportlab_fallback(self, pdf_path: Path, document, lecture, blocks, include_timestamps: bool, preview_only: bool) -> None:
        """Deterministic ReportLab fallback when Chromium is not available."""
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas

        font_name = "Helvetica"
        nirmala = Path(r"C:\Windows\Fonts\Nirmala.ttc")
        if nirmala.exists():
            try:
                pdfmetrics.registerFont(TTFont("NirmalaUI", str(nirmala), subfontIndex=0))
                font_name = "NirmalaUI"
            except Exception:
                pass

        c = canvas.Canvas(str(pdf_path), pagesize=A4)
        width, height = A4
        y = height - 50
        c.setFont(font_name, 16)
        c.drawString(45, y, document.title[:85])
        y -= 24
        c.setFont(font_name, 10)
        c.drawString(45, y, f"Subject: {lecture.subject if lecture else 'General'} | Mode: {document.extraction_mode}")
        y -= 24
        if preview_only:
            c.drawString(45, y, "[PREVIEW MODE — Unlock full document]")
            y -= 20

        for b in blocks:
            if y < 65:
                c.showPage()
                c.setFont(font_name, 10)
                y = height - 50
            ts = f"[{_fmt_ts(b.timestamp_start)}] " if include_timestamps else ""
            text_line = f"{ts}{b.original_text}"
            if b.latex:
                text_line += f"  (LaTeX: {b.latex})"
            c.drawString(45, y, text_line[:95])
            y -= 16
        c.save()
