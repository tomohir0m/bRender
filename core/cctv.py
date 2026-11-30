"""Security-camera (CCTV) look: burned-in OSD, IR night mode, frame stutter and compression artifacts.

- OSD uses Blender's render stamp (burned in after compositing, so lens distortion never bends the text).
  The timestamp advances per frame through a `frame_change_pre` handler.
- IR night mode and compression are stages inside the `Brender_Optics` compositor group
  (see `optics_compositor`), plus an IR illuminator spot light parented to the camera.
- Frame stutter adds removable Stepped F-Curve modifiers to every animated object in the scene.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

import bpy
from bpy.app.handlers import persistent

from . import exposure

OSD_FLAG_KEY = "brender_osd"
IR_LIGHT_NAME = "Brender_IR_Illuminator"
STUTTER_MOD_NAME = "BRENDER_STUTTER"
_DEFAULT_START = "2026-01-01 00:00:00"

DATE_FORMATS = {
    "YMD": "%Y-%m-%d",
    "MDY": "%m/%d/%Y",
    "DMY": "%d-%m-%Y",
    "YMD_JP": "%Y/%m/%d",
}


# ---------------------------------------------------------------------------
# Vehicle speed for dashcam OSD
# ---------------------------------------------------------------------------
SPEED_PROP = "speed_kmh"
_SPEED_CACHE: dict[str, tuple[int, tuple[float, float, float], float]] = {}


def _speed_from_fcurve(scene, frame):
    """Exact speed from an animated `speed_kmh` custom property on the camera or any parent."""
    from . import compat

    obj = scene.camera
    while obj is not None:
        if SPEED_PROP in obj.keys():
            fc = compat.find_fcurve(obj, f'["{SPEED_PROP}"]', 0)
            if fc is not None:
                return max(0.0, float(fc.evaluate(frame)))
            return max(0.0, float(obj[SPEED_PROP]))
        obj = obj.parent
    return None


def vehicle_speed_kmh(scene, frame=None):
    """Speed shown in the dashcam OSD.

    Uses an animated `speed_kmh` property when the camera rig provides one (exact for any frame),
    otherwise the camera's world-space travel between consecutive frames (smoothed).
    """
    frame = scene.frame_current if frame is None else frame
    kmh = _speed_from_fcurve(scene, frame)
    if kmh is not None:
        return kmh
    cam = scene.camera
    if cam is None:
        return None
    pos = tuple(cam.matrix_world.translation)
    fps = scene.render.fps / max(1e-6, scene.render.fps_base)
    prev = _SPEED_CACHE.get(scene.name)
    value = prev[2] if prev else 0.0
    if prev is not None and frame == prev[0] + 1:
        d = sum((a - b) ** 2 for a, b in zip(pos, prev[1])) ** 0.5
        raw = d * fps * 3.6
        value = raw if prev[2] == 0.0 else prev[2] * 0.6 + raw * 0.4
    if prev is None or frame != prev[0]:
        _SPEED_CACHE[scene.name] = (frame, pos, value)
    return value


# ---------------------------------------------------------------------------
# OSD (timestamp / camera label / REC)
# ---------------------------------------------------------------------------
def _parse_start(text: str) -> datetime:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.strip(), fmt)
        except (ValueError, AttributeError):
            continue
    return datetime.strptime(_DEFAULT_START, "%Y-%m-%d %H:%M:%S")


def osd_text(scene: bpy.types.Scene, props, frame: int | None = None) -> str:
    frame = scene.frame_current if frame is None else frame
    fps = scene.render.fps / max(1e-6, scene.render.fps_base)
    elapsed = (frame - scene.frame_start) / max(1.0, fps)
    stamp = _parse_start(props.cctv_start_time) + timedelta(seconds=math.floor(elapsed))
    date_fmt = DATE_FORMATS.get(props.cctv_date_format, DATE_FORMATS["YMD"])
    parts = [stamp.strftime(f"{date_fmt}  %H:%M:%S")]
    if getattr(props, "cctv_show_speed", False):
        kmh = vehicle_speed_kmh(scene, frame)
        if kmh is not None:
            if getattr(props, "cctv_speed_unit", "KMH") == "MPH":
                parts.append(f"{int(round(kmh * 0.621371)):3d} MPH")
            else:
                parts.append(f"{int(round(kmh)):3d} km/h")
    if props.cctv_label.strip():
        parts.append(props.cctv_label.strip())
    if props.cctv_show_rec:
        # Blinking REC indicator (1 Hz)
        parts.append("REC" if int(elapsed * 2.0) % 2 == 0 else "   ")
    return "   ".join(parts)


def apply_osd(scene: bpy.types.Scene, props) -> None:
    r = scene.render
    enabled = bool(props.cctv_enabled and props.cctv_osd)
    if not enabled:
        if scene.get(OSD_FLAG_KEY):
            r.use_stamp = False
            r.use_stamp_note = False
            scene[OSD_FLAG_KEY] = False
        exposure.leave_osd_mode(scene)
        return

    # The stamp is drawn before the view transform: move exposure into the compositor so the
    # OSD text is not darkened (see core/exposure.py)
    exposure.enter_osd_mode(scene)

    r.use_stamp = True
    for attr in dir(r):
        if attr.startswith("use_stamp_") and attr not in ("use_stamp_note", "use_stamp_labels"):
            try:
                setattr(r, attr, False)
            except (AttributeError, TypeError):
                pass
    r.use_stamp_note = True
    r.use_stamp_labels = False
    height = r.resolution_y * r.resolution_percentage / 100.0
    r.stamp_font_size = max(8, int(round(height * float(props.cctv_osd_size))))
    r.stamp_foreground = (1.0, 1.0, 1.0, 1.0)
    r.stamp_background = (0.0, 0.0, 0.0, float(props.cctv_osd_background))
    r.stamp_note_text = osd_text(scene, props)
    scene[OSD_FLAG_KEY] = True


@persistent
def _on_frame_change(scene, *_args):
    if scene is None or not scene.get(OSD_FLAG_KEY):
        return
    props = getattr(scene, "brender", None)
    if props is None:
        return
    try:
        scene.render.stamp_note_text = osd_text(scene, props)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# IR night illuminator (camera-mounted wide spot light)
# ---------------------------------------------------------------------------
def apply_ir_light(scene: bpy.types.Scene, props) -> None:
    light_obj = bpy.data.objects.get(IR_LIGHT_NAME)
    want = bool(props.cctv_enabled and props.cctv_ir_night)
    cam = scene.camera
    if not want or cam is None:
        if light_obj is not None:
            data = light_obj.data
            bpy.data.objects.remove(light_obj, do_unlink=True)
            if data is not None and data.users == 0:
                bpy.data.lights.remove(data)
        return

    if light_obj is None:
        ld = bpy.data.lights.new(IR_LIGHT_NAME, type="SPOT")
        light_obj = bpy.data.objects.new(IR_LIGHT_NAME, ld)
        target_col = cam.users_collection[0] if cam.users_collection else scene.collection
        target_col.objects.link(light_obj)
    ld = light_obj.data
    ld.spot_size = math.radians(125.0)
    ld.spot_blend = 0.85
    ld.color = (1.0, 1.0, 1.0)
    ld.energy = 250.0 * float(props.cctv_ir_strength)
    if hasattr(ld, "shadow_soft_size"):
        ld.shadow_soft_size = 0.02
    light_obj.parent = cam
    light_obj.matrix_parent_inverse.identity()
    light_obj.location = (0.0, -0.04, 0.0)
    light_obj.rotation_euler = (0.0, 0.0, 0.0)
    light_obj.hide_select = True


# ---------------------------------------------------------------------------
# Frame stutter (held frames like a low-fps DVR)
# ---------------------------------------------------------------------------
def _animated_ids(scene: bpy.types.Scene):
    seen = set()
    for obj in scene.objects:
        for idb in (obj, getattr(obj, "data", None)):
            if idb is None or idb in seen:
                continue
            seen.add(idb)
            anim = getattr(idb, "animation_data", None)
            if anim is not None and anim.action is not None:
                yield idb


def _iter_all_fcurves(id_block):
    from . import compat

    fcurves = compat.find_fcurves(id_block)
    if fcurves is not None:
        yield from fcurves


def clear_stutter(scene: bpy.types.Scene) -> int:
    removed = 0
    for idb in _animated_ids(scene):
        for fc in _iter_all_fcurves(idb):
            for m in [m for m in fc.modifiers if m.name == STUTTER_MOD_NAME]:
                fc.modifiers.remove(m)
                removed += 1
    return removed


def apply_stutter(scene: bpy.types.Scene, props) -> int:
    clear_stutter(scene)
    step = int(props.cctv_stutter) if props.cctv_enabled else 1
    if step <= 1:
        return 0
    added = 0
    for idb in _animated_ids(scene):
        for fc in _iter_all_fcurves(idb):
            mod = fc.modifiers.new(type="STEPPED")
            mod.name = STUTTER_MOD_NAME
            mod.frame_step = float(step)
            mod.frame_offset = float(scene.frame_start)
            added += 1
    return added


# ---------------------------------------------------------------------------
def sync_cctv(scene: bpy.types.Scene, props) -> None:
    apply_osd(scene, props)
    apply_ir_light(scene, props)


def register_handlers() -> None:
    # post: object transforms are already evaluated for the new frame (needed for the speed fallback)
    if _on_frame_change not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(_on_frame_change)


def unregister_handlers() -> None:
    if _on_frame_change in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(_on_frame_change)
