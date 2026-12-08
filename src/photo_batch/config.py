"""Runtime configuration and color parsing helpers."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from dotenv import load_dotenv

from photo_batch.models import OutputFormat

NAMED_COLORS: dict[str, tuple[int, int, int, int]] = {
    "white": (255, 255, 255, 255),
    "black": (0, 0, 0, 255),
    "transparent": (0, 0, 0, 0),
    "gray": (128, 128, 128, 255),
    "grey": (128, 128, 128, 255),
    "light-gray": (243, 244, 246, 255),
    "slate": (15, 23, 42, 255),
}


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Application settings resolved from environment variables."""

    host: str = "127.0.0.1"
    port: int = 8000
    default_format: OutputFormat = "jpg"
    default_quality: int = 90
    default_prefix: str = "product"
    max_upload_files: int = 100
    max_file_mb: int = 25


def get_config() -> AppConfig:
    """Load `.env` if present and construct an `AppConfig` instance."""
    load_dotenv()

    raw_format = os.getenv("PHOTO_BATCH_DEFAULT_FORMAT", "jpg").strip().lower()
    if raw_format == "jpeg":
        raw_format = "jpg"
    default_format: OutputFormat = raw_format if raw_format in {"jpg", "png", "webp"} else "jpg"  # type: ignore[assignment]

    return AppConfig(
        host=os.getenv("PHOTO_BATCH_HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=int(os.getenv("PHOTO_BATCH_PORT", "8000")),
        default_format=default_format,
        default_quality=max(1, min(100, int(os.getenv("PHOTO_BATCH_DEFAULT_QUALITY", "90")))),
        default_prefix=os.getenv("PHOTO_BATCH_DEFAULT_PREFIX", "product").strip() or "product",
        max_upload_files=max(1, int(os.getenv("PHOTO_BATCH_MAX_UPLOAD_FILES", "100"))),
        max_file_mb=max(1, int(os.getenv("PHOTO_BATCH_MAX_FILE_MB", "25"))),
    )


def parse_background_color(value: str | None) -> tuple[int, int, int, int]:
    """Parse hex, rgb()/rgba(), named, or comma-separated colors into an RGBA tuple."""
    if value is None or not value.strip():
        return (255, 255, 255, 255)

    cleaned = value.strip().lower()
    if cleaned in NAMED_COLORS:
        return NAMED_COLORS[cleaned]

    if cleaned.startswith("#"):
        hex_part = cleaned[1:]
        if len(hex_part) == 3:
            r, g, b = (int(ch * 2, 16) for ch in hex_part)
            return (r, g, b, 255)
        if len(hex_part) == 6:
            r = int(hex_part[0:2], 16)
            g = int(hex_part[2:4], 16)
            b = int(hex_part[4:6], 16)
            return (r, g, b, 255)
        if len(hex_part) == 8:
            r = int(hex_part[0:2], 16)
            g = int(hex_part[2:4], 16)
            b = int(hex_part[4:6], 16)
            a = int(hex_part[6:8], 16)
            return (r, g, b, a)
        raise ValueError(f"Invalid hex color: {value!r}")

    func_match = re.fullmatch(r"rgba?\(\s*([^)]+)\s*\)", cleaned)
    raw_numbers = func_match.group(1) if func_match else cleaned
    parts = [p.strip() for p in raw_numbers.split(",")]
    if len(parts) not in {3, 4}:
        raise ValueError(f"Unsupported background color format: {value!r}")

    rgb = [int(parts[i]) for i in range(3)]
    if len(parts) == 4:
        alpha_raw = float(parts[3])
        alpha = (
            round(alpha_raw * 255)
            if 0.0 <= alpha_raw <= 1.0 and "." in parts[3]
            else int(alpha_raw)
        )
    else:
        alpha = 255

    rgba = (rgb[0], rgb[1], rgb[2], alpha)
    if any(not 0 <= c <= 255 for c in rgba):
        raise ValueError(f"Color channel out of range (0-255): {value!r}")
    return rgba
