"""Extensible Render Backend & Post-Render Hook architecture.

Designed for Route A (Pure Physical Cycles / EEVEE Next) today, while providing
clean extension points for:
- Route B: Spectral engines (Octane / LuxCore) via `register_backend()`
- Route C: Local AI / Neural Relighting refiner (ComfyUI multi-pass) via `register_post_hook()`
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import sys
import traceback
from typing import Callable

import bpy
from bpy.app.handlers import persistent

from . import compat, exposure, i18n


def _apply_style_view_transform(vs, props) -> None:
    if getattr(props, "render_style", "PHOTOREAL") == "TOON":
        compat.safe_set_enum(vs, "view_transform", ["Standard"])
        compat.safe_set_enum(vs, "look", ["None"])


class RenderBackend(ABC):
    id: str = "BASE"
    name_ja: str = "Base"
    name_en: str = "Base"

    @abstractmethod
    def apply(self, scene: bpy.types.Scene, props) -> None:
        """Configure the scene's render engine & color management for maximum realism."""


class CyclesPhysicalBackend(RenderBackend):
    id = "CYCLES_PHYSICAL"
    name_ja = "Cycles (高画質・推奨)"
    name_en = "Cycles (high quality, recommended)"

    def apply(self, scene: bpy.types.Scene, props) -> None:
        compat.safe_set_enum(scene.render, "engine", ["CYCLES"])
        c = scene.cycles

        # Quality tier tuning (samples, adaptive noise threshold, physical bounce depths)
        tier = getattr(props, "quality_tier", "PRODUCTION")
        if tier == "LIGHTWEIGHT":
            samples, noise_thr = 32, 0.05
            bounces = (6, 2, 3, 4, 0, 6)
            use_caustics = False
            use_guiding = False
            prev_samples, prev_denoise, prev_thr = 8, False, 0.10
            prefilter = "FAST"
        elif tier == "PREVIEW":
            samples, noise_thr = 64, 0.03
            bounces = (8, 4, 6, 8, 2, 8)
            use_caustics = False
            use_guiding = False
            prev_samples, prev_denoise, prev_thr = 16, True, 0.06
            prefilter = "FAST"
        elif tier == "CINEMA_ULTRA":
            samples, noise_thr = 512, 0.006
            bounces = (20, 8, 12, 16, 4, 16)
            use_caustics = True
            use_guiding = True
            prev_samples, prev_denoise, prev_thr = 24, True, 0.04
            prefilter = "ACCURATE"
        else:  # PRODUCTION
            samples, noise_thr = 256, 0.010
            bounces = (12, 4, 8, 12, 2, 12)
            use_caustics = True
            use_guiding = False
            prev_samples, prev_denoise, prev_thr = 16, True, 0.05
            prefilter = "ACCURATE"

        if getattr(props, "custom_samples_override", False):
            samples = int(getattr(props, "custom_samples", samples))

        # Activate GPU immediately for viewport Cycles too (avoids CPU lockups on GPU machines & Metal Macs)
        prefs = i18n.get_prefs()
        gpu_ok = ensure_gpu(scene, enabled=getattr(prefs, "auto_gpu", True))

        c.samples = samples
        c.use_adaptive_sampling = True
        c.adaptive_threshold = noise_thr

        # Physical bounce depths & Caustics (scaled by tier so weak PCs never stall)
        c.max_bounces = bounces[0]
        c.diffuse_bounces = bounces[1]
        c.glossy_bounces = bounces[2]
        c.transmission_bounces = bounces[3]
        c.volume_bounces = bounces[4]
        c.transparent_max_bounces = bounces[5]
        if hasattr(c, "caustics_reflective"):
            c.caustics_reflective = use_caustics
        if hasattr(c, "caustics_refractive"):
            c.caustics_refractive = use_caustics
        if hasattr(c, "blur_glossy"):
            c.blur_glossy = 0.5  # Keeps crisp speculars while eliminating firefly speckles
        c.sample_clamp_direct = 0.0  # Keep real bright specular highlights for optical halation!
        c.sample_clamp_indirect = 10.0

        # Path Guiding is CPU-only (ignored on Metal/OptiX/CUDA) and heavy on low-spec CPUs -> Ultra CPU only
        if hasattr(c, "use_guiding"):
            try:
                c.use_guiding = bool(use_guiding and not gpu_ok)
            except Exception:
                pass

        # Detail-preserving OIDN (uses GPU/Metal acceleration when available)
        use_denoise = bool(getattr(props, "detail_denoise", True))
        c.use_denoising = use_denoise
        if use_denoise:
            compat.safe_set_enum(c, "denoiser", ["OPENIMAGEDENOISE", "OPTIX"])
            compat.safe_set_enum(c, "denoising_input_passes", ["RGB_ALBEDO_NORMAL", "RGB_ALBEDO"])
            compat.safe_set_enum(c, "denoising_prefilter", [prefilter, "FAST"])
            if hasattr(c, "denoising_use_gpu"):
                try:
                    c.denoising_use_gpu = bool(gpu_ok)
                except Exception:
                    pass

        # Viewport fast responsive feedback (delay denoising until sample 4 so orbiting never stutters!)
        c.preview_samples = prev_samples
        if hasattr(c, "use_preview_adaptive_sampling"):
            c.use_preview_adaptive_sampling = True
        if hasattr(c, "preview_adaptive_threshold"):
            c.preview_adaptive_threshold = prev_thr
        c.use_preview_denoising = prev_denoise
        if prev_denoise:
            if hasattr(c, "preview_denoising_start_sample"):
                c.preview_denoising_start_sample = 4
            if hasattr(c, "preview_denoising_input_passes"):
                passes = ["RGB_ALBEDO_NORMAL", "RGB_ALBEDO"] if tier == "CINEMA_ULTRA" else ["RGB_ALBEDO", "RGB_ALBEDO_NORMAL"]
                compat.safe_set_enum(c, "preview_denoising_input_passes", passes)
            if hasattr(c, "preview_denoising_prefilter"):
                compat.safe_set_enum(c, "preview_denoising_prefilter", ["FAST", "NONE"])

        # Physical CMOS Rolling Shutter (native Cycles feature — huge realism win for iPhone/CMOS!)
        if hasattr(c, "rolling_shutter_type"):
            if getattr(props, "rolling_shutter", False):
                compat.safe_set_enum(c, "rolling_shutter_type", ["TOP"])
                c.rolling_shutter_duration = float(getattr(props, "rolling_duration", 0.12))
            else:
                compat.safe_set_enum(c, "rolling_shutter_type", ["NONE"])

        # Film / Motion Blur (180-degree shutter rule -> 0.5)
        scene.render.use_motion_blur = bool(getattr(props, "motion_blur_enabled", True))
        shutter_deg = float(getattr(props, "shutter_angle", 180.0))
        scene.render.motion_blur_shutter = max(0.05, min(1.0, shutter_deg / 360.0))

        # Color Management (AgX + physical exposure)
        vs = scene.view_settings
        compat.safe_set_enum(vs, "view_transform", ["AgX", "Filmic", "Standard"])
        preferred_look = getattr(props, "color_look", "AgX - Medium High Contrast")
        compat.safe_set_enum(
            vs,
            "look",
            [preferred_look, "AgX - Medium High Contrast", "AgX - Punchy", "None"],
        )
        exposure.set_static(scene, float(getattr(props, "exposure_ev", 0.0)))
        _apply_style_view_transform(vs, props)

        # Optional multi-pass export hook (Depth, Normal, Diffuse Color / Albedo, Mist) for future AI Refiner
        if getattr(props, "enable_multipass_hook", False):
            vl = scene.view_layers[0]
            for pass_attr in ("use_pass_z", "use_pass_normal", "use_pass_diffuse_color", "use_pass_mist"):
                if hasattr(vl, pass_attr):
                    setattr(vl, pass_attr, True)


class EeveeNextBackend(RenderBackend):
    id = "EEVEE_NEXT"
    name_ja = "EEVEE (高速)"
    name_en = "EEVEE (fast)"

    def apply(self, scene: bpy.types.Scene, props) -> None:
        compat.safe_set_enum(scene.render, "engine", ["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"])
        eevee = scene.eevee
        tier = getattr(props, "quality_tier", "PRODUCTION")
        if hasattr(eevee, "use_raytracing"):
            # Keep screen-space raytracing OFF on Lightweight / Preview tiers so weak/integrated GPUs stay smooth
            eevee.use_raytracing = tier in ("PRODUCTION", "CINEMA_ULTRA")
        if hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = {"LIGHTWEIGHT": 32, "PREVIEW": 64, "PRODUCTION": 128, "CINEMA_ULTRA": 256}.get(tier, 128)
        if hasattr(eevee, "taa_samples"):
            eevee.taa_samples = {"LIGHTWEIGHT": 16, "PREVIEW": 24, "PRODUCTION": 32, "CINEMA_ULTRA": 64}.get(tier, 32)

        scene.render.use_motion_blur = bool(getattr(props, "motion_blur_enabled", True))
        shutter_deg = float(getattr(props, "shutter_angle", 180.0))
        scene.render.motion_blur_shutter = max(0.05, min(1.0, shutter_deg / 360.0))

        vs = scene.view_settings
        compat.safe_set_enum(vs, "view_transform", ["AgX", "Filmic", "Standard"])
        compat.safe_set_enum(vs, "look", ["AgX - Medium High Contrast", "AgX - Punchy", "None"])
        exposure.set_static(scene, float(getattr(props, "exposure_ev", 0.0)))
        _apply_style_view_transform(vs, props)


_BACKENDS: dict[str, RenderBackend] = {
    CyclesPhysicalBackend.id: CyclesPhysicalBackend(),
    EeveeNextBackend.id: EeveeNextBackend(),
}

PostRenderHook = Callable[[bpy.types.Scene, str], None]
_POST_RENDER_HOOKS: list[PostRenderHook] = []


def register_backend(backend: RenderBackend) -> None:
    """Extension hook for external engines (Octane, LuxCore, etc.)."""
    _BACKENDS[backend.id] = backend


def register_post_hook(hook: PostRenderHook) -> None:
    """Extension hook for post-render AI / ComfyUI / external refinement pipelines."""
    _POST_RENDER_HOOKS.append(hook)


def get_backend(backend_id: str) -> RenderBackend:
    return _BACKENDS.get(backend_id, _BACKENDS[CyclesPhysicalBackend.id])


def iter_backends():
    return _BACKENDS.values()


def run_post_hooks(scene: bpy.types.Scene, output_path: str) -> None:
    for hook in _POST_RENDER_HOOKS:
        try:
            hook(scene, output_path)
        except Exception:
            print(f"[bRender] post-render hook {hook!r} failed:")
            traceback.print_exc()


# ---------------------------------------------------------------------------
# GPU device selection (checked once per session; macOS Metal-first & safe)
# ---------------------------------------------------------------------------
_GPU_STATE = {"checked": False, "available": False}
_GPU_TYPES = ("METAL",) if sys.platform == "darwin" else ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")


def _refresh_cycles_devices(cprefs) -> None:
    if hasattr(cprefs, "refresh_devices"):
        cprefs.refresh_devices()
    else:
        cprefs.get_devices()


def _detect_gpu() -> bool:
    try:
        addon = bpy.context.preferences.addons.get("cycles")
        if addon is None:
            return False
        cprefs = addon.preferences
        # Respect a device type the user already configured in Preferences
        if cprefs.compute_device_type != "NONE":
            _refresh_cycles_devices(cprefs)
            return any(d.use and d.type == cprefs.compute_device_type for d in cprefs.devices)
        for dev_type in _GPU_TYPES:
            if not compat.has_enum_item(cprefs, "compute_device_type", dev_type):
                continue
            try:
                cprefs.compute_device_type = dev_type
                _refresh_cycles_devices(cprefs)
                gpu_devs = [d for d in cprefs.devices if d.type == dev_type]
                if gpu_devs:
                    for d in cprefs.devices:
                        d.use = d.type == dev_type
                    return True
            except Exception:
                continue
        if compat.has_enum_item(cprefs, "compute_device_type", "NONE"):
            cprefs.compute_device_type = "NONE"
    except Exception:
        pass
    return False


def ensure_gpu(scene: bpy.types.Scene, enabled: bool = True) -> bool:
    """Switch Cycles to GPU if one is available. Device detection runs at most once per session."""
    if not enabled or scene.render.engine != "CYCLES" or not hasattr(scene, "cycles"):
        return False
    if not _GPU_STATE["checked"]:
        _GPU_STATE["available"] = _detect_gpu()
        _GPU_STATE["checked"] = True
    if _GPU_STATE["available"]:
        scene.cycles.device = "GPU"
    return _GPU_STATE["available"]


# ---------------------------------------------------------------------------
# Post-render hook dispatch (fires only for renders started from bRender)
# ---------------------------------------------------------------------------
RENDER_FLAG_KEY = "brender_render_active"


def mark_render_started(scene: bpy.types.Scene) -> None:
    scene[RENDER_FLAG_KEY] = True


@persistent
def _on_render_complete(scene, *_args):
    if scene is None or not scene.get(RENDER_FLAG_KEY):
        return
    scene[RENDER_FLAG_KEY] = False
    if _POST_RENDER_HOOKS:
        run_post_hooks(scene, bpy.path.abspath(scene.render.filepath))


@persistent
def _on_render_cancel(scene, *_args):
    if scene is not None and scene.get(RENDER_FLAG_KEY):
        scene[RENDER_FLAG_KEY] = False


def register_handlers() -> None:
    if _on_render_complete not in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.append(_on_render_complete)
    if _on_render_cancel not in bpy.app.handlers.render_cancel:
        bpy.app.handlers.render_cancel.append(_on_render_cancel)


def unregister_handlers() -> None:
    if _on_render_complete in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.remove(_on_render_complete)
    if _on_render_cancel in bpy.app.handlers.render_cancel:
        bpy.app.handlers.render_cancel.remove(_on_render_cancel)
