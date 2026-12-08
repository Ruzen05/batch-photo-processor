"""Typer CLI with Rich progress and summary tables for photo_batch."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

from photo_batch import __version__
from photo_batch.config import get_config, parse_background_color
from photo_batch.models import FitMode, OutputFormat, ProcessOptions, WatermarkPosition
from photo_batch.services.presets import list_presets
from photo_batch.services.processor import PathTraversalError, discover_images, process_batch

app = typer.Typer(
    name="photo-batch",
    help="Batch product photo processor: EXIF normalization, smart resize, watermarks, and export.",
    no_args_is_help=True,
    rich_markup_mode="rich",
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"photo-batch {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", "-v", callback=_version_callback, is_eager=True, help="Show version."
        ),
    ] = False,
) -> None:
    """Batch Product Photo Processor CLI."""


@app.command()
def presets() -> None:
    """List built-in e-commerce resize presets."""
    table = Table(title="Built-in E-Commerce Photo Presets", header_style="bold cyan")
    table.add_column("Preset", style="bold green")
    table.add_column("Dimensions", justify="right")
    table.add_column("Fit", style="magenta")
    table.add_column("Quality", justify="right")
    table.add_column("Recommended", style="yellow")
    table.add_column("Description")

    for spec in list_presets():
        table.add_row(
            spec.name,
            f"{spec.width}x{spec.height}",
            spec.fit,
            str(spec.quality),
            spec.recommended_format,
            spec.description,
        )

    console.print(table)


@app.command()
def process(
    input_dir: Annotated[
        Path,
        typer.Argument(help="Directory containing source product photos."),
    ],
    out_dir: Annotated[
        Path | None,
        typer.Option(
            "--out-dir", "-o", help="Destination directory (default: <input_dir>/processed)."
        ),
    ] = None,
    preset: Annotated[
        str | None,
        typer.Option("--preset", "-p", help="Built-in preset name (see `photo-batch presets`)."),
    ] = None,
    width: Annotated[
        int | None,
        typer.Option("--width", "-W", min=1, help="Target width in pixels."),
    ] = None,
    height: Annotated[
        int | None,
        typer.Option("--height", "-H", min=1, help="Target height in pixels."),
    ] = None,
    fit: Annotated[
        FitMode | None,
        typer.Option("--fit", help="Resize strategy: contain, cover, or pad."),
    ] = None,
    background: Annotated[
        str,
        typer.Option("--background", "--bg", help="Background color for pad/JPG flattening."),
    ] = "#ffffff",
    watermark_text: Annotated[
        str | None,
        typer.Option("--watermark-text", help="Text watermark overlay."),
    ] = None,
    watermark_logo: Annotated[
        Path | None,
        typer.Option("--watermark-logo", help="Path to transparent PNG watermark logo."),
    ] = None,
    position: Annotated[
        WatermarkPosition,
        typer.Option(
            "--position",
            help=(
                "Watermark placement: bottom-right, bottom-left, "
                "top-right, top-left, center, tiled."
            ),
        ),
    ] = "bottom-right",
    opacity: Annotated[
        float,
        typer.Option("--opacity", min=0.0, max=1.0, help="Watermark opacity between 0.0 and 1.0."),
    ] = 0.35,
    prefix: Annotated[
        str | None,
        typer.Option("--prefix", help="Output filename prefix."),
    ] = None,
    pattern: Annotated[
        str,
        typer.Option(
            "--pattern",
            help="Filename template using {prefix}, {slug}, {index}, {width}, {height}, {ext}.",
        ),
    ] = "{prefix}_{slug}_{index:03d}_{width}x{height}.{ext}",
    output_format: Annotated[
        OutputFormat | None,
        typer.Option("--format", "-f", help="Output image format: jpg, png, or webp."),
    ] = None,
    quality: Annotated[
        int | None,
        typer.Option("--quality", "-q", min=1, max=100, help="Output compression quality (1-100)."),
    ] = None,
    strip_exif: Annotated[
        bool,
        typer.Option(
            "--strip-exif/--keep-exif", help="Strip all EXIF metadata from output images."
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Simulate processing without writing any output files."),
    ] = False,
    recursive: Annotated[
        bool,
        typer.Option("--recursive", "-r", help="Scan subdirectories recursively."),
    ] = False,
) -> None:
    """Batch-process product photos with EXIF fixes, resizing, watermarks, and renaming."""
    cfg = get_config()
    try:
        bg_rgba = parse_background_color(background)
        options = ProcessOptions(
            preset=preset,
            width=width,
            height=height,
            fit=fit,
            background=bg_rgba,
            watermark_text=watermark_text,
            watermark_logo=watermark_logo,
            watermark_position=position,
            watermark_opacity=opacity,
            prefix=prefix or cfg.default_prefix,
            pattern=pattern,
            output_format=output_format or cfg.default_format,
            quality=quality,
            strip_exif=strip_exif,
            dry_run=dry_run,
            recursive=recursive,
        )
        resolved_out = out_dir or (input_dir / "processed")
        discovered = discover_images(input_dir, recursive=recursive, exclude_dir=resolved_out)
    except (ValueError, FileNotFoundError, PathTraversalError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if not discovered:
        console.print(f"[yellow]No supported images found in[/yellow] {input_dir}")
        raise typer.Exit(code=0)

    mode_label = "[cyan]DRY RUN[/cyan]" if dry_run else "[green]PROCESSING[/green]"
    console.print(f"{mode_label} {len(discovered)} image(s) from [bold]{input_dir}[/bold]")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Processing photos", total=len(discovered))
        summary = process_batch(
            input_dir=input_dir,
            out_dir=resolved_out,
            options=options,
            on_progress=lambda _report: progress.advance(task_id, 1),
        )

    table = Table(title="Batch Results", header_style="bold blue")
    table.add_column("Output Filename", style="cyan")
    table.add_column("Original", justify="right")
    table.add_column("Output", justify="right")
    table.add_column("Format", justify="center")
    table.add_column("Bytes", justify="right")
    table.add_column("Status", justify="center")

    for report in summary.reports[:25]:
        table.add_row(
            report.output_filename,
            f"{report.original_width}x{report.original_height}",
            f"{report.output_width}x{report.output_height}",
            report.output_format.upper(),
            f"{report.bytes_written:,}",
            report.status,
        )

    console.print(table)
    if len(summary.reports) > 25:
        console.print(f"[dim]... and {len(summary.reports) - 25} more files.[/dim]")

    console.print(
        f"[bold green]Done:[/bold green] {summary.processed_count} processed, "
        f"{summary.failed_count} failed, {summary.total_bytes_written:,} bytes written."
    )
    if summary.manifest_path:
        console.print(f"Manifest saved to: [bold]{summary.manifest_path}[/bold]")

    if summary.failed_count > 0:
        for err in summary.errors:
            console.print(f"[red]Failed:[/red] {err['source_path']} -> {err['error']}")
        raise typer.Exit(code=2)


@app.command()
def serve(
    host: Annotated[str | None, typer.Option("--host", help="Bind address.")] = None,
    port: Annotated[int | None, typer.Option("--port", min=1, max=65535, help="Port.")] = None,
    reload: Annotated[bool, typer.Option("--reload", help="Enable auto-reload.")] = False,
) -> None:
    """Launch the FastAPI dark-mode Batch Product Photo Studio."""
    cfg = get_config()
    bind_host = host or cfg.host
    bind_port = port or cfg.port
    console.print(
        f"[bold cyan]Starting Batch Photo Studio[/bold cyan] at http://{bind_host}:{bind_port}"
    )
    uvicorn.run("photo_batch.web:app", host=bind_host, port=bind_port, reload=reload)
