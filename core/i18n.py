"""Complete Japanese (default) & English UI localization for Brender."""

from __future__ import annotations

import bpy

STRINGS: dict[str, tuple[str, str]] = {
    # Main tabs / header
    "panel_title": ("bRender スタジオ", "bRender Studio"),
    "mode_simple": ("シンプル", "Simple"),
    "mode_custom": ("カスタム", "Custom"),
    "lang_toggle": ("言語", "Language"),
    "sec_camera": ("1. カメラ & レンズ", "1. Camera & Lens"),
    "sec_space": ("2. 空間 & ライティング", "2. Space & Lighting"),
    "sec_optics": ("3. 光学リアル & 質感", "3. Optical Realism & Surface"),
    "sec_motion": ("4. 手ブレ・AF・自動露出", "4. Handheld, AF & Auto-Exposure"),
    "sec_output": ("5. 解像度 & 出力", "5. Resolution & Output"),
    # Camera presets
    "cam_preset": ("実在カメラ", "Camera Profile"),
    "cam_apply": ("カメラ適用", "Apply Camera"),
    "cam_focal": ("焦点距離 (mm)", "Focal Length (mm)"),
    "cam_fstop": ("絞り (F値)", "Aperture (f-stop)"),
    "cam_sensor": ("センサー幅 (mm)", "Sensor Width (mm)"),
    "cam_anamorphic": ("アナモルフィック比率", "Anamorphic Ratio"),
    "cam_dof_enable": ("被写界深度 (ボケ)", "Depth of Field"),
    "cam_focus_selected": ("選択オブジェクトへピント合わせ", "Focus Active Object"),
    "cam_create_target": ("AF ピントターゲット作成", "Create AF Target Empty"),
    "cam_shutter": ("シャッター角 (°)", "Shutter Angle (°)"),
    "cam_rolling": ("CMOS ローリングシャッター", "CMOS Rolling Shutter"),
    # Space presets
    "space_preset": ("空間プリセット", "Space Preset"),
    "space_apply": ("空間リグ構築", "Build Space Rig"),
    "space_clear": ("bRender リグを削除", "Remove bRender Rig"),
    "space_exposure": ("露出 (EV)", "Exposure (EV)"),
    "space_temp": ("色温度 (K)", "Color Temp (K)"),
    "space_key_power": ("キーライト強度", "Key Light Power"),
    "space_sun_elev": ("太陽高度 (°)", "Sun Elevation (°)"),
    "space_sun_rot": ("太陽方位 (°)", "Sun Rotation (°)"),
    "space_fog_density": ("空気フォグ密度", "Atmospheric Haze"),
    "space_fog_aniso": ("光条の強さ (ゴッドレイ)", "God-Ray Anisotropy"),
    # Optics
    "opt_enable": ("リアルタイム光学チェーン有効", "Enable Live Optical Chain"),
    "opt_rebuild": ("光学ノード再構築", "Rebuild Optics"),
    "opt_master": ("光学リアル強度", "Optical Realism Strength"),
    "opt_halation": ("物理ハレーション (赤橙滲み)", "Physical Halation"),
    "opt_mist": ("ブラックミスト拡散 (Bloom)", "Black Pro-Mist Diffusion"),
    "opt_ca": ("周辺色収差", "Chromatic Aberration"),
    "opt_distort": ("レンズ歪み", "Lens Distortion"),
    "opt_softness": ("光学馴染ませ (過剰CGシャープ緩和)", "Optical Softness"),
    "opt_vignette": ("周辺減光 (ビネット)", "Lens Vignette"),
    "opt_grain": ("センサー粒状感 (暗部強め)", "Sensor Film Grain"),
    "opt_grain_size": ("粒子サイズ", "Grain Size"),
    "opt_contrast": ("シネマコントラスト", "Cinema Contrast"),
    # Surface Realizer & Audit
    "surf_title": ("質感リアライザー (非破壊)", "Surface Realizer (Non-destructive)"),
    "surf_apply": ("選択物にリアル不完全性を注入", "Inject Micro-Imperfections"),
    "surf_remove": ("選択物から注入を解除", "Remove Surface Injection"),
    "surf_bevel": ("角の丸み (mm)", "Micro Bevel (mm)"),
    "surf_rough_var": ("ラフネスムラ強度", "Roughness Variation"),
    "surf_bump": ("微細うねり (塗装・表面)", "Micro Surface Bump"),
    "surf_clamp_albedo": ("極端な白/黒を物理補正", "Physical Albedo Clamp"),
    "audit_run": ("実写化診断を実行", "Run Realism Audit"),
    "audit_fix": ("検出項目を自動最適化", "Auto-Fix Issues"),
    # Motion / Handheld / AF / AE
    "mot_preset": ("手ブレ種類", "Handheld Preset"),
    "opt_lofi_sensor": ("荒画質・実機センサー劣化 (ドラレコ感)", "Lo-Fi Sensor / ISP Roughness"),
    "mot_apply": ("4層手ブレを適用", "Apply 4-Layer Shake"),
    "mot_clear": ("手ブレを解除", "Clear Shake"),
    "mot_intensity": ("手ブレ強度", "Shake Intensity"),
    "mot_breath": ("呼吸の揺れ", "Breathing Sway"),
    "mot_drift": ("腕の保持ドリフト", "Arm Hold Drift"),
    "mot_tremor": ("微細ハンド振動", "Micro Hand Tremor"),
    "mot_walk": ("歩行ステップ衝撃", "Walk Step Impulse"),
    "mot_af_bake": ("AF ピント追従＋微細な迷いを焼付", "Bake Organic AF Pull"),
    "mot_ae_bake": ("自動露出 (AE) 追従遅れを焼付", "Bake Auto-Exposure Lag"),
    "mot_ae_strength": ("AE 応答の遅れ・揺らぎ", "AE Lag Strength"),
    "mot_blur_enable": ("物理モーションブラー", "Physical Motion Blur"),
    # Output & Render
    "out_res_preset": ("解像度プリセット", "Resolution Preset"),
    "out_scale": ("ドラフト倍率 (%)", "Render Scale (%)"),
    "out_quality": ("品質プリセット", "Quality Tier"),
    "out_samples": ("サンプル数", "Samples"),
    "out_denoise_detail": ("デノイズ質感保護 (OIDN Accurate)", "Detail-Preserving Denoise"),
    "out_backend": ("レンダーエンジン", "Render Backend"),
    "out_video_fmt": ("動画形式", "Video Format"),
    "out_fps": ("フレームレート (fps)", "Frame Rate (fps)"),
    "out_render_img": ("静止画をレンダリング", "Render Still Image"),
    "out_render_vid": ("動画をレンダリング", "Render Video"),
    "out_export_passes": ("マルチパス (AI拡張用) を有効化", "Enable Multi-Pass (AI Hook)"),
    # Presets JSON
    "preset_save": ("現在設定を JSON 保存", "Save Preset JSON"),
    "preset_load": ("JSON プリセット読込", "Load Preset JSON"),
}


def is_ja(context=None) -> bool:
    try:
        ctx = context or bpy.context
        if ctx and ctx.scene and hasattr(ctx.scene, "brender"):
            return ctx.scene.brender.ui_language == "JA"
    except Exception:
        pass
    return True


def tr(key: str, context=None) -> str:
    pair = STRINGS.get(key)
    if pair is None:
        return key
    return pair[0] if is_ja(context) else pair[1]
