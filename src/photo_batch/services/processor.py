"""Core image processing pipeline: safe scanning, EXIF, resize, watermark, export."""

from __future__ import annotations

import io
import json
import math
import re
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from photo_batch.models import (
    BatchSummary,
    FitMode,
    OutputFormat,
    ProcessedFileReport,
    ProcessOptions,
    WatermarkPosition,
)
from photo_batch.services.presets import resolve_resize_target

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"}
)

ORIENTATION_EXIF_TAG = 274

PILLOW_FORMAT_MAP: dict[OutputFormat, str] = {
    "jpg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
}


class PathTraversalError(ValueError):
    """Raised when a candidate path escapes its allowed base directory."""


def safe_resolve_within(base_dir: Path, target: Path | str) -> Path:
    """Resolve `target` within `base_dir`, raising `PathTraversalError` on escape."""
    raw_str = str(target)
    if "\x00" in raw_str:
        raise PathTraversalError("Path contains null byte")

    resolved_base = base_dir.resolve()
    target_path = Path(target)
    candidate = (
        target_path.resolve()
        if target_path.is_absolute()
        else (resolved_base / target_path).resolve()
    )

    if not candidate.is_relative_to(resolved_base):
        raise PathTraversalError(f"Path {target!r} escapes base directory {base_dir!r}")
    return candidate


def slugify(text: str, fallback: str = "image") -> str:
    """Convert arbitrary text into a lowercase ASCII filename-safe slug."""
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-")
    return cleaned or fallback


def sanitize_filename(filename: str, fallback: str = "image.jpg") -> str:
    """Strip directory components and unsafe characters from a generated filename."""
    leaf = Path(filename.replace("\\", "/")).name
    leaf = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", leaf).strip(" .")
    if not leaf or leaf in {".", ".."}:
        return fallback
    return leaf


def discover_images(
    input_dir: Path,
    *,
    recursive: bool = False,
    exclude_dir: Path | None = None,
) -> list[Path]:
    """Safely discover supported image files inside `input_dir`."""
    resolved_input = input_dir.resolve()
    if not resolved_input.exists() or not resolved_input.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    resolved_exclude = exclude_dir.resolve() if exclude_dir is not None else None
    iterator = resolved_input.rglob("*") if recursive else resolved_input.iterdir()
    discovered: list[Path] = []

    for entry in sorted(iterator, key=lambda p: str(p).lower()):
        safe_entry = safe_resolve_within(resolved_input, entry)
        if resolved_exclude is not None and safe_entry.is_relative_to(resolved_exclude):
            continue
        if safe_entry.is_file() and safe_entry.suffix.lower() in SUPPORTED_EXTENSIONS:
            discovered.append(safe_entry)

    return discovered


def build_output_filename(
    *,
    source_name: str,
    index: int,
    width: int,
    height: int,
    options: ProcessOptions,
    used_names: set[str],
    out_dir: Path | None = None,
) -> str:
    """Generate a collision-free output filename from `options.pattern`."""
    stem = Path(source_name).stem
    safe_prefix = slugify(options.prefix, fallback="product")
    safe_slug = slugify(stem, fallback="image")
    ext = options.output_format

    try:
        rendered = options.pattern.format(
            prefix=safe_prefix,
            slug=safe_slug,
            index=index,
            width=width,
            height=height,
            ext=ext,
        )
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Invalid filename pattern {options.pattern!r}: {exc}") from exc

    candidate = sanitize_filename(rendered, fallback=f"{safe_prefix}_{safe_slug}_{index:03d}.{ext}")
    if not candidate.lower().endswith(f".{ext}"):
        candidate = f"{Path(candidate).stem}.{ext}"

    return _dedupe_filename(candidate, used_names=used_names, out_dir=out_dir)


def _dedupe_filename(candidate: str, *, used_names: set[str], out_dir: Path | None) -> str:
    stem = Path(candidate).stem
    suffix = Path(candidate).suffix
    attempt = candidate
    counter = 1

    while attempt.lower() in used_names or (out_dir is not None and (out_dir / attempt).exists()):
        attempt = f"{stem}_{counter}{suffix}"
        counter += 1

    used_names.add(attempt.lower())
    return attempt


def _resize_image(
    image: Image.Image,
    target_w: int,
    target_h: int,
    fit: FitMode,
    background: tuple[int, int, int, int],
) -> Image.Image:
    if fit == "contain":
        return ImageOps.contain(image, (target_w, target_h), method=Image.Resampling.LANCZOS)

    if fit == "cover":
        return ImageOps.fit(
            image,
            (target_w, target_h),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )

    # fit == "pad"
    fitted = ImageOps.contain(image, (target_w, target_h), method=Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target_w, target_h), background)
    fitted_rgba = fitted.convert("RGBA")
    offset_x = (target_w - fitted_rgba.width) // 2
    offset_y = (target_h - fitted_rgba.height) // 2
    canvas.paste(fitted_rgba, (offset_x, offset_y), fitted_rgba)
    return canvas


def _load_watermark_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _create_text_stamp(
    text: str, image_w: int, image_h: int, opacity: float, tiled: bool
) -> Image.Image:
    base_dim = min(image_w, image_h)
    scale_factor = 0.036 if tiled else 0.045
    font_size = max(14, round(base_dim * scale_factor))
    font = _load_watermark_font(font_size)

    probe = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    draw = ImageDraw.Draw(probe)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = max(1, bbox[2] - bbox[0])
    text_h = max(1, bbox[3] - bbox[1])
    pad = max(4, font_size // 4)

    stamp = Image.new("RGBA", (text_w + pad * 2, text_h + pad * 2), (0, 0, 0, 0))
    stamp_draw = ImageDraw.Draw(stamp)
    fg_alpha = max(0, min(255, round(255 * opacity)))
    shadow_alpha = max(0, min(255, round(150 * opacity)))

    pos = (pad - bbox[0], pad - bbox[1])
    shadow_offset = max(1, font_size // 18)
    stamp_draw.text(
        (pos[0] + shadow_offset, pos[1] + shadow_offset),
        text,
        font=font,
        fill=(0, 0, 0, shadow_alpha),
    )
    stamp_draw.text(pos, text, font=font, fill=(255, 255, 255, fg_alpha))
    return stamp


def _create_logo_stamp(
    logo: Image.Image,
    image_w: int,
    image_h: int,
    scale: float,
    opacity: float,
    tiled: bool,
) -> Image.Image:
    rgba_logo = logo.convert("RGBA")
    effective_scale = min(scale, 0.16) if tiled else scale
    target_w = max(16, round(image_w * effective_scale))
    aspect = rgba_logo.height / max(1, rgba_logo.width)
    target_h = max(16, round(target_w * aspect))

    max_h = max(16, round(image_h * 0.45))
    if target_h > max_h:
        target_h = max_h
        target_w = max(16, round(target_h / max(aspect, 1e-6)))

    resized = rgba_logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
    if opacity < 1.0:
        alpha = resized.getchannel("A")
        scaled_alpha = alpha.point(lambda p: round(p * opacity))
        resized.putalpha(scaled_alpha)
    return resized


def _compute_anchor(
    canvas_w: int,
    canvas_h: int,
    stamp_w: int,
    stamp_h: int,
    position: WatermarkPosition,
) -> tuple[int, int]:
    margin = max(12, round(min(canvas_w, canvas_h) * 0.03))
    if position == "bottom-right":
        return (max(0, canvas_w - stamp_w - margin), max(0, canvas_h - stamp_h - margin))
    if position == "bottom-left":
        return (margin, max(0, canvas_h - stamp_h - margin))
    if position == "top-right":
        return (max(0, canvas_w - stamp_w - margin), margin)
    if position == "top-left":
        return (margin, margin)
    return ((canvas_w - stamp_w) // 2, (canvas_h - stamp_h) // 2)


def _apply_stamp_to_image(
    base: Image.Image,
    stamp: Image.Image,
    position: WatermarkPosition,
) -> Image.Image:
    base_rgba = base.convert("RGBA")
    canvas_w, canvas_h = base_rgba.size

    if position == "tiled":
        diag = math.ceil(math.hypot(canvas_w, canvas_h)) + max(stamp.width, stamp.height) * 2
        grid = Image.new("RGBA", (diag, diag), (0, 0, 0, 0))
        step_x = max(stamp.width + 48, round(stamp.width * 1.6))
        step_y = max(stamp.height + 48, round(stamp.height * 2.2))

        for row_idx, y in enumerate(range(0, diag, step_y)):
            row_offset = (step_x // 2) if (row_idx % 2 == 1) else 0
            for x in range(-row_offset, diag, step_x):
                grid.paste(stamp, (x, y), stamp)

        rotated = grid.rotate(30, resample=Image.Resampling.BICUBIC)
        crop_x = (rotated.width - canvas_w) // 2
        crop_y = (rotated.height - canvas_h) // 2
        cropped = rotated.crop((crop_x, crop_y, crop_x + canvas_w, crop_y + canvas_h))
        return Image.alpha_composite(base_rgba, cropped)

    overlay = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    x, y = _compute_anchor(canvas_w, canvas_h, stamp.width, stamp.height, position)
    overlay.paste(stamp, (x, y), stamp)
    return Image.alpha_composite(base_rgba, overlay)


def _apply_watermarks(
    image: Image.Image,
    options: ProcessOptions,
    logo_image: Image.Image | None,
) -> tuple[Image.Image, bool]:
    has_text = bool(options.watermark_text and options.watermark_text.strip())
    has_logo = logo_image is not None
    if not has_text and not has_logo:
        return image, False

    tiled = options.watermark_position == "tiled"
    working = image

    if has_logo and logo_image is not None:
        logo_stamp = _create_logo_stamp(
            logo_image,
            working.width,
            working.height,
            scale=options.watermark_scale,
            opacity=options.watermark_opacity,
            tiled=tiled,
        )
        working = _apply_stamp_to_image(working, logo_stamp, options.watermark_position)

    if has_text and options.watermark_text:
        text_stamp = _create_text_stamp(
            options.watermark_text.strip(),
            working.width,
            working.height,
            opacity=options.watermark_opacity,
            tiled=tiled,
        )
        working = _apply_stamp_to_image(working, text_stamp, options.watermark_position)

    return working, True


def _prepare_output_exif(source_image: Image.Image, strip_exif: bool) -> bytes | None:
    if strip_exif:
        return None
    if "exif" not in source_image.info:
        return None
    exif = source_image.getexif()
    if not exif:
        return None
    # Pixels are already normalized via exif_transpose; reset Orientation to 1.
    if ORIENTATION_EXIF_TAG in exif:
        exif[ORIENTATION_EXIF_TAG] = 1
    return exif.tobytes()


def _encode_image(
    image: Image.Image,
    *,
    output_format: OutputFormat,
    quality: int,
    background: tuple[int, int, int, int],
    exif_bytes: bytes | None,
) -> bytes:
    buf = io.BytesIO()
    pil_format = PILLOW_FORMAT_MAP[output_format]
    save_kwargs: dict[str, object] = {}

    if exif_bytes is not None:
        save_kwargs["exif"] = exif_bytes

    if output_format == "jpg":
        if image.mode in {"RGBA", "LA", "P"}:
            rgba = image.convert("RGBA")
            flattened = Image.new("RGB", rgba.size, background[:3])
            flattened.paste(rgba, (0, 0), rgba)
            to_save = flattened
        elif image.mode != "RGB":
            to_save = image.convert("RGB")
        else:
            to_save = image
        save_kwargs.update({"quality": quality, "optimize": True, "progressive": True})
    elif output_format == "png":
        to_save = image if image.mode in {"RGBA", "RGB", "L", "LA"} else image.convert("RGBA")
        save_kwargs.update({"optimize": True})
    else:
        to_save = image if image.mode in {"RGBA", "RGB"} else image.convert("RGBA")
        save_kwargs.update({"quality": quality, "method": 4})

    to_save.save(buf, format=pil_format, **save_kwargs)
    return buf.getvalue()


def process_single_image(
    source_image: Image.Image,
    *,
    source_label: str,
    index: int,
    options: ProcessOptions,
    used_names: set[str],
    out_dir: Path | None = None,
    logo_image: Image.Image | None = None,
) -> tuple[bytes, ProcessedFileReport]:
    """Process one PIL image according to `options` and return `(encoded_bytes, report)`."""
    source_exif = source_image.getexif()
    orientation = source_exif.get(ORIENTATION_EXIF_TAG, 1) if source_exif else 1
    exif_oriented = orientation != 1

    normalized = ImageOps.exif_transpose(source_image)
    orig_w, orig_h = normalized.size

    target_w, target_h, fit_mode, quality = resolve_resize_target(options, orig_w, orig_h)
    resized = _resize_image(normalized, target_w, target_h, fit_mode, options.background)
    watermarked_img, watermarked = _apply_watermarks(resized, options, logo_image)

    out_w, out_h = watermarked_img.size
    output_filename = build_output_filename(
        source_name=source_label,
        index=index,
        width=out_w,
        height=out_h,
        options=options,
        used_names=used_names,
        out_dir=out_dir,
    )

    exif_bytes = _prepare_output_exif(source_image, options.strip_exif)
    encoded = _encode_image(
        watermarked_img,
        output_format=options.output_format,
        quality=quality,
        background=options.background,
        exif_bytes=exif_bytes,
    )

    output_path = str((out_dir / output_filename) if out_dir is not None else Path(output_filename))
    report = ProcessedFileReport(
        source_path=source_label,
        output_path=output_path,
        output_filename=output_filename,
        original_width=orig_w,
        original_height=orig_h,
        output_width=out_w,
        output_height=out_h,
        output_format=options.output_format,
        bytes_written=0 if options.dry_run else len(encoded),
        exif_oriented=exif_oriented,
        exif_stripped=options.strip_exif,
        watermarked=watermarked,
        status="dry-run" if options.dry_run else "processed",
    )
    return encoded, report


def _load_logo_from_options(options: ProcessOptions) -> Image.Image | None:
    if options.watermark_logo is None:
        return None
    logo_path = Path(options.watermark_logo)
    if not logo_path.exists() or not logo_path.is_file():
        raise FileNotFoundError(f"Watermark logo not found: {logo_path}")
    with Image.open(logo_path) as logo_img:
        return logo_img.convert("RGBA")


def process_batch(
    input_dir: Path,
    out_dir: Path | None,
    options: ProcessOptions,
    *,
    on_progress: Callable[[ProcessedFileReport], None] | None = None,
) -> BatchSummary:
    """Scan `input_dir`, process all supported images, and write outputs + `manifest.json`."""
    resolved_input = input_dir.resolve()
    resolved_out = (out_dir if out_dir is not None else resolved_input / "processed").resolve()

    images = discover_images(
        resolved_input,
        recursive=options.recursive,
        exclude_dir=resolved_out,
    )
    logo_image = _load_logo_from_options(options)

    if not options.dry_run:
        resolved_out.mkdir(parents=True, exist_ok=True)

    used_names: set[str] = set()
    reports: list[ProcessedFileReport] = []
    errors: list[dict[str, str]] = []
    total_bytes = 0

    for idx, img_path in enumerate(images, start=1):
        try:
            safe_path = safe_resolve_within(resolved_input, img_path)
            with Image.open(safe_path) as src_img:
                encoded, report = process_single_image(
                    src_img,
                    source_label=str(safe_path),
                    index=idx,
                    options=options,
                    used_names=used_names,
                    out_dir=resolved_out,
                    logo_image=logo_image,
                )

            if not options.dry_run:
                target_out = safe_resolve_within(resolved_out, report.output_filename)
                target_out.write_bytes(encoded)
                total_bytes += len(encoded)

            reports.append(report)
            if on_progress is not None:
                on_progress(report)
        except Exception as exc:
            errors.append({"source_path": str(img_path), "error": str(exc)})

    manifest_path: str | None = None
    summary = BatchSummary(
        total_discovered=len(images),
        processed_count=len(reports),
        skipped_count=max(0, len(images) - len(reports) - len(errors)),
        failed_count=len(errors),
        total_bytes_written=total_bytes,
        dry_run=options.dry_run,
        out_dir=str(resolved_out),
        manifest_path=None,
        reports=reports,
        errors=errors,
    )

    if not options.dry_run:
        manifest_file = safe_resolve_within(resolved_out, "manifest.json")
        manifest_path = str(manifest_file)
        summary.manifest_path = manifest_path
        manifest_file.write_text(json.dumps(summary.to_dict(), indent=2), encoding="utf-8")

    return summary


def process_bytes_batch(
    items: Sequence[tuple[str, bytes]],
    options: ProcessOptions,
    *,
    logo_bytes: bytes | None = None,
) -> tuple[list[tuple[str, bytes]], BatchSummary]:
    """Process in-memory `(filename, bytes)` items for web/API batch workflows."""
    logo_image: Image.Image | None = None
    if logo_bytes is not None:
        with Image.open(io.BytesIO(logo_bytes)) as img:
            logo_image = img.convert("RGBA")
    elif options.watermark_logo is not None:
        logo_image = _load_logo_from_options(options)

    used_names: set[str] = set()
    outputs: list[tuple[str, bytes]] = []
    reports: list[ProcessedFileReport] = []
    errors: list[dict[str, str]] = []
    total_bytes = 0

    for idx, (raw_name, raw_bytes) in enumerate(items, start=1):
        safe_name = sanitize_filename(raw_name, fallback=f"upload_{idx}.jpg")
        ext = Path(safe_name).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            errors.append(
                {
                    "source_path": safe_name,
                    "error": f"Unsupported image extension {ext or '(none)'}",
                }
            )
            continue

        try:
            with Image.open(io.BytesIO(raw_bytes)) as src_img:
                encoded, report = process_single_image(
                    src_img,
                    source_label=safe_name,
                    index=idx,
                    options=options,
                    used_names=used_names,
                    out_dir=None,
                    logo_image=logo_image,
                )
            outputs.append((report.output_filename, encoded))
            total_bytes += len(encoded)
            reports.append(report)
        except Exception as exc:
            errors.append({"source_path": safe_name, "error": str(exc)})

    summary = BatchSummary(
        total_discovered=len(items),
        processed_count=len(reports),
        skipped_count=0,
        failed_count=len(errors),
        total_bytes_written=total_bytes,
        dry_run=options.dry_run,
        out_dir="archive.zip",
        manifest_path="manifest.json",
        reports=reports,
        errors=errors,
    )
    return outputs, summary
