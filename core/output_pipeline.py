"""Resolution presets, high-quality Still/Video output & post-render extension hooks."""

from __future__ import annotations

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
