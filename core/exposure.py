"""Scene exposure routing (view transform vs. compositor) so burned-in OSD text stays readable.

Blender draws the render stamp (our CCTV / dashcam OSD) after compositing but *before* the view
transform, so `view_settings.exposure` also darkens the stamp. A strongly negative exposure (common
with physically bright skies, e.g. -6 EV) turns white OSD text black, and the stamp colour is clamped
to 0..1 so it cannot be compensated.

While the recorder OSD is on, bRender therefore runs in "OSD-safe" mode:
  - the exposure value (and any animation such as an AE bake) moves to the scene custom property
    `brender_exposure`, and `view_settings.exposure` is held at 0;
  - an Exposure node at the very end of the compositor applies `brender_exposure` (via a driver).
The result is mathematically identical to view exposure, but the stamp is drawn unexposed.
Leaving the mode moves everything back.
"""

from __future__ import annotations

import bpy

from . import compat

MODE_KEY = "brender_osd_exposure_mode"
VALUE_KEY = "brender_exposure"
NODE_NAME = "Brender_Exposure_Stage"
VIEW_PATH = "view_settings.exposure"
PROP_PATH = f'["{VALUE_KEY}"]'


def in_osd_mode(scene: bpy.types.Scene) -> bool:
    return bool(scene.get(MODE_KEY, 0))


def data_path(scene: bpy.types.Scene) -> str:
    return PROP_PATH if in_osd_mode(scene) else VIEW_PATH


def find_fcurve(scene: bpy.types.Scene):
    return compat.find_fcurve(scene, data_path(scene), 0)


def get(scene: bpy.types.Scene) -> float:
    if in_osd_mode(scene):
        return float(scene.get(VALUE_KEY, 0.0))
    return float(scene.view_settings.exposure)


def set_static(scene: bpy.types.Scene, ev: float) -> None:
    if in_osd_mode(scene):
        scene[VALUE_KEY] = float(ev)
    else:
        scene.view_settings.exposure = float(ev)


def _compositor(scene):
    tree, is_v5 = compat.get_or_create_compositor_tree(scene)
    rl, out_node = compat.ensure_compositor_io_nodes(tree, is_v5)
    return tree, rl, out_node


def ensure_node(scene: bpy.types.Scene) -> None:
    """Make sure the Exposure node exists, is driven by the scene properties and is the last stage."""
    if VALUE_KEY not in scene:
        scene[VALUE_KEY] = 0.0
    if MODE_KEY not in scene:
        scene[MODE_KEY] = 0
    tree, rl, out_node = _compositor(scene)
    node = tree.nodes.get(NODE_NAME)
    if node is None:
        node = tree.nodes.new("CompositorNodeExposure")
        node.name = NODE_NAME
        node.label = "bRender Exposure (OSD-safe)"
        node.location = (out_node.location.x - 200, out_node.location.y - 160)
    sock = node.inputs.get("Exposure")
    if sock is not None and getattr(sock, "is_linked", False) is False:
        anim = tree.animation_data
        has_driver = False
        if anim is not None:
            has_driver = any(NODE_NAME in d.data_path for d in anim.drivers)
        if not has_driver:
            fcd = sock.driver_add("default_value")
            drv = fcd.driver
            drv.type = "SCRIPTED"
            for name, path in (("e", PROP_PATH), ("m", f'["{MODE_KEY}"]')):
                var = drv.variables.new()
                var.name = name
                var.type = "SINGLE_PROP"
                var.targets[0].id_type = "SCENE"
                var.targets[0].id = scene
                var.targets[0].data_path = path
            drv.expression = "e * m"

    # Keep it as the final stage before the output
    out_in = out_node.inputs[0]
    upstream = out_in.links[0].from_socket if out_in.is_linked else None
    if upstream is not None and upstream.node == node:
        return
    if upstream is None:
        upstream = rl.outputs["Image"] if "Image" in rl.outputs else rl.outputs[0]
    img_in = node.inputs.get("Image") or node.inputs[0]
    # A stage may have been inserted *after* us (… -> Exposure -> Stage -> Output). Move it in front:
    # … -> Stage -> Exposure -> Output, never creating a loop.
    stage = upstream.node
    our_src = img_in.links[0].from_socket if img_in.is_linked else None
    for lk in list(node.outputs[0].links):
        if lk.to_node == stage:
            src = our_src or (rl.outputs["Image"] if "Image" in rl.outputs else rl.outputs[0])
            tree.links.new(src, lk.to_socket)
    tree.links.new(upstream, img_in)
    tree.links.new(node.outputs[0], out_in)


def enter_osd_mode(scene: bpy.types.Scene) -> None:
    if in_osd_mode(scene):
        ensure_node(scene)
        return
    ev = float(scene.view_settings.exposure)
    fc = compat.find_fcurve(scene, VIEW_PATH, 0)
    if fc is not None:
        ev = float(fc.evaluate(scene.frame_current))
        fc.data_path = PROP_PATH
    scene[VALUE_KEY] = ev
    scene[MODE_KEY] = 1
    scene.view_settings.exposure = 0.0
    ensure_node(scene)


def leave_osd_mode(scene: bpy.types.Scene) -> None:
    if not in_osd_mode(scene):
        return
    ev = float(scene.get(VALUE_KEY, 0.0))
    fc = compat.find_fcurve(scene, PROP_PATH, 0)
    if fc is not None:
        fc.data_path = VIEW_PATH
    scene[MODE_KEY] = 0
    scene.view_settings.exposure = ev
