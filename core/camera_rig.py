"""Real-Camera Rig: Physical Optics, 4-Layer Handheld Shake, Organic AF Pull & AE Lag."""

from __future__ import annotations

import math

import bpy
from mathutils import Vector

from . import compat, exposure
from .presets import CAMERA_PROFILES, HANDHELD_PRESETS

SHAKE_MOD_PREFIX = "BRENDER_SHAKE_"
AF_TARGET_NAME = "Brender_AF_Target"
AF_BAKED_TARGET_KEY = "brender_af_target"
AE_BASE_KEY = "brender_ae_base"


def ensure_active_camera(scene: bpy.types.Scene) -> bpy.types.Object:
    cam = scene.camera
    if cam is not None and cam.type == "CAMERA":
        return cam
    for obj in scene.objects:
        if obj.type == "CAMERA":
            scene.camera = obj
            return obj
    cam_data = bpy.data.cameras.new("Brender_Camera")
    cam_obj = bpy.data.objects.new("Brender_Camera", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = (0.0, -4.5, 1.6)
    cam_obj.rotation_euler = (math.radians(78.0), 0.0, 0.0)
    scene.camera = cam_obj
    return cam_obj


def sync_camera_from_props(scene: bpy.types.Scene, props) -> bpy.types.Object:
    cam_obj = ensure_active_camera(scene)
    cam = cam_obj.data

    if getattr(props, "camera_projection", "PERSP") == "FISHEYE":
        cam.type = "PANO"
        if hasattr(cam, "panorama_type"):
            compat.safe_set_enum(cam, "panorama_type", ["FISHEYE_EQUIDISTANT", "FISHEYE_EQUISOLID"])
            cam.fisheye_fov = math.radians(180.0)
        elif hasattr(cam, "cycles"):
            compat.safe_set_enum(cam.cycles, "panorama_type", ["FISHEYE_EQUIDISTANT", "FISHEYE_EQUISOLID"])
            cam.cycles.fisheye_fov = math.radians(180.0)
    elif cam.type == "PANO":
        cam.type = "PERSP"

    cam.sensor_fit = "HORIZONTAL"
    cam.sensor_width = float(props.sensor_width)
    cam.lens = float(props.focal_length)

    cam.dof.use_dof = bool(props.use_dof)
    cam.dof.aperture_fstop = max(0.7, float(props.fstop))
    cam.dof.aperture_blades = int(props.aperture_blades)
    cam.dof.aperture_ratio = max(0.5, float(props.anamorphic_ratio))

    # Motion blur shutter angle (180 deg -> 0.5)
    scene.render.use_motion_blur = bool(props.motion_blur_enabled)
    scene.render.motion_blur_shutter = max(0.05, min(1.0, float(props.shutter_angle) / 360.0))

    if hasattr(scene, "cycles") and hasattr(scene.cycles, "rolling_shutter_type"):
        if bool(props.rolling_shutter):
            compat.safe_set_enum(scene.cycles, "rolling_shutter_type", ["TOP"])
            scene.cycles.rolling_shutter_duration = float(props.rolling_duration)
        else:
            compat.safe_set_enum(scene.cycles, "rolling_shutter_type", ["NONE"])

    return cam_obj


def apply_camera_profile(scene: bpy.types.Scene, props, profile_id: str) -> None:
    prof = CAMERA_PROFILES.get(profile_id)
    if prof is None:
        return
    props.sensor_width = prof.sensor_width_mm
    props.focal_length = prof.focal_length_mm
    props.fstop = prof.fstop
    props.aperture_blades = prof.aperture_blades
    props.anamorphic_ratio = prof.aperture_ratio
    props.shutter_angle = prof.shutter_angle_deg
    props.rolling_shutter = prof.rolling_shutter
    props.rolling_duration = prof.rolling_duration
    props.color_look = prof.color_look
    props.camera_projection = prof.projection
    props.cctv_enabled = prof.cctv
    if prof.cctv:
        props.cctv_osd = True
        if prof.recorder == "DASHCAM":
            # Typical dashcam burn-in: date/time + vehicle speed, no camera name, no REC
            props.cctv_label = ""
            props.cctv_show_rec = False
            props.cctv_show_speed = True
            props.cctv_date_format = "YMD_JP"
            props.cctv_compression = 0.25
        else:
            if not props.cctv_label.strip():
                props.cctv_label = "CAM 01"
            props.cctv_show_rec = True
            props.cctv_show_speed = False
            props.cctv_date_format = "YMD"

    # Sync optical look sliders to authentic camera/lens profile
    props.opt_halation = prof.halation
    props.opt_mist = prof.mist_bloom
    props.opt_ca = prof.chromatic_aberration
    props.opt_distortion = prof.lens_distortion
    props.opt_softness = prof.optical_softness
    props.opt_vignette = prof.vignette
    props.opt_grain = prof.grain
    props.opt_grain_size = prof.grain_size
    props.opt_contrast = prof.contrast
    if hasattr(props, "opt_lofi_sensor"):
        props.opt_lofi_sensor = prof.lofi_sensor

    # Match default handheld preset (user can freely customize afterward)
    props.handheld_preset = prof.default_shake
    hp = HANDHELD_PRESETS.get(prof.default_shake)
    if hp is not None:
        props.shake_breath = hp.breath
        props.shake_drift = hp.drift
        props.shake_tremor = hp.tremor
        props.shake_walk = hp.walk

    sync_camera_from_props(scene, props)


def _object_world_center(obj: bpy.types.Object) -> Vector:
    if obj.bound_box:
        pts = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        return sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)
    return obj.matrix_world.translation.copy()


def focus_active_object(scene: bpy.types.Scene, active_obj: bpy.types.Object | None) -> float:
    cam_obj = ensure_active_camera(scene)
    cam_obj.data.dof.use_dof = True
    if active_obj is None or active_obj == cam_obj:
        return cam_obj.data.dof.focus_distance
    center = _object_world_center(active_obj)
    dist = max(0.05, (cam_obj.matrix_world.translation - center).length)
    cam_obj.data.dof.focus_object = None
    cam_obj.data.dof.focus_distance = dist
    return dist


def create_af_target(scene: bpy.types.Scene, active_obj: bpy.types.Object | None) -> bpy.types.Object:
    cam_obj = ensure_active_camera(scene)
    target = bpy.data.objects.get(AF_TARGET_NAME)
    if target is None:
        target = bpy.data.objects.new(AF_TARGET_NAME, None)
        target.empty_display_type = "SPHERE"
        target.empty_display_size = 0.18
        col = compat.get_or_create_collection(scene, "Brender_Camera_Rig")
        col.objects.link(target)

    if active_obj is not None and active_obj != cam_obj and active_obj != target:
        target.location = _object_world_center(active_obj)
    else:
        forward = cam_obj.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -3.0))
        target.location = cam_obj.matrix_world.translation + forward

    cam_obj.data.dof.use_dof = True
    cam_obj.data.dof.focus_object = target
    return target


# ---------------------------------------------------------------------------
# 4-Layer Physical Human Handheld Camera Motion (Non-Destructive Additive)
# ---------------------------------------------------------------------------
def clear_handheld_shake(cam_obj: bpy.types.Object) -> int:
    if cam_obj is None or cam_obj.animation_data is None or cam_obj.animation_data.action is None:
        return 0
    _, fcurves = compat.ensure_fcurves(cam_obj, f"{cam_obj.name}_BrenderAction")
    removed = 0
    for fc in fcurves:
        to_del = [m for m in fc.modifiers if m.name.startswith(SHAKE_MOD_PREFIX)]
        for m in to_del:
            fc.modifiers.remove(m)
            removed += 1
    return removed


def apply_4layer_handheld_shake(scene: bpy.types.Scene, props) -> int:
    """Apply 4 physiological handheld layers (Breath / Arm Drift / Micro Tremor / Walk Impulse).

    Uses additive Noise F-Curve modifiers so any user camera keyframes stay 100% intact.
    """
    cam_obj = ensure_active_camera(scene)
    clear_handheld_shake(cam_obj)

    master = float(props.shake_intensity)
    breath = float(props.shake_breath) * master
    drift = float(props.shake_drift) * master
    tremor = float(props.shake_tremor) * master
    walk = float(props.shake_walk) * master

    if (breath + drift + tremor + walk) <= 1e-4:
        return 0

    fps = max(12.0, float(scene.render.fps))
    _, fcurves = compat.ensure_fcurves(cam_obj, f"{cam_obj.name}_BrenderAction")
    frame_start = scene.frame_start

    def ensure_base_curve(data_path: str, idx: int, current_val: float):
        fc = compat.ensure_fcurve(fcurves, data_path, idx)
        if len(fc.keyframe_points) == 0:
            fc.keyframe_points.insert(frame_start, current_val)
        return fc

    def add_noise(fc, name: str, scale: float, strength: float, phase: float, depth: int = 1):
        if strength <= 1e-6:
            return 0
        mod = fc.modifiers.new(type="NOISE")
        mod.name = f"{SHAKE_MOD_PREFIX}{name}"
        mod.scale = max(1.0, scale)
        mod.strength = strength
        mod.phase = phase
        mod.depth = depth
        if hasattr(mod, "blend_type"):
            mod.blend_type = "ADD"
        return 1

    rx = ensure_base_curve("rotation_euler", 0, cam_obj.rotation_euler.x)
    ry = ensure_base_curve("rotation_euler", 1, cam_obj.rotation_euler.y)
    rz = ensure_base_curve("rotation_euler", 2, cam_obj.rotation_euler.z)
    lx = ensure_base_curve("location", 0, cam_obj.location.x)
    ly = ensure_base_curve("location", 1, cam_obj.location.y)
    lz = ensure_base_curve("location", 2, cam_obj.location.z)

    count = 0
    # Layer 1: Breathing Sway (~0.25 Hz slow organic pitch + slight vertical float)
    if breath > 0.0:
        count += add_noise(rx, "BREATH_PITCH", fps * 3.8, math.radians(0.65) * breath, 1.3, 1)
        count += add_noise(lz, "BREATH_Z", fps * 3.8, 0.012 * breath, 1.8, 1)
        count += add_noise(ry, "BREATH_ROLL", fps * 4.4, math.radians(0.22) * breath, 4.1, 1)

    # Layer 2: Arm Hold Drift (~1.0 Hz organic yaw/pitch/roll drift)
    if drift > 0.0:
        count += add_noise(rx, "DRIFT_PITCH", fps * 1.15, math.radians(0.85) * drift, 7.2, 2)
        count += add_noise(rz, "DRIFT_YAW", fps * 1.35, math.radians(1.05) * drift, 13.4, 2)
        count += add_noise(ry, "DRIFT_ROLL", fps * 1.05, math.radians(0.65) * drift, 21.7, 2)
        count += add_noise(lx, "DRIFT_X", fps * 1.4, 0.018 * drift, 3.5, 1)
        count += add_noise(ly, "DRIFT_Y", fps * 1.5, 0.014 * drift, 9.2, 1)

    # Layer 3: Micro Hand Tremor (~6-8 Hz tiny smartphone/telephoto micro vibration)
    if tremor > 0.0:
        count += add_noise(rx, "TREMOR_PITCH", fps * 0.14, math.radians(0.18) * tremor, 31.1, 1)
        count += add_noise(rz, "TREMOR_YAW", fps * 0.13, math.radians(0.20) * tremor, 43.7, 1)
        count += add_noise(ry, "TREMOR_ROLL", fps * 0.16, math.radians(0.14) * tremor, 57.3, 1)

    # Layer 4: Walking Step Impulse (~1.85 Hz rhythmic vertical impact + lateral sway + roll)
    if walk > 0.0:
        count += add_noise(lz, "WALK_BOUNCE", fps * 0.52, 0.055 * walk, 2.0, 2)
        count += add_noise(lx, "WALK_SWAY", fps * 1.04, 0.032 * walk, 5.5, 1)
        count += add_noise(rx, "WALK_NOD", fps * 0.52, math.radians(1.15) * walk, 2.4, 2)
        count += add_noise(ry, "WALK_TILT", fps * 1.04, math.radians(1.35) * walk, 6.2, 1)

    return count


# ---------------------------------------------------------------------------
# Organic Autofocus (AF) Hunt + Focus Breathing Baker
# ---------------------------------------------------------------------------
def bake_organic_af_pull(scene: bpy.types.Scene, props) -> int:
    """Bake realistic autofocus servo lag, tiny micro-hunt, and subtle lens focus breathing."""
    cam_obj = ensure_active_camera(scene)
    cam = cam_obj.data
    target = cam.dof.focus_object or bpy.data.objects.get(AF_TARGET_NAME)
    if target is None:
        return 0

    cam.dof.use_dof = True
    # Remember the target so the bake can be cleared and the hard lock restored later
    cam[AF_BAKED_TARGET_KEY] = target.name
    # Detach hard lock so we can bake organic focus_distance with servo lag
    cam.dof.focus_object = None
    base_lens = float(props.focal_length)

    start_f = scene.frame_start
    end_f = scene.frame_end
    orig_frame = scene.frame_current
    fps = max(12.0, float(scene.render.fps))

    _, cam_fcurves = compat.ensure_fcurves(cam, f"{cam.name}_BrenderAF")
    fc_dist = compat.ensure_fcurve(cam_fcurves, "dof.focus_distance", 0)
    fc_lens = compat.ensure_fcurve(cam_fcurves, "lens", 0)
    fc_dist.keyframe_points.clear()
    fc_lens.keyframe_points.clear()

    # Low-pass spring-damper AF tracking with subtle real-lens overshoot
    cur_dist = None
    vel = 0.0
    stiffness = 14.0 / fps
    damping = 0.72
    keyed = 0

    for f in range(start_f, end_f + 1):
        scene.frame_set(f)
        true_dist = max(0.08, (cam_obj.matrix_world.translation - target.matrix_world.translation).length)
        if cur_dist is None:
            cur_dist = true_dist
        else:
            err = true_dist - cur_dist
            vel = vel * damping + err * stiffness
            # Tiny organic AF micro-search pulse
            hunt = math.sin(f * 0.23) * 0.004 * true_dist if abs(err) > 0.04 else 0.0
            cur_dist = max(0.08, cur_dist + vel + hunt)

        # Subtle real-lens focus breathing (~1.4% focal shift at close focus)
        breath_factor = 1.0 + 0.014 * (1.0 / (1.0 + cur_dist))
        fc_dist.keyframe_points.insert(f, cur_dist, options={"FAST"})
        fc_lens.keyframe_points.insert(f, base_lens * breath_factor, options={"FAST"})
        keyed += 1

    fc_dist.update()
    fc_lens.update()
    scene.frame_set(orig_frame)
    return keyed


# ---------------------------------------------------------------------------
# Physical Auto-Exposure (AE) Lag Baker (Signature Real-Camera Cue!)
# ---------------------------------------------------------------------------
def bake_auto_exposure_lag(scene: bpy.types.Scene, props) -> int:
    """Bake real camera Auto-Exposure (AE) follow-delay onto `scene.view_settings.exposure`.

    When camera pans toward bright light sources or sky, exposure lags for ~0.35s
    (brief realistic highlight bloom) before smoothly adapting down.
    """
    cam_obj = ensure_active_camera(scene)
    strength = float(props.ae_lag_strength)
    base_ev = float(props.exposure_ev)
    start_f = scene.frame_start
    end_f = scene.frame_end
    orig_frame = scene.frame_current
    fps = max(12.0, float(scene.render.fps))

    lights = [o for o in scene.objects if o.type == "LIGHT"]

    _, sc_fcurves = compat.ensure_fcurves(scene, f"{scene.name}_BrenderAE")
    fc_ev = compat.ensure_fcurve(sc_fcurves, exposure.data_path(scene), 0)
    fc_ev.keyframe_points.clear()

    # Exponential lag filter (tau ~ 0.38s like real smartphone/cinema AE metering)
    alpha = min(0.35, 1.0 / max(2.0, fps * 0.38))
    cur_ev = base_ev
    keyed = 0

    for f in range(start_f, end_f + 1):
        scene.frame_set(f)
        cam_pos = cam_obj.matrix_world.translation
        cam_fwd = (cam_obj.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -1.0))).normalized()

        # Estimate scene luminance entering lens from light alignment + upward sky glance
        sky_glance = max(0.0, cam_fwd.z)
        light_glare = 0.0
        for lo in lights:
            if lo.data.type == "SUN":
                sun_dir = (lo.matrix_world.to_quaternion() @ Vector((0.0, 0.0, 1.0))).normalized()
                align = max(0.0, cam_fwd.dot(sun_dir))
                light_glare += (align ** 3) * 1.35
            else:
                to_l = lo.matrix_world.translation - cam_pos
                dist = max(0.5, to_l.length)
                align = max(0.0, cam_fwd.dot(to_l.normalized()))
                power_w = getattr(lo.data, "energy", 50.0)
                light_glare += (align ** 2) * min(1.2, power_w / (dist * dist * 80.0))

        # Target EV darkens when looking into bright sources, brightens in shadow + tiny metering ripple
        metering_ripple = math.sin(f * 0.11) * 0.04 * strength
        target_ev = base_ev - (sky_glance * 0.55 + min(1.5, light_glare) * 0.75) * strength + metering_ripple

        # Smooth AE response lag
        cur_ev = cur_ev + (target_ev - cur_ev) * alpha
        fc_ev.keyframe_points.insert(f, cur_ev, options={"FAST"})
        keyed += 1

    fc_ev.update()
    scene[AE_BASE_KEY] = base_ev
    scene.frame_set(orig_frame)
    return keyed


def clear_af_bake(scene: bpy.types.Scene, props) -> bool:
    """Remove baked AF keys and re-attach the AF target (hard focus lock)."""
    cam_obj = scene.camera
    if cam_obj is None or cam_obj.type != "CAMERA":
        return False
    cam = cam_obj.data
    removed = compat.remove_fcurve(cam, "dof.focus_distance", 0)
    removed = compat.remove_fcurve(cam, "lens", 0) or removed
    cam.lens = float(props.focal_length)
    tname = cam.get(AF_BAKED_TARGET_KEY)
    target = bpy.data.objects.get(tname) if tname else None
    if target is None:
        target = bpy.data.objects.get(AF_TARGET_NAME)
    if target is not None:
        cam.dof.focus_object = target
    if AF_BAKED_TARGET_KEY in cam:
        del cam[AF_BAKED_TARGET_KEY]
    return removed


def clear_ae_bake(scene: bpy.types.Scene, props) -> bool:
    """Remove baked AE keys and restore the exposure slider value."""
    removed = compat.remove_fcurve(scene, exposure.data_path(scene), 0)
    exposure.set_static(scene, float(props.exposure_ev))
    if AE_BASE_KEY in scene:
        del scene[AE_BASE_KEY]
    return removed


def has_af_bake(scene: bpy.types.Scene) -> bool:
    cam_obj = scene.camera
    if cam_obj is None or cam_obj.type != "CAMERA":
        return False
    return compat.find_fcurve(cam_obj.data, "dof.focus_distance", 0) is not None


def has_ae_bake(scene: bpy.types.Scene) -> bool:
    return exposure.find_fcurve(scene) is not None
