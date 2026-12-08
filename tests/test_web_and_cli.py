"""Integration tests for FastAPI studio endpoints and Typer CLI commands."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from typer.testing import CliRunner

from photo_batch.cli import app as cli_app
from photo_batch.web import app as web_app

client = TestClient(web_app)
runner = CliRunner()


def _png_bytes(
    size: tuple[int, int] = (240, 160), color: tuple[int, int, int, int] = (50, 90, 200, 255)
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, format="PNG")
    return buf.getvalue()


def test_health_home_and_presets_endpoints() -> None:
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json()["status"] == "ok"

    home_res = client.get("/")
    assert home_res.status_code == 200
    assert "Batch Product Photo Studio" in home_res.text

    presets_res = client.get("/api/presets")
    assert presets_res.status_code == 200
    preset_names = [p["name"] for p in presets_res.json()["presets"]]
    assert "square-1080" in preset_names
    assert "thumb-600" in preset_names


def test_api_process_returns_zip_and_manifest() -> None:
    img1 = _png_bytes((300, 180), (10, 140, 90, 255))
    img2 = _png_bytes((180, 300), (200, 70, 50, 255))
    logo = _png_bytes((60, 30), (255, 255, 255, 180))

    res = client.post(
        "/api/process",
        files=[
            ("files", ("Blue Sneaker.png", img1, "image/png")),
            ("files", ("Red Bag.png", img2, "image/png")),
            ("watermark_logo", ("brand.png", logo, "image/png")),
        ],
        data={
            "preset": "thumb-600",
            "watermark_text": "STUDIO",
            "position": "tiled",
            "opacity": "0.3",
            "prefix": "catalog",
            "output_format": "webp",
            "strip_exif": "true",
        },
    )

    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    assert res.headers["x-processed-count"] == "2"
    assert res.headers["x-failed-count"] == "0"

    header_summary = json.loads(res.headers["x-batch-summary"])
    assert header_summary["processed_count"] == 2

    with zipfile.ZipFile(io.BytesIO(res.content), mode="r") as zf:
        names = zf.namelist()
        assert "manifest.json" in names
        image_entries = [n for n in names if n != "manifest.json"]
        assert len(image_entries) == 2

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["processed_count"] == 2
        for entry_name in image_entries:
            assert entry_name.startswith("catalog_")
            assert entry_name.endswith("_600x600.webp")
            with Image.open(io.BytesIO(zf.read(entry_name))) as out_im:
                assert out_im.size == (600, 600)
                assert out_im.format == "WEBP"


def test_api_process_rejects_invalid_fit_and_unsupported_files() -> None:
    bad_fit = client.post(
        "/api/process",
        files=[("files", ("item.png", _png_bytes(), "image/png"))],
        data={"fit": "stretch"},
    )
    assert bad_fit.status_code == 422

    bad_ext = client.post(
        "/api/process",
        files=[("files", ("notes.txt", b"not an image", "text/plain"))],
    )
    assert bad_ext.status_code == 400


def test_cli_presets_and_process(tmp_path: Path) -> None:
    presets_result = runner.invoke(cli_app, ["presets"])
    assert presets_result.exit_code == 0
    for name in ("square-1080", "shopify-2048", "amazon-2000", "etsy-1500", "thumb-600"):
        assert name in presets_result.output

    in_dir = tmp_path / "photos"
    in_dir.mkdir()
    Image.new("RGB", (500, 250), (30, 120, 210)).save(in_dir / "Hero Lamp.jpg", format="JPEG")

    dry_out = tmp_path / "dry"
    dry_res = runner.invoke(
        cli_app,
        [
            "process",
            str(in_dir),
            "--out-dir",
            str(dry_out),
            "--preset",
            "etsy-1500",
            "--dry-run",
        ],
    )
    assert dry_res.exit_code == 0
    assert not dry_out.exists()

    out_dir = tmp_path / "out"
    proc_res = runner.invoke(
        cli_app,
        [
            "process",
            str(in_dir),
            "--out-dir",
            str(out_dir),
            "--width",
            "300",
            "--height",
            "300",
            "--fit",
            "pad",
            "--watermark-text",
            "ACME",
            "--position",
            "bottom-right",
            "--opacity",
            "0.4",
            "--prefix",
            "drop",
            "--format",
            "png",
            "--strip-exif",
        ],
    )
    assert proc_res.exit_code == 0
    assert (out_dir / "manifest.json").exists()
    outputs = list(out_dir.glob("*.png"))
    assert len(outputs) == 1
    assert outputs[0].name == "drop_hero-lamp_001_300x300.png"
