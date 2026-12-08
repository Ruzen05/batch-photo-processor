"""Built-in e-commerce resize presets and dimension resolution helpers."""

from __future__ import annotations

from photo_batch.models import FitMode, PresetSpec, ProcessOptions

PRESETS: dict[str, PresetSpec] = {
    "square-1080": PresetSpec(
        name="square-1080",
        width=1080,
        height=1080,
        fit="pad",
        quality=90,
        description="Universal 1:1 square product card for social & catalogs (1080x1080)",
        recommended_format="jpg",
    ),
    "shopify-2048": PresetSpec(
        name="shopify-2048",
        width=2048,
        height=2048,
        fit="pad",
        quality=92,
        description="Shopify high-resolution zoomable product square (2048x2048)",
        recommended_format="jpg",
    ),
    "amazon-2000": PresetSpec(
        name="amazon-2000",
        width=2000,
        height=2000,
        fit="pad",
        quality=92,
        description="Amazon zoom-ready main product listing canvas (2000x2000)",
        recommended_format="jpg",
    ),
    "etsy-1500": PresetSpec(
        name="etsy-1500",
        width=1500,
        height=1500,
        fit="contain",
        quality=90,
        description="Etsy crisp gallery image preserving aspect ratio (max 1500x1500)",
        recommended_format="jpg",
    ),
    "thumb-600": PresetSpec(
        name="thumb-600",
        width=600,
        height=600,
        fit="cover",
        quality=85,
        description="Storefront grid thumbnail with centered crop (600x600)",
        recommended_format="webp",
    ),
}


def get_preset(name: str) -> PresetSpec:
    """Look up a built-in preset by name (case-insensitive)."""
    key = name.strip().lower()
    if key not in PRESETS:
        available = ", ".join(PRESETS.keys())
        raise ValueError(f"Unknown preset {name!r}. Available presets: {available}")
    return PRESETS[key]


def list_presets() -> list[PresetSpec]:
    """Return all built-in presets in display order."""
    return list(PRESETS.values())


def resolve_resize_target(
    options: ProcessOptions,
    source_width: int,
    source_height: int,
) -> tuple[int, int, FitMode, int]:
    """Resolve effective `(target_width, target_height, fit_mode, quality)` for an image."""
    preset_spec = get_preset(options.preset) if options.preset else None

    if options.fit is not None:
        fit: FitMode = options.fit
    elif preset_spec is not None:
        fit = preset_spec.fit
    else:
        fit = "contain"

    target_w = (
        options.width if options.width is not None else (preset_spec.width if preset_spec else None)
    )
    target_h = (
        options.height
        if options.height is not None
        else (preset_spec.height if preset_spec else None)
    )

    if target_w is None and target_h is None:
        target_w, target_h = source_width, source_height
    elif target_w is not None and target_h is None:
        target_h = max(1, round(source_height * (target_w / source_width)))
    elif target_h is not None and target_w is None:
        target_w = max(1, round(source_width * (target_h / source_height)))

    assert target_w is not None and target_h is not None

    if options.quality is not None:
        quality = options.quality
    elif preset_spec is not None:
        quality = preset_spec.quality
    else:
        quality = 90

    return target_w, target_h, fit, quality
