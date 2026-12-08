"""Batch product photo processor package."""

from photo_batch.models import (
    BatchSummary,
    FitMode,
    OutputFormat,
    PresetSpec,
    ProcessedFileReport,
    ProcessOptions,
    WatermarkPosition,
)

__version__ = "0.1.0"

__all__ = [
    "BatchSummary",
    "FitMode",
    "OutputFormat",
    "PresetSpec",
    "ProcessOptions",
    "ProcessedFileReport",
    "WatermarkPosition",
    "__version__",
]
