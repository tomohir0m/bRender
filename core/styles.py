"""Render styles: Photoreal (default) / Toon / Fantasy, with their look presets."""

from __future__ import annotations

from dataclasses import dataclass

import bpy

from . import compat, render_backend, style_compositor, toon

PREV_BACKEND_KEY = "brender_prev_backend"


@dataclass(frozen=True)
class ToonPreset:
    id: str
    name_ja: str
    name_en: str
    steps: int
    softness: float
    shadow_color: tuple[float, float, float]
    rim: float
    specular: float
    outline_width: float
    painterly: float
    posterize: float
    comic: float


TOON_PRESETS: dict[str, ToonPreset] = {
    "ANIME_CEL": ToonPreset("ANIME_CEL", "アニメ調セル (2 階調・リムライト)", "Anime Cel (2 tones + rim)", 2, 0.02, (0.60, 0.56, 0.78), 0.45, 0.6, 1.0, 0.0, 0.0, 0.0),
    "SOFT_CEL": ToonPreset("SOFT_CEL", "やわらかセル (3 階調・ぼかし境界)", "Soft Cel (3 soft tones)", 3, 0.12, (0.66, 0.62, 0.80), 0.25, 0.3, 0.6, 0.0, 0.0, 0.0),
    "FLAT": ToonPreset("FLAT", "フラット (影なし・ベタ塗り)", "Flat (no shading)", 1, 0.0, (1.0, 1.0, 1.0), 0.0, 0.0, 1.0, 0.0, 0.0, 0.0),
    "COMIC": ToonPreset("COMIC", "モノクロ・マンガ調 (白黒インク)", "Comic Ink (B/W)", 2, 0.01, (0.25, 0.25, 0.25), 0.0, 0.8, 1.6, 0.0, 0.0, 1.0),
    "PAINTERLY": ToonPreset("PAINTERLY", "絵画調 (筆のタッチ)", "Painterly (brush strokes)", 4, 0.9, (0.58, 0.55, 0.70), 0.2, 0.15, 0.4, 1.0, 0.0, 0.0),
    "POSTER": ToonPreset("POSTER", "ポスター調 (色数を減らす)", "Poster (reduced colors)", 3, 0.03, (0.50, 0.48, 0.62), 0.3, 0.5, 0.8, 0.0, 1.0, 0.0),
}


@dataclass(frozen=True)
class FantasyLook:
    id: str
    name_ja: str
    name_en: str
    glow: float
    glow_threshold: float
    diffusion: float
    saturation: float
    shadow_tint: tuple[float, float, float]
    highlight_tint: tuple[float, float, float]
    vignette: float
    vignette_color: tuple[float, float, float]
    painterly: float


FANTASY_LOOKS: dict[str, FantasyLook] = {
    "DREAMY": FantasyLook("DREAMY", "ドリーミー (パステル・光のにじみ)", "Dreamy (pastel glow)", 0.55, 0.65, 0.4, 0.9, (0.62, 0.50, 0.70), (0.55, 0.50, 0.48), 0.25, (0.55, 0.45, 0.70), 0.0),
    "STORYBOOK": FantasyLook("STORYBOOK", "絵本 (鮮やか・やわらか)", "Storybook (vivid & soft)", 0.3, 0.8, 0.2, 1.3, (0.45, 0.50, 0.62), (0.62, 0.55, 0.42), 0.3, (0.30, 0.20, 0.10), 0.35),
    "DARK": FantasyLook("DARK", "ダークファンタジー (青緑×橙・重い影)", "Dark Fantasy (teal & orange)", 0.35, 0.9, 0.1, 0.85, (0.35, 0.55, 0.60), (0.66, 0.52, 0.36), 0.55, (0.0, 0.01, 0.02), 0.0),
    "ETHEREAL": FantasyLook("ETHEREAL", "幻想の光 (シアン×マゼンタ)", "Ethereal (cyan & magenta)", 0.7, 0.55, 0.45, 1.1, (0.42, 0.60, 0.72), (0.68, 0.48, 0.66), 0.3, (0.05, 0.05, 0.25), 0.0),
    "GOLDEN_MYTH": FantasyLook("GOLDEN_MYTH", "神話の黄金光 (逆光・荘厳)", "Golden Myth (backlit gold)", 0.6, 0.75, 0.3, 1.1, (0.45, 0.45, 0.58), (0.72, 0.58, 0.32), 0.35, (0.20, 0.10, 0.02), 0.0),
}


def apply_toon_preset(props, preset_id: str) -> None:
    p = TOON_PRESETS.get(preset_id)
    if p is None:
        return
    props.toon_steps = p.steps
    props.toon_softness = p.softness
    props.toon_shadow_color = p.shadow_color
    props.toon_rim = p.rim
    props.toon_specular = p.specular
    props.toon_outline_width = p.outline_width
    props.toon_painterly = p.painterly
    props.toon_posterize = p.posterize
    props.toon_comic = p.comic


def apply_fantasy_look(props, look_id: str) -> None:
    f = FANTASY_LOOKS.get(look_id)
    if f is None:
        return
    props.fx_glow = f.glow
    props.fx_glow_threshold = f.glow_threshold
    props.fx_diffusion = f.diffusion
    props.fx_saturation = f.saturation
    props.fx_shadow_tint = f.shadow_tint
    props.fx_highlight_tint = f.highlight_tint
    props.fx_vignette = f.vignette
    props.fx_vignette_color = f.vignette_color
    props.fx_painterly = f.painterly


def _set_color_management(scene, style: str) -> None:
    vs = scene.view_settings
    if style == "TOON":
        # Flat toon colors need a display transform that does not desaturate / compress them
        compat.safe_set_enum(vs, "view_transform", ["Standard"])
        compat.safe_set_enum(vs, "look", ["None"])


def apply_render_style(scene: bpy.types.Scene, props, context=None) -> None:
    """Switch the whole scene to the selected render style (reversible)."""
    style = props.render_style
    if style == "TOON":
        if scene.get(PREV_BACKEND_KEY) is None:
            scene[PREV_BACKEND_KEY] = props.render_backend_id
        if props.render_backend_id != "EEVEE_NEXT":
            props.render_backend_id = "EEVEE_NEXT"  # Shader to RGB only works in EEVEE
        toon.ensure_toon_group()
        toon.sync_toon_shader(props)
        toon.inject_toon(toon.target_objects(scene))
        toon.apply_outlines(scene, props, context)
    else:
        toon.remove_toon(scene)
        prev = scene.get(PREV_BACKEND_KEY)
        if prev is not None:
            try:
                props.render_backend_id = prev
            except TypeError:
                pass
            del scene[PREV_BACKEND_KEY]

    backend = render_backend.get_backend(props.render_backend_id)
    backend.apply(scene, props)
    _set_color_management(scene, style)
    from . import optics_compositor

    optics_compositor.sync_optics_from_props(scene, props, context=context)
    style_compositor.sync_style(scene, props)


def sync_style_live(scene: bpy.types.Scene, props) -> None:
    style = props.render_style
    if style == "TOON":
        toon.sync_toon_shader(props)
        toon.update_outline_style(scene, props)
    style_compositor.sync_style(scene, props)
