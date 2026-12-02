"""Japanese/English N-Panel UI for Brender Studio (Simple <-> Custom), split into collapsible sub-panels."""

from __future__ import annotations

import time

import bpy

from ..core import camera_rig, fantasy_fx, i18n, render_client, updater
from ..core import render_job
from ..core.i18n import tr

_CATEGORY = "bRender"
_PARENT = "BRENDER_PT_main"


def _draw_settings_tab(layout, context) -> None:
    prefs = i18n.get_prefs(context)
    upd = updater.get_state_snapshot()

    # 1. Language & general preferences
    gen_box = layout.box()
    gen_box.label(text=tr("settings_general", context), icon="PREFERENCES")
    if prefs is not None:
        row_lang = gen_box.row(align=True)
        row_lang.label(text=tr("lang_toggle", context), icon="WORLD")
        row_lang.prop(prefs, "language", text="")
        gen_box.prop(prefs, "auto_gpu", text=tr("settings_auto_gpu", context))
    else:
        gen_box.label(text=tr("settings_prefs_unavailable", context), icon="INFO")

    # 1b. Direct render server connection
    srv_box = layout.box()
    srv_box.label(text=tr("srv_section", context), icon="NETWORK_DRIVE")
    if prefs is not None:
        srv_state = render_client.get_state_snapshot()
        scol = srv_box.column(align=True)
        scol.prop(prefs, "server_url", text=tr("srv_url", context))
        scol.prop(prefs, "server_api_token", text=tr("srv_token", context))
        scol.prop(prefs, "server_auto_download", text=tr("srv_auto_download", context))
        if srv_state.busy == "testing":
            srv_box.label(text=tr("srv_testing", context), icon="SORTTIME")
        elif srv_state.last_error_ja or srv_state.last_error_en:
            err = srv_state.last_error_ja if i18n.is_ja(context) else srv_state.last_error_en
            srv_box.label(text=err[:100], icon="ERROR")
        elif srv_state.connected and (srv_state.last_message_ja or srv_state.last_message_en):
            info = srv_state.last_message_ja if i18n.is_ja(context) else srv_state.last_message_en
            srv_box.label(text=info[:100], icon="CHECKMARK")
        srow = srv_box.row(align=True)
        srow.enabled = srv_state.busy == "idle"
        srow.operator("brender.server_test", text=tr("srv_test", context), icon="CHECKMARK")
        srow.operator("brender.server_open_api_keys", text=tr("srv_get_key", context), icon="URL")
    else:
        srv_box.label(text=tr("settings_prefs_unavailable", context), icon="INFO")

    # 2. Updates
    upd_box = layout.box()
    upd_box.label(text=tr("upd_section", context), icon="FILE_REFRESH")

    if upd.status == "checking":
        upd_box.label(text=tr("upd_checking", context), icon="SORTTIME")
    elif upd.status == "installing":
        upd_box.label(text=tr("upd_installing", context), icon="SORTTIME")
    elif upd.status == "update_available" and upd.latest is not None:
        upd_box.label(text=f"{tr('upd_available', context)}: v{upd.latest.version}", icon="INFO")
    elif upd.status == "updated" and upd.updated_version:
        upd_box.label(text=f"v{upd.updated_version} — {tr('upd_restart', context)}", icon="CHECKMARK")
    elif upd.status == "up_to_date":
        upd_box.label(text=f"{tr('upd_up_to_date', context)} (v{upd.current_version})", icon="CHECKMARK")
    elif upd.status == "offline":
        upd_box.label(text=tr("upd_offline", context), icon="ERROR")
        if hasattr(bpy.ops, "extensions") and hasattr(bpy.ops.extensions, "userpref_show_online"):
            upd_box.operator("extensions.userpref_show_online", text=tr("upd_enable_online", context), icon="INTERNET")
    elif upd.status == "error":
        err = upd.error_ja if i18n.is_ja(context) else upd.error_en
        if err:
            upd_box.label(text=err[:120], icon="ERROR")

    if upd.last_checked_at > 0:
        ts_text = time.strftime("%Y-%m-%d %H:%M", time.localtime(upd.last_checked_at))
    else:
        ts_text = tr("settings_not_checked", context)
    upd_box.label(text=f"{tr('settings_last_checked', context)}: {ts_text}", icon="TIME")

    if upd.status == "update_available" and upd.latest is not None:
        row_inst = upd_box.row(align=True)
        row_inst.scale_y = 1.25
        row_inst.operator("brender.install_update", text=tr("upd_install_now", context), icon="IMPORT")

    row_chk = upd_box.row(align=True)
    row_chk.enabled = upd.status not in ("checking", "installing")
    row_chk.operator("brender.check_update", text=tr("upd_check_now", context), icon="FILE_REFRESH")

    if prefs is not None:
        ucol = upd_box.column(align=True)
        ucol.prop(prefs, "auto_check_updates", text=tr("upd_auto_check", context))
        sub = ucol.column(align=True)
        sub.enabled = prefs.auto_check_updates
        sub.prop(prefs, "auto_install_updates", text=tr("upd_auto_install", context))

    repo_row = upd_box.row(align=True)
    if updater.is_extension_repo_registered():
        repo_row.label(text=tr("upd_repo_registered", context), icon="CHECKMARK")
    else:
        repo_row.operator("brender.register_extension_repo", text=tr("upd_repo_register", context), icon="PACKAGE")

    # 3. Version information
    ver_box = layout.box()
    ver_box.label(text=tr("settings_version_section", context), icon="INFO")
    vcol = ver_box.column(align=True)
    vcol.label(text=f"{tr('settings_version_current', context)}: v{upd.current_version}")
    if upd.latest is not None:
        vcol.label(text=f"{tr('settings_version_latest', context)}: v{upd.latest.version}")
    vcol.label(text=f"{tr('settings_blender_version', context)}: {bpy.app.version_string}")
    repo_module, _ = updater.get_install_target()
    if repo_module:
        install_text = f"{tr('settings_install_ext', context)} ({repo_module})"
    else:
        install_text = tr("settings_install_legacy", context)
    vcol.label(text=f"{tr('settings_install_mode', context)}: {install_text}")

    link_row = ver_box.row(align=True)
    link_row.operator("brender.open_releases", text=tr("upd_releases", context), icon="URL")
    link_row.operator("brender.open_website", text=tr("settings_github", context), icon="WORLD")


class _BrenderSubPanel:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = _CATEGORY
    bl_parent_id = _PARENT
    bl_label = ""
    bl_options = {"DEFAULT_CLOSED"}
    title_key = ""
    title_icon = "NONE"

    @classmethod
    def poll(cls, context):
        scene = getattr(context, "scene", None)
        return scene is not None and hasattr(scene, "brender") and scene.brender.ui_mode != "SETTINGS"

    def draw_header(self, context):
        self.layout.label(text=tr(self.title_key, context), icon=self.title_icon)

    @staticmethod
    def is_custom(context) -> bool:
        return context.scene.brender.ui_mode == "CUSTOM"


class BRENDER_PT_main(bpy.types.Panel):
    bl_idname = _PARENT
    bl_label = "bRender"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = _CATEGORY

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        is_settings = props.ui_mode == "SETTINGS"

        if not is_settings:
            upd = updater.get_state_snapshot()
            if upd.status == "installing":
                box = layout.box()
                box.label(text=tr("upd_installing", context), icon="SORTTIME")
            elif upd.status == "update_available" and upd.latest is not None:
                box = layout.box()
                box.label(text=f"{tr('upd_available', context)}: v{upd.latest.version}", icon="INFO")
                urow = box.row(align=True)
                urow.operator("brender.install_update", text=tr("upd_install_now", context), icon="IMPORT")
                urow.operator("brender.open_releases", text=tr("upd_releases", context), icon="URL")
            elif upd.status == "updated" and upd.updated_version:
                box = layout.box()
                box.label(text=f"v{upd.updated_version} — {tr('upd_restart', context)}", icon="CHECKMARK")

        row_tabs = layout.row(align=True)
        row_tabs.scale_y = 1.15
        for mode_id, key, icon in (
            ("SIMPLE", "mode_simple", "NONE"),
            ("CUSTOM", "mode_custom", "NONE"),
            ("SETTINGS", "mode_settings", "PREFERENCES"),
        ):
            row_tabs.prop_enum(props, "ui_mode", mode_id, text=tr(key, context), icon=icon)

        if is_settings:
            _draw_settings_tab(layout, context)
            return

        row = layout.row(align=True)
        row.scale_y = 1.2
        for style_id, key in (("PHOTOREAL", "style_photoreal"), ("TOON", "style_toon"), ("FANTASY", "style_fantasy")):
            row.prop_enum(props, "render_style", style_id, text=tr(key, context))


class BRENDER_PT_camera(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_camera"
    title_key = "sec_camera"
    title_icon = "CAMERA_DATA"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        layout.prop(props, "camera_preset", text="")
        row = layout.row(align=True)
        row.scale_y = 1.25
        row.operator("brender.apply_camera_profile", text=tr("cam_apply", context), icon="CHECKMARK")

        row_af = layout.row(align=True)
        row_af.operator("brender.focus_active", text=tr("cam_focus_selected", context), icon="PIVOT_CURSOR")
        row_af.operator("brender.create_af_target", text="AF", icon="EMPTY_AXIS")

        if self.is_custom(context):
            col = layout.column(align=True)
            col.prop(props, "focal_length", text=tr("cam_focal", context))
            col.prop(props, "fstop", text=tr("cam_fstop", context))
            col.prop(props, "sensor_width", text=tr("cam_sensor", context))
            col.prop(props, "anamorphic_ratio", text=tr("cam_anamorphic", context))
            col.prop(props, "use_dof", text=tr("cam_dof_enable", context))
            col.separator()
            col.prop(props, "shutter_angle", text=tr("cam_shutter", context))
            col.prop(props, "rolling_shutter", text=tr("cam_rolling", context))
            col.prop(props, "camera_projection", text=tr("cam_projection", context))


class BRENDER_PT_cctv(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_cctv"
    bl_parent_id = "BRENDER_PT_camera"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        props = context.scene.brender
        self.layout.prop(props, "cctv_enabled", text="")
        self.layout.label(text=tr("sec_cctv", context), icon="VIEW_CAMERA")

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        layout.enabled = props.cctv_enabled

        col = layout.column(align=True)
        col.prop(props, "cctv_osd", text=tr("cctv_osd", context))
        sub = col.column(align=True)
        sub.enabled = props.cctv_osd
        sub.prop(props, "cctv_label", text=tr("cctv_label", context))
        sub.prop(props, "cctv_start_time", text=tr("cctv_start", context))
        sub.prop(props, "cctv_date_format", text=tr("cctv_date_fmt", context))
        row = sub.row(align=True)
        row.prop(props, "cctv_show_rec", text="REC", toggle=True)
        row.prop(props, "cctv_show_speed", text=tr("cctv_speed", context), toggle=True)
        sub2 = row.row(align=True)
        sub2.enabled = props.cctv_show_speed
        sub2.prop(props, "cctv_speed_unit", text="")
        sub.prop(props, "cctv_osd_size", text=tr("cctv_osd_size", context))
        sub.prop(props, "cctv_osd_background", text=tr("cctv_osd_bg", context))
        sub.label(text=tr("cctv_osd_note", context), icon="INFO")

        col = layout.column(align=True)
        row = col.row(align=True)
        row.prop(props, "cctv_ir_night", text=tr("cctv_ir", context), toggle=True, icon="LIGHT_SPOT")
        sub = row.row(align=True)
        sub.enabled = props.cctv_ir_night
        sub.prop(props, "cctv_ir_strength", text="")
        col.prop(props, "cctv_stutter", text=tr("cctv_stutter", context))
        col.prop(props, "cctv_compression", text=tr("cctv_compression", context))


class BRENDER_PT_toon(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_toon"
    title_key = "sec_toon"
    title_icon = "SHADING_SOLID"

    @classmethod
    def poll(cls, context):
        return _BrenderSubPanel.poll(context) and context.scene.brender.render_style == "TOON"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        custom = self.is_custom(context)

        layout.prop(props, "toon_preset", text="")
        layout.operator("brender.reapply_style", text=tr("style_reapply", context), icon="FILE_REFRESH")

        col = layout.column(align=True)
        col.label(text=tr("toon_shading", context))
        col.prop(props, "toon_steps", text=tr("toon_steps", context))
        col.prop(props, "toon_shadow_color", text=tr("toon_shadow", context))
        if custom:
            col.prop(props, "toon_softness", text=tr("toon_soft", context))
            col.prop(props, "toon_specular", text=tr("toon_spec", context))
            row = col.row(align=True)
            row.prop(props, "toon_rim", text=tr("toon_rim", context))
            row.prop(props, "toon_rim_color", text="")
        else:
            col.prop(props, "toon_rim", text=tr("toon_rim", context))

        col = layout.column(align=True)
        col.label(text=tr("toon_outline", context))
        col.prop(props, "toon_outline_method", text="")
        if props.toon_outline_method != "NONE":
            row = col.row(align=True)
            row.prop(props, "toon_outline_width", text=tr("toon_line_width", context))
            row.prop(props, "toon_outline_color", text="")

        col = layout.column(align=True)
        col.label(text=tr("toon_post", context))
        row = col.row(align=True)
        row.prop(props, "toon_painterly", text=tr("toon_painterly", context))
        if custom:
            row.prop(props, "toon_painterly_size", text="")
        col.prop(props, "toon_posterize", text=tr("toon_posterize", context))
        col.prop(props, "toon_comic", text=tr("toon_comic", context))
        layout.label(text=tr("toon_eevee_note", context), icon="INFO")


class BRENDER_PT_fantasy(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_fantasy"
    title_key = "sec_fantasy"
    title_icon = "OUTLINER_OB_LIGHTPROBE"

    @classmethod
    def poll(cls, context):
        return _BrenderSubPanel.poll(context) and context.scene.brender.render_style == "FANTASY"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        custom = self.is_custom(context)

        layout.prop(props, "fantasy_look", text="")
        col = layout.column(align=True)
        col.prop(props, "fx_glow", text=tr("fx_glow", context))
        col.prop(props, "fx_diffusion", text=tr("fx_diffusion", context))
        col.prop(props, "fx_saturation", text=tr("fx_saturation", context))
        col.prop(props, "fx_vignette", text=tr("fx_vignette", context))
        if custom:
            col.prop(props, "fx_glow_threshold", text=tr("fx_glow_thr", context))
            col.prop(props, "fx_painterly", text=tr("fx_painterly", context))
            row = col.row(align=True)
            row.prop(props, "fx_shadow_tint", text=tr("fx_shadow_tint", context))
            row = col.row(align=True)
            row.prop(props, "fx_highlight_tint", text=tr("fx_highlight_tint", context))
            row = col.row(align=True)
            row.prop(props, "fx_vignette_color", text=tr("fx_vignette_color", context))


class BRENDER_PT_fantasy_fx(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_fantasy_fx"
    bl_parent_id = "BRENDER_PT_fantasy"
    title_key = "sec_fx"
    title_icon = "PARTICLES"

    @classmethod
    def poll(cls, context):
        return _BrenderSubPanel.poll(context) and context.scene.brender.render_style == "FANTASY"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        row = layout.row(align=True)
        row.prop(props, "fx_particle_type", text="")
        row.operator("brender.fx_add", text="", icon="ADD")
        row.operator("brender.fx_remove_all", text="", icon="TRASH")
        active = fantasy_fx.active_fx(context.scene)
        if active:
            names = [
                (fantasy_fx.FX_TYPES[a].name_ja if i18n.is_ja(context) else fantasy_fx.FX_TYPES[a].name_en)
                for a in active if a in fantasy_fx.FX_TYPES
            ]
            layout.label(text=" / ".join(names), icon="CHECKMARK")
        col = layout.column(align=True)
        col.prop(props, "fx_particle_density", text=tr("fx_density", context))
        col.prop(props, "fx_particle_size", text=tr("fx_size", context))
        col.prop(props, "fx_particle_glow", text=tr("fx_pglow", context))
        col.prop(props, "fx_particle_speed", text=tr("fx_speed", context))


class BRENDER_PT_space(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_space"
    title_key = "sec_space"
    title_icon = "LIGHT_SUN"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        custom = self.is_custom(context)
        is_hdri = props.space_preset == "HDRI_ENVIRONMENT"

        layout.prop(props, "space_preset", text="")
        if is_hdri:
            layout.prop(props, "hdri_path", text="")
        row = layout.row(align=True)
        row.scale_y = 1.2
        row.operator("brender.build_space_rig", text=tr("space_apply", context), icon="LIGHT_AREA")
        row.operator("brender.clear_space_rig", text="", icon="TRASH")

        col = layout.column(align=True)
        col.prop(props, "exposure_ev", text=tr("space_exposure", context))
        if is_hdri:
            col.prop(props, "hdri_strength", text=tr("space_hdri_strength", context))
            col.prop(props, "hdri_rotation", text=tr("space_hdri_rotation", context))
        col.prop(props, "fog_density", text=tr("space_fog_density", context))
        if custom:
            col.prop(props, "color_temp_k", text=tr("space_temp", context))
            col.prop(props, "key_power", text=tr("space_key_power", context))
            col.prop(props, "sun_elevation", text=tr("space_sun_elev", context))
            col.prop(props, "sun_rotation", text=tr("space_sun_rot", context))
            col.prop(props, "fog_anisotropy", text=tr("space_fog_aniso", context))


class BRENDER_PT_optics(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_optics"
    title_key = "sec_optics"
    title_icon = "SHADERFX"

    @classmethod
    def poll(cls, context):
        return _BrenderSubPanel.poll(context) and context.scene.brender.render_style != "TOON"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        custom = self.is_custom(context)

        row = layout.row(align=True)
        row.prop(props, "optics_enabled", text=tr("opt_enable", context))
        row.operator("brender.rebuild_optics", text="", icon="FILE_REFRESH")

        row_vp = layout.row(align=True)
        row_vp.enabled = props.optics_enabled
        row_vp.prop(props, "viewport_compositor", text=tr("opt_vp_comp", context))

        row_cmp = layout.row(align=True)
        row_cmp.prop(props, "compare_enabled", text=tr("opt_compare", context), toggle=True, icon="SPLIT_HORIZONTAL")
        sub = row_cmp.row(align=True)
        sub.enabled = props.compare_enabled
        sub.prop(props, "compare_split", text="")

        col = layout.column(align=True)
        col.prop(props, "optics_master", text=tr("opt_master", context))
        if not custom:
            col.prop(props, "opt_mist", text=tr("opt_mist", context))
            col.prop(props, "opt_grain", text=tr("opt_grain", context))
        else:
            col.prop(props, "opt_halation", text=tr("opt_halation", context))
            col.prop(props, "opt_mist", text=tr("opt_mist", context))
            col.prop(props, "opt_ca", text=tr("opt_ca", context))
            col.prop(props, "opt_distortion", text=tr("opt_distort", context))
            col.prop(props, "opt_softness", text=tr("opt_softness", context))
            col.prop(props, "opt_vignette", text=tr("opt_vignette", context))
            col.prop(props, "opt_grain", text=tr("opt_grain", context))
            col.prop(props, "opt_grain_size", text=tr("opt_grain_size", context))
            col.prop(props, "opt_lofi_sensor", text=tr("opt_lofi_sensor", context))
            col.prop(props, "opt_contrast", text=tr("opt_contrast", context))


class BRENDER_PT_surface(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_surface"
    title_key = "surf_title"
    title_icon = "MATERIAL"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return _BrenderSubPanel.poll(context) and context.scene.brender.render_style == "PHOTOREAL"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        row_s = layout.row(align=True)
        row_s.operator("brender.inject_surface", text=tr("surf_apply", context), icon="MOD_BEVEL")
        row_s.operator("brender.remove_surface", text="", icon="X")
        if self.is_custom(context):
            scol = layout.column(align=True)
            scol.prop(props, "surf_bevel_mm", text=tr("surf_bevel", context))
            scol.prop(props, "surf_rough_var", text=tr("surf_rough_var", context))
            scol.prop(props, "surf_bump", text=tr("surf_bump", context))
            scol.prop(props, "surf_clamp_albedo", text=tr("surf_clamp_albedo", context))

        row_au = layout.row(align=True)
        row_au.operator("brender.run_audit", text=tr("audit_run", context), icon="VIEWZOOM")
        row_au.operator("brender.autofix_audit", text=tr("audit_fix", context), icon="TOOL_SETTINGS")
        if props.last_audit_summary:
            box = layout.box()
            for part in props.last_audit_summary.split(" | ")[:4]:
                box.label(text=part, icon="INFO")


class BRENDER_PT_motion(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_motion"
    title_key = "sec_motion"
    title_icon = "FORCE_TURBULENCE"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        props = scene.brender

        layout.prop(props, "handheld_preset", text="")
        layout.prop(props, "shake_intensity", text=tr("mot_intensity", context))
        row_m = layout.row(align=True)
        row_m.operator("brender.apply_shake", text=tr("mot_apply", context), icon="PLAY")
        row_m.operator("brender.clear_shake", text="", icon="TRASH")

        if self.is_custom(context):
            mcol = layout.column(align=True)
            mcol.prop(props, "shake_breath", text=tr("mot_breath", context))
            mcol.prop(props, "shake_drift", text=tr("mot_drift", context))
            mcol.prop(props, "shake_tremor", text=tr("mot_tremor", context))
            mcol.prop(props, "shake_walk", text=tr("mot_walk", context))
            mcol.prop(props, "motion_blur_enabled", text=tr("mot_blur_enable", context))
            mcol.separator()
            mcol.prop(props, "ae_lag_strength", text=tr("mot_ae_strength", context))

        col = layout.column(align=True)
        row_af = col.row(align=True)
        row_af.operator("brender.bake_af", text=tr("mot_af_bake_short", context), icon="CON_TRACKTO")
        row_af.operator("brender.clear_af_bake", text="", icon="X")
        row_ae = col.row(align=True)
        row_ae.operator("brender.bake_ae", text=tr("mot_ae_bake_short", context), icon="LIGHT")
        row_ae.operator("brender.clear_ae_bake", text="", icon="X")

        if camera_rig.has_af_bake(scene) or camera_rig.has_ae_bake(scene):
            info = layout.column(align=True)
            if camera_rig.has_af_bake(scene):
                info.label(text=tr("mot_af_baked", context), icon="KEYTYPE_KEYFRAME_VEC")
            if camera_rig.has_ae_bake(scene):
                info.label(text=tr("mot_ae_baked", context), icon="KEYTYPE_KEYFRAME_VEC")


class BRENDER_PT_output(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_output"
    title_key = "sec_output"
    title_icon = "OUTPUT"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender

        layout.prop(props, "res_preset", text="")
        row_q = layout.row(align=True)
        row_q.prop(props, "render_scale", text="")
        row_q.prop(props, "quality_tier", text="")
        layout.prop(props, "render_backend_id", text=tr("out_backend", context))

        if self.is_custom(context):
            ocol = layout.column(align=True)
            ocol.prop(props, "video_format", text=tr("out_video_fmt", context))
            ocol.prop(props, "fps", text=tr("out_fps", context))
            ocol.prop(props, "detail_denoise", text=tr("out_denoise_detail", context))
            row_sp = ocol.row(align=True)
            row_sp.prop(props, "custom_samples_override", text="")
            sub_sp = row_sp.row()
            sub_sp.enabled = props.custom_samples_override
            sub_sp.prop(props, "custom_samples", text=tr("out_samples", context))
            ocol.prop(props, "enable_multipass_hook", text=tr("out_export_passes", context))

        fcol = layout.column(align=True)
        row_dir = fcol.row(align=True)
        row_dir.prop(props, "output_dir", text="")
        row_dir.operator("brender.open_output_dir", text="", icon="FILE_FOLDER")
        fcol.prop(props, "output_name", text=tr("out_name", context))
        fcol.prop(props, "output_auto_version", text=tr("out_auto_version", context))

        row_r = layout.row(align=True)
        row_r.scale_y = 1.4
        row_r.operator("brender.render_still", text=tr("out_render_img", context), icon="RENDER_STILL")
        row_r.operator("brender.render_video", text=tr("out_render_vid", context), icon="RENDER_ANIMATION")

        if self.is_custom(context):
            row_js = layout.row(align=True)
            row_js.operator("brender.save_preset", text=tr("preset_save", context), icon="EXPORT")
            row_js.operator("brender.load_preset", text=tr("preset_load", context), icon="IMPORT")


class BRENDER_UL_queue(bpy.types.UIList):
    bl_idname = "BRENDER_UL_queue"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "enabled", text="")
        if item.camera is not None:
            row.label(text=item.camera.name, icon="OUTLINER_OB_CAMERA")
        else:
            row.label(text="—", icon="ERROR")
        row.prop(item, "mode", text="")


class BRENDER_PT_queue(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_queue"
    title_key = "sec_queue"
    title_icon = "SEQ_STRIP_DUPLICATE"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender

        row = layout.row()
        row.template_list("BRENDER_UL_queue", "", props, "queue", props, "queue_index", rows=3)
        side = row.column(align=True)
        side.operator("brender.queue_add", text="", icon="ADD")
        side.operator("brender.queue_remove", text="", icon="REMOVE")
        side.separator()
        side.operator("brender.queue_add_all", text="", icon="OUTLINER_OB_CAMERA")

        if 0 <= props.queue_index < len(props.queue):
            layout.prop(props.queue[props.queue_index], "camera", text="")

        row_r = layout.row()
        row_r.scale_y = 1.3
        row_r.operator("brender.queue_render", text=tr("queue_render", context), icon="RENDER_RESULT")
        layout.label(text=tr("queue_note", context), icon="INFO")


def _format_eta(seconds) -> str:
    if not seconds or seconds <= 0:
        return ""
    sec = int(seconds)
    if sec < 60:
        return f"{sec}s"
    return f"{(sec + 59) // 60}m"


class BRENDER_PT_server(_BrenderSubPanel, bpy.types.Panel):
    bl_idname = "BRENDER_PT_server"
    title_key = "sec_server"
    title_icon = "NETWORK_DRIVE"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        ja = i18n.is_ja(context)
        srv = render_client.get_state_snapshot()
        configured = render_client.is_configured(context)

        col = layout.column(align=True)
        col.prop(props, "job_name", text=tr("job_name", context))
        col.prop(props, "job_source", text="")
        if props.job_source == "CURRENT":
            col.prop(props, "job_type", text="")
        col = layout.column(align=True)
        col.label(text=tr("job_quality", context))
        col.prop(props, "job_quality", text="")
        col.prop(props, "job_speed", text=tr("srv_speed", context))
        est = render_job.estimate_job(context.scene, props)
        if est:
            col.label(text=est["label_ja"] if ja else est["label_en"],
                      icon="ERROR" if est["heavy"] else "TIME")
        col = layout.column(align=True)
        col.prop(props, "job_pack", text=tr("job_pack", context))
        col.prop(props, "job_compress", text=tr("job_compress", context))
        row = col.row(align=True)
        row.prop(props, "job_require_gpu", text=tr("job_gpu", context), toggle=True)
        row.prop(props, "job_vram_gb", text=tr("job_vram", context))

        # Primary direct submission or settings shortcut
        if configured:
            row_sub = layout.row()
            row_sub.scale_y = 1.35
            row_sub.enabled = srv.busy == "idle"
            row_sub.operator("brender.server_submit", text=tr("srv_submit", context), icon="EXPORT")
        else:
            tip = layout.box()
            tip.label(text=tr("srv_need_key", context), icon="INFO")
            tip.operator("brender.open_settings_tab", text=tr("srv_open_settings", context), icon="PREFERENCES")

        row_tools = layout.row(align=True)
        row_tools.operator("brender.job_check", text=tr("job_check", context), icon="VIEWZOOM")
        row_tools.operator("brender.job_save", text=tr("job_save", context), icon="FILE_TICK")

        # Live transfer / status feedback
        if srv.busy == "uploading" and srv.upload_total > 0:
            pct = min(100.0, srv.upload_sent * 100.0 / srv.upload_total)
            mb_sent = srv.upload_sent / (1024 * 1024)
            mb_tot = srv.upload_total / (1024 * 1024)
            pbox = layout.box()
            pbox.label(
                text=f"{tr('srv_uploading', context)}: {pct:.0f}% ({mb_sent:.1f}/{mb_tot:.1f} MB)",
                icon="SORTTIME",
            )
        elif srv.busy == "downloading":
            pbox = layout.box()
            if srv.download_total > 0:
                pct = min(100.0, srv.download_received * 100.0 / srv.download_total)
                pbox.label(text=f"{tr('srv_downloading', context)}: {pct:.0f}% {srv.download_label[:30]}", icon="IMPORT")
            else:
                pbox.label(text=f"{tr('srv_downloading', context)}… {srv.download_label[:30]}", icon="IMPORT")

        if srv.last_error_ja or srv.last_error_en:
            ebox = layout.box()
            ebox.label(text=(srv.last_error_ja if ja else srv.last_error_en)[:100], icon="ERROR")
        elif srv.last_message_ja or srv.last_message_en:
            mbox = layout.box()
            mbox.label(text=(srv.last_message_ja if ja else srv.last_message_en)[:100], icon="CHECKMARK")
            if srv.last_saved_dir:
                mbox.operator("brender.server_open_saved_dir", text=tr("srv_open_dir", context), icon="FILE_FOLDER")

        # Recent server jobs & controls
        if configured:
            jbox = layout.box()
            hdr = jbox.row(align=True)
            hdr.label(text=tr("srv_recent_jobs", context), icon="TIME")
            rbtn = hdr.row(align=True)
            rbtn.enabled = srv.busy == "idle"
            rbtn.operator("brender.server_refresh", text="", icon="FILE_REFRESH")
            hdr.operator("brender.server_open_web", text="", icon="URL")
            if not srv.jobs:
                jbox.label(text=tr("srv_no_jobs", context))
            else:
                for job in srv.jobs[:5]:
                    jid = str(job.get("job_id") or "")
                    title = str(job.get("label") or job.get("filename") or jid)[:26]
                    status = str(job.get("status") or "")
                    status_label = str(job.get("status_label") or status) if ja else status
                    prog = job.get("progress") if isinstance(job.get("progress"), dict) else {}
                    done = int(prog.get("frames_done") or 0)
                    total = int(prog.get("frames_total") or 0)
                    pct = float(prog.get("percent") or 0.0)
                    eta = _format_eta(prog.get("eta_seconds"))

                    item_col = jbox.column(align=True)
                    top = item_col.row(align=True)
                    icon = "CHECKMARK" if status == "completed" else ("ERROR" if status in ("failed", "rejected") else "TIME")
                    top.label(text=title, icon=icon)
                    if status == "rendering" and total > 0:
                        detail = f"{status_label} {pct:.0f}% ({done}/{total})" + (f" ~{eta}" if eta else "")
                    elif status in ("queued", "starting", "validating", "encoding") and job.get("status_message") and ja:
                        detail = str(job["status_message"])[:42]
                    else:
                        detail = status_label
                    item_col.label(text=detail)

                    if status in ("failed", "rejected") and isinstance(job.get("error"), dict):
                        err_msg = str(job["error"].get("message") or job["error"].get("code") or "")[:48]
                        if err_msg:
                            item_col.label(text=err_msg, icon="ERROR")

                    arow = item_col.row(align=True)
                    if job.get("can_cancel"):
                        op = arow.operator("brender.server_cancel", text=tr("srv_cancel", context), icon="CANCEL")
                        op.job_id = jid
                    if job.get("can_retry"):
                        op = arow.operator("brender.server_retry", text=tr("srv_retry", context), icon="FILE_REFRESH")
                        op.job_id = jid
                    if status == "completed" and job.get("outputs"):
                        dl_label = tr("srv_saved", context) if jid in srv.downloaded_files else tr("srv_download", context)
                        dl_row = arow.row(align=True)
                        dl_row.enabled = srv.busy == "idle"
                        op = dl_row.operator("brender.server_download", text=dl_label, icon="IMPORT")
                        op.job_id = jid

        if props.job_last_report:
            box = layout.box()
            for part in props.job_last_report.split(" | ")[:6]:
                box.label(text=part)


CLASSES = (
    BRENDER_PT_main,
    BRENDER_PT_camera,
    BRENDER_PT_cctv,
    BRENDER_PT_toon,
    BRENDER_PT_fantasy,
    BRENDER_PT_fantasy_fx,
    BRENDER_PT_space,
    BRENDER_PT_optics,
    BRENDER_PT_surface,
    BRENDER_PT_motion,
    BRENDER_PT_output,
    BRENDER_UL_queue,
    BRENDER_PT_queue,
    BRENDER_PT_server,
)
