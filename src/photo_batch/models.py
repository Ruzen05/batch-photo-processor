"""Typed domain models for batch photo processing."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

FitMode = Literal["contain", "cover", "pad"]
WatermarkPosition = Literal[
    "bottom-right",
    "bottom-left",
    "top-right",
    "top-left",
    "center",
    "tiled",
]
OutputFormat = Literal["jpg", "png", "webp"]

VALID_FIT_MODES: frozenset[str] = frozenset({"contain", "cover", "pad"})
VALID_WATERMARK_POSITIONS: frozenset[str] = frozenset(
    {"bottom-right", "bottom-left", "top-right", "top-left", "center", "tiled"}
)
VALID_OUTPUT_FORMATS: frozenset[str] = frozenset({"jpg", "png", "webp"})


@dataclass(frozen=True, slots=True)
class PresetSpec:
    """Definition of a built-in e-commerce resize preset."""

    name: str
    width: int
    height: int
    fit: FitMode
    quality: int
    description: str
    recommended_format: OutputFormat = "jpg"

    def to_dict(self) -> dict[str, Any]:
        """Serialize preset specification to a JSON-friendly dict."""
        return asdict(self)


@dataclass(slots=True)
class ProcessOptions:
    """Configuration options controlling a batch image processing run."""

    preset: str | None = None
    width: int | None = None
    height: int | None = None
    fit: FitMode | None = None
    background: tuple[int, int, int, int] = (255, 255, 255, 255)
    watermark_text: str | None = None
    watermark_logo: Path | None = None
    watermark_position: WatermarkPosition = "bottom-right"
    watermark_opacity: float = 0.35
    watermark_scale: float = 0.18
    prefix: str = "product"
    pattern: str = "{prefix}_{slug}_{index:03d}_{width}x{height}.{ext}"
    output_format: OutputFormat = "jpg"
    quality: int | None = None
    strip_exif: bool = False
    dry_run: bool = False
    recursive: bool = False

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Validate option ranges and normalize background tuple."""
        if self.fit is not None and self.fit not in VALID_FIT_MODES:
            raise ValueError(
                f"Invalid fit mode {self.fit!r}. Expected one of {sorted(VALID_FIT_MODES)}."
            )
        if self.watermark_position not in VALID_WATERMARK_POSITIONS:
            raise ValueError(
                f"Invalid watermark position {self.watermark_position!r}. "
                f"Expected one of {sorted(VALID_WATERMARK_POSITIONS)}."
            )
        fmt = self.output_format.lower()
        if fmt == "jpeg":
            fmt = "jpg"
        if fmt not in VALID_OUTPUT_FORMATS:
            raise ValueError(
                f"Invalid output format {self.output_format!r}. "
                f"Expected one of {sorted(VALID_OUTPUT_FORMATS)}."
            )
        self.output_format = fmt  # type: ignore[assignment]

        if self.width is not None and self.width <= 0:
            raise ValueError("width must be a positive integer")
        if self.height is not None and self.height <= 0:
            raise ValueError("height must be a positive integer")
        if not 0.0 <= self.watermark_opacity <= 1.0:
            raise ValueError("watermark_opacity must be between 0.0 and 1.0")
        if not 0.0 < self.watermark_scale <= 1.0:
            raise ValueError("watermark_scale must be in (0.0, 1.0]")
        if self.quality is not None and not 1 <= self.quality <= 100:
            raise ValueError("quality must be between 1 and 100")

        bg = tuple(int(c) for c in self.background)
        if len(bg) == 3:
            bg = (bg[0], bg[1], bg[2], 255)
        if len(bg) != 4 or any(not 0 <= c <= 255 for c in bg):
            raise ValueError("background must be an RGB or RGBA tuple with values 0-255")
        self.background = bg  # type: ignore[assignment]


@dataclass(slots=True)
class ProcessedFileReport:
    """Result record for a single image in a batch run."""

    source_path: str
    output_path: str
    output_filename: str
    original_width: int
    original_height: int
    output_width: int
    output_height: int
    output_format: str
    bytes_written: int
    exif_oriented: bool
    exif_stripped: bool
    watermarked: bool
    status: Literal["processed", "dry-run", "failed"] = "processed"
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize report to a JSON-friendly dictionary."""
        return asdict(self)


@dataclass(slots=True)
class BatchSummary:
    """Aggregate summary of a completed or dry-run batch job."""

    total_discovered: int
    processed_count: int
    skipped_count: int
    failed_count: int
    total_bytes_written: int
    dry_run: bool
    out_dir: str
    manifest_path: str | None
    reports: list[ProcessedFileReport] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize batch summary and nested reports to a dictionary."""
        return {
            "total_discovered": self.total_discovered,
            "processed_count": self.processed_count,
            "skipped_count": self.skipped_count,
            "failed_count": self.failed_count,
            "total_bytes_written": self.total_bytes_written,
            "dry_run": self.dry_run,
            "out_dir": self.out_dir,
            "manifest_path": self.manifest_path,
            "reports": [r.to_dict() for r in self.reports],
            "errors": self.errors,
        }
