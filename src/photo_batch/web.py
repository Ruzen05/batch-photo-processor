"""FastAPI Dark-Mode Batch Product Photo Studio and ZIP processing API."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import HTMLResponse

from photo_batch import __version__
from photo_batch.config import get_config, parse_background_color
from photo_batch.models import FitMode, OutputFormat, ProcessOptions, WatermarkPosition
from photo_batch.services.presets import list_presets
from photo_batch.services.processor import process_bytes_batch

app = FastAPI(
    title="Batch Product Photo Studio",
    description=(
        "Production-grade batch photo resizing, EXIF normalization, watermarking, and export."
    ),
    version=__version__,
)


def _parse_optional_int(raw: str | None, field_name: str) -> int | None:
    if raw is None or not raw.strip():
        return None
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be an integer") from exc


def _parse_bool(raw: str | bool | None, default: bool = False) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@app.get("/health")
def health() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok", "service": "photo-batch", "version": __version__}


@app.get("/api/presets")
def api_presets() -> dict[str, list[dict[str, Any]]]:
    """List all built-in e-commerce presets."""
    return {"presets": [p.to_dict() for p in list_presets()]}


@app.post("/api/process")
async def api_process(
    files: Annotated[list[UploadFile], File(description="Product images to process.")],
    preset: Annotated[str | None, Form()] = None,
    width: Annotated[str | None, Form()] = None,
    height: Annotated[str | None, Form()] = None,
    fit: Annotated[str | None, Form()] = None,
    background: Annotated[str, Form()] = "#ffffff",
    watermark_text: Annotated[str | None, Form()] = None,
    watermark_logo: Annotated[UploadFile | None, File()] = None,
    position: Annotated[WatermarkPosition, Form()] = "bottom-right",
    opacity: Annotated[float, Form()] = 0.35,
    prefix: Annotated[str, Form()] = "product",
    output_format: Annotated[OutputFormat, Form()] = "jpg",
    quality: Annotated[str | None, Form()] = None,
    strip_exif: Annotated[str, Form()] = "false",
) -> Response:
    """Process uploaded images and return a `.zip` archive plus JSON batch headers."""
    cfg = get_config()
    if not files:
        raise HTTPException(status_code=400, detail="At least one image file must be uploaded.")
    if len(files) > cfg.max_upload_files:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files ({len(files)}). Maximum allowed is {cfg.max_upload_files}.",
        )

    max_bytes = cfg.max_file_mb * 1024 * 1024
    items: list[tuple[str, bytes]] = []
    for upload in files:
        data = await upload.read()
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File {upload.filename!r} exceeds {cfg.max_file_mb} MB limit.",
            )
        items.append((upload.filename or "upload.jpg", data))

    logo_bytes: bytes | None = None
    if watermark_logo is not None and watermark_logo.filename:
        raw_logo = await watermark_logo.read()
        if raw_logo:
            logo_bytes = raw_logo

    parsed_fit: FitMode | None = None
    if fit and fit.strip():
        parsed_fit = fit.strip().lower()  # type: ignore[assignment]

    try:
        options = ProcessOptions(
            preset=preset.strip() if preset and preset.strip() else None,
            width=_parse_optional_int(width, "width"),
            height=_parse_optional_int(height, "height"),
            fit=parsed_fit,
            background=parse_background_color(background),
            watermark_text=watermark_text.strip()
            if watermark_text and watermark_text.strip()
            else None,
            watermark_position=position,
            watermark_opacity=opacity,
            prefix=prefix.strip() or cfg.default_prefix,
            output_format=output_format,
            quality=_parse_optional_int(quality, "quality"),
            strip_exif=_parse_bool(strip_exif, default=False),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    outputs, summary = process_bytes_batch(items, options, logo_bytes=logo_bytes)
    if summary.processed_count == 0:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "No images could be processed.",
                "errors": summary.errors,
            },
        )

    archive_buf = io.BytesIO()
    with zipfile.ZipFile(archive_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for out_name, encoded in outputs:
            zf.writestr(out_name, encoded)
        zf.writestr("manifest.json", json.dumps(summary.to_dict(), indent=2))

    summary_header = json.dumps(summary.to_dict(), separators=(",", ":"))
    headers = {
        "Content-Disposition": 'attachment; filename="processed_photos.zip"',
        "X-Batch-Summary": summary_header,
        "X-Processed-Count": str(summary.processed_count),
        "X-Failed-Count": str(summary.failed_count),
    }
    return Response(content=archive_buf.getvalue(), media_type="application/zip", headers=headers)


STUDIO_HTML = (
    """<!DOCTYPE html>
<html lang="en" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Batch Product Photo Studio</title>
  <style>
    :root {
      --bg: #070b14;
      --surface: #0f1625;
      --surface-2: #162033;
      --border: #24324d;
      --text: #e6edf8;
      --muted: #93a4c3;
      --accent: #6366f1;
      --accent-hover: #818cf8;
      --emerald: #10b981;
      --danger: #f43f5e;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: radial-gradient(circle at top right, #131c31 0%, var(--bg) 55%);
      color: var(--text);
      min-height: 100vh;
      line-height: 1.5;
    }
    .container { max-width: 1160px; margin: 0 auto; padding: 32px 20px 64px; }
    header {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 16px; margin-bottom: 28px; border-bottom: 1px solid var(--border); padding-bottom: 20px;
    }
    h1 { margin: 0; font-size: 1.65rem; letter-spacing: -0.02em; }
    .subtitle { margin: 4px 0 0; color: var(--muted); font-size: 0.92rem; }
    .badge {
      background: rgba(99, 102, 241, 0.16);
      color: #a5b4fc;
      border: 1px solid rgba(99, 102, 241, 0.35);
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 0.8rem;
      font-weight: 600;
    }
    .grid { display: grid; grid-template-columns: 1.1fr 0.9fr; gap: 22px; }
    @media (max-width: 900px) { .grid { grid-template-columns: 1fr; } }
    .card {
      background: rgba(15, 22, 37, 0.92); border: 1px solid var(--border);
      border-radius: 16px; padding: 22px; box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
    }
    .card h2 { margin: 0 0 14px; font-size: 1.05rem; color: #f1f5f9; }
    .dropzone {
      border: 2px dashed var(--border); border-radius: 14px; padding: 28px 18px;
      text-align: center; background: var(--surface-2); cursor: pointer; transition: 0.2s;
    }
    .dropzone.dragover { border-color: var(--accent); background: rgba(99, 102, 241, 0.12); }
    .dropzone p { margin: 6px 0; color: var(--muted); font-size: 0.9rem; }
    .file-list { margin-top: 12px; display: flex; flex-wrap: wrap; gap: 8px; }
    .file-pill {
      background: #1d2942; border: 1px solid var(--border); border-radius: 8px;
      padding: 4px 10px; font-size: 0.8rem; color: #cbd5e1;
    }
    .presets-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
      gap: 10px; margin-bottom: 16px;
    }
    .preset-btn {
      text-align: left;
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 10px;
      padding: 10px 12px;
      cursor: pointer;
      transition: 0.15s;
    }
    .preset-btn.active { border-color: var(--accent); background: rgba(99, 102, 241, 0.2); }
    .preset-btn strong { display: block; font-size: 0.86rem; }
    .preset-btn span { font-size: 0.76rem; color: var(--muted); }
    .form-row {
      display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin-bottom: 12px;
    }
    .form-row-3 {
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 12px;
    }
    label {
      display: block; font-size: 0.78rem; color: var(--muted); margin-bottom: 5px; font-weight: 500;
    }
    input, select {
      width: 100%;
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 8px;
      padding: 9px 11px;
      font-size: 0.88rem;
    }
    input[type="range"] { padding: 0; accent-color: var(--accent); }
    .checkbox-row { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
    .checkbox-row input { width: auto; }
    .primary-btn {
      width: 100%; margin-top: 14px; padding: 12px 16px; border: none; border-radius: 10px;
      background: linear-gradient(135deg, var(--accent), #4f46e5); color: white; font-weight: 600;
      font-size: 0.95rem; cursor: pointer; transition: transform 0.1s, opacity 0.2s;
    }
    .primary-btn:hover { opacity: 0.95; }
    .primary-btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .status-bar {
      margin-top: 14px; padding: 11px 14px; border-radius: 10px; font-size: 0.86rem; display: none;
    }
    .status-bar.ok {
      display: block;
      background: rgba(16, 185, 129, 0.14);
      border: 1px solid rgba(16, 185, 129, 0.4);
      color: #6ee7b7;
    }
    .status-bar.err {
      display: block;
      background: rgba(244, 63, 94, 0.14);
      border: 1px solid rgba(244, 63, 94, 0.4);
      color: #fda4af;
    }
    table { width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 0.82rem; }
    th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; }
    .empty-state {
      color: var(--muted); font-size: 0.86rem; text-align: center; padding: 26px 10px;
    }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Batch Product Photo Studio</h1>
        <p class="subtitle">
          EXIF normalization, smart e-commerce resize, alpha watermarks &amp; ZIP manifest export
        </p>
      </div>
      <span class="badge">photo-batch v"""
    + __version__
    + """</span>
    </header>

    <form id="studioForm" class="grid">
      <div class="card">
        <h2>1. Source Photos &amp; Preset</h2>
        <div id="dropzone" class="dropzone">
          <strong>Drop product photos here or click to select</strong>
          <p>Supports JPG, PNG, WebP, BMP, TIFF</p>
          <input
            id="fileInput" type="file" name="files" multiple
            accept=".jpg,.jpeg,.png,.webp,.bmp,.tiff,.tif" hidden
          />
        </div>
        <div id="fileList" class="file-list"></div>

        <h2 style="margin-top:20px;">2. Resize Preset or Custom Dimensions</h2>
        <div id="presetsGrid" class="presets-grid"></div>
        <input type="hidden" id="presetInput" name="preset" value="square-1080" />

        <div class="form-row-3">
          <div>
            <label for="width">Custom Width (px)</label>
            <input id="width" name="width" type="number" min="1" placeholder="Preset default" />
          </div>
          <div>
            <label for="height">Custom Height (px)</label>
            <input id="height" name="height" type="number" min="1" placeholder="Preset default" />
          </div>
          <div>
            <label for="fit">Fit Strategy</label>
            <select id="fit" name="fit">
              <option value="">Preset default</option>
              <option value="pad">Pad (canvas)</option>
              <option value="contain">Contain (fit)</option>
              <option value="cover">Cover (crop)</option>
            </select>
          </div>
        </div>

        <div class="form-row-3">
          <div>
            <label for="background">Background Color</label>
            <input id="background" name="background" type="text" value="#ffffff" />
          </div>
          <div>
            <label for="output_format">Output Format</label>
            <select id="output_format" name="output_format">
              <option value="jpg">JPG</option>
              <option value="webp">WebP</option>
              <option value="png">PNG</option>
            </select>
          </div>
          <div>
            <label for="quality">Quality (1-100)</label>
            <input
              id="quality" name="quality" type="number" min="1" max="100"
              placeholder="Preset default"
            />
          </div>
        </div>
      </div>

      <div class="card">
        <h2>3. Watermark, Naming &amp; Export</h2>
        <div class="form-row">
          <div>
            <label for="watermark_text">Text Watermark</label>
            <input
              id="watermark_text" name="watermark_text" type="text"
              placeholder="e.g. © Studio Brand"
            />
          </div>
          <div>
            <label for="watermark_logo">PNG Logo Watermark (optional)</label>
            <input id="watermark_logo" name="watermark_logo" type="file" accept=".png,.webp" />
          </div>
        </div>

        <div class="form-row">
          <div>
            <label for="position">Watermark Position</label>
            <select id="position" name="position">
              <option value="bottom-right">Bottom Right</option>
              <option value="bottom-left">Bottom Left</option>
              <option value="top-right">Top Right</option>
              <option value="top-left">Top Left</option>
              <option value="center">Center</option>
              <option value="tiled">Tiled Diagonal</option>
            </select>
          </div>
          <div>
            <label for="opacity">Opacity: <span id="opacityVal">0.35</span></label>
            <input
              id="opacity" name="opacity" type="range" min="0" max="1" step="0.05" value="0.35"
            />
          </div>
        </div>

        <div class="form-row">
          <div>
            <label for="prefix">Filename Prefix</label>
            <input id="prefix" name="prefix" type="text" value="product" />
          </div>
          <div class="checkbox-row" style="padding-top: 22px;">
            <input id="strip_exif" name="strip_exif" type="checkbox" value="true" />
            <label for="strip_exif" style="margin:0;">Strip all EXIF metadata</label>
          </div>
        </div>

        <button id="submitBtn" type="submit" class="primary-btn">Process &amp; Download ZIP</button>
        <div id="statusBar" class="status-bar"></div>

        <h2 style="margin-top:22px;">Batch Manifest Preview</h2>
        <div id="manifestBox" class="empty-state">
          Upload images and click Process to view the manifest report.
        </div>
      </div>
    </form>
  </div>

  <script>
    const dropzone = document.getElementById("dropzone");
    const fileInput = document.getElementById("fileInput");
    const fileList = document.getElementById("fileList");
    const presetsGrid = document.getElementById("presetsGrid");
    const presetInput = document.getElementById("presetInput");
    const opacityInput = document.getElementById("opacity");
    const opacityVal = document.getElementById("opacityVal");
    const statusBar = document.getElementById("statusBar");
    const manifestBox = document.getElementById("manifestBox");
    const submitBtn = document.getElementById("submitBtn");
    let selectedFiles = [];

    opacityInput.addEventListener("input", () => { opacityVal.textContent = opacityInput.value; });

    function renderFileList() {
      fileList.innerHTML = "";
      selectedFiles.forEach((f) => {
        const pill = document.createElement("span");
        pill.className = "file-pill";
        pill.textContent = `${f.name} (${Math.round(f.size / 1024)} KB)`;
        fileList.appendChild(pill);
      });
    }

    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      selectedFiles = Array.from(e.dataTransfer.files);
      renderFileList();
    });
    fileInput.addEventListener("change", () => {
      selectedFiles = Array.from(fileInput.files);
      renderFileList();
    });

    async function loadPresets() {
      const res = await fetch("/api/presets");
      const data = await res.json();
      presetsGrid.innerHTML = "";
      const customBtn = document.createElement("button");
      customBtn.type = "button";
      customBtn.className = "preset-btn";
      customBtn.innerHTML = "<strong>Custom</strong><span>Manual dimensions</span>";
      customBtn.onclick = () => selectPreset("", customBtn);
      presetsGrid.appendChild(customBtn);

      data.presets.forEach((p, idx) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "preset-btn" + (idx === 0 ? " active" : "");
        btn.innerHTML = `<strong>${p.name}</strong><span>${p.width}x${p.height} · ${p.fit}</span>`;
        btn.onclick = () => selectPreset(p.name, btn);
        presetsGrid.appendChild(btn);
      });
    }

    function selectPreset(name, activeBtn) {
      presetInput.value = name;
      document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
      activeBtn.classList.add("active");
    }

    document.getElementById("studioForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!selectedFiles.length) {
        statusBar.className = "status-bar err";
        statusBar.textContent = "Please select at least one image first.";
        return;
      }
      submitBtn.disabled = true;
      statusBar.className = "status-bar ok";
      statusBar.textContent = `Processing ${selectedFiles.length} image(s)...`;

      const formData = new FormData(e.target);
      formData.delete("files");
      selectedFiles.forEach((f) => formData.append("files", f));
      if (!document.getElementById("strip_exif").checked) {
        formData.set("strip_exif", "false");
      }

      try {
        const res = await fetch("/api/process", { method: "POST", body: formData });
        if (!res.ok) {
          const err = await res.json();
          throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
        }
        const summaryHeader = res.headers.get("X-Batch-Summary");
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "processed_photos.zip";
        a.click();
        URL.revokeObjectURL(url);

        if (summaryHeader) {
          const summary = JSON.parse(summaryHeader);
          statusBar.className = "status-bar ok";
          statusBar.textContent =
            `Downloaded ZIP with ${summary.processed_count} processed image(s) ` +
            `(${summary.total_bytes_written.toLocaleString()} bytes).`;
          const rows = summary.reports.map((r) => `
            <tr>
              <td>${r.output_filename}</td>
              <td>${r.original_width}x${r.original_height}</td>
              <td>${r.output_width}x${r.output_height}</td>
              <td>${r.output_format.toUpperCase()}</td>
              <td>${r.bytes_written.toLocaleString()} B</td>
            </tr>`).join("");
          manifestBox.innerHTML =
            "<table><thead><tr><th>Output</th><th>Orig</th><th>New</th>" +
            "<th>Fmt</th><th>Size</th></tr></thead>" +
            `<tbody>${rows}</tbody></table>`;
        }
      } catch (err) {
        statusBar.className = "status-bar err";
        statusBar.textContent = `Error: ${err.message}`;
      } finally {
        submitBtn.disabled = false;
      }
    });

    loadPresets();
  </script>
</body>
</html>
"""
)


@app.get("/", response_class=HTMLResponse)
def studio_home() -> HTMLResponse:
    """Serve the dark-mode Batch Product Photo Studio web UI."""
    return HTMLResponse(content=STUDIO_HTML)
