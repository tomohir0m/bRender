"""Scene PropertyGroup for Brender with real-time live-update callbacks."""

from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from ..core import (
    camera_rig,
    optics_compositor,
    output_pipeline,
    render_backend,
    space_lighting,
)
from ..core.presets import (
    CAMERA_PROFILES,
    HANDHELD_PRESETS,
    RESOLUTION_PRESETS,
    SPACE_PRESETS,
)

_GUARD = {"updating": False}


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


def _enum_cameras(self, context):
    ja = getattr(self, "ui_language", "JA") == "JA"
    return [
        (p.id, p.name_ja if ja else p.name_en, p.desc_ja)
        for p in CAMERA_PROFILES.values()
    ]


def _enum_spaces(self, context):
    ja = getattr(self, "ui_language", "JA") == "JA"
    return [
        (p.id, p.name_ja if ja else p.name_en, "")
        for p in SPACE_PRESETS.values()
    ]


def _enum_handheld(self, context):
    ja = getattr(self, "ui_language", "JA") == "JA"
    return [
        (p.id, p.name_ja if ja else p.name_en, "")
        for p in HANDHELD_PRESETS.values()
    ]


def _enum_resolutions(self, context):
    ja = getattr(self, "ui_language", "JA") == "JA"
    return [
        (p.id, p.name_ja if ja else p.name_en, f"{p.width}x{p.height}")
        for p in RESOLUTION_PRESETS.values()
    ]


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
        output_pipeline.apply_resolution_and_fps(context.scene, self)
        backend = render_backend.get_backend(self.render_backend_id)
        backend.apply(context.scene, self)


class BrenderSceneProperties(bpy.types.PropertyGroup):
    # UI mode & localization
    ui_mode: EnumProperty(
        name="UI Mode",
        items=[
            ("SIMPLE", "シンプル / Simple", "3ステップの簡単スタジオ操作"),
            ("CUSTOM", "カスタム / Custom", "物理パラメータをすべて詳細調整"),
        ],
        default="SIMPLE",
    )
    ui_language: EnumProperty(
        name="Language",
        items=[
            ("JA", "日本語", "Japanese UI"),
            ("EN", "English", "English UI"),
        ],
        default="JA",
    )

    # 1. Camera & Lens
    camera_preset: EnumProperty(name="Camera Profile", items=_enum_cameras)
    focal_length: FloatProperty(
        name="Focal Length",
        default=35.0,
        min=2.0,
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

    # 3. Optical Realism Chain (live Viewport Compositor)
    optics_enabled: BoolProperty(name="Live Optics", default=True, update=_on_optics_update)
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
            ("25", "25% (超高速テスト)", "Quarter resolution draft"),
            ("50", "50% (プレビュー)", "Half resolution preview"),
            ("100", "100% (本番解像度)", "Full resolution"),
        ],
        default="100",
        update=_on_output_update,
    )
    quality_tier: EnumProperty(
        name="Quality Tier",
        items=[
            ("PREVIEW", "高速テスト (48 spp)", "Fast lookdev"),
            ("PRODUCTION", "本番リアル (192 spp)", "High quality balanced"),
            ("CINEMA_ULTRA", "究極シネマ (512 spp)", "Maximum physical fidelity"),
        ],
        default="PRODUCTION",
        update=_on_output_update,
    )
    custom_samples_override: BoolProperty(name="Manual Samples", default=False, update=_on_output_update)
    custom_samples: IntProperty(name="Samples", default=256, min=8, max=4096, update=_on_output_update)
    detail_denoise: BoolProperty(name="Detail Denoise", default=True, update=_on_output_update)
    render_backend_id: EnumProperty(
        name="Backend",
        items=[
            ("CYCLES_PHYSICAL", "Cycles 物理極限", "Physical Cycles backend"),
            ("EEVEE_NEXT", "EEVEE Next 高速", "Realtime EEVEE Next backend"),
        ],
        default="CYCLES_PHYSICAL",
        update=_on_output_update,
    )
    video_format: EnumProperty(
        name="Video Format",
        items=[
            ("MP4_HIGH", "MP4 (H.264 高画質)", "High-bitrate H.264 MP4"),
            ("PRORES_HQ", "MOV (ProRes 編集用)", "ProRes QuickTime"),
            ("PNG_SEQ", "PNG 16-bit 連番 (劣化ゼロ)", "Lossless 16-bit PNG sequence"),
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
