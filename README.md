# Batch Product Photo Processor (`photo_batch`)

[![CI](https://img.shields.io/github/actions/workflow/status/Ruzen05/batch-photo-processor/ci.yml?branch=main&label=CI)](.github/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://docs.astral.sh/ruff/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Production-grade CLI and dark-mode FastAPI studio for automating e-commerce product photography workflows: EXIF orientation normalization, marketplace resize presets, alpha-blended text and PNG logo watermarks, pattern-based batch renaming, and JSON manifest reporting.

## Processing Pipeline

```mermaid
flowchart LR
    A["Input Photos (.jpg, .png, .webp, .bmp, .tiff)"] --> B["EXIF Transpose & Smart Resize (contain / cover / pad)"]
    B --> C["Alpha Watermark (Text or PNG Logo · 6 Positions / Tiled)"]
    C --> D["Safe Rename, Format Export & manifest.json"]
```

## Features

- **E-Commerce Presets & Custom Resize**: Built-in `square-1080`, `shopify-2048`, `amazon-2000`, `etsy-1500`, and `thumb-600` presets, plus custom `--width`, `--height`, and `--fit` (`contain`, `cover`, `pad` with configurable RGB/RGBA background).
- **EXIF Normalization & Privacy**: Automatically transposes camera orientation (`ImageOps.exif_transpose`), updates orientation tags, or strips all EXIF metadata with `--strip-exif`.
- **Flexible Alpha Watermarking**: Apply crisp text watermarks or transparent PNG logos at `bottom-right`, `bottom-left`, `top-right`, `top-left`, `center`, or `tiled` diagonal grids with configurable opacity (`0.0–1.0`).
- **Safe Batch Renaming & Manifests**: Format outputs using `{prefix}_{slug}_{index:03d}_{width}x{height}.{ext}`, automatic filename sanitization, collision deduplication, `--dry-run` simulation, and structured `manifest.json` reports.
- **Path-Traversal Hardening**: Directory scanning and file output enforce `safe_resolve_within` boundary checks.
- **CLI + Dark-Mode Studio UI**: Rich-powered Typer CLI (`photo-batch`) and FastAPI web studio (`GET /`) returning `.zip` archives with `X-Batch-Summary` headers.

## Built-in E-Commerce Presets

| Preset | Dimensions | Fit Mode | Quality | Recommended Format | Description |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `square-1080` | `1080x1080` | `pad` | `90` | `jpg` | Universal 1:1 square product card for social & catalogs |
| `shopify-2048` | `2048x2048` | `pad` | `92` | `jpg` | Shopify high-resolution zoomable product square |
| `amazon-2000` | `2000x2000` | `pad` | `92` | `jpg` | Amazon zoom-ready main product listing canvas |
| `etsy-1500` | `1500x1500` | `contain` | `90` | `jpg` | Etsy crisp gallery image preserving aspect ratio |
| `thumb-600` | `600x600` | `cover` | `85` | `webp` | Storefront grid thumbnail with centered crop |

## Quick Start

### Installation

```bash
uv sync --python 3.12
```

Or run via `python -m photo_batch`:

```bash
uv run python -m photo_batch presets
```

### CLI Usage

List built-in presets:

```bash
uv run photo-batch presets
```

Process a product folder with a preset, tiled text watermark, and EXIF stripping:

```bash
uv run photo-batch process ./raw_photos \
  --out-dir ./ready_photos \
  --preset shopify-2048 \
  --watermark-text "© Studio Brand" \
  --position tiled \
  --opacity 0.25 \
  --prefix spring26 \
  --format webp \
  --strip-exif
```

Run a dry-run preview without writing files:

```bash
uv run photo-batch process ./raw_photos --preset square-1080 --dry-run
```

Apply a custom padded resize with a PNG logo watermark:

```bash
uv run photo-batch process ./raw_photos \
  --width 1200 --height 1200 --fit pad --background "#f8fafc" \
  --watermark-logo ./brand-logo.png --position bottom-right --opacity 0.45
```

### Web Studio (`FastAPI`)

Launch the dark-mode Batch Product Photo Studio:

```bash
uv run photo-batch serve --host 127.0.0.1 --port 8000
```

Endpoints:
- `GET /` — Interactive dark-mode studio UI (drag & drop upload, preset cards, watermark & format controls, live manifest preview, automatic `.zip` download).
- `GET /api/presets` — JSON catalog of built-in presets.
- `POST /api/process` — Multipart upload endpoint returning `processed_photos.zip` (images + `manifest.json`) alongside `X-Batch-Summary`, `X-Processed-Count`, and `X-Failed-Count` headers.
- `GET /health` — Service health probe.

## Docker

Build and run the containerized studio:

```bash
docker build -t batch-photo-processor .
docker run --rm -p 8000:8000 batch-photo-processor
```

## Development & CI

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
```

GitHub Actions (`.github/workflows/ci.yml`) runs Ruff linting, formatting checks, and `pytest` across Python `3.11` and `3.12`.

## License

MIT License — Copyright (c) 2026 [Ruzen05](LICENSE).
