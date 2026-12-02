"""Complete Japanese (default) & English UI localization for Brender."""

from __future__ import annotations

import bpy

STRINGS: dict[str, tuple[str, str]] = {
    # Main tabs / header
    "panel_title": ("bRender スタジオ", "bRender Studio"),
    "mode_simple": ("シンプル", "Simple"),
    "mode_custom": ("カスタム", "Custom"),
    "mode_settings": ("設定", "Settings"),
    "lang_toggle": ("言語", "Language"),
    "sec_camera": ("1. カメラ & レンズ", "1. Camera & Lens"),
    "sec_space": ("2. 空間 & ライティング", "2. Space & Lighting"),
    "sec_optics": ("3. レンズ・光学効果", "3. Lens & Optics"),
    "sec_motion": ("5. 手ブレ・AF・自動露出", "5. Handheld, AF & Auto-Exposure"),
    "sec_output": ("6. 解像度 & 出力", "6. Resolution & Output"),
    "sec_queue": ("7. レンダーキュー", "7. Render Queue"),
    # Camera presets
    "cam_preset": ("カメラプロファイル", "Camera Profile"),
    "cam_apply": ("カメラを適用", "Apply Camera"),
    "cam_focal": ("焦点距離 (mm)", "Focal Length (mm)"),
    "cam_fstop": ("絞り (F値)", "Aperture (f-stop)"),
    "cam_sensor": ("センサー幅 (mm)", "Sensor Width (mm)"),
    "cam_anamorphic": ("アナモルフィック比率", "Anamorphic Ratio"),
    "cam_dof_enable": ("被写界深度 (ボケ)", "Depth of Field"),
    "cam_focus_selected": ("選択物にピントを合わせる", "Focus on Selected"),
    "cam_create_target": ("ピント用ターゲットを作成", "Create Focus Target"),
    "cam_shutter": ("シャッター角 (°)", "Shutter Angle (°)"),
    "cam_rolling": ("CMOS ローリングシャッター", "CMOS Rolling Shutter"),
    "cam_projection": ("投影方式", "Projection"),
    "sec_cctv": ("録画カメラ効果 (防犯カメラ・ドラレコ)", "Recorder FX (CCTV / Dashcam)"),
    "cctv_speed": ("車速", "Speed"),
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
    "space_apply": ("ライティングを作成", "Build Lighting"),
    "space_clear": ("ライティングを削除", "Remove Lighting"),
    "space_exposure": ("露出 (EV)", "Exposure (EV)"),
    "space_temp": ("色温度 (K)", "Color Temp (K)"),
    "space_key_power": ("キーライト強度", "Key Light Power"),
    "space_sun_elev": ("太陽高度 (°)", "Sun Elevation (°)"),
    "space_sun_rot": ("太陽方位 (°)", "Sun Rotation (°)"),
    "space_fog_density": ("霧の濃さ", "Fog Density"),
    "space_fog_aniso": ("光の筋の強さ", "Light Shaft Strength"),
    "space_hdri_strength": ("HDRI 明るさ", "HDRI Strength"),
    "space_hdri_rotation": ("HDRI 回転 (°)", "HDRI Rotation (°)"),
    # Optics
    "opt_enable": ("レンズ効果を有効にする", "Enable Lens Effects"),
    "opt_vp_comp": ("ビューポート表示", "Viewport Preview"),
    "opt_rebuild": ("レンズ効果を作り直す", "Rebuild Lens Effects"),
    "opt_master": ("全体の強さ", "Overall Strength"),
    "opt_halation": ("ハレーション (明部の赤いにじみ)", "Halation"),
    "opt_mist": ("にじみ (ブルーム)", "Bloom / Diffusion"),
    "opt_ca": ("色収差", "Chromatic Aberration"),
    "opt_distort": ("レンズ歪み", "Lens Distortion"),
    "opt_softness": ("周辺のぼけ", "Edge Softness"),
    "opt_vignette": ("周辺減光 (ビネット)", "Lens Vignette"),
    "opt_grain": ("粒状ノイズ", "Grain"),
    "opt_grain_size": ("粒子サイズ", "Grain Size"),
    "opt_contrast": ("コントラスト", "Contrast"),
    "opt_compare": ("前後比較", "Before / After"),
    # Surface Realizer & Audit
    "surf_title": ("4. 表面の質感", "4. Surface Detail"),
    "surf_apply": ("選択物に細かな凹凸・ムラを追加", "Add Surface Detail to Selected"),
    "surf_remove": ("選択物から凹凸・ムラを外す", "Remove Surface Detail"),
    "surf_bevel": ("角の丸み (mm)", "Micro Bevel (mm)"),
    "surf_rough_var": ("つやのムラ", "Roughness Variation"),
    "surf_bump": ("表面の細かな凹凸", "Surface Bump"),
    "surf_clamp_albedo": ("極端な白・黒を抑える", "Limit Extreme White / Black"),
    "audit_run": ("シーンをチェック", "Check Scene"),
    "audit_fix": ("指摘箇所を自動修正", "Auto-Fix Issues"),
    # Motion / Handheld / AF / AE
    "mot_preset": ("手ブレ種類", "Handheld Preset"),
    "opt_lofi_sensor": ("画質の粗さ (小型カメラ風)", "Lo-Fi Sensor"),
    "mot_apply": ("手ブレを適用", "Apply Shake"),
    "mot_clear": ("手ブレを解除", "Clear Shake"),
    "mot_intensity": ("手ブレ強度", "Shake Intensity"),
    "mot_breath": ("呼吸の揺れ", "Breathing Sway"),
    "mot_drift": ("腕のゆっくりした揺れ", "Arm Drift"),
    "mot_tremor": ("手の細かい震え", "Hand Tremor"),
    "mot_walk": ("歩行の上下動", "Walking Bounce"),
    "mot_af_bake": ("オートフォーカスの動きを記録", "Bake Autofocus"),
    "mot_ae_bake": ("自動露出の動きを記録", "Bake Auto-Exposure"),
    "mot_af_bake_short": ("AF を記録", "Bake AF"),
    "mot_ae_bake_short": ("自動露出を記録", "Bake AE"),
    "mot_af_baked": ("AF 記録済み (× で解除)", "AF baked (× to clear)"),
    "mot_ae_baked": ("自動露出 記録済み (露出スライダーで全体を上下)", "AE baked (exposure slider shifts it)"),
    "mot_ae_strength": ("自動露出の遅れ", "Auto-Exposure Delay"),
    "mot_blur_enable": ("モーションブラー", "Motion Blur"),
    # Output & Render
    "out_res_preset": ("解像度プリセット", "Resolution Preset"),
    "out_scale": ("解像度の倍率 (%)", "Render Scale (%)"),
    "out_quality": ("品質プリセット", "Quality Tier"),
    "out_samples": ("サンプル数", "Samples"),
    "out_denoise_detail": ("ノイズ除去 (細部を残す)", "Denoise (keep detail)"),
    "out_backend": ("レンダーエンジン", "Render Backend"),
    "out_video_fmt": ("動画形式", "Video Format"),
    "out_fps": ("フレームレート (fps)", "Frame Rate (fps)"),
    "out_render_img": ("静止画をレンダリング", "Render Still Image"),
    "out_render_vid": ("動画をレンダリング", "Render Video"),
    "out_name": ("ファイル名", "File Name"),
    "out_auto_version": ("連番で上書き防止 (_v001)", "Auto Version (_v001)"),
    "queue_render": ("キューを順番にレンダー", "Render Queue"),
    "queue_note": ("実行中は Blender を操作できません", "Blender is busy while the queue runs"),
    "out_export_passes": ("追加パスを出力 (深度・法線など)", "Export Extra Passes (depth, normal…)"),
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
    "toon_painterly": ("絵画風", "Painterly"),
    "toon_posterize": ("減色", "Posterize"),
    "toon_comic": ("白黒化", "Black & White"),
    "toon_eevee_note": ("トゥーンは EEVEE で描画します", "Toon renders with EEVEE"),
    "fx_glow": ("光のにじみ", "Glow"),
    "fx_glow_thr": ("にじみ始める明るさ", "Glow Threshold"),
    "fx_diffusion": ("全体のソフトさ", "Softness"),
    "fx_saturation": ("彩度", "Saturation"),
    "fx_vignette": ("周辺の色付け", "Color Vignette"),
    "fx_painterly": ("絵画風", "Painterly"),
    "fx_shadow_tint": ("暗部の色味", "Shadow Tint"),
    "fx_highlight_tint": ("明部の色味", "Highlight Tint"),
    "fx_vignette_color": ("周辺の色", "Vignette Color"),
    "fx_density": ("量", "Density"),
    "fx_size": ("大きさ", "Size"),
    "fx_pglow": ("発光", "Glow"),
    "fx_speed": ("動き", "Motion"),
    # Server render job
    "sec_server": ("8. サーバーレンダー", "8. Server Render"),
    "job_name": ("ジョブ名", "Job Name"),
    "job_pack": ("外部ファイルを同梱", "Pack External Files"),
    "job_compress": ("圧縮して保存", "Save Compressed"),
    "job_gpu": ("GPU 必須", "Require GPU"),
    "job_vram": ("必要 VRAM (GB)", "Min VRAM (GB)"),
    "job_quality": ("サーバーでの画質", "Server Quality"),
    "job_check": ("ジョブ内容をチェック", "Check Job"),
    "job_save": ("サーバー用に保存", "Save for Render Server"),
    # Presets JSON
    "preset_save": ("設定を保存 (JSON)", "Save Settings (JSON)"),
    "preset_load": ("設定を読み込み (JSON)", "Load Settings (JSON)"),
    # Updater & extension repository
    "upd_section": ("アップデート", "Updates"),
    "upd_available": ("新しいバージョンがあります", "Update available"),
    "upd_install_now": ("今すぐ更新", "Update Now"),
    "upd_check_now": ("更新を確認", "Check for Updates"),
    "upd_checking": ("更新を確認中…", "Checking for updates..."),
    "upd_installing": ("更新をインストール中…", "Installing update..."),
    "upd_up_to_date": ("最新バージョンです", "Up to date"),
    "upd_restart": ("更新済み (Blender を再起動)", "Updated (restart Blender)"),
    "upd_releases": ("変更履歴", "Release Notes"),
    "upd_offline": ("オンラインアクセスが無効です", "Online Access is disabled"),
    "upd_enable_online": ("ネットワーク設定を開く", "Open Network Settings"),
    "upd_auto_check": ("起動時に更新を自動確認", "Check for updates on startup"),
    "upd_auto_install": ("見つかったら自動で更新", "Install updates automatically"),
    "upd_repo_register": ("Blender 標準リポジトリを登録", "Add Blender Extension Repository"),
    "upd_repo_registered": ("Blender 標準リポジトリ登録済み", "Blender Extension Repository registered"),
    # Settings tab
    "settings_general": ("一般", "General"),
    "settings_auto_gpu": ("レンダー時に GPU を自動で使う", "Use GPU Automatically on Render"),
    "settings_version_section": ("バージョン情報", "Version Info"),
    "settings_version_current": ("現在のバージョン", "Current Version"),
    "settings_version_latest": ("最新バージョン", "Latest Version"),
    "settings_blender_version": ("Blender", "Blender"),
    "settings_install_mode": ("導入形式", "Install Type"),
    "settings_install_ext": ("エクステンション", "Extension"),
    "settings_install_legacy": ("アドオン", "Add-on"),
    "settings_last_checked": ("最終確認", "Last Checked"),
    "settings_not_checked": ("未確認", "Not checked yet"),
    "settings_github": ("GitHub", "GitHub"),
    "settings_prefs_unavailable": ("アドオン設定を取得できません", "Add-on preferences unavailable"),
    # Direct render server API
    "srv_section": ("レンダーサーバー連携", "Render Server Connection"),
    "srv_url": ("サーバー URL", "Server URL"),
    "srv_token": ("API キー", "API Key"),
    "srv_auto_download": ("完了時に自動でダウンロード", "Auto-download on completion"),
    "srv_test": ("接続テスト", "Test Connection"),
    "srv_testing": ("接続確認中…", "Testing connection..."),
    "srv_get_key": ("API キー発行ページ", "Get API Key"),
    "srv_open_settings": ("設定タブで API キーを設定", "Set API Key in Settings"),
    "srv_need_key": ("直接送信には API キーが必要です", "Set an API key to submit directly"),
    "srv_speed": ("速さ", "Speed"),
    "srv_submit": ("サーバーへ直接送信", "Submit to Render Server"),
    "srv_uploading": ("アップロード中", "Uploading"),
    "srv_downloading": ("ダウンロード中", "Downloading"),
    "srv_refresh": ("更新", "Refresh"),
    "srv_open_web": ("Web で開く", "Open Web"),
    "srv_open_dir": ("保存先を開く", "Open Folder"),
    "srv_recent_jobs": ("最近のジョブ", "Recent Jobs"),
    "srv_no_jobs": ("ジョブはまだありません", "No jobs yet"),
    "srv_cancel": ("停止", "Cancel"),
    "srv_retry": ("再実行", "Retry"),
    "srv_download": ("保存", "Download"),
    "srv_saved": ("保存済み", "Saved"),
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
