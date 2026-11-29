"""Blender Operators for Brender Studio."""

from __future__ import annotations

import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from ..core import (
    camera_rig,
    i18n,
    optics_compositor,
    output_pipeline,
    presets,
    render_backend,
    space_lighting,
    surface_realizer,
)


class BRENDER_OT_apply_camera_profile(bpy.types.Operator):
    bl_idname = "brender.apply_camera_profile"
    bl_label = "Apply Camera Profile"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        camera_rig.apply_camera_profile(scene, props, props.camera_preset)
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        prof = presets.CAMERA_PROFILES.get(props.camera_preset)
        if prof is not None:
            props.res_preset = prof.default_res
            output_pipeline.apply_resolution_and_fps(scene, props)
            name = prof.name_ja if i18n.is_ja(context) else prof.name_en
            self.report({"INFO"}, f"bRender: {name}")
        return {"FINISHED"}


class BRENDER_OT_focus_active(bpy.types.Operator):
    bl_idname = "brender.focus_active"
    bl_label = "Focus Active Object"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        dist = camera_rig.focus_active_object(context.scene, context.active_object)
        self.report({"INFO"}, f"ピント距離: {dist:.2f} m" if i18n.is_ja(context) else f"Focus: {dist:.2f} m")
        return {"FINISHED"}


class BRENDER_OT_create_af_target(bpy.types.Operator):
    bl_idname = "brender.create_af_target"
    bl_label = "Create AF Target"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        tgt = camera_rig.create_af_target(context.scene, context.active_object)
        self.report(
            {"INFO"},
            f"AF ターゲットを作成しました: {tgt.name}" if i18n.is_ja(context) else f"Created AF Target: {tgt.name}",
        )
        return {"FINISHED"}


class BRENDER_OT_build_space_rig(bpy.types.Operator):
    bl_idname = "brender.build_space_rig"
    bl_label = "Build Space Lighting Rig"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        name = space_lighting.build_space_rig(scene, props)
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        sp = presets.SPACE_PRESETS.get(props.space_preset)
        if sp is not None:
            props.opt_mist = max(props.opt_mist, sp.mist_boost)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        self.report({"INFO"}, f"空間リグを構築しました: {name}" if i18n.is_ja(context) else f"Built Space Rig: {props.space_preset}")
        return {"FINISHED"}


class BRENDER_OT_clear_space_rig(bpy.types.Operator):
    bl_idname = "brender.clear_space_rig"
    bl_label = "Remove Brender Space Rig"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = space_lighting.clear_space_rig(context.scene)
        self.report({"INFO"}, f"{n} 個のリグオブジェクトを削除しました" if i18n.is_ja(context) else f"Removed {n} rig objects")
        return {"FINISHED"}


class BRENDER_OT_rebuild_optics(bpy.types.Operator):
    bl_idname = "brender.rebuild_optics"
    bl_label = "Rebuild Optical Compositor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        optics_compositor.rebuild_optics_fresh(context.scene, context.scene.brender, context=context)
        self.report({"INFO"}, "リアルタイム光学チェーンを再構築しました" if i18n.is_ja(context) else "Rebuilt live optical chain")
        return {"FINISHED"}


class BRENDER_OT_inject_surface(bpy.types.Operator):
    bl_idname = "brender.inject_surface"
    bl_label = "Inject Micro-Imperfections"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objs = list(context.selected_objects)
        if not objs and context.active_object is not None:
            objs = [context.active_object]
        n = surface_realizer.inject_micro_imperfections(objs, context.scene.brender)
        if n == 0:
            self.report({"WARNING"}, "対象メッシュを選択してください" if i18n.is_ja(context) else "Select at least one mesh object")
        else:
            self.report(
                {"INFO"},
                f"{n} 個のマテリアルへリアル微細質感を注入しました" if i18n.is_ja(context) else f"Injected realism FX into {n} material(s)",
            )
        return {"FINISHED"}


class BRENDER_OT_remove_surface(bpy.types.Operator):
    bl_idname = "brender.remove_surface"
    bl_label = "Remove Micro-Imperfections"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objs = list(context.selected_objects)
        if not objs and context.active_object is not None:
            objs = [context.active_object]
        n = surface_realizer.remove_micro_imperfections(objs)
        self.report({"INFO"}, f"{n} 個のマテリアルを元に戻しました" if i18n.is_ja(context) else f"Restored {n} material(s)")
        return {"FINISHED"}


class BRENDER_OT_run_audit(bpy.types.Operator):
    bl_idname = "brender.run_audit"
    bl_label = "Run Realism Audit"

    def execute(self, context):
        ja = i18n.is_ja(context)
        findings = surface_realizer.run_realism_audit(context.scene, ja=ja)
        if not findings:
            msg = "問題なし: 実写品質の物理基準を満たしています" if ja else "All good: physical realism checks passed"
            context.scene.brender.last_audit_summary = msg
            self.report({"INFO"}, msg)
        else:
            context.scene.brender.last_audit_summary = " | ".join(findings)
            self.report({"WARNING"}, f"{len(findings)} 件の改善ポイントを検出しました" if ja else f"Found {len(findings)} realism issue(s)")
        return {"FINISHED"}


class BRENDER_OT_autofix_audit(bpy.types.Operator):
    bl_idname = "brender.autofix_audit"
    bl_label = "Auto-Fix Realism Issues"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        camera_rig.sync_camera_from_props(scene, props)
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        ja = i18n.is_ja(context)
        props.last_audit_summary = "自動最適化を適用しました" if ja else "Auto-optimization applied"
        self.report({"INFO"}, props.last_audit_summary)
        return {"FINISHED"}


class BRENDER_OT_apply_shake(bpy.types.Operator):
    bl_idname = "brender.apply_shake"
    bl_label = "Apply 4-Layer Handheld Shake"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = camera_rig.apply_4layer_handheld_shake(context.scene, context.scene.brender)
        self.report(
            {"INFO"},
            f"4層物理手ブレを適用しました ({n} レイヤー)" if i18n.is_ja(context) else f"Applied {n} handheld shake layers",
        )
        return {"FINISHED"}


class BRENDER_OT_clear_shake(bpy.types.Operator):
    bl_idname = "brender.clear_shake"
    bl_label = "Clear Handheld Shake"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = camera_rig.clear_handheld_shake(context.scene.camera)
        self.report({"INFO"}, f"手ブレモディファイアを解除しました ({n})" if i18n.is_ja(context) else f"Cleared {n} shake modifiers")
        return {"FINISHED"}


class BRENDER_OT_bake_af(bpy.types.Operator):
    bl_idname = "brender.bake_af"
    bl_label = "Bake Organic AF Pull"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = camera_rig.bake_organic_af_pull(context.scene, context.scene.brender)
        if n == 0:
            self.report(
                {"WARNING"},
                "先に「AF ピントターゲット作成」でターゲットを配置してください" if i18n.is_ja(context) else "Create an AF Target Empty first",
            )
        else:
            self.report(
                {"INFO"},
                f"自然な AF 追従＋フォーカスブリージングを {n} フレーム焼付けました" if i18n.is_ja(context) else f"Baked organic AF across {n} frames",
            )
        return {"FINISHED"}


class BRENDER_OT_bake_ae(bpy.types.Operator):
    bl_idname = "brender.bake_ae"
    bl_label = "Bake Auto-Exposure Lag"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = camera_rig.bake_auto_exposure_lag(context.scene, context.scene.brender)
        self.report(
            {"INFO"},
            f"実機カメラ風 AE 自動露出追従を {n} フレーム焼付けました" if i18n.is_ja(context) else f"Baked Auto-Exposure lag across {n} frames",
        )
        return {"FINISHED"}


class BRENDER_OT_render_still(bpy.types.Operator):
    bl_idname = "brender.render_still"
    bl_label = "Render Still Image"

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        camera_rig.sync_camera_from_props(scene, props)
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        output_pipeline.configure_output_format(scene, props, is_video=False)
        bpy.ops.render.render("INVOKE_DEFAULT", write_still=False)
        return {"FINISHED"}


class BRENDER_OT_render_video(bpy.types.Operator):
    bl_idname = "brender.render_video"
    bl_label = "Render Video Animation"

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        camera_rig.sync_camera_from_props(scene, props)
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        output_pipeline.configure_output_format(scene, props, is_video=True)
        bpy.ops.render.render("INVOKE_DEFAULT", animation=True)
        return {"FINISHED"}


class BRENDER_OT_save_preset(bpy.types.Operator, ExportHelper):
    bl_idname = "brender.save_preset"
    bl_label = "Save bRender Preset JSON"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        presets.save_settings_json(context.scene.brender, self.filepath)
        self.report({"INFO"}, f"プリセットを保存しました: {self.filepath}")
        return {"FINISHED"}


class BRENDER_OT_load_preset(bpy.types.Operator, ImportHelper):
    bl_idname = "brender.load_preset"
    bl_label = "Load bRender Preset JSON"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        n = presets.load_settings_json(props, self.filepath)
        camera_rig.sync_camera_from_props(scene, props)
        space_lighting.sync_space_live(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        output_pipeline.apply_resolution_and_fps(scene, props)
        self.report({"INFO"}, f"{n} 項目のプリセットを読み込みました")
        return {"FINISHED"}


CLASSES = (
    BRENDER_OT_apply_camera_profile,
    BRENDER_OT_focus_active,
    BRENDER_OT_create_af_target,
    BRENDER_OT_build_space_rig,
    BRENDER_OT_clear_space_rig,
    BRENDER_OT_rebuild_optics,
    BRENDER_OT_inject_surface,
    BRENDER_OT_remove_surface,
    BRENDER_OT_run_audit,
    BRENDER_OT_autofix_audit,
    BRENDER_OT_apply_shake,
    BRENDER_OT_clear_shake,
    BRENDER_OT_bake_af,
    BRENDER_OT_bake_ae,
    BRENDER_OT_render_still,
    BRENDER_OT_render_video,
    BRENDER_OT_save_preset,
    BRENDER_OT_load_preset,
)
