"""Real-world camera profiles, lighting spaces, handheld motion & resolution presets."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CameraProfile:
    id: str
    name_ja: str
    name_en: str
    desc_ja: str
    sensor_width_mm: float
    focal_length_mm: float
    fstop: float
    aperture_blades: int
    aperture_ratio: float  # 1.0 = spherical, 2.0 = true anamorphic oval bokeh
    shutter_angle_deg: float
    rolling_shutter: bool
    rolling_duration: float
    # Optical realism parameters (0.0 - 1.0 normalized UX sliders)
    halation: float
    mist_bloom: float
    chromatic_aberration: float
    lens_distortion: float
    optical_softness: float
    vignette: float
    grain: float
    grain_size: float
    contrast: float
    color_look: str  # AgX look preference
    default_shake: str
    default_res: str
    lofi_sensor: float = 0.0  # 0 = clean cinema/studio, 0.5-1.0 = rough real dashcam/bodycam ISP texture
    desc_en: str = ""
    projection: str = "PERSP"  # "PERSP" or "FISHEYE" (Cycles panoramic)
    cctv: bool = False  # enables the recorder (CCTV / dashcam) effects panel defaults
    recorder: str = ""  # "CCTV" or "DASHCAM": picks OSD layout defaults


CAMERA_PROFILES: dict[str, CameraProfile] = {
    "HASSELBLAD_X2D_90": CameraProfile(
        id="HASSELBLAD_X2D_90",
        name_ja="Hasselblad X2D + 90mm (中判・物撮り向け)",
        name_en="Hasselblad X2D + 90mm (Product Studio)",
        desc_ja="中判 43.8mm センサー。階調が豊かでボケが自然。商品・物撮り向け",
        sensor_width_mm=43.8,
        focal_length_mm=90.0,
        fstop=8.0,
        aperture_blades=9,
        aperture_ratio=1.0,
        shutter_angle_deg=180.0,
        rolling_shutter=False,
        rolling_duration=0.05,
        halation=0.04,
        mist_bloom=0.06,
        chromatic_aberration=0.03,
        lens_distortion=0.01,
        optical_softness=0.04,
        vignette=0.08,
        grain=0.04,
        grain_size=0.80,
        contrast=0.18,
        color_look="AgX - Medium High Contrast",
        default_shake="TRIPOD",
        default_res="UHD_4K",
    ),
    "IPHONE_16_PRO": CameraProfile(
        id="IPHONE_16_PRO",
        name_ja="iPhone 16 Pro (スマートフォン 24mm)",
        name_en="iPhone 16 Pro (24mm Smartphone)",
        desc_ja="小型センサー。ピントが深く、広角の歪みとローリングシャッターあり。手持ちのスマホ撮影向け",
        sensor_width_mm=9.8,
        focal_length_mm=6.76,  # ~24mm full-frame equivalent
        fstop=1.78,
        aperture_blades=0,
        aperture_ratio=1.0,
        shutter_angle_deg=140.0,
        rolling_shutter=True,
        rolling_duration=0.15,
        halation=0.05,
        mist_bloom=0.10,
        chromatic_aberration=0.16,
        lens_distortion=0.22,
        optical_softness=0.04,
        vignette=0.18,
        grain=0.18,
        grain_size=0.60,
        contrast=0.28,
        color_look="AgX - Punchy",
        default_shake="SMARTPHONE",
        default_res="VERTICAL_9_16",
    ),
    "SONY_FX3_35": CameraProfile(
        id="SONY_FX3_35",
        name_ja="Sony FX3 + 35mm f/1.4 (フルサイズ・汎用)",
        name_en="Sony FX3 + 35mm f/1.4 GM (Modern Cinema)",
        desc_ja="フルサイズ 35mm。ボケが滑らかで、屋外・日常・映像全般に使える汎用設定",
        sensor_width_mm=36.0,
        focal_length_mm=35.0,
        fstop=1.8,
        aperture_blades=11,
        aperture_ratio=1.0,
        shutter_angle_deg=180.0,
        rolling_shutter=True,
        rolling_duration=0.08,
        halation=0.16,
        mist_bloom=0.22,
        chromatic_aberration=0.10,
        lens_distortion=0.08,
        optical_softness=0.15,
        vignette=0.20,
        grain=0.14,
        grain_size=0.95,
        contrast=0.22,
        color_look="AgX - Medium High Contrast",
        default_shake="CINEMA_RIG",
        default_res="UHD_4K",
    ),
    "ARRI_ANAMORPHIC": CameraProfile(
        id="ARRI_ANAMORPHIC",
        name_ja="ARRI Alexa + 40mm アナモルフィック (映画)",
        name_en="ARRI Alexa + 40mm Anamorphic (Feature Film)",
        desc_ja="アナモルフィックレンズ。ボケが縦長の楕円になり、ハレーションとにじみが強め。映画風の映像向け",
        sensor_width_mm=36.7,
        focal_length_mm=40.0,
        fstop=2.0,
        aperture_blades=8,
        aperture_ratio=2.0,  # True 2x Anamorphic oval bokeh
        shutter_angle_deg=180.0,
        rolling_shutter=False,
        rolling_duration=0.04,
        halation=0.38,
        mist_bloom=0.38,
        chromatic_aberration=0.18,
        lens_distortion=0.16,
        optical_softness=0.24,
        vignette=0.30,
        grain=0.20,
        grain_size=1.15,
        contrast=0.30,
        color_look="AgX - Punchy",
        default_shake="CINEMA_RIG",
        default_res="CINEMA_239",
    ),
    "LEICA_M11_50": CameraProfile(
        id="LEICA_M11_50",
        name_ja="Leica M11 + 50mm f/1.4 (スナップ)",
        name_en="Leica M11 + 50mm f/1.4 (Editorial Snap)",
        desc_ja="50mm 標準レンズ。コントラストがはっきりし、周辺減光が自然。スナップ・人物向け",
        sensor_width_mm=36.0,
        focal_length_mm=50.0,
        fstop=1.6,
        aperture_blades=11,
        aperture_ratio=1.0,
        shutter_angle_deg=180.0,
        rolling_shutter=False,
        rolling_duration=0.05,
        halation=0.12,
        mist_bloom=0.16,
        chromatic_aberration=0.09,
        lens_distortion=0.05,
        optical_softness=0.12,
        vignette=0.28,
        grain=0.11,
        grain_size=0.90,
        contrast=0.26,
        color_look="AgX - Medium High Contrast",
        default_shake="BREATH_ONLY",
        default_res="UHD_4K",
    ),
    "KODAK_VISION3_500T": CameraProfile(
        id="KODAK_VISION3_500T",
        name_ja="Kodak Vision3 500T (35mm 映画フィルム)",
        name_en="Kodak Vision3 500T (35mm Cinema Film)",
        desc_ja="映画用フィルムの再現。赤橙のハレーションと暗部の粒状感が強め",
        sensor_width_mm=24.89,
        focal_length_mm=35.0,
        fstop=2.0,
        aperture_blades=7,
        aperture_ratio=1.0,
        shutter_angle_deg=180.0,
        rolling_shutter=False,
        rolling_duration=0.05,
        halation=0.55,
        mist_bloom=0.32,
        chromatic_aberration=0.15,
        lens_distortion=0.12,
        optical_softness=0.28,
        vignette=0.32,
        grain=0.34,
        grain_size=1.35,
        contrast=0.25,
        color_look="AgX - Punchy",
        default_shake="CINEMA_RIG",
        default_res="DCI_4K",
        lofi_sensor=0.08,
    ),
    "DASHCAM_WIDE_140": CameraProfile(
        id="DASHCAM_WIDE_140",
        name_ja="ドライブレコーダー (超広角)",
        name_en="Dashcam 140° Wide (Lo-Fi CMOS Real)",
        desc_ja="小型センサーの超広角。ノイズ・歪み・色収差・輪郭強調が強く、日時と車速を表示",
        sensor_width_mm=6.4,
        focal_length_mm=2.9,  # ~16mm equiv ultra-wide dashcam FOV
        fstop=2.0,
        aperture_blades=0,
        aperture_ratio=1.0,
        shutter_angle_deg=155.0,
        rolling_shutter=True,
        rolling_duration=0.20,
        halation=0.45,
        mist_bloom=0.52,
        chromatic_aberration=0.48,
        lens_distortion=0.68,
        optical_softness=0.28,
        vignette=0.34,
        grain=0.62,
        grain_size=1.20,
        contrast=0.32,
        color_look="AgX - Punchy",
        default_shake="CAR_DASHCAM",
        default_res="FHD_1080",
        lofi_sensor=0.68,
        cctv=True,
        recorder="DASHCAM",
    ),
    "GOPRO_HERO_WIDE": CameraProfile(
        id="GOPRO_HERO_WIDE",
        name_ja="GoPro HERO (アクションカメラ)",
        name_en="GoPro HERO (Action Cam Ultra-Wide)",
        desc_ja="1/1.9型センサーの超広角。樽型の歪みが強く、全体にピントが合う。主観・スポーツ向け",
        desc_en="Ultra-wide 1/1.9in sensor, strong barrel distortion, deep focus. POV / sports",
        sensor_width_mm=6.17,
        focal_length_mm=2.92,
        fstop=2.5,
        aperture_blades=0,
        aperture_ratio=1.0,
        shutter_angle_deg=120.0,
        rolling_shutter=True,
        rolling_duration=0.14,
        halation=0.10,
        mist_bloom=0.18,
        chromatic_aberration=0.30,
        lens_distortion=0.60,
        optical_softness=0.14,
        vignette=0.22,
        grain=0.22,
        grain_size=0.75,
        contrast=0.30,
        color_look="AgX - Punchy",
        default_shake="ACTION_RUN",
        default_res="UHD_4K",
        lofi_sensor=0.22,
    ),
    "DJI_DRONE_24": CameraProfile(
        id="DJI_DRONE_24",
        name_ja="ドローン (4/3型センサー・24mm 相当)",
        name_en="Aerial Drone (4/3 Sensor · 24mm Gimbal)",
        desc_ja="4/3型センサーの空撮カメラ。ジンバルによる滑らかでゆっくりした揺れ",
        desc_en="4/3 aerial camera with smooth gimbal float and clear atmosphere",
        sensor_width_mm=17.3,
        focal_length_mm=12.3,
        fstop=2.8,
        aperture_blades=0,
        aperture_ratio=1.0,
        shutter_angle_deg=180.0,
        rolling_shutter=True,
        rolling_duration=0.07,
        halation=0.06,
        mist_bloom=0.12,
        chromatic_aberration=0.10,
        lens_distortion=0.10,
        optical_softness=0.08,
        vignette=0.12,
        grain=0.10,
        grain_size=0.80,
        contrast=0.24,
        color_look="AgX - Medium High Contrast",
        default_shake="DRONE_GIMBAL",
        default_res="UHD_4K",
    ),
    "CCTV_SECURITY": CameraProfile(
        id="CCTV_SECURITY",
        name_ja="防犯カメラ (固定・広角)",
        name_en="Security Camera (CCTV Fixed Wide)",
        desc_ja="固定設置の広角監視カメラ。画質が粗く、歪みとノイズが強め。日時とカメラ名を表示",
        desc_en="Ceiling-mounted wide surveillance camera: low-bitrate roughness, heavy distortion, high-ISO noise",
        sensor_width_mm=5.6,
        focal_length_mm=2.8,
        fstop=1.6,
        aperture_blades=0,
        aperture_ratio=1.0,
        shutter_angle_deg=200.0,
        rolling_shutter=True,
        rolling_duration=0.22,
        halation=0.30,
        mist_bloom=0.40,
        chromatic_aberration=0.40,
        lens_distortion=0.75,
        optical_softness=0.35,
        vignette=0.30,
        grain=0.70,
        grain_size=1.30,
        contrast=0.20,
        color_look="AgX - Medium High Contrast",
        default_shake="TRIPOD",
        default_res="FHD_1080",
        lofi_sensor=0.85,
        cctv=True,
        recorder="CCTV",
    ),
    "CCTV_DOME_FISHEYE": CameraProfile(
        id="CCTV_DOME_FISHEYE",
        name_ja="防犯カメラ (天井・魚眼)",
        name_en="Security Camera (Ceiling Dome Fisheye)",
        desc_ja="天井設置の 180° 魚眼カメラ。部屋全体を円形に写す (Cycles 専用)",
        desc_en="Ceiling-mounted 180° fisheye dome camera covering the whole room (Cycles only)",
        sensor_width_mm=5.6,
        focal_length_mm=1.6,
        fstop=2.0,
        aperture_blades=0,
        aperture_ratio=1.0,
        shutter_angle_deg=200.0,
        rolling_shutter=True,
        rolling_duration=0.22,
        halation=0.28,
        mist_bloom=0.36,
        chromatic_aberration=0.35,
        lens_distortion=0.0,
        optical_softness=0.38,
        vignette=0.20,
        grain=0.70,
        grain_size=1.30,
        contrast=0.20,
        color_look="AgX - Medium High Contrast",
        default_shake="TRIPOD",
        default_res="SQUARE_1_1",
        lofi_sensor=0.85,
        projection="FISHEYE",
        cctv=True,
        recorder="CCTV",
    ),
}


@dataclass(frozen=True)
class ResolutionPreset:
    id: str
    name_ja: str
    name_en: str
    width: int
    height: int


RESOLUTION_PRESETS: dict[str, ResolutionPreset] = {
    "UHD_4K": ResolutionPreset("UHD_4K", "4K UHD (3840×2160 · 16:9)", "4K UHD (3840x2160 · 16:9)", 3840, 2160),
    "DCI_4K": ResolutionPreset("DCI_4K", "4K DCI (4096×2160)", "4K DCI Cinema (4096x2160)", 4096, 2160),
    "CINEMA_239": ResolutionPreset("CINEMA_239", "シネマスコープ 2.39:1 (3840×1608)", "Cinemascope (3840x1608 · 2.39:1)", 3840, 1608),
    "QHD_2K": ResolutionPreset("QHD_2K", "2K QHD (2560×1440 · 16:9)", "2K QHD (2560x1440 · 16:9)", 2560, 1440),
    "FHD_1080": ResolutionPreset("FHD_1080", "フルHD (1920×1080 · 16:9)", "Full HD (1920x1080 · 16:9)", 1920, 1080),
    "VERTICAL_9_16": ResolutionPreset("VERTICAL_9_16", "縦動画 9:16 (1080×1920)", "Vertical 9:16 (1080x1920 · Reels)", 1080, 1920),
    "SQUARE_1_1": ResolutionPreset("SQUARE_1_1", "正方形 1:1 (2048×2048)", "Square 1:1 (2048x2048 · Product)", 2048, 2048),
    "PORTRAIT_4_5": ResolutionPreset("PORTRAIT_4_5", "縦長 4:5 (2160×2700)", "Portrait 4:5 (2160x2700 · Editorial)", 2160, 2700),
}


@dataclass(frozen=True)
class HandheldPreset:
    id: str
    name_ja: str
    name_en: str
    breath: float
    drift: float
    tremor: float
    walk: float


HANDHELD_PRESETS: dict[str, HandheldPreset] = {
    "TRIPOD": HandheldPreset("TRIPOD", "固定 (揺れなし)", "Locked (no shake)", 0.0, 0.0, 0.0, 0.0),
    "BREATH_ONLY": HandheldPreset("BREATH_ONLY", "手持ち・静止 (呼吸の揺れのみ)", "Handheld, still (breathing only)", 0.35, 0.12, 0.05, 0.0),
    "SMARTPHONE": HandheldPreset("SMARTPHONE", "スマートフォン手持ち", "Smartphone handheld", 0.45, 0.55, 0.65, 0.0),
    "CINEMA_RIG": HandheldPreset("CINEMA_RIG", "手持ち・大型カメラ", "Handheld, heavy camera", 0.55, 0.42, 0.12, 0.0),
    "WALKING": HandheldPreset("WALKING", "歩きながら撮影", "Walking", 0.40, 0.50, 0.35, 0.72),
    "CAR_DASHCAM": HandheldPreset("CAR_DASHCAM", "車載 (路面の振動)", "In-car (road vibration)", 0.12, 0.18, 0.85, 0.28),
    "ACTION_RUN": HandheldPreset("ACTION_RUN", "走りながら撮影", "Running", 0.55, 0.85, 0.75, 1.0),
    "DRONE_GIMBAL": HandheldPreset("DRONE_GIMBAL", "ドローン (ジンバル)", "Drone (gimbal)", 0.30, 0.22, 0.02, 0.0),
}


@dataclass(frozen=True)
class SpacePreset:
    id: str
    name_ja: str
    name_en: str
    exposure_ev: float
    color_temp_k: float
    key_power: float
    sun_elevation_deg: float
    sun_rotation_deg: float
    fog_density: float
    fog_anisotropy: float
    mist_boost: float


SPACE_PRESETS: dict[str, SpacePreset] = {
    "WINDOW_GOBO_SUN": SpacePreset(
        "WINDOW_GOBO_SUN",
        "物撮り: 窓からの日差し (葉の影付き)",
        "Product: Window Sunlight (leaf shadows)",
        0.05,
        5750.0,
        3.2,
        28.0,
        48.0,
        0.0,
        0.65,
        0.08,
    ),
    "STUDIO_CLEAN": SpacePreset(
        "STUDIO_CLEAN",
        "物撮り: 白背景スタジオ",
        "Product: White Studio",
        0.0,
        5600.0,
        320.0,
        38.0,
        45.0,
        0.0,
        0.3,
        0.12,
    ),
    "STUDIO_DRAMATIC": SpacePreset(
        "STUDIO_DRAMATIC",
        "物撮り: 黒背景スタジオ (輪郭を照らす光)",
        "Product: Black Studio (rim light)",
        -0.35,
        5200.0,
        420.0,
        28.0,
        130.0,
        0.004,
        0.65,
        0.24,
    ),
    "OUTDOOR_DAYLIGHT": SpacePreset(
        "OUTDOOR_DAYLIGHT",
        "屋外: 晴れた昼",
        "Outdoor: Clear Day",
        -1.6,
        5800.0,
        1.0,
        36.0,
        35.0,
        0.0018,
        0.62,
        0.14,
    ),
    "OUTDOOR_GOLDEN": SpacePreset(
        "OUTDOOR_GOLDEN",
        "屋外: 夕方 (低い太陽・薄い霞)",
        "Outdoor: Late Afternoon (low sun, haze)",
        -0.8,
        3900.0,
        1.0,
        9.5,
        62.0,
        0.0065,
        0.78,
        0.32,
    ),
    "FANTASY_GODRAYS": SpacePreset(
        "FANTASY_GODRAYS",
        "霧と光の筋 (ゴッドレイ)",
        "Fog & Light Shafts",
        -0.4,
        4400.0,
        1.4,
        16.0,
        48.0,
        0.022,
        0.82,
        0.42,
    ),
    "FANTASY_NIGHT_MIST": SpacePreset(
        "FANTASY_NIGHT_MIST",
        "夜・青い霧",
        "Night with Blue Mist",
        0.35,
        7800.0,
        180.0,
        12.0,
        210.0,
        0.026,
        0.74,
        0.48,
    ),
    "HDRI_ENVIRONMENT": SpacePreset(
        "HDRI_ENVIRONMENT",
        "HDRI 画像 (.hdr / .exr)",
        "HDRI Image (.hdr / .exr)",
        0.0,
        6500.0,
        1.0,
        30.0,
        0.0,
        0.0,
        0.6,
        0.10,
    ),
}


EXPORTABLE_PROPS = [
    "camera_preset",
    "focal_length",
    "fstop",
    "sensor_width",
    "anamorphic_ratio",
    "use_dof",
    "shutter_angle",
    "rolling_shutter",
    "space_preset",
    "exposure_ev",
    "color_temp_k",
    "key_power",
    "sun_elevation",
    "sun_rotation",
    "fog_density",
    "fog_anisotropy",
    "optics_enabled",
    "viewport_compositor",
    "optics_master",
    "opt_halation",
    "opt_mist",
    "opt_ca",
    "opt_distortion",
    "opt_softness",
    "opt_vignette",
    "opt_grain",
    "opt_grain_size",
    "opt_contrast",
    "handheld_preset",
    "shake_intensity",
    "shake_breath",
    "shake_drift",
    "shake_tremor",
    "shake_walk",
    "motion_blur_enabled",
    "res_preset",
    "render_scale",
    "quality_tier",
    "fps",
    "aperture_blades",
    "rolling_duration",
    "opt_lofi_sensor",
    "ae_lag_strength",
    "video_format",
    "render_backend_id",
    "detail_denoise",
    "custom_samples_override",
    "custom_samples",
    "hdri_path",
    "hdri_strength",
    "hdri_rotation",
    "output_dir",
    "output_name",
    "output_auto_version",
    "camera_projection",
    "cctv_enabled",
    "cctv_osd",
    "cctv_label",
    "cctv_start_time",
    "cctv_date_format",
    "cctv_show_rec",
    "cctv_osd_size",
    "cctv_osd_background",
    "cctv_ir_night",
    "cctv_ir_strength",
    "cctv_stutter",
    "cctv_compression",
    "cctv_show_speed",
    "cctv_speed_unit",
    "render_style",
    "toon_preset",
    "toon_steps",
    "toon_softness",
    "toon_shadow_color",
    "toon_rim",
    "toon_rim_color",
    "toon_specular",
    "toon_outline_method",
    "toon_outline_width",
    "toon_outline_color",
    "toon_painterly",
    "toon_painterly_size",
    "toon_posterize",
    "toon_comic",
    "fantasy_look",
    "fx_glow",
    "fx_glow_threshold",
    "fx_diffusion",
    "fx_saturation",
    "fx_shadow_tint",
    "fx_highlight_tint",
    "fx_vignette",
    "fx_vignette_color",
    "fx_painterly",
    "fx_particle_density",
    "fx_particle_size",
    "fx_particle_glow",
    "fx_particle_speed",
]


def save_settings_json(props, filepath: str) -> None:
    data = {"brender_preset_version": "0.4.0", "settings": {}}
    for key in EXPORTABLE_PROPS:
        if hasattr(props, key):
            val = getattr(props, key)
            if not isinstance(val, (str, int, float, bool)):
                val = list(val)  # colors / vectors
            data["settings"][key] = val
    Path(filepath).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_settings_json(props, filepath: str) -> int:
    raw = json.loads(Path(filepath).read_text(encoding="utf-8"))
    settings = raw.get("settings", raw)
    applied = 0
    for key, val in settings.items():
        if key in EXPORTABLE_PROPS and hasattr(props, key):
            try:
                setattr(props, key, val)
                applied += 1
            except Exception:
                pass
    return applied
