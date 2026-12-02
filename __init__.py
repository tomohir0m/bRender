"""Brender — Simple yet customizable ultra-photorealistic studio extension for Blender 4.2 - 5.3+."""

from __future__ import annotations

import bpy
from bpy.props import PointerProperty

from .core import cctv, render_backend, render_client, updater
from .ui import operators, panels, properties

bl_info = {
    "name": "bRender — Photoreal Camera & LookDev Studio",
    "author": "tomohir0m",
    "version": (0, 5, 9),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar (N) > bRender",
    "description": "Ultra-photorealistic real-camera profiles, live optics, 4-layer handheld shake, AF/AE & lighting spaces",
    "category": "Render",
}

_ALL_CLASSES = (
    properties.BrenderAddonPreferences,
    properties.BrenderQueueItem,
    properties.BrenderSceneProperties,
    *operators.CLASSES,
    *panels.CLASSES,
)


def register() -> None:
    for cls in _ALL_CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.brender = PointerProperty(type=properties.BrenderSceneProperties)
    render_backend.register_handlers()
    cctv.register_handlers()
    updater.register_handlers()


def unregister() -> None:
    render_client.unregister_handlers()
    updater.unregister_handlers()
    cctv.unregister_handlers()
    render_backend.unregister_handlers()
    if hasattr(bpy.types.Scene, "brender"):
        del bpy.types.Scene.brender
    for cls in reversed(_ALL_CLASSES):
        bpy.utils.unregister_class(cls)
