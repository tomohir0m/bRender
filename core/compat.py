"""Blender 4.2 LTS - 5.3.0+ compatibility utilities for Brender.

Encapsulates version differences cleanly:
- Blender 5.0+ `scene.compositing_node_group` vs 4.x `scene.node_tree`
- Socket-based vs property-based Compositor nodes (Glare, Lensdist, Blur)
- Blender 4.4+ / 5.x Slotted Actions (`channelbag.fcurves`) vs legacy `action.fcurves`
- Safe enum checks (`AgX`, `Nishita`, `ShaderNodeMix`)
"""

from __future__ import annotations

import bpy


def blender_version() -> tuple[int, int, int]:
    return tuple(bpy.app.version[:3])


def has_enum_item(rna_obj, prop_name: str, identifier: str) -> bool:
    try:
        prop = rna_obj.bl_rna.properties.get(prop_name)
        if prop is None or prop.type != "ENUM":
            return False
        return any(item.identifier == identifier for item in prop.enum_items)
    except Exception:
        return False


def safe_set_enum(rna_obj, prop_name: str, candidates: list[str]) -> str | None:
    """Safely assign the first valid enum identifier (supports dynamic enums like 'CYCLES')."""
    for cid in candidates:
        try:
            setattr(rna_obj, prop_name, cid)
            if getattr(rna_obj, prop_name, None) == cid:
                return cid
        except (TypeError, ValueError, AttributeError):
            continue
    return None


def safe_set_node_enum(node, prop_name: str | None, socket_name: str | None, candidates: list[str]) -> str | None:
    """Set a node option across Blender 5.x MENU sockets (`inputs[socket_name]`) and 4.x enum attributes."""
    if socket_name:
        sock = next((s for s in node.inputs if s.identifier == socket_name), None) or node.inputs.get(socket_name)
        if sock is not None and hasattr(sock, "default_value"):
            for cid in candidates:
                try:
                    sock.default_value = cid
                    if sock.default_value == cid:
                        return cid
                except (TypeError, ValueError, AttributeError):
                    continue
    if prop_name and hasattr(node, prop_name):
        return safe_set_enum(node, prop_name, candidates)
    return None


def _find_input_socket(node, name_or_id: str, prefer_sequence: bool):
    """Find a node input socket by identifier first, then by name (preferring RGBA/VECTOR for sequences)."""
    by_id = next((s for s in node.inputs if s.identifier == name_or_id), None)
    if by_id is not None:
        return by_id
    matches = [s for s in node.inputs if s.name == name_or_id]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    if prefer_sequence:
        for sock in matches:
            if getattr(sock, "type", "") in ("RGBA", "VECTOR"):
                return sock
    else:
        for sock in matches:
            if getattr(sock, "type", "") not in ("RGBA", "VECTOR"):
                return sock
    return matches[0]


def glare_output_socket(glare_node):
    """Return the glare-only output socket (`Glare` on Blender 5.x, `Image` on 4.x with mix=1)."""
    return glare_node.outputs.get("Glare") or glare_node.outputs[0]


def set_glare_size(glare_node, legacy_int_size: int) -> bool:
    """Set Glare size across Blender 4.x (int 1..9) and 5.x (normalized float 0.0..1.0 socket)."""
    size_sock = glare_node.inputs.get("Size")
    if size_sock is not None and getattr(size_sock, "type", "") == "VALUE":
        norm = min(1.0, max(0.05, float(legacy_int_size) / 10.0))
        return safe_set_param(glare_node, None, ["Size"], norm)
    return safe_set_param(glare_node, "size", ["Size"], int(legacy_int_size))


def filter_image_socket(filter_node):
    """Return the Image input socket of CompositorNodeFilter (index 0 on Blender 5.x, index 1 on 4.x)."""
    sock = filter_node.inputs.get("Image")
    if sock is not None:
        return sock
    return filter_node.inputs[1] if len(filter_node.inputs) > 1 else filter_node.inputs[0]


def _media_type_for(file_format: str) -> str:
    if file_format == "FFMPEG":
        return "VIDEO"
    if file_format == "OPEN_EXR_MULTILAYER":
        return "MULTI_LAYER_IMAGE"
    return "IMAGE"


def set_file_format(image_settings, candidates: list[str]) -> str | None:
    """Set `image_settings.file_format`, switching Blender 5.0+ `media_type` first.

    Blender 5.0 split output formats by media type: while `media_type` is 'VIDEO',
    image formats such as 'PNG' are not valid `file_format` values (and vice versa),
    so the media type has to change before the file format does.
    """
    has_media_type = hasattr(image_settings, "media_type")
    for cid in candidates:
        if has_media_type:
            safe_set_enum(image_settings, "media_type", [_media_type_for(cid)])
        if safe_set_enum(image_settings, "file_format", [cid]) == cid:
            return cid
    return None


def safe_set_param(node, prop_name: str | None, socket_names: list[str] | None, value) -> bool:
    """Set a value on either an input socket (Blender 4.4+/5.x) or node attribute (4.x)."""
    prefer_seq = isinstance(value, (tuple, list))
    if socket_names:
        for sname in socket_names:
            sock = _find_input_socket(node, sname, prefer_seq)
            if sock is not None and hasattr(sock, "default_value"):
                try:
                    dv = sock.default_value
                    if hasattr(dv, "__len__") and not isinstance(dv, (str, bytes)):
                        if isinstance(value, (str, bytes)):
                            continue
                        n = len(dv)
                        if isinstance(value, (int, float)):
                            sock.default_value = tuple([float(value)] * n)
                        else:
                            vals = list(value)
                            if len(vals) < n:
                                vals.extend([1.0] * (n - len(vals)))
                            sock.default_value = tuple(vals[:n])
                    else:
                        if prefer_seq:
                            continue
                        sock.default_value = value
                    return True
                except Exception:
                    pass
    if prop_name and hasattr(node, prop_name):
        try:
            cur = getattr(node, prop_name)
            if hasattr(cur, "__len__") and not isinstance(value, (str, bytes)):
                n = len(cur)
                vals = list(value)
                if len(vals) < n:
                    vals.extend([1.0] * (n - len(vals)))
                setattr(node, prop_name, tuple(vals[:n]))
            else:
                setattr(node, prop_name, value)
            return True
        except Exception:
            pass
    return False


def get_or_create_compositor_tree(scene: bpy.types.Scene):
    """Return `(node_tree, is_v5_group)` across Blender 4.2-4.5 and 5.0-5.3+."""
    if hasattr(scene, "compositing_node_group"):
        tree = scene.compositing_node_group
        if tree is None:
            tree = bpy.data.node_groups.new(
                name=f"Brender_Comp_{scene.name}",
                type="CompositorNodeTree",
            )
            scene.compositing_node_group = tree
        # Ensure Image output exists on the CompositorNodeTree interface in Blender 5.x
        try:
            has_img_out = any(
                item.in_out == "OUTPUT" and item.socket_type == "NodeSocketColor"
                for item in tree.interface.items_tree
                if getattr(item, "item_type", "") == "SOCKET"
            )
            if not has_img_out:
                tree.interface.new_socket(
                    name="Image",
                    in_out="OUTPUT",
                    socket_type="NodeSocketColor",
                )
        except Exception:
            pass
        return tree, True

    # Blender 4.2 - 4.5 path
    if hasattr(scene, "use_nodes") and not scene.use_nodes:
        scene.use_nodes = True
    return scene.node_tree, False


def ensure_compositor_io_nodes(tree, is_v5_group: bool):
    """Find or create Render Layers input and Composite/GroupOutput node."""
    rl = next((n for n in tree.nodes if n.type == "R_LAYERS"), None)
    if rl is None:
        rl = tree.nodes.new("CompositorNodeRLayers")
        rl.location = (-600, 0)

    if is_v5_group:
        out_node = next((n for n in tree.nodes if n.type == "GROUP_OUTPUT"), None)
        if out_node is None:
            out_node = tree.nodes.new("NodeGroupOutput")
            out_node.location = (600, 0)
    else:
        out_node = next((n for n in tree.nodes if n.type == "COMPOSITE"), None)
        if out_node is None:
            out_node = tree.nodes.new("CompositorNodeComposite")
            out_node.location = (600, 0)
    return rl, out_node


def enable_viewport_compositor(context, mode: str = "CAMERA") -> None:
    """Set real-time Viewport Compositor mode ('DISABLED', 'CAMERA', 'ALWAYS') in all 3D views."""
    try:
        wm = context.window_manager
        fallbacks = [mode] if mode == "DISABLED" else [mode, "CAMERA", "ALWAYS"]
        for win in wm.windows:
            for area in win.screen.areas:
                if area.type == "VIEW_3D":
                    for space in area.spaces:
                        if space.type == "VIEW_3D" and hasattr(space.shading, "use_compositor"):
                            safe_set_enum(space.shading, "use_compositor", fallbacks)
    except Exception:
        pass


def create_color_mix_node(tree, blend_type: str = "MIX", clamp: bool = True):
    """Create a Color Mix node cleanly across Blender 4.2-4.5 and 5.0-5.3+ with zero console errors.

    Returns `(node, fac_socket, color_a_socket, color_b_socket, result_socket)`.
    """
    use_legacy_comp_mix = (
        getattr(tree, "bl_idname", "") == "CompositorNodeTree"
        and blender_version() < (5, 0, 0)
    )
    if not use_legacy_comp_mix:
        try:
            node = tree.nodes.new("ShaderNodeMix")
            node.data_type = "RGBA"
            safe_set_enum(node, "blend_type", [blend_type, "MIX"])
            if hasattr(node, "clamp_factor"):
                node.clamp_factor = True
            if hasattr(node, "clamp_result"):
                node.clamp_result = clamp
            fac = node.inputs[0]
            rgba_ins = [s for s in node.inputs if s.type == "RGBA"]
            rgba_outs = [s for s in node.outputs if s.type == "RGBA"]
            return node, fac, rgba_ins[0], rgba_ins[1], rgba_outs[0]
        except Exception:
            pass

    node = tree.nodes.new("CompositorNodeMixRGB")
    safe_set_enum(node, "blend_type", [blend_type, "MIX"])
    node.use_clamp = clamp
    return node, node.inputs[0], node.inputs[1], node.inputs[2], node.outputs[0]


def create_math_node(tree, operation: str = "ADD", clamp: bool = False):
    """Create a Math node across Blender 4.2-4.5 (`CompositorNodeMath`) and 5.0+ (`ShaderNodeMath`)."""
    use_legacy_comp = (
        getattr(tree, "bl_idname", "") == "CompositorNodeTree"
        and blender_version() < (5, 0, 0)
    )
    order = ("CompositorNodeMath", "ShaderNodeMath") if use_legacy_comp else ("ShaderNodeMath", "CompositorNodeMath")
    last_err = None
    for bl_idname in order:
        try:
            node = tree.nodes.new(bl_idname)
            safe_set_enum(node, "operation", [operation, "ADD"])
            if hasattr(node, "use_clamp"):
                node.use_clamp = clamp
            return node
        except Exception as exc:
            last_err = exc
    raise last_err


def create_rgb_to_bw_node(tree):
    """Create an RGB-to-BW node across Blender 4.2-5.3+ (`CompositorNodeRGBToBW`, fallback `ShaderNodeRGBToBW`)."""
    order = ("CompositorNodeRGBToBW", "ShaderNodeRGBToBW")
    last_err = None
    for bl_idname in order:
        try:
            return tree.nodes.new(bl_idname)
        except Exception as exc:
            last_err = exc
    raise last_err


def ensure_fcurves(id_block, action_name: str):
    """Return `(action, fcurves_collection)` safely across Blender 4.2-4.3 and 4.4+/5.x Slotted Actions."""
    anim = id_block.animation_data
    if anim is None:
        anim = id_block.animation_data_create()

    action = anim.action
    if action is None:
        action = bpy.data.actions.new(name=action_name)
        anim.action = action

    # Blender 4.4+ / 5.x Slotted Action API
    if hasattr(action, "layers"):
        try:
            from bpy_extras import anim_utils

            slot = anim.action_slot
            if slot is None:
                # Reuse matching slot or create a new one for this ID type
                id_type = id_block.id_type
                slot = next(
                    (s for s in action.slots if s.target_id_type == id_type),
                    None,
                )
                if slot is None:
                    slot = action.slots.new(id_type=id_type, name=id_block.name)
                anim.action_slot = slot
            cbag = anim_utils.action_ensure_channelbag_for_slot(action, slot)
            return action, cbag.fcurves
        except Exception:
            pass

    # Legacy Blender 4.2 - 4.3 API
    return action, action.fcurves


def find_fcurves(id_block):
    """Return the existing F-Curve collection of `id_block` (or None) without creating anything."""
    anim = getattr(id_block, "animation_data", None)
    if anim is None or anim.action is None:
        return None
    action = anim.action
    if hasattr(action, "layers"):
        slot = getattr(anim, "action_slot", None)
        if slot is None:
            return None
        try:
            from bpy_extras import anim_utils

            cbag = anim_utils.action_get_channelbag_for_slot(action, slot)
            return cbag.fcurves if cbag is not None else None
        except Exception:
            pass
    return getattr(action, "fcurves", None)


def find_fcurve(id_block, data_path: str, index: int = 0):
    fcurves = find_fcurves(id_block)
    if fcurves is None:
        return None
    return fcurves.find(data_path, index=index)


def remove_fcurve(id_block, data_path: str, index: int = 0) -> bool:
    fcurves = find_fcurves(id_block)
    if fcurves is None:
        return False
    fc = fcurves.find(data_path, index=index)
    if fc is None:
        return False
    fcurves.remove(fc)
    return True


def ensure_fcurve(fcurves, data_path: str, index: int = 0):
    fc = fcurves.find(data_path, index=index)
    if fc is None:
        fc = fcurves.new(data_path=data_path, index=index)
    return fc


def get_or_create_collection(scene: bpy.types.Scene, name: str) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    if col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


def set_mask_shape(node, center: tuple[float, float] | None = None, size: tuple[float, float] | None = None) -> None:
    """Set Box/Ellipse mask position & size across 4.x (`x`/`mask_width`) and 5.x (socket-based) APIs."""
    if center is not None:
        if not safe_set_param(node, None, ["Position"], center):
            safe_set_param(node, "x", ["X"], center[0])
            safe_set_param(node, "y", ["Y"], center[1])
    if size is not None:
        if not safe_set_param(node, None, ["Size"], size):
            # NOTE: `node.width` is the node's UI width, never the mask width
            safe_set_param(node, "mask_width", ["Width"], size[0])
            safe_set_param(node, "mask_height", ["Height"], size[1])
