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
    "sec_optics": ("3. 光学リアル", "3. Optical Realism"),
    "sec_motion": ("5. 手ブレ・AF・自動露出", "5. Handheld, AF & Auto-Exposure"),
    "sec_output": ("6. 解像度 & 出力", "6. Resolution & Output"),
    "sec_queue": ("7. レンダーキュー", "7. Render Queue"),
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
    "cam_projection": ("投影方式", "Projection"),
    "sec_cctv": ("防犯カメラ効果", "Security Camera FX"),
    "cctv_osd": ("画面表示 (日時・カメラ名)", "On-Screen Display"),
    "cctv_label": ("カメラ名", "Camera Label"),
    "cctv_start": ("開始日時", "Start Time"),
    "cctv_date_fmt": ("日付形式", "Date Format"),
    "cctv_osd_size": ("文字サイズ", "Text Size"),
    "cctv_osd_bg": ("文字の背景", "Text Background"),
    "cctv_osd_note": ("画面表示はレンダー結果にのみ焼き付きます", "OSD is burned into renders only"),
    "cctv_ir": ("夜間赤外線モード", "IR Night Mode"),
    "cctv_stutter": ("コマ落ち (n フレーム保持)", "Frame Stutter (hold n)"),
    "cctv_compression": ("圧縮ノイズ", "Compression Artifacts"),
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
    "space_hdri_strength": ("HDRI 明るさ", "HDRI Strength"),
    "space_hdri_rotation": ("HDRI 回転 (°)", "HDRI Rotation (°)"),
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
    "opt_compare": ("前後比較", "Before / After"),
    # Surface Realizer & Audit
    "surf_title": ("4. 質感リアライザー", "4. Surface Realizer"),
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
    "mot_af_bake_short": ("AF 焼付", "Bake AF"),
    "mot_ae_bake_short": ("AE 自動露出焼付", "Bake AE"),
    "mot_af_baked": ("AF 焼付済み (× で解除)", "AF baked (× to clear)"),
    "mot_ae_baked": ("AE 焼付済み (露出スライダーは全体をシフト)", "AE baked (exposure slider shifts the curve)"),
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
    "out_name": ("ファイル名", "File Name"),
    "out_auto_version": ("連番で上書き防止 (_v001)", "Auto Version (_v001)"),
    "queue_render": ("キューを順番にレンダー", "Render Queue"),
    "queue_note": ("実行中は Blender を操作できません", "Blender is busy while the queue runs"),
    "out_export_passes": ("マルチパス (AI拡張用) を有効化", "Enable Multi-Pass (AI Hook)"),
    # Render styles (0.4.0)
    "style_photoreal": ("実写", "Photoreal"),
    "style_toon": ("トゥーン", "Toon"),
    "style_fantasy": ("ファンタジー", "Fantasy"),
    "sec_toon": ("トゥーン", "Toon"),
    "sec_fantasy": ("ファンタジー", "Fantasy"),
    "sec_fx": ("エフェクト・パーティクル", "Effects & Particles"),
    "style_reapply": ("スタイルを適用し直す", "Re-apply Style"),
    "toon_shading": ("陰影", "Shading"),
    "toon_steps": ("階調数", "Tones"),
    "toon_shadow": ("影の色", "Shadow Color"),
    "toon_soft": ("境界のぼかし", "Edge Softness"),
    "toon_spec": ("ハイライト", "Highlight"),
    "toon_rim": ("リムライト", "Rim Light"),
    "toon_outline": ("輪郭線", "Outline"),
    "toon_line_width": ("線の太さ", "Line Width"),
    "toon_post": ("仕上げ", "Finish"),
    "toon_painterly": ("絵画調 (筆のタッチ)", "Painterly"),
    "toon_posterize": ("ポスター化 (色数を減らす)", "Posterize"),
    "toon_comic": ("白黒インク", "Comic Ink"),
    "toon_eevee_note": ("トゥーンは EEVEE で描画します", "Toon renders with EEVEE"),
    "fx_glow": ("光のにじみ", "Glow"),
    "fx_glow_thr": ("にじむ明るさのしきい値", "Glow Threshold"),
    "fx_diffusion": ("やわらかい拡散", "Soft Diffusion"),
    "fx_saturation": ("彩度", "Saturation"),
    "fx_vignette": ("色付き周辺減光", "Color Vignette"),
    "fx_painterly": ("やわらかい絵画調", "Soft Painterly"),
    "fx_shadow_tint": ("影の色味", "Shadow Tint"),
    "fx_highlight_tint": ("光の色味", "Highlight Tint"),
    "fx_vignette_color": ("周辺減光の色", "Vignette Color"),
    "fx_density": ("量", "Density"),
    "fx_size": ("大きさ", "Size"),
    "fx_pglow": ("発光", "Glow"),
    "fx_speed": ("動き", "Motion"),
    # Presets JSON
    "preset_save": ("現在設定を JSON 保存", "Save Preset JSON"),
    "preset_load": ("JSON プリセット読込", "Load Preset JSON"),
}


ADDON_ID = __package__.rpartition(".")[0] if __package__ else "brender"


def get_prefs(context=None):
    try:
        ctx = context or bpy.context
        addon = ctx.preferences.addons.get(ADDON_ID)
        return addon.preferences if addon is not None else None
    except Exception:
        return None


def is_ja(context=None) -> bool:
    prefs = get_prefs(context)
    lang = getattr(prefs, "language", "JA") if prefs is not None else "JA"
    if lang == "JA":
        return True
    if lang == "EN":
        return False
    try:
        locale = bpy.app.translations.locale or ""
    except Exception:
        locale = ""
    return locale.startswith("ja")


def tr(key: str, context=None) -> str:
    pair = STRINGS.get(key)
    if pair is None:
        return key
    return pair[0] if is_ja(context) else pair[1]


def msg(context, ja: str, en: str) -> str:
    return ja if is_ja(context) else en
