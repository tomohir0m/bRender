"""2-Tier Japanese/English N-Panel UI for Brender Studio (Simple <-> Custom)."""

from __future__ import annotations

import bpy

from ..core.i18n import tr


class BRENDER_PT_main(bpy.types.Panel):
    bl_idname = "BRENDER_PT_main"
    bl_label = "bRender"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "bRender"

    def draw(self, context):
        layout = self.layout
        props = context.scene.brender
        custom = props.ui_mode == "CUSTOM"

        # Header: Simple / Custom Mode + Language switch
        top = layout.box()
        row = top.row(align=True)
        row.prop(props, "ui_mode", expand=True)
        row_lang = top.row(align=True)
        row_lang.label(text=tr("lang_toggle", context), icon="WORLD")
        row_lang.prop(props, "ui_language", expand=True)

        # ------------------------------------------------------------------
        # 1. CAMERA & LENS
        # ------------------------------------------------------------------
        box = layout.box()
        box.label(text=tr("sec_camera", context), icon="CAMERA_DATA")
        box.prop(props, "camera_preset", text="")
        row = box.row(align=True)
        row.scale_y = 1.25
        row.operator("brender.apply_camera_profile", text=tr("cam_apply", context), icon="CHECKMARK")

        row_af = box.row(align=True)
        row_af.operator("brender.focus_active", text=tr("cam_focus_selected", context), icon="PIVOT_CURSOR")
        row_af.operator("brender.create_af_target", text="AF", icon="EMPTY_AXIS")

        if custom:
            col = box.column(align=True)
            col.prop(props, "focal_length", text=tr("cam_focal", context))
            col.prop(props, "fstop", text=tr("cam_fstop", context))
            col.prop(props, "sensor_width", text=tr("cam_sensor", context))
            col.prop(props, "anamorphic_ratio", text=tr("cam_anamorphic", context))
            col.prop(props, "use_dof", text=tr("cam_dof_enable", context))
            col.separator()
            col.prop(props, "shutter_angle", text=tr("cam_shutter", context))
            col.prop(props, "rolling_shutter", text=tr("cam_rolling", context))

        # ------------------------------------------------------------------
        # 2. SPACE & LIGHTING
        # ------------------------------------------------------------------
        box = layout.box()
        box.label(text=tr("sec_space", context), icon="LIGHT_SUN")
        box.prop(props, "space_preset", text="")
        row = box.row(align=True)
        row.scale_y = 1.2
        row.operator("brender.build_space_rig", text=tr("space_apply", context), icon="LIGHT_AREA")
        row.operator("brender.clear_space_rig", text="", icon="TRASH")

        col = box.column(align=True)
        col.prop(props, "exposure_ev", text=tr("space_exposure", context))
        col.prop(props, "fog_density", text=tr("space_fog_density", context))
        if custom:
            col.prop(props, "color_temp_k", text=tr("space_temp", context))
            col.prop(props, "key_power", text=tr("space_key_power", context))
            col.prop(props, "sun_elevation", text=tr("space_sun_elev", context))
            col.prop(props, "sun_rotation", text=tr("space_sun_rot", context))
            col.prop(props, "fog_anisotropy", text=tr("space_fog_aniso", context))

        # ------------------------------------------------------------------
        # 3. OPTICAL REALISM & SURFACE REALIZER
        # ------------------------------------------------------------------
        box = layout.box()
        box.label(text=tr("sec_optics", context), icon="SHADERFX")
        row = box.row(align=True)
        row.prop(props, "optics_enabled", text=tr("opt_enable", context))
        row.operator("brender.rebuild_optics", text="", icon="FILE_REFRESH")

        col = box.column(align=True)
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

        box.separator()
        box.label(text=tr("surf_title", context), icon="MATERIAL")
        row_s = box.row(align=True)
        row_s.operator("brender.inject_surface", text=tr("surf_apply", context), icon="MOD_BEVEL")
        row_s.operator("brender.remove_surface", text="", icon="X")
        if custom:
            scol = box.column(align=True)
            scol.prop(props, "surf_bevel_mm", text=tr("surf_bevel", context))
            scol.prop(props, "surf_rough_var", text=tr("surf_rough_var", context))
            scol.prop(props, "surf_bump", text=tr("surf_bump", context))
            scol.prop(props, "surf_clamp_albedo", text=tr("surf_clamp_albedo", context))

        row_au = box.row(align=True)
        row_au.operator("brender.run_audit", text=tr("audit_run", context), icon="VIEWZOOM")
        row_au.operator("brender.autofix_audit", text=tr("audit_fix", context), icon="TOOL_SETTINGS")
        if props.last_audit_summary:
            sub = box.box()
            for part in props.last_audit_summary.split(" | ")[:4]:
                sub.label(text=part, icon="INFO")

        # ------------------------------------------------------------------
        # 4. HANDHELD MOTION, AF & AUTO-EXPOSURE
        # ------------------------------------------------------------------
        box = layout.box()
        box.label(text=tr("sec_motion", context), icon="FORCE_TURBULENCE")
        box.prop(props, "handheld_preset", text="")
        box.prop(props, "shake_intensity", text=tr("mot_intensity", context))
        row_m = box.row(align=True)
        row_m.operator("brender.apply_shake", text=tr("mot_apply", context), icon="PLAY")
        row_m.operator("brender.clear_shake", text="", icon="TRASH")

        if custom:
            mcol = box.column(align=True)
            mcol.prop(props, "shake_breath", text=tr("mot_breath", context))
            mcol.prop(props, "shake_drift", text=tr("mot_drift", context))
            mcol.prop(props, "shake_tremor", text=tr("mot_tremor", context))
            mcol.prop(props, "shake_walk", text=tr("mot_walk", context))
            mcol.prop(props, "motion_blur_enabled", text=tr("mot_blur_enable", context))
            mcol.separator()
            mcol.prop(props, "ae_lag_strength", text=tr("mot_ae_strength", context))

        row_bk = box.row(align=True)
        row_bk.operator("brender.bake_af", text="AF 焼付", icon="CON_TRACKTO")
        row_bk.operator("brender.bake_ae", text="AE 自動露出焼付", icon="LIGHT")

        # ------------------------------------------------------------------
        # 5. RESOLUTION & OUTPUT
        # ------------------------------------------------------------------
        box = layout.box()
        box.label(text=tr("sec_output", context), icon="OUTPUT")
        box.prop(props, "res_preset", text="")
        row_q = box.row(align=True)
        row_q.prop(props, "render_scale", text="")
        row_q.prop(props, "quality_tier", text="")

        if custom:
            ocol = box.column(align=True)
            ocol.prop(props, "render_backend_id", text=tr("out_backend", context))
            ocol.prop(props, "video_format", text=tr("out_video_fmt", context))
            ocol.prop(props, "fps", text=tr("out_fps", context))
            ocol.prop(props, "detail_denoise", text=tr("out_denoise_detail", context))
            row_sp = ocol.row(align=True)
            row_sp.prop(props, "custom_samples_override", text="")
            sub_sp = row_sp.row()
            sub_sp.enabled = props.custom_samples_override
            sub_sp.prop(props, "custom_samples", text=tr("out_samples", context))
            ocol.prop(props, "enable_multipass_hook", text=tr("out_export_passes", context))

        row_r = box.row(align=True)
        row_r.scale_y = 1.4
        row_r.operator("brender.render_still", text=tr("out_render_img", context), icon="RENDER_STILL")
        row_r.operator("brender.render_video", text=tr("out_render_vid", context), icon="RENDER_ANIMATION")

        if custom:
            row_js = box.row(align=True)
            row_js.operator("brender.save_preset", text=tr("preset_save", context), icon="EXPORT")
            row_js.operator("brender.load_preset", text=tr("preset_load", context), icon="IMPORT")


CLASSES = (BRENDER_PT_main,)
