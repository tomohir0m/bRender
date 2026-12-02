"""Blender Operators for Brender Studio."""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from ..core import (
    camera_rig,
    render_client,
    render_job,
    cctv,
    fantasy_fx,
    style_compositor,
    styles,
    i18n,
    optics_compositor,
    output_pipeline,
    presets,
    render_backend,
    space_lighting,
    surface_realizer,
    updater,
)
from ..core.i18n import msg
from . import properties


class BRENDER_OT_apply_camera_profile(bpy.types.Operator):
    bl_idname = "brender.apply_camera_profile"
    bl_label = "Apply Camera Profile"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        prof = presets.CAMERA_PROFILES.get(props.camera_preset)
        # Suppress 20+ cascading property callbacks during batch preset write -> single clean sync!
        with properties.suspend_updates():
            camera_rig.apply_camera_profile(scene, props, props.camera_preset)
            if prof is not None:
                props.res_preset = prof.default_res
        output_pipeline.apply_resolution_and_fps(scene, props)
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        cctv.sync_cctv(scene, props)
        cctv.apply_stutter(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        if prof is not None:
            name = prof.name_ja if i18n.is_ja(context) else prof.name_en
            self.report({"INFO"}, f"bRender: {name}")
        return {"FINISHED"}


class BRENDER_OT_focus_active(bpy.types.Operator):
    bl_idname = "brender.focus_active"
    bl_label = "Focus Active Object"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        dist = camera_rig.focus_active_object(context.scene, context.active_object)
        self.report({"INFO"}, msg(context, f"ピント距離: {dist:.2f} m", f"Focus: {dist:.2f} m"))
        return {"FINISHED"}


class BRENDER_OT_create_af_target(bpy.types.Operator):
    bl_idname = "brender.create_af_target"
    bl_label = "Create AF Target"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        tgt = camera_rig.create_af_target(context.scene, context.active_object)
        self.report({"INFO"}, msg(context, f"AF ターゲットを作成しました: {tgt.name}", f"Created AF Target: {tgt.name}"))
        return {"FINISHED"}


class BRENDER_OT_build_space_rig(bpy.types.Operator):
    bl_idname = "brender.build_space_rig"
    bl_label = "Build Space Lighting Rig"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        try:
            with properties.suspend_updates():
                name = space_lighting.build_space_rig(scene, props, is_ja=i18n.is_ja(context))
                sp = presets.SPACE_PRESETS.get(props.space_preset)
                if sp is not None:
                    props.opt_mist = max(props.opt_mist, sp.mist_boost)
        except FileNotFoundError:
            self.report(
                {"ERROR"},
                msg(context, "HDRI ファイル (.hdr / .exr) を指定してください", "Choose an HDRI file (.hdr / .exr) first"),
            )
            return {"CANCELLED"}
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        self.report({"INFO"}, msg(context, f"空間リグを構築しました: {name}", f"Built Space Rig: {name}"))
        return {"FINISHED"}


class BRENDER_OT_clear_space_rig(bpy.types.Operator):
    bl_idname = "brender.clear_space_rig"
    bl_label = "Remove Brender Space Rig"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = space_lighting.clear_space_rig(context.scene)
        self.report({"INFO"}, msg(context, f"{n} 個のリグオブジェクトを削除しました", f"Removed {n} rig objects"))
        return {"FINISHED"}


class BRENDER_OT_rebuild_optics(bpy.types.Operator):
    bl_idname = "brender.rebuild_optics"
    bl_label = "Rebuild Optical Compositor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        optics_compositor.rebuild_optics_fresh(context.scene, context.scene.brender, context=context)
        self.report({"INFO"}, msg(context, "リアルタイム光学チェーンを再構築しました", "Rebuilt live optical chain"))
        return {"FINISHED"}


def _target_objects(context):
    objs = list(context.selected_objects)
    if not objs and context.active_object is not None:
        objs = [context.active_object]
    return objs


class BRENDER_OT_inject_surface(bpy.types.Operator):
    bl_idname = "brender.inject_surface"
    bl_label = "Inject Micro-Imperfections"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = surface_realizer.inject_micro_imperfections(_target_objects(context), context.scene.brender)
        if n == 0:
            self.report({"WARNING"}, msg(context, "対象メッシュを選択してください", "Select at least one mesh object"))
        else:
            self.report(
                {"INFO"},
                msg(context, f"{n} 個のマテリアルへリアル微細質感を注入しました", f"Injected realism FX into {n} material(s)"),
            )
        return {"FINISHED"}


class BRENDER_OT_remove_surface(bpy.types.Operator):
    bl_idname = "brender.remove_surface"
    bl_label = "Remove Micro-Imperfections"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = surface_realizer.remove_micro_imperfections(_target_objects(context))
        self.report({"INFO"}, msg(context, f"{n} 個のマテリアルを元に戻しました", f"Restored {n} material(s)"))
        return {"FINISHED"}


class BRENDER_OT_run_audit(bpy.types.Operator):
    bl_idname = "brender.run_audit"
    bl_label = "Run Realism Audit"

    def execute(self, context):
        ja = i18n.is_ja(context)
        findings = surface_realizer.run_realism_audit(context.scene, ja=ja)
        if not findings:
            text = msg(context, "問題なし: 実写品質の物理基準を満たしています", "All good: physical realism checks passed")
            context.scene.brender.last_audit_summary = text
            self.report({"INFO"}, text)
        else:
            context.scene.brender.last_audit_summary = " | ".join(findings)
            self.report({"WARNING"}, msg(context, f"{len(findings)} 件の改善ポイントを検出しました", f"Found {len(findings)} realism issue(s)"))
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
        props.last_audit_summary = msg(context, "自動最適化を適用しました", "Auto-optimization applied")
        self.report({"INFO"}, props.last_audit_summary)
        return {"FINISHED"}


class BRENDER_OT_apply_shake(bpy.types.Operator):
    bl_idname = "brender.apply_shake"
    bl_label = "Apply 4-Layer Handheld Shake"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = camera_rig.apply_4layer_handheld_shake(context.scene, context.scene.brender)
        self.report({"INFO"}, msg(context, f"4層物理手ブレを適用しました ({n} レイヤー)", f"Applied {n} handheld shake layers"))
        return {"FINISHED"}


class BRENDER_OT_clear_shake(bpy.types.Operator):
    bl_idname = "brender.clear_shake"
    bl_label = "Clear Handheld Shake"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = camera_rig.clear_handheld_shake(context.scene.camera)
        self.report({"INFO"}, msg(context, f"手ブレモディファイアを解除しました ({n})", f"Cleared {n} shake modifiers"))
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
                msg(context, "先に「AF ピントターゲット作成」でターゲットを配置してください", "Create an AF Target Empty first"),
            )
        else:
            self.report(
                {"INFO"},
                msg(context, f"自然な AF 追従＋フォーカスブリージングを {n} フレーム焼付けました", f"Baked organic AF across {n} frames"),
            )
        return {"FINISHED"}


class BRENDER_OT_clear_af_bake(bpy.types.Operator):
    bl_idname = "brender.clear_af_bake"
    bl_label = "Clear AF Bake"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ok = camera_rig.clear_af_bake(context.scene, context.scene.brender)
        if ok:
            self.report({"INFO"}, msg(context, "AF 焼付を解除し、ターゲット追従に戻しました", "Cleared AF bake and re-attached the target"))
        else:
            self.report({"INFO"}, msg(context, "AF 焼付はありません", "No AF bake found"))
        return {"FINISHED"}


class BRENDER_OT_bake_ae(bpy.types.Operator):
    bl_idname = "brender.bake_ae"
    bl_label = "Bake Auto-Exposure Lag"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = camera_rig.bake_auto_exposure_lag(context.scene, context.scene.brender)
        self.report(
            {"INFO"},
            msg(context, f"実機カメラ風 AE 自動露出追従を {n} フレーム焼付けました", f"Baked Auto-Exposure lag across {n} frames"),
        )
        return {"FINISHED"}


class BRENDER_OT_clear_ae_bake(bpy.types.Operator):
    bl_idname = "brender.clear_ae_bake"
    bl_label = "Clear AE Bake"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ok = camera_rig.clear_ae_bake(context.scene, context.scene.brender)
        if ok:
            self.report({"INFO"}, msg(context, "AE 焼付を解除しました", "Cleared AE bake"))
        else:
            self.report({"INFO"}, msg(context, "AE 焼付はありません", "No AE bake found"))
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def prepare_scene_for_render(context, is_video: bool) -> str:
    scene = context.scene
    props = scene.brender
    camera_rig.sync_camera_from_props(scene, props)
    backend = render_backend.get_backend(props.render_backend_id)
    backend.apply(scene, props)
    prefs = i18n.get_prefs(context)
    render_backend.ensure_gpu(scene, enabled=getattr(prefs, "auto_gpu", True))
    optics_compositor.sync_optics_from_props(scene, props, context=context)
    style_compositor.sync_style(scene, props)
    path = output_pipeline.prepare_render(scene, props, is_video=is_video)
    cctv.sync_cctv(scene, props)
    render_backend.mark_render_started(scene)
    return path


class BRENDER_OT_render_still(bpy.types.Operator):
    bl_idname = "brender.render_still"
    bl_label = "Render Still Image"

    def execute(self, context):
        path = prepare_scene_for_render(context, is_video=False)
        self.report({"INFO"}, msg(context, f"保存先: {path}", f"Saving to: {path}"))
        bpy.ops.render.render("INVOKE_DEFAULT", write_still=True)
        return {"FINISHED"}


class BRENDER_OT_render_video(bpy.types.Operator):
    bl_idname = "brender.render_video"
    bl_label = "Render Video Animation"

    def execute(self, context):
        path = prepare_scene_for_render(context, is_video=True)
        self.report({"INFO"}, msg(context, f"保存先: {path}", f"Saving to: {path}"))
        bpy.ops.render.render("INVOKE_DEFAULT", animation=True)
        return {"FINISHED"}


class BRENDER_OT_open_output_dir(bpy.types.Operator):
    bl_idname = "brender.open_output_dir"
    bl_label = "Open Output Folder"

    def execute(self, context):
        directory = output_pipeline.resolve_output_dir(context.scene.brender)
        os.makedirs(directory, exist_ok=True)
        bpy.ops.wm.path_open(filepath=directory)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Render queue (several cameras / shots rendered one after another)
# ---------------------------------------------------------------------------
class BRENDER_OT_queue_add(bpy.types.Operator):
    bl_idname = "brender.queue_add"
    bl_label = "Add Camera to Queue"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.brender
        active = context.active_object
        cam = active if active is not None and active.type == "CAMERA" else context.scene.camera
        item = props.queue.add()
        item.camera = cam
        props.queue_index = len(props.queue) - 1
        return {"FINISHED"}


class BRENDER_OT_queue_add_all(bpy.types.Operator):
    bl_idname = "brender.queue_add_all"
    bl_label = "Add All Cameras to Queue"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.brender
        existing = {it.camera for it in props.queue if it.camera is not None}
        added = 0
        for obj in context.scene.objects:
            if obj.type == "CAMERA" and obj not in existing:
                props.queue.add().camera = obj
                added += 1
        self.report({"INFO"}, msg(context, f"{added} 台のカメラを追加しました", f"Added {added} camera(s)"))
        return {"FINISHED"}


class BRENDER_OT_queue_remove(bpy.types.Operator):
    bl_idname = "brender.queue_remove"
    bl_label = "Remove Queue Item"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.brender
        if 0 <= props.queue_index < len(props.queue):
            props.queue.remove(props.queue_index)
            props.queue_index = max(0, min(props.queue_index, len(props.queue) - 1))
        return {"FINISHED"}


class BRENDER_OT_queue_render(bpy.types.Operator):
    bl_idname = "brender.queue_render"
    bl_label = "Render Queue"
    bl_description = (
        "キューのカメラを順番にレンダーします (完了まで Blender は操作できません) / "
        "Render every queued camera in order (Blender stays busy until done)"
    )

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        jobs = [it for it in props.queue if it.enabled and it.camera is not None]
        if not jobs:
            self.report({"WARNING"}, msg(context, "キューに有効なカメラがありません", "The queue has no enabled cameras"))
            return {"CANCELLED"}
        orig_cam = scene.camera
        done = 0
        try:
            for it in jobs:
                scene.camera = it.camera
                is_video = it.mode == "VIDEO"
                path = prepare_scene_for_render(context, is_video=is_video)
                print(f"[bRender] queue {done + 1}/{len(jobs)}: {it.camera.name} -> {path}")
                if is_video:
                    bpy.ops.render.render(animation=True)
                else:
                    bpy.ops.render.render(write_still=True)
                done += 1
        finally:
            scene.camera = orig_cam
        self.report({"INFO"}, msg(context, f"{done} 件のレンダーが完了しました", f"Finished {done} render(s)"))
        return {"FINISHED"}


class BRENDER_OT_reapply_style(bpy.types.Operator):
    bl_idname = "brender.reapply_style"
    bl_label = "Re-apply Render Style"
    bl_description = "追加したオブジェクトにもスタイルを適用し直します / Re-apply the style (e.g. to newly added objects)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        styles.apply_render_style(context.scene, context.scene.brender, context)
        self.report({"INFO"}, msg(context, "スタイルを適用し直しました", "Re-applied render style"))
        return {"FINISHED"}


class BRENDER_OT_fx_add(bpy.types.Operator):
    bl_idname = "brender.fx_add"
    bl_label = "Add Fantasy Effect"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.brender
        fantasy_fx.add_fx(context.scene, props, props.fx_particle_type)
        fx = fantasy_fx.FX_TYPES[props.fx_particle_type]
        self.report({"INFO"}, msg(context, f"エフェクトを追加しました: {fx.name_ja}", f"Added effect: {fx.name_en}"))
        return {"FINISHED"}


class BRENDER_OT_fx_remove_all(bpy.types.Operator):
    bl_idname = "brender.fx_remove_all"
    bl_label = "Remove All Fantasy Effects"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        n = fantasy_fx.remove_fx(context.scene)
        self.report({"INFO"}, msg(context, f"{n} 個のエフェクトを削除しました", f"Removed {n} effect(s)"))
        return {"FINISHED"}


class BRENDER_OT_job_check(bpy.types.Operator):
    bl_idname = "brender.job_check"
    bl_label = "Check Render Job"
    bl_description = "サーバーで足りなくなる素材やジョブ内容を確認します / Check assets and job contents for the render server"

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        report = render_job.check_assets()
        tasks = render_job.collect_tasks(scene, props)
        issues = render_job.blocking_issues(report, tasks)
        frames = sum(
            (t["frames"][1] - t["frames"][0]) // max(1, t["frames"][2]) + 1 if t["type"] == "animation" else 1 for t in tasks
        )
        lines = [msg(context, f"タスク {len(tasks)} 件・合計 {frames} フレーム", f"{len(tasks)} task(s), {frames} frame(s)")]
        n_unpacked = len(report["unpacked_images"]) + len(report["unpacked_fonts"]) + len(report["unpacked_sounds"])
        if n_unpacked:
            lines.append(msg(context, f"同梱する外部ファイル: {n_unpacked} 件", f"External files to pack: {n_unpacked}")
                         if props.job_pack else
                         msg(context, f"同梱されていない外部ファイル: {n_unpacked} 件", f"Unpacked external files: {n_unpacked}"))
        est = render_job.estimate_job(scene, props)
        if est:
            lines.append(msg(context, est["label_ja"], est["label_en"]))
            if est["heavy"]:
                lines.append(msg(context, "⚠ 重い設定です。画質を「標準」か「速さ優先」にすると大きく短くなります",
                                 "⚠ Heavy settings. Choose Standard or Fast quality to cut render time"))
        for issue in issues:
            lines.append("⚠ " + issue)
        if not issues:
            lines.append(msg(context, "問題なし: サーバーでレンダリングできます", "OK: ready for the render server"))
        props.job_last_report = " | ".join(lines)
        self.report({"WARNING" if issues else "INFO"}, lines[-1])
        return {"FINISHED"}


class BRENDER_OT_job_save(bpy.types.Operator, ExportHelper):
    bl_idname = "brender.job_save"
    bl_label = "Save for Render Server"
    bl_description = (
        "ジョブ情報を埋め込んだ .blend のコピーを保存します (開いているファイルはそのまま) / "
        "Save a copy of this file with the render job embedded (the open file is unchanged)"
    )
    filename_ext = ".blend"
    filter_glob: StringProperty(default="*.blend", options={"HIDDEN"})

    def invoke(self, context, event):
        stem = bpy.path.display_name_from_filepath(bpy.data.filepath) or context.scene.name
        self.filepath = bpy.path.ensure_ext(stem + "_job", ".blend")
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        tasks = render_job.collect_tasks(scene, props)
        if not tasks:
            self.report({"ERROR"}, msg(context, "レンダーするカメラがありません", "No camera to render"))
            return {"CANCELLED"}
        manifest = render_job.save_job_copy(context, self.filepath)
        issues = render_job.blocking_issues(manifest["assets"], tasks)
        frames = manifest["stats"]["frames_total"]
        text = msg(
            context,
            f"サーバー用に保存しました: {os.path.basename(self.filepath)} (タスク {len(tasks)} 件・{frames} フレーム)",
            f"Saved for render server: {os.path.basename(self.filepath)} ({len(tasks)} task(s), {frames} frames)",
        )
        if issues:
            text += " | ⚠ " + " / ".join(issues)
        props.job_last_report = text
        self.report({"WARNING" if issues else "INFO"}, text)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# JSON presets
# ---------------------------------------------------------------------------
class BRENDER_OT_save_preset(bpy.types.Operator, ExportHelper):
    bl_idname = "brender.save_preset"
    bl_label = "Save bRender Preset JSON"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        presets.save_settings_json(context.scene.brender, self.filepath)
        self.report({"INFO"}, msg(context, f"プリセットを保存しました: {self.filepath}", f"Saved preset: {self.filepath}"))
        return {"FINISHED"}


class BRENDER_OT_load_preset(bpy.types.Operator, ImportHelper):
    bl_idname = "brender.load_preset"
    bl_label = "Load bRender Preset JSON"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        with properties.suspend_updates():
            n = presets.load_settings_json(props, self.filepath)
        camera_rig.sync_camera_from_props(scene, props)
        space_lighting.sync_space_live(scene, props)
        backend = render_backend.get_backend(props.render_backend_id)
        backend.apply(scene, props)
        optics_compositor.sync_optics_from_props(scene, props, context=context)
        output_pipeline.apply_resolution_and_fps(scene, props)
        self.report({"INFO"}, msg(context, f"{n} 項目のプリセットを読み込みました", f"Loaded {n} preset value(s)"))
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Updater & Extension Repository
# ---------------------------------------------------------------------------
class BRENDER_OT_check_update(bpy.types.Operator):
    bl_idname = "brender.check_update"
    bl_label = "Check for bRender Updates"
    bl_description = "GitHub から最新の bRender リリースを確認します / Check GitHub for the latest bRender release"

    def execute(self, context):
        ok, ja, en = updater.start_update_check(force=True, auto_install=False)
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"}


class BRENDER_OT_install_update(bpy.types.Operator):
    bl_idname = "brender.install_update"
    bl_label = "Update bRender"
    bl_description = "最新版の bRender をダウンロードして更新します / Download and install the latest bRender release"

    def execute(self, context):
        ok, ja, en = updater.start_update_install()
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


class BRENDER_OT_open_releases(bpy.types.Operator):
    bl_idname = "brender.open_releases"
    bl_label = "Open bRender Releases"
    bl_description = "GitHub のリリースページをブラウザで開きます / Open the GitHub releases page in your browser"

    def execute(self, context):
        state = updater.get_state_snapshot()
        url = state.latest.release_url if state.latest is not None else updater.RELEASES_PAGE_URL
        if not url.startswith(f"https://github.com/{updater.REPO_SLUG}/"):
            url = updater.RELEASES_PAGE_URL
        bpy.ops.wm.url_open(url=url)
        return {"FINISHED"}


class BRENDER_OT_open_website(bpy.types.Operator):
    bl_idname = "brender.open_website"
    bl_label = "Open bRender GitHub"
    bl_description = "bRender の GitHub リポジトリをブラウザで開きます / Open the bRender GitHub repository in your browser"

    def execute(self, context):
        bpy.ops.wm.url_open(url=updater.REPO_URL)
        return {"FINISHED"}


class BRENDER_OT_register_extension_repo(bpy.types.Operator):
    bl_idname = "brender.register_extension_repo"
    bl_label = "Add bRender Extension Repository"
    bl_description = (
        "Blender 標準のエクステンションリポジトリに bRender を追加します / "
        "Add the official static bRender repository to Blender's Get Extensions preferences"
    )

    def execute(self, context):
        ok, ja, en = updater.register_extension_repo()
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


# ---------------------------------------------------------------------------
# Direct Render Server API
# ---------------------------------------------------------------------------
class BRENDER_OT_open_settings_tab(bpy.types.Operator):
    bl_idname = "brender.open_settings_tab"
    bl_label = "Open bRender Settings"
    bl_description = "bRender の設定タブを開きます / Switch to the bRender Settings tab"

    def execute(self, context):
        context.scene.brender.ui_mode = "SETTINGS"
        return {"FINISHED"}


class BRENDER_OT_server_test(bpy.types.Operator):
    bl_idname = "brender.server_test"
    bl_label = "Test Render Server Connection"
    bl_description = "設定した URL と API キーでレンダーサーバーへ接続できるか確認します / Test render server connectivity and API key"

    def execute(self, context):
        ok, ja, en = render_client.start_test_connection(context)
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


class BRENDER_OT_server_refresh(bpy.types.Operator):
    bl_idname = "brender.server_refresh"
    bl_label = "Refresh Server Jobs"
    bl_description = "レンダーサーバー上のジョブ進捗と一覧を更新します / Refresh job progress and list from the render server"

    def execute(self, context):
        ok, ja, en = render_client.start_refresh_jobs(context, silent=False)
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


class BRENDER_OT_server_submit(bpy.types.Operator):
    bl_idname = "brender.server_submit"
    bl_label = "Submit to Render Server"
    bl_description = (
        "現在のシーンを直接レンダーサーバーへ送信して描画を開始します (開いているファイルは変更しません) / "
        "Package and upload the current scene directly to the render server (the open file is unchanged)"
    )

    def execute(self, context):
        scene = context.scene
        props = scene.brender
        if not updater.is_online_access_allowed():
            self.report(
                {"WARNING"},
                msg(
                    context,
                    "Blender のオンラインアクセスが無効です（プリファレンス → システム → オンラインアクセスを許可）",
                    "Blender Online Access is disabled (Preferences > System > Allow Online Access)",
                ),
            )
            return {"CANCELLED"}
        if not render_client.is_configured(context):
            self.report(
                {"WARNING"},
                msg(
                    context,
                    "API キーが未設定です。設定タブで Engawa の個人 API キーを入力してください",
                    "API key is not set. Enter your personal API key in the Settings tab",
                ),
            )
            return {"CANCELLED"}
        tasks = render_job.collect_tasks(scene, props)
        if not tasks:
            self.report({"ERROR"}, msg(context, "レンダーするカメラがありません", "No camera to render"))
            return {"CANCELLED"}

        snap = render_client.get_state_snapshot()
        if snap.busy != "idle":
            self.report({"WARNING"}, msg(context, "別のサーバー処理を実行中です", "Another server operation is in progress"))
            return {"CANCELLED"}

        stem = props.job_name.strip() or bpy.path.display_name_from_filepath(bpy.data.filepath) or scene.name
        filename = render_client.sanitize_filename(f"{stem}_job.blend", fallback="render_job.blend")
        if not filename.lower().endswith(".blend"):
            filename += ".blend"
        tmp_path = Path(tempfile.gettempdir()) / f"brender_upload_{uuid.uuid4().hex[:12]}.blend"

        # If server capabilities report no zstd support, save uncompressed for this upload
        prev_compress = bool(props.job_compress)
        force_uncompressed = (
            prev_compress
            and isinstance(snap.capabilities.get("limits"), dict)
            and snap.capabilities["limits"].get("compressed_blend") is False
        )
        try:
            if force_uncompressed:
                props.job_compress = False
            manifest = render_job.save_job_copy(context, str(tmp_path))
        except Exception as exc:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            self.report({"ERROR"}, msg(context, f"ジョブの作成に失敗しました: {exc}", f"Failed to prepare job: {exc}"))
            return {"CANCELLED"}
        finally:
            if force_uncompressed:
                props.job_compress = prev_compress

        label = str((manifest.get("job") or {}).get("name") or stem)
        speed = str(getattr(props, "job_speed", "normal") or "normal")
        encode_video = str(getattr(props, "video_format", "MP4_HIGH")) != "PNG_SEQ"
        ok, ja, en = render_client.start_submit_job(
            tmp_path,
            filename=filename,
            label=label,
            speed=speed,
            encode_video=encode_video,
            context=context,
        )
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


class BRENDER_OT_server_cancel(bpy.types.Operator):
    bl_idname = "brender.server_cancel"
    bl_label = "Cancel Server Job"
    bl_description = "実行中・待機中のサーバージョブを停止します / Cancel a running or queued server job"
    job_id: StringProperty(name="Job ID", default="")

    def execute(self, context):
        if not self.job_id:
            return {"CANCELLED"}
        ok, ja, en = render_client.start_job_action(self.job_id, "cancel", context=context)
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


class BRENDER_OT_server_retry(bpy.types.Operator):
    bl_idname = "brender.server_retry"
    bl_label = "Retry Server Job"
    bl_description = "失敗したサーバージョブを再実行します / Retry a failed server job"
    job_id: StringProperty(name="Job ID", default="")

    def execute(self, context):
        if not self.job_id:
            return {"CANCELLED"}
        ok, ja, en = render_client.start_job_action(self.job_id, "retry", context=context)
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


class BRENDER_OT_server_download(bpy.types.Operator):
    bl_idname = "brender.server_download"
    bl_label = "Download Server Output"
    bl_description = "完了したサーバージョブの出力ファイルを出力フォルダへ保存します / Download finished outputs to the output folder"
    job_id: StringProperty(name="Job ID", default="")

    def execute(self, context):
        if not self.job_id:
            return {"CANCELLED"}
        ok, ja, en = render_client.start_download_job(self.job_id, context=context)
        self.report({"INFO" if ok else "WARNING"}, msg(context, ja, en))
        return {"FINISHED"} if ok else {"CANCELLED"}


class BRENDER_OT_server_open_web(bpy.types.Operator):
    bl_idname = "brender.server_open_web"
    bl_label = "Open Render Server Web Page"
    bl_description = "ブラウザでレンダーサーバー画面を開きます / Open the render server web page in your browser"

    def execute(self, context):
        bpy.ops.wm.url_open(url=render_client.get_render_page_url(context))
        return {"FINISHED"}


class BRENDER_OT_server_open_api_keys(bpy.types.Operator):
    bl_idname = "brender.server_open_api_keys"
    bl_label = "Open API Key Settings Page"
    bl_description = "ブラウザで個人 API キーの発行画面を開きます / Open the personal API key settings page in your browser"

    def execute(self, context):
        bpy.ops.wm.url_open(url=render_client.get_api_key_page_url(context))
        return {"FINISHED"}


class BRENDER_OT_server_open_saved_dir(bpy.types.Operator):
    bl_idname = "brender.server_open_saved_dir"
    bl_label = "Open Downloaded Folder"
    bl_description = "サーバーから保存した出力フォルダを開きます / Open the folder containing downloaded server outputs"

    def execute(self, context):
        snap = render_client.get_state_snapshot()
        target = snap.last_saved_dir or str(render_client.resolve_output_dir(context.scene.brender.output_dir))
        os.makedirs(target, exist_ok=True)
        bpy.ops.wm.path_open(filepath=target)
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
    BRENDER_OT_clear_af_bake,
    BRENDER_OT_bake_ae,
    BRENDER_OT_clear_ae_bake,
    BRENDER_OT_render_still,
    BRENDER_OT_render_video,
    BRENDER_OT_open_output_dir,
    BRENDER_OT_queue_add,
    BRENDER_OT_queue_add_all,
    BRENDER_OT_queue_remove,
    BRENDER_OT_queue_render,
    BRENDER_OT_save_preset,
    BRENDER_OT_load_preset,
    BRENDER_OT_reapply_style,
    BRENDER_OT_job_check,
    BRENDER_OT_job_save,
    BRENDER_OT_fx_add,
    BRENDER_OT_fx_remove_all,
    BRENDER_OT_check_update,
    BRENDER_OT_install_update,
    BRENDER_OT_open_releases,
    BRENDER_OT_open_website,
    BRENDER_OT_register_extension_repo,
    BRENDER_OT_open_settings_tab,
    BRENDER_OT_server_test,
    BRENDER_OT_server_refresh,
    BRENDER_OT_server_submit,
    BRENDER_OT_server_cancel,
    BRENDER_OT_server_retry,
    BRENDER_OT_server_download,
    BRENDER_OT_server_open_web,
    BRENDER_OT_server_open_api_keys,
    BRENDER_OT_server_open_saved_dir,
)
