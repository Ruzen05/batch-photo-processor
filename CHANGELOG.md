# Changelog

All notable changes to this project will be documented in this file.

## [0.1.0] - 2026-12-08

### Added
- Initial release of `batch-photo-processor` (`photo_batch`).
- Typed domain models (`ProcessOptions`, `PresetSpec`, `ProcessedFileReport`, `BatchSummary`) and `.env`-backed runtime config.
- Built-in e-commerce resize presets (`square-1080`, `shopify-2048`, `amazon-2000`, `etsy-1500`, `thumb-600`) and custom `contain`/`cover`/`pad` sizing.
- Safe folder scanning with `safe_resolve_within`, EXIF orientation normalization, optional EXIF stripping, text & PNG logo watermarks (including `tiled` diagonal), format conversion (`jpg`, `png`, `webp`), collision-safe renaming, `--dry-run`, and `manifest.json` reporting.
- Typer + Rich CLI (`process`, `presets`, `serve`) and `python -m photo_batch`.
- FastAPI dark-mode Batch Product Photo Studio with `.zip` + `X-Batch-Summary` export.
- Unit and integration tests, Dockerfile, and GitHub Actions CI for Python 3.11 and 3.12.
