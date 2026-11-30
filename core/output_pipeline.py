"""Resolution presets, high-quality Still/Video output & post-render extension hooks."""

from __future__ import annotations

import os
import re
from datetime import datetime

import bpy

from . import compat
from .presets import RESOLUTION_PRESETS


def apply_resolution_and_fps(scene: bpy.types.Scene, props) -> None:
    rp = RESOLUTION_PRESETS.get(getattr(props, "res_preset", "UHD_4K"))
    if rp is not None:
        scene.render.resolution_x = rp.width
        scene.render.resolution_y = rp.height
    scene.render.resolution_percentage = int(getattr(props, "render_scale", 100))
    scene.render.fps = int(getattr(props, "fps", 24))
    scene.render.fps_base = 1.0


def configure_output_format(scene: bpy.types.Scene, props, is_video: bool) -> None:
    apply_resolution_and_fps(scene, props)
    img = scene.render.image_settings

    if is_video:
        # Animate Cycles noise seed per frame so grain never freezes like dirty glass!
        if hasattr(scene, "cycles") and hasattr(scene.cycles, "use_animated_seed"):
            scene.cycles.use_animated_seed = True

        vfmt = getattr(props, "video_format", "MP4_HIGH")
        if vfmt == "PNG_SEQ":
            compat.safe_set_enum(img, "file_format", ["PNG"])
            img.color_mode = "RGBA"
            img.color_depth = "16"
        else:
            compat.safe_set_enum(img, "file_format", ["FFMPEG"])
            ff = scene.render.ffmpeg
            if vfmt == "PRORES_HQ":
                compat.safe_set_enum(ff, "format", ["QUICKTIME", "MPEG4"])
                compat.safe_set_enum(ff, "codec", ["PRORES", "H264"])
                compat.safe_set_enum(ff, "constant_rate_factor", ["HIGH", "PERC_LOSSLESS"])
            else:  # MP4_HIGH
                compat.safe_set_enum(ff, "format", ["MPEG4"])
                compat.safe_set_enum(ff, "codec", ["H264"])
                compat.safe_set_enum(ff, "constant_rate_factor", ["PERC_LOSSLESS", "HIGH"])
                compat.safe_set_enum(ff, "ffmpeg_preset", ["GOOD", "BEST"])
    else:
        compat.safe_set_enum(img, "file_format", ["PNG"])
        img.color_mode = "RGBA"
        img.color_depth = "16"


_SAFE_RE = re.compile(r'[\\/:*?"<>|]+')


def _sanitize(name: str) -> str:
    return _SAFE_RE.sub("_", name).strip() or "render"


def expand_name(scene: bpy.types.Scene, template: str) -> str:
    cam = scene.camera.name if scene.camera is not None else "camera"
    now = datetime.now()
    out = (template or "{scene}_{camera}")
    out = out.replace("{scene}", scene.name).replace("{camera}", cam)
    out = out.replace("{date}", now.strftime("%Y%m%d")).replace("{time}", now.strftime("%H%M%S"))
    return _sanitize(out)


def _next_version(directory: str, base: str) -> int:
    pat = re.compile(re.escape(base) + r"_v(\d{3,})")
    highest = 0
    if os.path.isdir(directory):
        for fname in os.listdir(directory):
            m = pat.match(fname)
            if m:
                highest = max(highest, int(m.group(1)))
    return highest + 1


def resolve_output_dir(props) -> str:
    raw = getattr(props, "output_dir", "//renders/") or "//renders/"
    if raw.startswith("//") and not bpy.data.filepath:
        # Unsaved .blend: relative paths have no anchor -> use a folder in the user's home
        return os.path.join(os.path.expanduser("~"), "bRender_renders")
    return os.path.normpath(bpy.path.abspath(raw))


def resolve_output_path(scene: bpy.types.Scene, props, is_video: bool) -> str:
    """Build `scene.render.filepath` from the bRender output folder / name template / auto-version."""
    directory = resolve_output_dir(props)
    os.makedirs(directory, exist_ok=True)
    base = expand_name(scene, getattr(props, "output_name", "{scene}_{camera}"))
    if getattr(props, "output_auto_version", True):
        base = f"{base}_v{_next_version(directory, base):03d}"
    path = os.path.join(directory, base)
    if is_video:
        vfmt = getattr(props, "video_format", "MP4_HIGH")
        path += "_####" if vfmt == "PNG_SEQ" else "_"
    return path


def prepare_render(scene: bpy.types.Scene, props, is_video: bool) -> str:
    configure_output_format(scene, props, is_video=is_video)
    path = resolve_output_path(scene, props, is_video)
    scene.render.filepath = path
    scene.render.use_file_extension = True
    return path
