"""Unit tests for the core batch photo processing service."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from photo_batch.config import parse_background_color
from photo_batch.models import ProcessOptions
from photo_batch.services.presets import get_preset, list_presets
from photo_batch.services.processor import (
    PathTraversalError,
    build_output_filename,
    process_batch,
    safe_resolve_within,
)


def _make_test_image(
    path: Path,
    size: tuple[int, int] = (400, 200),
    color: tuple[int, int, int] = (40, 120, 200),
    fmt: str = "JPEG",
    exif_orientation: int | None = None,
    artist: str | None = None,
) -> Path:
    img = Image.new("RGB", size, color)
    save_kwargs: dict[str, object] = {}
    if exif_orientation is not None or artist is not None:
        exif = Image.Exif()
        if exif_orientation is not None:
            exif[274] = exif_orientation
        if artist is not None:
            exif[315] = artist
        save_kwargs["exif"] = exif.tobytes()
    img.save(path, format=fmt, **save_kwargs)
    return path


def _make_logo_png(path: Path, size: tuple[int, int] = (120, 60)) -> Path:
    logo = Image.new("RGBA", size, (255, 64, 64, 200))
    logo.save(path, format="PNG")
    return path


def test_presets_catalog_and_lookup() -> None:
    presets = list_presets()
    names = [p.name for p in presets]
    assert names == ["square-1080", "shopify-2048", "amazon-2000", "etsy-1500", "thumb-600"]
    assert get_preset("SHOPIFY-2048").width == 2048
    with pytest.raises(ValueError, match="Unknown preset"):
        get_preset("unknown-preset")


def test_resize_contain_cover_and_pad(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    _make_test_image(in_dir / "wide.png", size=(400, 200), color=(20, 80, 180), fmt="PNG")

    # contain: fits inside 200x200 preserving 2:1 ratio -> 200x100
    out_contain = tmp_path / "contain"
    summary_contain = process_batch(
        in_dir,
        out_contain,
        ProcessOptions(width=200, height=200, fit="contain", output_format="png"),
    )
    assert summary_contain.processed_count == 1
    with Image.open(out_contain / summary_contain.reports[0].output_filename) as im:
        assert im.size == (200, 100)

    # cover: crops centered to exact 200x200
    out_cover = tmp_path / "cover"
    summary_cover = process_batch(
        in_dir,
        out_cover,
        ProcessOptions(width=200, height=200, fit="cover", output_format="png"),
    )
    with Image.open(out_cover / summary_cover.reports[0].output_filename) as im:
        assert im.size == (200, 200)

    # pad: exact 200x200 canvas with custom background color visible on top border
    out_pad = tmp_path / "pad"
    bg = parse_background_color("rgba(10, 20, 30, 255)")
    summary_pad = process_batch(
        in_dir,
        out_pad,
        ProcessOptions(width=200, height=200, fit="pad", background=bg, output_format="png"),
    )
    with Image.open(out_pad / summary_pad.reports[0].output_filename) as im:
        assert im.size == (200, 200)
        assert im.convert("RGBA").getpixel((5, 5)) == (10, 20, 30, 255)
        assert im.convert("RGBA").getpixel((100, 100)) == (20, 80, 180, 255)


def test_exif_orientation_fix_and_strip(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    # Raw 300x150 with Orientation=6 (90 CW) should transpose to 150x300
    _make_test_image(
        in_dir / "rotated.jpg",
        size=(300, 150),
        exif_orientation=6,
        artist="StudioCam",
    )

    out_keep = tmp_path / "keep"
    summary_keep = process_batch(
        in_dir,
        out_keep,
        ProcessOptions(strip_exif=False, output_format="jpg"),
    )
    rep_keep = summary_keep.reports[0]
    assert rep_keep.exif_oriented is True
    assert rep_keep.exif_stripped is False
    assert (rep_keep.original_width, rep_keep.original_height) == (150, 300)
    with Image.open(out_keep / rep_keep.output_filename) as im:
        assert im.size == (150, 300)
        exif = im.getexif()
        assert exif.get(274) == 1
        assert exif.get(315) == "StudioCam"

    out_strip = tmp_path / "strip"
    summary_strip = process_batch(
        in_dir,
        out_strip,
        ProcessOptions(strip_exif=True, output_format="jpg"),
    )
    rep_strip = summary_strip.reports[0]
    assert rep_strip.exif_stripped is True
    with Image.open(out_strip / rep_strip.output_filename) as im:
        assert im.size == (150, 300)
        assert len(im.getexif()) == 0


def test_text_logo_and_tiled_watermarks(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    _make_test_image(in_dir / "item.png", size=(320, 320), color=(30, 30, 30), fmt="PNG")
    logo_path = _make_logo_png(tmp_path / "logo.png")

    # Baseline without watermark
    out_plain = tmp_path / "plain"
    res_plain = process_batch(
        in_dir,
        out_plain,
        ProcessOptions(width=320, height=320, fit="cover", output_format="png"),
    )
    plain_img = Image.open(out_plain / res_plain.reports[0].output_filename).convert("RGB")

    # Text watermark
    out_text = tmp_path / "text"
    res_text = process_batch(
        in_dir,
        out_text,
        ProcessOptions(
            width=320,
            height=320,
            fit="cover",
            watermark_text="ACME STUDIO",
            watermark_position="bottom-right",
            watermark_opacity=0.8,
            output_format="png",
        ),
    )
    assert res_text.reports[0].watermarked is True
    text_img = Image.open(out_text / res_text.reports[0].output_filename).convert("RGB")
    assert ImageChops.difference(plain_img, text_img).getbbox() is not None

    # PNG logo watermark
    out_logo = tmp_path / "logo"
    res_logo = process_batch(
        in_dir,
        out_logo,
        ProcessOptions(
            width=320,
            height=320,
            fit="cover",
            watermark_logo=logo_path,
            watermark_position="top-left",
            watermark_opacity=0.6,
            output_format="png",
        ),
    )
    logo_img = Image.open(out_logo / res_logo.reports[0].output_filename).convert("RGB")
    assert ImageChops.difference(plain_img, logo_img).getbbox() is not None

    # Tiled diagonal text watermark
    out_tiled = tmp_path / "tiled"
    res_tiled = process_batch(
        in_dir,
        out_tiled,
        ProcessOptions(
            width=320,
            height=320,
            fit="cover",
            watermark_text="SAMPLE",
            watermark_position="tiled",
            watermark_opacity=0.5,
            output_format="png",
        ),
    )
    tiled_img = Image.open(out_tiled / res_tiled.reports[0].output_filename).convert("RGB")
    diff_bbox = ImageChops.difference(plain_img, tiled_img).getbbox()
    assert diff_bbox is not None
    # Tiled watermark spans widely across the canvas
    assert (diff_bbox[2] - diff_bbox[0]) > 150
    assert (diff_bbox[3] - diff_bbox[1]) > 150


def test_rename_pattern_sanitization_and_collisions(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    # Pre-existing file on disk triggers collision dedupe
    (out_dir / "shop_red-shoe_001_400x400.webp").write_bytes(b"existing")

    options = ProcessOptions(prefix="Shop!!", output_format="webp")
    used: set[str] = set()
    first = build_output_filename(
        source_name="Red Shoe (2026).jpg",
        index=1,
        width=400,
        height=400,
        options=options,
        used_names=used,
        out_dir=out_dir,
    )
    second = build_output_filename(
        source_name="Red Shoe (2026).png",
        index=1,
        width=400,
        height=400,
        options=options,
        used_names=used,
        out_dir=out_dir,
    )
    assert first == "shop_red-shoe-2026_001_400x400.webp"

    third = build_output_filename(
        source_name="Red Shoe.png",
        index=1,
        width=400,
        height=400,
        options=options,
        used_names=used,
        out_dir=out_dir,
    )
    assert second == "shop_red-shoe-2026_001_400x400_1.webp"
    assert third == "shop_red-shoe_001_400x400_1.webp"


def test_dry_run_and_manifest_behavior(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    _make_test_image(in_dir / "one.bmp", size=(100, 100), fmt="BMP")
    _make_test_image(in_dir / "two.tiff", size=(120, 80), fmt="TIFF")

    dry_out = tmp_path / "dry_out"
    dry_summary = process_batch(
        in_dir,
        dry_out,
        ProcessOptions(preset="thumb-600", output_format="webp", dry_run=True),
    )
    assert dry_summary.dry_run is True
    assert dry_summary.processed_count == 2
    assert dry_summary.total_bytes_written == 0
    assert dry_summary.manifest_path is None
    assert not dry_out.exists()

    real_out = tmp_path / "real_out"
    real_summary = process_batch(
        in_dir,
        real_out,
        ProcessOptions(preset="thumb-600", output_format="webp", dry_run=False),
    )
    assert real_summary.processed_count == 2
    assert real_summary.manifest_path is not None
    manifest_data = json.loads((real_out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest_data["processed_count"] == 2
    assert len(manifest_data["reports"]) == 2
    for rep in manifest_data["reports"]:
        assert (real_out / rep["output_filename"]).exists()


def test_safe_resolve_within_rejects_traversal(tmp_path: Path) -> None:
    base = tmp_path / "sandbox"
    base.mkdir()
    inside = base / "photo.jpg"
    inside.write_bytes(b"ok")

    assert safe_resolve_within(base, "photo.jpg") == inside.resolve()

    with pytest.raises(PathTraversalError):
        safe_resolve_within(base, "../outside.jpg")

    with pytest.raises(PathTraversalError):
        safe_resolve_within(base, tmp_path / "outside.jpg")

    with pytest.raises(PathTraversalError):
        safe_resolve_within(base, "bad\x00name.jpg")

    # Verify in-memory image bytes helper sanity via BytesIO
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), (1, 2, 3)).save(buf, format="PNG")
    assert len(buf.getvalue()) > 0
