"""Scene PropertyGroup for Brender with real-time live-update callbacks."""

from __future__ import annotations

from contextlib import contextmanager

import bpy
from bpy.props import (
    BoolProperty,
    FloatVectorProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from ..core import (
    camera_rig,
    cctv,
    i18n,
    optics_compositor,
    output_pipeline,
    render_backend,
    space_lighting,
    styles,
    updater,
)
from ..core import fantasy_fx
from ..core.presets import (
    CAMERA_PROFILES,
    HANDHELD_PRESETS,
    RESOLUTION_PRESETS,
    SPACE_PRESETS,
)

_GUARD = {"updating": False}


@contextmanager
def suspend_updates():
    """Temporarily suppress live property callbacks during batch preset writes."""
    prev = _GUARD["updating"]
    _GUARD["updating"] = True
    try:
        yield
    finally:
        _GUARD["updating"] = prev


def _with_guard(fn):
    def wrapper(self, context):
        if _GUARD["updating"]:
            return
        _GUARD["updating"] = True
        try:
            fn(self, context)
        finally:
            _GUARD["updating"] = False

    return wrapper


# Blender keeps only borrowed references to dynamic EnumProperty strings, so every
# item list must stay alive in Python. Cache one list per (kind, language).
_ENUM_CACHE: dict[tuple, list] = {}


def _cached_items(kind: str, build):
    ja = i18n.is_ja()
    key = (kind, ja)
    items = _ENUM_CACHE.get(key)
    if items is None:
        items = build(ja)
        _ENUM_CACHE[key] = items
    return items


def _enum_cameras(self, context):
    return _cached_items(
        "camera",
        lambda ja: [
            (p.id, p.name_ja if ja else p.name_en, p.desc_ja if ja else (p.desc_en or p.name_en))
            for p in CAMERA_PROFILES.values()
        ],
    )


def _enum_spaces(self, context):
    return _cached_items(
        "space",
        lambda ja: [(p.id, p.name_ja if ja else p.name_en, "") for p in SPACE_PRESETS.values()],
    )


def _enum_handheld(self, context):
    return _cached_items(
        "handheld",
        lambda ja: [(p.id, p.name_ja if ja else p.name_en, "") for p in HANDHELD_PRESETS.values()],
    )


def _enum_resolutions(self, context):
    return _cached_items(
        "resolution",
        lambda ja: [
            (p.id, p.name_ja if ja else p.name_en, f"{p.width}x{p.height}")
            for p in RESOLUTION_PRESETS.values()
        ],
    )


def _enum_backends(self, context):
    ids = tuple(b.id for b in render_backend.iter_backends())
    return _cached_items(
        ("backend", ids),
        lambda ja: [
            (b.id, b.name_ja if ja else b.name_en, "")
            for b in render_backend.iter_backends()
        ],
    )


@_with_guard
def _on_camera_update(self, context):
    if context and context.scene:
        camera_rig.sync_camera_from_props(context.scene, self)


@_with_guard
def _on_optics_update(self, context):
    if context and context.scene:
        optics_compositor.sync_optics_from_props(context.scene, self, context=context)


@_with_guard
def _on_space_live_update(self, context):
    if context and context.scene:
        space_lighting.sync_space_live(context.scene, self)


@_with_guard
def _on_cctv_update(self, context):
    if context and context.scene:
        cctv.sync_cctv(context.scene, self)
        optics_compositor.sync_optics_from_props(context.scene, self, context=context)


@_with_guard
def _on_cctv_stutter_update(self, context):
    if context and context.scene:
        cctv.apply_stutter(context.scene, self)


@_with_guard
def _on_cctv_enabled_update(self, context):
    if context and context.scene:
        cctv.sync_cctv(context.scene, self)
        cctv.apply_stutter(context.scene, self)
        optics_compositor.sync_optics_from_props(context.scene, self, context=context)


@_with_guard
def _on_style_live(self, context):
    if context and context.scene:
        styles.sync_style_live(context.scene, self)


@_with_guard
def _on_fx_particles(self, context):
    if context and context.scene:
        fantasy_fx.sync_fx(context.scene, self)


@_with_guard
def _on_render_style(self, context):
    if context and context.scene:
        styles.apply_render_style(context.scene, self, context)


@_with_guard
def _on_toon_preset(self, context):
    styles.apply_toon_preset(self, self.toon_preset)
    if context and context.scene and self.render_style == "TOON":
        styles.sync_style_live(context.scene, self)


@_with_guard
def _on_fantasy_look(self, context):
    styles.apply_fantasy_look(self, self.fantasy_look)
    if context and context.scene and self.render_style == "FANTASY":
        styles.sync_style_live(context.scene, self)


def _on_outline_method(self, context):
    if context and context.scene and self.render_style == "TOON":
        from ..core import toon

        toon.apply_outlines(context.scene, self, context)
        styles.sync_style_live(context.scene, self)


def _enum_toon_presets(self, context):
    return _cached_items(
        "toon",
        lambda ja: [(p.id, p.name_ja if ja else p.name_en, "") for p in styles.TOON_PRESETS.values()],
    )


def _enum_fantasy_looks(self, context):
    return _cached_items(
        "fantasy",
        lambda ja: [(p.id, p.name_ja if ja else p.name_en, "") for p in styles.FANTASY_LOOKS.values()],
    )


def _enum_fx_types(self, context):
    return _cached_items(
        "fx",
        lambda ja: [(p.id, p.name_ja if ja else p.name_en, "") for p in fantasy_fx.FX_TYPES.values()],
    )


def _enum_outline_methods(self, context):
    return _cached_items(
        "outline",
        lambda ja: [
            ("INVERTED_HULL", "反転ハル (軽い・ビューポートに表示)" if ja else "Inverted Hull (fast, viewport)", ""),
            ("LINE_ART", "Line Art (きれいな線・やや重い)" if ja else "Line Art (clean lines, heavier)", ""),
            ("FREESTYLE", "Freestyle (高品質・レンダー時のみ)" if ja else "Freestyle (best quality, render only)", ""),
            ("COMPOSITOR", "コンポジット (奥行きと面の向きから検出)" if ja else "Compositor (depth / normal edges)", ""),
            ("NONE", "なし" if ja else "None", ""),
        ],
    )


@_with_guard
def _on_handheld_preset_change(self, context):
    hp = HANDHELD_PRESETS.get(self.handheld_preset)
    if hp is not None:
        self.shake_breath = hp.breath
        self.shake_drift = hp.drift
        self.shake_tremor = hp.tremor
        self.shake_walk = hp.walk


@_with_guard
def _on_output_update(self, context):
    if context and context.scene:
        if self.quality_tier == "LIGHTWEIGHT":
            self.viewport_compositor = "DISABLED"
        output_pipeline.apply_resolution_and_fps(context.scene, self)
        backend = render_backend.get_backend(self.render_backend_id)
        backend.apply(context.scene, self)
        if bpy.data.node_groups.get(optics_compositor.OPTICS_GROUP_NAME) is not None:
            optics_compositor.sync_optics_from_props(context.scene, self, context=context)


def _poll_camera(self, obj):
    return obj.type == "CAMERA"


class BrenderQueueItem(bpy.types.PropertyGroup):
    camera: PointerProperty(name="Camera", type=bpy.types.Object, poll=_poll_camera)
    enabled: BoolProperty(name="Enabled", default=True)
    mode: EnumProperty(
        name="Mode",
        items=[
            ("STILL", "Still", "Still image of the current frame"),
            ("VIDEO", "Video", "Full frame range animation"),
        ],
        default="STILL",
    )


class BrenderSceneProperties(bpy.types.PropertyGroup):
    # Render style (0.4.0)
    render_style: EnumProperty(
        name="Render Style",
        items=[
            ("PHOTOREAL", "実写 / Photoreal", "実写カメラの表現 / Real camera look"),
            ("TOON", "トゥーン / Toon", "セルシェーディングと輪郭線 / Cel shading and outlines"),
            ("FANTASY", "ファンタジー / Fantasy", "光のにじみ・色彩演出・パーティクル / Glow, color and particles"),
        ],
        default="PHOTOREAL",
        update=_on_render_style,
    )

    # Toon
    toon_preset: EnumProperty(name="Toon Preset", items=_enum_toon_presets, update=_on_toon_preset)
    toon_steps: IntProperty(name="Tones", default=2, min=1, max=6, update=_on_style_live)
    toon_softness: FloatProperty(name="Edge Softness", default=0.02, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    toon_shadow_color: FloatVectorProperty(
        name="Shadow Color", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.60, 0.56, 0.78), update=_on_style_live
    )
    toon_rim: FloatProperty(name="Rim Light", default=0.45, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    toon_rim_color: FloatVectorProperty(
        name="Rim Color", subtype="COLOR", size=3, min=0.0, max=1.0, default=(1.0, 0.95, 0.9), update=_on_style_live
    )
    toon_specular: FloatProperty(name="Highlight", default=0.6, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    toon_outline_method: EnumProperty(name="Outline", items=_enum_outline_methods, update=_on_outline_method)
    toon_outline_width: FloatProperty(name="Line Width", default=1.0, min=0.1, max=5.0, precision=2, update=_on_style_live)
    toon_outline_color: FloatVectorProperty(
        name="Line Color", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.03, 0.03, 0.05), update=_on_style_live
    )
    toon_painterly: FloatProperty(name="Painterly", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    toon_painterly_size: IntProperty(name="Brush Size", default=14, min=2, max=40, update=_on_style_live)
    toon_posterize: FloatProperty(name="Posterize", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    toon_comic: FloatProperty(name="Comic Ink", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)

    # Fantasy look
    fantasy_look: EnumProperty(name="Fantasy Look", items=_enum_fantasy_looks, update=_on_fantasy_look)
    fx_glow: FloatProperty(name="Glow", default=0.55, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    fx_glow_threshold: FloatProperty(name="Glow Threshold", default=0.65, min=0.1, max=3.0, precision=2, update=_on_style_live)
    fx_diffusion: FloatProperty(name="Diffusion", default=0.4, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    fx_saturation: FloatProperty(name="Saturation", default=0.9, min=0.0, max=2.0, precision=2, update=_on_style_live)
    fx_shadow_tint: FloatVectorProperty(
        name="Shadow Tint", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.62, 0.50, 0.70), update=_on_style_live
    )
    fx_highlight_tint: FloatVectorProperty(
        name="Highlight Tint", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.55, 0.50, 0.48), update=_on_style_live
    )
    fx_vignette: FloatProperty(name="Color Vignette", default=0.25, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)
    fx_vignette_color: FloatVectorProperty(
        name="Vignette Color", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.55, 0.45, 0.70), update=_on_style_live
    )
    fx_painterly: FloatProperty(name="Soft Painterly", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=_on_style_live)

    # Fantasy particles
    fx_particle_type: EnumProperty(name="Effect", items=_enum_fx_types)
    fx_particle_density: FloatProperty(name="Density", default=1.0, min=0.05, max=5.0, precision=2, update=_on_fx_particles)
    fx_particle_size: FloatProperty(name="Size", default=1.0, min=0.1, max=5.0, precision=2, update=_on_fx_particles)
    fx_particle_glow: FloatProperty(name="Glow", default=1.0, min=0.0, max=5.0, precision=2, update=_on_fx_particles)
    fx_particle_speed: FloatProperty(name="Motion", default=1.0, min=0.0, max=5.0, precision=2, update=_on_fx_particles)

    # UI mode & localization
    ui_mode: EnumProperty(
        name="UI Mode",
        items=[
            ("SIMPLE", "シンプル / Simple", "3ステップの簡単スタジオ操作 / 3-step studio workflow"),
            ("CUSTOM", "カスタム / Custom", "物理パラメータをすべて詳細調整 / Full physical parameter controls"),
            ("SETTINGS", "設定 / Settings", "バージョン情報・アップデート確認・言語設定 / Version info, updates & language"),
        ],
        default="SIMPLE",
    )

    # 1. Camera & Lens
    camera_preset: EnumProperty(name="Camera Profile", items=_enum_cameras)
    focal_length: FloatProperty(
        name="Focal Length",
        default=35.0,
        min=1.0,
        max=300.0,
        step=50,
        precision=1,
        update=_on_camera_update,
    )
    sensor_width: FloatProperty(
        name="Sensor Width",
        default=36.0,
        min=4.0,
        max=70.0,
        precision=1,
        update=_on_camera_update,
    )
    use_dof: BoolProperty(name="Depth of Field", default=True, update=_on_camera_update)
    fstop: FloatProperty(
        name="Aperture (F-Stop)",
        default=2.0,
        min=0.95,
        max=22.0,
        precision=2,
        update=_on_camera_update,
    )
    aperture_blades: IntProperty(
        name="Blades",
        default=9,
        min=0,
        max=16,
        update=_on_camera_update,
    )
    anamorphic_ratio: FloatProperty(
        name="Anamorphic Ratio",
        default=1.0,
        min=0.5,
        max=2.5,
        precision=2,
        update=_on_camera_update,
    )
    shutter_angle: FloatProperty(
        name="Shutter Angle",
        default=180.0,
        min=15.0,
        max=360.0,
        precision=0,
        update=_on_camera_update,
    )
    rolling_shutter: BoolProperty(
        name="CMOS Rolling Shutter",
        default=False,
        update=_on_camera_update,
    )
    rolling_duration: FloatProperty(
        name="Rolling Duration",
        default=0.12,
        min=0.01,
        max=0.6,
        precision=2,
        update=_on_camera_update,
    )
    color_look: StringProperty(name="Color Look", default="AgX - Medium High Contrast")
    camera_projection: EnumProperty(
        name="Projection",
        items=[
            ("PERSP", "Perspective", "Standard lens"),
            ("FISHEYE", "Fisheye 180°", "Cycles panoramic fisheye"),
        ],
        default="PERSP",
        update=_on_camera_update,
    )

    # Security camera (CCTV) effects
    cctv_enabled: BoolProperty(name="CCTV Effects", default=False, update=_on_cctv_enabled_update)
    cctv_osd: BoolProperty(name="OSD", default=True, update=_on_cctv_update)
    cctv_label: StringProperty(name="Camera Label", default="CAM 01", update=_on_cctv_update)
    cctv_start_time: StringProperty(
        name="Start Time",
        default="2026-01-01 23:14:05",
        description="YYYY-MM-DD HH:MM:SS (1 フレーム目の時刻) / time at the first frame",
        update=_on_cctv_update,
    )
    cctv_date_format: EnumProperty(
        name="Date Format",
        items=[
            ("YMD", "2026-01-31", ""),
            ("YMD_JP", "2026/01/31", ""),
            ("MDY", "01/31/2026", ""),
            ("DMY", "31-01-2026", ""),
        ],
        default="YMD",
        update=_on_cctv_update,
    )
    cctv_show_rec: BoolProperty(name="REC", default=True, update=_on_cctv_update)
    cctv_show_speed: BoolProperty(
        name="Speed",
        default=False,
        description="車速を表示 (カメラの移動量、または親オブジェクトの speed_kmh プロパティから) / Show vehicle speed",
        update=_on_cctv_update,
    )
    cctv_speed_unit: EnumProperty(
        name="Speed Unit",
        items=[("KMH", "km/h", ""), ("MPH", "MPH", "")],
        default="KMH",
        update=_on_cctv_update,
    )
    cctv_osd_size: FloatProperty(name="OSD Size", default=0.035, min=0.015, max=0.08, precision=3, update=_on_cctv_update)
    cctv_osd_background: FloatProperty(
        name="OSD Background", default=0.6, min=0.0, max=1.0, subtype="FACTOR", update=_on_cctv_update
    )
    cctv_ir_night: BoolProperty(name="IR Night", default=False, update=_on_cctv_update)
    cctv_ir_strength: FloatProperty(name="IR Strength", default=1.0, min=0.0, max=10.0, precision=2, update=_on_cctv_update)
    cctv_stutter: IntProperty(
        name="Frame Stutter",
        default=1,
        min=1,
        max=8,
        description="n フレームごとに動きを止めて低 fps の録画機を再現 (1 = オフ) / Hold every n frames like a low-fps DVR (1 = off)",
        update=_on_cctv_stutter_update,
    )
    cctv_compression: FloatProperty(
        name="Compression", default=0.4, min=0.0, max=1.0, subtype="FACTOR", update=_on_cctv_update
    )

    # 2. Space & Lighting
    space_preset: EnumProperty(name="Space Preset", items=_enum_spaces)
    exposure_ev: FloatProperty(
        name="Exposure (EV)",
        default=0.0,
        min=-6.0,
        max=6.0,
        precision=2,
        update=_on_space_live_update,
    )
    color_temp_k: FloatProperty(
        name="Color Temp (K)",
        default=5600.0,
        min=2000.0,
        max=11000.0,
        step=500,
        precision=0,
        update=_on_space_live_update,
    )
    key_power: FloatProperty(
        name="Key Power",
        default=320.0,
        min=0.0,
        max=5000.0,
        precision=1,
        update=_on_space_live_update,
    )
    sun_elevation: FloatProperty(
        name="Sun Elevation",
        default=32.0,
        min=1.0,
        max=89.0,
        precision=1,
        update=_on_space_live_update,
    )
    sun_rotation: FloatProperty(
        name="Sun Rotation",
        default=45.0,
        min=0.0,
        max=360.0,
        precision=1,
        update=_on_space_live_update,
    )
    fog_density: FloatProperty(
        name="Fog Density",
        default=0.0,
        min=0.0,
        max=0.15,
        precision=4,
        update=_on_space_live_update,
    )
    fog_anisotropy: FloatProperty(
        name="God-Ray Anisotropy",
        default=0.72,
        min=0.0,
        max=0.92,
        precision=2,
        update=_on_space_live_update,
    )

    hdri_path: StringProperty(
        name="HDRI File",
        subtype="FILE_PATH",
        default="",
        description=".hdr / .exr 環境マップ / Environment map image",
    )
    hdri_strength: FloatProperty(
        name="HDRI Strength",
        default=1.0,
        min=0.0,
        max=20.0,
        precision=2,
        update=_on_space_live_update,
    )
    hdri_rotation: FloatProperty(
        name="HDRI Rotation",
        default=0.0,
        min=0.0,
        max=360.0,
        precision=1,
        update=_on_space_live_update,
    )

    # 3. Optical Realism Chain (live Viewport Compositor)
    optics_enabled: BoolProperty(name="Live Optics", default=True, update=_on_optics_update)
    viewport_compositor: EnumProperty(
        name="Viewport Preview",
        items=[
            ("CAMERA", "カメラビューのみ / Camera Only", "カメラ視点時のみリアルタイム光学表示（標準・軽量） / Live optics in Camera View only (default, fast)"),
            ("DISABLED", "オフ（レンダー時のみ・最軽量） / Off (Render Only)", "ビューポート負荷ゼロ。最終レンダー時のみ適用 / Zero viewport overhead; applied on final render"),
            ("ALWAYS", "常に表示 / Always", "すべての 3D ビューで常時リアルタイム表示 / Always preview in every 3D viewport"),
        ],
        default="CAMERA",
        update=_on_optics_update,
    )
    optics_master: FloatProperty(
        name="Optical Strength",
        default=1.0,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_halation: FloatProperty(
        name="Halation",
        default=0.16,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_mist: FloatProperty(
        name="Black Pro-Mist",
        default=0.20,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_ca: FloatProperty(
        name="Chromatic Aberration",
        default=0.10,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_lofi_sensor: FloatProperty(
        name="Lo-Fi Sensor / ISP Roughness",
        description="高画質レンダーを維持しつつ実機ドラレコ・小型CMOS風の荒い質感とISP輪郭強調を付与",
        default=0.0,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_distortion: FloatProperty(
        name="Lens Distortion",
        default=0.08,
        min=-1.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_softness: FloatProperty(
        name="Optical Softness",
        default=0.12,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_vignette: FloatProperty(
        name="Vignette",
        default=0.18,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_grain: FloatProperty(
        name="Sensor Grain",
        default=0.14,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )
    opt_grain_size: FloatProperty(
        name="Grain Size",
        default=1.0,
        min=0.35,
        max=2.5,
        precision=2,
        update=_on_optics_update,
    )
    opt_contrast: FloatProperty(
        name="Cinema Contrast",
        default=0.22,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )

    compare_enabled: BoolProperty(
        name="Before / After",
        description="左側に光学処理前、右側に処理後を並べて表示 / Show raw render on the left, bRender optics on the right",
        default=False,
        update=_on_optics_update,
    )
    compare_split: FloatProperty(
        name="Split",
        default=0.5,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=_on_optics_update,
    )

    # Surface Realizer & Audit
    surf_bevel_mm: FloatProperty(name="Micro Bevel (mm)", default=2.2, min=0.0, max=25.0, precision=2)
    surf_rough_var: FloatProperty(name="Roughness Var", default=0.14, min=0.0, max=0.6, subtype="FACTOR")
    surf_bump: FloatProperty(name="Micro Bump", default=0.03, min=0.0, max=0.25, subtype="FACTOR")
    surf_clamp_albedo: BoolProperty(name="Physical Albedo Clamp", default=True)
    last_audit_summary: StringProperty(name="Audit Summary", default="")

    # 4. Handheld Shake, AF & AE
    handheld_preset: EnumProperty(
        name="Handheld Preset",
        items=_enum_handheld,
        update=_on_handheld_preset_change,
    )
    shake_intensity: FloatProperty(name="Shake Intensity", default=1.0, min=0.0, max=2.5, precision=2)
    shake_breath: FloatProperty(name="Breath", default=0.4, min=0.0, max=1.5, subtype="FACTOR")
    shake_drift: FloatProperty(name="Arm Drift", default=0.4, min=0.0, max=1.5, subtype="FACTOR")
    shake_tremor: FloatProperty(name="Micro Tremor", default=0.2, min=0.0, max=1.5, subtype="FACTOR")
    shake_walk: FloatProperty(name="Walk Impulse", default=0.0, min=0.0, max=1.5, subtype="FACTOR")
    motion_blur_enabled: BoolProperty(name="Motion Blur", default=True, update=_on_camera_update)
    ae_lag_strength: FloatProperty(name="AE Lag Strength", default=0.65, min=0.1, max=1.5, subtype="FACTOR")

    # 5. Resolution, Quality & Output
    res_preset: EnumProperty(name="Resolution Preset", items=_enum_resolutions, update=_on_output_update)
    render_scale: EnumProperty(
        name="Render Scale",
        items=[
            ("25", "25% (下書き)", "Quarter resolution draft"),
            ("50", "50% (確認用)", "Half resolution preview"),
            ("100", "100% (本番)", "Full resolution"),
        ],
        default="100",
        update=_on_output_update,
    )
    quality_tier: EnumProperty(
        name="Quality Tier",
        items=[
            ("LIGHTWEIGHT", "軽量 / Low-Spec PC (32 spp)", "低スペックPC・ノートPC向け。ビューポート最軽量 / Fast & safe for low-spec PCs"),
            ("PREVIEW", "プレビュー / Preview (64 spp)", "確認用の速い設定 / Fast look-development"),
            ("PRODUCTION", "標準 / Standard (256 spp)", "画質と速度のバランス / Balanced final quality"),
            ("CINEMA_ULTRA", "最高品質 / Best (512 spp)", "時間をかけて最高の画質 / Maximum quality, slowest"),
        ],
        default="PRODUCTION",
        update=_on_output_update,
    )
    custom_samples_override: BoolProperty(name="Manual Samples", default=False, update=_on_output_update)
    custom_samples: IntProperty(name="Samples", default=256, min=8, max=4096, update=_on_output_update)
    detail_denoise: BoolProperty(name="Detail Denoise", default=True, update=_on_output_update)
    render_backend_id: EnumProperty(name="Backend", items=_enum_backends, update=_on_output_update)
    video_format: EnumProperty(
        name="Video Format",
        items=[
            ("MP4_HIGH", "MP4 (H.264)", "High-bitrate H.264 MP4"),
            ("PRORES_HQ", "MOV (ProRes・編集用)", "ProRes QuickTime"),
            ("PNG_SEQ", "PNG 連番 (16-bit・無劣化)", "Lossless 16-bit PNG sequence"),
        ],
        default="MP4_HIGH",
    )
    fps: IntProperty(name="FPS", default=24, min=12, max=120, update=_on_output_update)
    enable_multipass_hook: BoolProperty(
        name="Multi-Pass AI Hook",
        default=False,
        description="Depth / Normal / Albedo / Mist パスを有効化（将来のAI仕上げ連携用）",
        update=_on_output_update,
    )

    # Output folder / naming
    output_dir: StringProperty(name="Output Folder", subtype="DIR_PATH", default="//renders/")
    output_name: StringProperty(
        name="File Name",
        default="{scene}_{camera}",
        description="{scene} {camera} {date} {time} が使えます / Tokens: {scene} {camera} {date} {time}",
    )
    output_auto_version: BoolProperty(
        name="Auto Version",
        default=True,
        description="_v001, _v002 ... と連番を付けて上書きを防ぐ / Append _v001, _v002 ... to avoid overwriting",
    )

    # Server render job (render_job.py)
    job_name: StringProperty(name="Job Name", default="", description="空欄ならファイル名 / Empty = file name")
    job_source: EnumProperty(
        name="Render",
        items=[
            ("CURRENT", "アクティブカメラ / Active Camera", "シーンのカメラ 1 台 / The scene camera"),
            ("QUEUE", "レンダーキュー / Render Queue", "キューの有効なカメラすべて / All enabled queue items"),
        ],
        default="CURRENT",
    )
    job_type: EnumProperty(
        name="Type",
        items=[
            ("ANIMATION", "動画 (フレーム範囲) / Animation", "シーンのフレーム範囲 / Scene frame range"),
            ("STILL", "静止画 (現在のフレーム) / Still", "現在のフレーム / Current frame"),
        ],
        default="ANIMATION",
    )
    job_pack: BoolProperty(
        name="Pack Resources",
        default=True,
        description="画像・フォント・音声を .blend に同梱 (開いているファイルは変更しません) / Pack images, fonts and sounds into the job file",
    )
    job_compress: BoolProperty(
        name="Compress",
        default=False,
        description="圧縮して保存 (小さくなるが、サーバー側で展開が必要) / Save compressed (server must decompress to read the job)",
    )
    job_quality: EnumProperty(
        name="Server Quality",
        items=[
            ("STANDARD", "標準 / Standard (128 spp)",
             "サーバーで速く仕上げる標準の画質。ノイズ除去前提でサンプル数とノイズの許容値を抑える / "
             "Balanced for server renders: fewer samples and a looser noise threshold, relying on denoising"),
            ("FAST", "速さ優先 / Fast (64 spp)", "確認用。いちばん速い / For checks, fastest"),
            ("FILE", "ファイルの設定のまま / As in this file",
             "シーンのサンプル数・ノイズの許容値をそのまま使う (重いことがある) / Use the scene's own settings (can be slow)"),
        ],
        default="STANDARD",
    )
    job_speed: EnumProperty(
        name="Speed",
        items=[
            ("normal", "通常 (低速・無料) / Normal", "通常サーバーで順番に描画 / Standard queue"),
            ("fast", "高速 (クレジット) / Fast", "専用 GPU 1 台で高速描画 / Dedicated single GPU"),
            ("turbo", "爆速 (複数 GPU・クレジット) / Turbo", "複数 GPU で並列描画 / Multi-GPU parallel render"),
        ],
        default="normal",
    )
    job_require_gpu: BoolProperty(name="Require GPU", default=True)
    job_vram_gb: IntProperty(name="Min VRAM (GB)", default=0, min=0, max=96)
    job_last_report: StringProperty(name="Job Report", default="")

    # Render queue
    queue: CollectionProperty(type=BrenderQueueItem)
    queue_index: IntProperty(default=0)


def _on_language_update(self, context):
    updater.tag_redraw()


class BrenderAddonPreferences(bpy.types.AddonPreferences):
    bl_idname = i18n.ADDON_ID

    language: EnumProperty(
        name="Language / 言語",
        items=[
            ("JA", "日本語", "Japanese UI"),
            ("EN", "English", "English UI"),
            ("AUTO", "Auto / 自動", "Follow Blender's interface language"),
        ],
        default="JA",
        update=_on_language_update,
    )
    auto_gpu: BoolProperty(
        name="Auto GPU",
        description="レンダー開始時に GPU (OptiX/CUDA/HIP/oneAPI/Metal) を自動で使う / Use a GPU automatically when rendering",
        default=True,
    )
    auto_check_updates: BoolProperty(
        name="Check for Updates on Startup",
        description="Blender 起動時に bRender の新しいバージョンを自動で確認します / Automatically check for new bRender releases on startup",
        default=True,
    )
    auto_install_updates: BoolProperty(
        name="Install Updates Automatically",
        description="新しいバージョンが見つかったら自動でダウンロード・インストールします (次回起動時に反映) / Automatically download and install new releases when found (applied after restart)",
        default=False,
    )
    server_url: StringProperty(
        name="Render Server URL",
        description="Engawa レンダーサーバーの URL (既定: https://engawa.site) / Render server base URL",
        default="https://engawa.site",
    )
    server_api_token: StringProperty(
        name="API Key",
        description="Engawa の個人 API キー (jobs:read, jobs:write, outputs:read) / Personal API key for direct submission",
        default="",
        subtype="PASSWORD",
    )
    server_auto_download: BoolProperty(
        name="Auto-Download Completed Renders",
        description="サーバーでの描画が完了したら自動で出力フォルダへ保存します / Automatically save finished outputs to the output folder",
        default=True,
    )

    def draw(self, context):
        layout = self.layout
        tr = i18n.tr
        layout.prop(self, "language", text=tr("lang_toggle", context))
        layout.prop(self, "auto_gpu", text=tr("settings_auto_gpu", context))

        sbox = layout.box()
        sbox.label(text=tr("srv_section", context), icon="NETWORK_DRIVE")
        scol = sbox.column(align=True)
        scol.prop(self, "server_url", text=tr("srv_url", context))
        scol.prop(self, "server_api_token", text=tr("srv_token", context))
        scol.prop(self, "server_auto_download", text=tr("srv_auto_download", context))
        srow = sbox.row(align=True)
        srow.operator("brender.server_test", text=tr("srv_test", context), icon="CHECKMARK")
        srow.operator("brender.server_open_api_keys", text=tr("srv_get_key", context), icon="URL")

        box = layout.box()
        state = updater.get_state_snapshot()
        header = box.row()
        header.label(text=f"{tr('upd_section', context)} (v{state.current_version})", icon="FILE_REFRESH")

        col = box.column(align=True)
        col.prop(self, "auto_check_updates", text=tr("upd_auto_check", context))
        sub = col.column(align=True)
        sub.enabled = self.auto_check_updates
        sub.prop(self, "auto_install_updates", text=tr("upd_auto_install", context))

        if state.status == "checking":
            box.label(text=tr("upd_checking", context), icon="SORTTIME")
        elif state.status == "installing":
            box.label(text=tr("upd_installing", context), icon="SORTTIME")
        elif state.status == "update_available" and state.latest is not None:
            box.label(text=f"{tr('upd_available', context)}: v{state.latest.version}", icon="INFO")
        elif state.status == "updated" and state.updated_version:
            box.label(text=f"v{state.updated_version} — {tr('upd_restart', context)}", icon="CHECKMARK")
        elif state.status == "up_to_date":
            box.label(text=tr("upd_up_to_date", context), icon="CHECKMARK")
        elif state.status == "offline":
            box.label(text=tr("upd_offline", context), icon="ERROR")
            if hasattr(bpy.ops, "extensions") and hasattr(bpy.ops.extensions, "userpref_show_online"):
                box.operator("extensions.userpref_show_online", text=tr("upd_enable_online", context), icon="INTERNET")
        elif state.status == "error":
            err = state.error_ja if i18n.is_ja(context) else state.error_en
            if err:
                box.label(text=err[:120], icon="ERROR")

        row = box.row(align=True)
        row.operator("brender.check_update", text=tr("upd_check_now", context), icon="FILE_REFRESH")
        if state.status == "update_available" and state.latest is not None:
            row.operator("brender.install_update", text=tr("upd_install_now", context), icon="IMPORT")
        row.operator("brender.open_releases", text=tr("upd_releases", context), icon="URL")

        repo_row = box.row(align=True)
        if updater.is_extension_repo_registered():
            repo_row.label(text=tr("upd_repo_registered", context), icon="CHECKMARK")
        else:
            repo_row.operator(
                "brender.register_extension_repo",
                text=tr("upd_repo_register", context),
                icon="PACKAGE",
            )
