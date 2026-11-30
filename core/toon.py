"""Toon render: non-destructive cel-shading injection + selectable outline methods.

Shading
    A shared ShaderNodeTree group (`Brender_Toon_Shader_v1`) turns lighting into flat tones
    (Shader to RGB -> stepped ramp) multiplied by each material's base color, plus rim light and
    a hard specular highlight. Every injected material uses the same group, so sliders update live.
    Original links are remembered on the material and restored on removal.

Outlines (choose one)
    INVERTED_HULL  Solidify shell with a backface-only black material (fast, viewport, any engine)
    LINE_ART       Grease Pencil Line Art for the whole scene (clean lines, heavier)
    FREESTYLE      Blender Freestyle render lines (highest quality, render-only, slow)
    COMPOSITOR     Depth / normal edge detection in the style compositor (fast, render passes)
"""

from __future__ import annotations

import bpy

from . import compat

TOON_GROUP_NAME = "Brender_Toon_Shader_v1"
TOON_NODE_NAME = "Brender_Toon"
TOON_ORIG_KEY = "brender_toon_orig"
DEFAULT_MAT_NAME = "bRender Toon Default"
OUTLINE_MOD_NAME = "BRENDER_OUTLINE"
OUTLINE_MAT_NAME = "Brender_Outline_Mat"
LINEART_OBJ_NAME = "Brender_LineArt"
FREESTYLE_FLAG_KEY = "brender_freestyle"
FREESTYLE_LINESET = "Brender_Toon_Lines"

# Objects / materials created by bRender itself are never toon-shaded or outlined
_SKIP_PREFIXES = ("Brender_", "BR_")


def _is_user_mesh(obj) -> bool:
    return obj.type == "MESH" and not obj.name.startswith(_SKIP_PREFIXES)


def target_objects(scene: bpy.types.Scene):
    return [o for o in scene.objects if _is_user_mesh(o)]


# ---------------------------------------------------------------------------
# Shared toon shader group
# ---------------------------------------------------------------------------
def _new_socket(ng, name, in_out, stype, default=None):
    if hasattr(ng, "interface"):
        sock = ng.interface.new_socket(name=name, in_out=in_out, socket_type=stype)
    else:  # pragma: no cover - pre-4.0 API
        coll = ng.inputs if in_out == "INPUT" else ng.outputs
        sock = coll.new(stype, name)
    if default is not None and hasattr(sock, "default_value"):
        sock.default_value = default
    return sock


def ensure_toon_group() -> bpy.types.NodeTree:
    ng = bpy.data.node_groups.get(TOON_GROUP_NAME)
    if ng is not None and ng.bl_idname == "ShaderNodeTree" and "BR_ToonAlphaMix" in ng.nodes:
        return ng
    if ng is None:
        ng = bpy.data.node_groups.new(TOON_GROUP_NAME, "ShaderNodeTree")
    ng.nodes.clear()
    # Keep existing sockets (materials stay linked when an older group is upgraded); add missing ones
    existing = set()
    if hasattr(ng, "interface"):
        existing = {(it.in_out, it.name) for it in ng.interface.items_tree if getattr(it, "item_type", "") == "SOCKET"}
    if ("INPUT", "Color") not in existing:
        _new_socket(ng, "Color", "INPUT", "NodeSocketColor", (0.8, 0.8, 0.8, 1.0))
    if ("INPUT", "Alpha") not in existing:
        _new_socket(ng, "Alpha", "INPUT", "NodeSocketFloat", 1.0)
    if ("OUTPUT", "Shader") not in existing:
        _new_socket(ng, "Shader", "OUTPUT", "NodeSocketShader")

    n, l = ng.nodes, ng.links
    g_in = n.new("NodeGroupInput")
    g_in.location = (-1000, 0)
    g_out = n.new("NodeGroupOutput")
    g_out.location = (900, 0)

    # Diffuse lighting -> luminance -> stepped tones
    diff = n.new("ShaderNodeBsdfDiffuse")
    diff.location = (-800, 200)
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2r = n.new("ShaderNodeShaderToRGB")
    s2r.location = (-620, 200)
    l.new(diff.outputs[0], s2r.inputs[0])
    luma = n.new("ShaderNodeRGBToBW")
    luma.location = (-460, 200)
    l.new(s2r.outputs["Color"], luma.inputs[0])
    ramp = n.new("ShaderNodeValToRGB")
    ramp.name = "BR_ToonRamp"
    ramp.location = (-300, 200)
    l.new(luma.outputs[0], ramp.inputs["Fac"])

    shade, sh_fac, sh_a, sh_b, sh_out = compat.create_color_mix_node(ng, "MULTIPLY", clamp=True)
    shade.location = (0, 120)
    sh_fac.default_value = 1.0
    l.new(g_in.outputs["Color"], sh_a)
    l.new(ramp.outputs["Color"], sh_b)

    # Hard specular highlight
    gloss = n.new("ShaderNodeBsdfGlossy" if hasattr(bpy.types, "ShaderNodeBsdfGlossy") else "ShaderNodeBsdfAnisotropic")
    gloss.location = (-800, -120)
    compat.safe_set_param(gloss, None, ["Roughness"], 0.25)
    g2r = n.new("ShaderNodeShaderToRGB")
    g2r.location = (-620, -120)
    l.new(gloss.outputs[0], g2r.inputs[0])
    gluma = n.new("ShaderNodeRGBToBW")
    gluma.location = (-460, -120)
    l.new(g2r.outputs["Color"], gluma.inputs[0])
    spec_cut = n.new("ShaderNodeMath")
    spec_cut.name = "BR_SpecCut"
    spec_cut.operation = "GREATER_THAN"
    spec_cut.location = (-300, -120)
    spec_cut.inputs[1].default_value = 0.55
    l.new(gluma.outputs[0], spec_cut.inputs[0])
    spec_amt = n.new("ShaderNodeMath")
    spec_amt.name = "BR_SpecAmount"
    spec_amt.operation = "MULTIPLY"
    spec_amt.location = (-140, -120)
    spec_amt.inputs[1].default_value = 0.5
    l.new(spec_cut.outputs[0], spec_amt.inputs[0])

    spec_add, sp_fac, sp_a, sp_b, sp_out = compat.create_color_mix_node(ng, "ADD", clamp=True)
    spec_add.location = (220, 60)
    sp_b.default_value = (1.0, 1.0, 1.0, 1.0)
    l.new(spec_amt.outputs[0], sp_fac)
    l.new(sh_out, sp_a)

    # Rim light (view-facing falloff, only on lit side)
    lw = n.new("ShaderNodeLayerWeight")
    lw.location = (-800, -360)
    lw.inputs["Blend"].default_value = 0.5
    rim_cut = n.new("ShaderNodeMath")
    rim_cut.name = "BR_RimCut"
    rim_cut.operation = "GREATER_THAN"
    rim_cut.location = (-460, -360)
    rim_cut.inputs[1].default_value = 0.72
    l.new(lw.outputs["Facing"], rim_cut.inputs[0])
    rim_lit = n.new("ShaderNodeMath")
    rim_lit.operation = "MULTIPLY"
    rim_lit.location = (-300, -360)
    l.new(rim_cut.outputs[0], rim_lit.inputs[0])
    l.new(luma.outputs[0], rim_lit.inputs[1])
    rim_amt = n.new("ShaderNodeMath")
    rim_amt.name = "BR_RimAmount"
    rim_amt.operation = "MULTIPLY"
    rim_amt.use_clamp = True
    rim_amt.location = (-140, -360)
    rim_amt.inputs[1].default_value = 0.4
    l.new(rim_lit.outputs[0], rim_amt.inputs[0])

    rim_add, rm_fac, rm_a, rm_b, rm_out = compat.create_color_mix_node(ng, "ADD", clamp=True)
    rim_add.name = "BR_RimAdd"
    rim_add.location = (420, 0)
    rm_b.default_value = (1.0, 0.95, 0.9, 1.0)
    l.new(rim_amt.outputs[0], rm_fac)
    l.new(sp_out, rm_a)

    emit = n.new("ShaderNodeEmission")
    emit.location = (640, 0)
    emit.inputs["Strength"].default_value = 1.0
    l.new(rm_out, emit.inputs["Color"])

    # Keep the original material's alpha (leaf cards, decals, fences) so cut-outs stay cut out
    transp = n.new("ShaderNodeBsdfTransparent")
    transp.location = (640, -160)
    amix = n.new("ShaderNodeMixShader")
    amix.name = "BR_ToonAlphaMix"
    amix.location = (800, 0)
    l.new(g_in.outputs["Alpha"], amix.inputs["Fac"])
    l.new(transp.outputs[0], amix.inputs[1])
    l.new(emit.outputs[0], amix.inputs[2])
    l.new(amix.outputs[0], g_out.inputs["Shader"])
    return ng


def _lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))


def sync_toon_shader(props) -> None:
    ng = bpy.data.node_groups.get(TOON_GROUP_NAME)
    if ng is None:
        return
    nodes = ng.nodes
    ramp = nodes.get("BR_ToonRamp")
    if ramp is not None:
        steps = max(1, int(props.toon_steps))
        soft = max(0.002, float(props.toon_softness) * 0.25)
        shadow = tuple(props.toon_shadow_color[:3]) + (1.0,)
        lit = (1.0, 1.0, 1.0, 1.0)
        cr = ramp.color_ramp
        cr.interpolation = "LINEAR"
        # Rebuild elements: each tone boundary gets a pair of stops (soft edge width = soft)
        while len(cr.elements) > 1:
            cr.elements.remove(cr.elements[-1])
        if steps == 1:
            cr.elements[0].position = 0.0
            cr.elements[0].color = lit
        else:
            tones = [_lerp(shadow, lit, i / (steps - 1)) for i in range(steps)]
            cr.elements[0].position = 0.0
            cr.elements[0].color = tones[0]
            thresholds = [0.12 + 0.6 * (i + 1) / steps for i in range(steps - 1)]
            for i, t in enumerate(thresholds):
                lo = cr.elements.new(max(0.0, t - soft))
                lo.color = tones[i]
                hi = cr.elements.new(min(1.0, t + soft))
                hi.color = tones[i + 1]
    spec_cut = nodes.get("BR_SpecCut")
    if spec_cut is not None:
        spec_cut.inputs[1].default_value = 0.82  # only true glints, not whole rough surfaces
    spec = nodes.get("BR_SpecAmount")
    if spec is not None:
        spec.inputs[1].default_value = float(props.toon_specular)
    rim = nodes.get("BR_RimAmount")
    if rim is not None:
        rim.inputs[1].default_value = float(props.toon_rim)
    rim_add = nodes.get("BR_RimAdd")
    if rim_add is not None:
        socks = [s for s in rim_add.inputs if s.type == "RGBA"]
        if len(socks) >= 2:
            socks[1].default_value = tuple(props.toon_rim_color[:3]) + (1.0,)


# ---------------------------------------------------------------------------
# Material injection / restore
# ---------------------------------------------------------------------------
def _active_output(nt):
    outs = [nd for nd in nt.nodes if nd.type == "OUTPUT_MATERIAL"]
    for nd in outs:
        if getattr(nd, "is_active_output", False):
            return nd
    return outs[0] if outs else None


def _base_color_source(from_node):
    """Return (linked_socket or None, default_color) describing the material's base color."""
    for name in ("Base Color", "Color"):
        sock = from_node.inputs.get(name) if hasattr(from_node, "inputs") else None
        if sock is not None and sock.type == "RGBA":
            if sock.is_linked:
                return sock.links[0].from_socket, None
            return None, tuple(sock.default_value)
    return None, (0.8, 0.8, 0.8, 1.0)


def _default_material() -> bpy.types.Material:
    mat = bpy.data.materials.get(DEFAULT_MAT_NAME)
    if mat is None:
        mat = bpy.data.materials.new(DEFAULT_MAT_NAME)
        mat.use_nodes = True
    return mat


def _fallback_color_socket(nt, node):
    """Colour for nodes without a Base Color input (node groups, custom shaders): first linked
    colour input, else the material's diffuse / albedo image texture."""
    for sock in getattr(node, "inputs", []):
        if sock.type == "RGBA" and sock.is_linked:
            return sock.links[0].from_socket
    best = None
    for nd in nt.nodes:
        if nd.type != "TEX_IMAGE" or nd.image is None:
            continue
        key = (nd.image.name + nd.name + nd.label).lower()
        if any(k in key for k in ("diff", "albedo", "col", "base")):
            return nd.outputs["Color"]
        if best is None and nd.image.colorspace_settings.name.lower().startswith("srgb"):
            best = nd.outputs["Color"]
    return best


def _upstream_principled(node, depth: int = 0):
    """First Principled BSDF feeding `node` (through mix / add shaders)."""
    if node is None or depth > 6:
        return None
    if node.type == "BSDF_PRINCIPLED":
        return node
    for sock in getattr(node, "inputs", []):
        if sock.is_linked and sock.type == "SHADER":
            found = _upstream_principled(sock.links[0].from_node, depth + 1)
            if found is not None:
                return found
    return None


def _resolve_color_and_alpha(nt, src_node):
    """Return (node holding the base colour, alpha socket to link or None, constant alpha).

    Handles plain BSDFs and the common foliage setup `Mix Shader(fac=alpha, Transparent, surface)`
    (e.g. Poly Haven trees), where the colour lives in a Principled BSDF further upstream."""
    color_node = src_node
    alpha_link, alpha_value = None, 1.0
    if src_node.type in ("MIX_SHADER", "ADD_SHADER"):
        color_node = _upstream_principled(src_node) or src_node
    if src_node.type == "MIX_SHADER":
        fac = src_node.inputs[0]
        s1, s2 = src_node.inputs[1], src_node.inputs[2]
        t1 = s1.is_linked and s1.links[0].from_node.type == "BSDF_TRANSPARENT"
        t2 = s2.is_linked and s2.links[0].from_node.type == "BSDF_TRANSPARENT"
        if t1 or t2:
            if fac.is_linked:
                src = fac.links[0].from_socket
                if t1:  # fac = opacity
                    alpha_link = src
                else:  # fac = transparency -> 1 - fac
                    inv = nt.nodes.new("ShaderNodeMath")
                    inv.operation = "SUBTRACT"
                    inv.name = TOON_NODE_NAME + "_AlphaInv"
                    inv.inputs[0].default_value = 1.0
                    nt.links.new(src, inv.inputs[1])
                    alpha_link = inv.outputs[0]
            else:
                alpha_value = float(fac.default_value) if t1 else 1.0 - float(fac.default_value)
            return color_node, alpha_link, alpha_value
    alpha = color_node.inputs.get("Alpha") if hasattr(color_node, "inputs") else None
    if alpha is not None and alpha.is_linked:
        alpha_link = alpha.links[0].from_socket
    elif alpha is not None and alpha.type == "VALUE":
        alpha_value = float(alpha.default_value)
    return color_node, alpha_link, alpha_value


def inject_toon(objects) -> int:
    ng = ensure_toon_group()
    done = set()
    for obj in objects:
        if not _is_user_mesh(obj):
            continue
        if not any(slot.material is not None for slot in obj.material_slots):
            # Material-less meshes would stay plain grey: give them a neutral material to toon-shade
            if len(obj.data.materials) == 0:
                obj.data.materials.append(_default_material())
            else:
                obj.data.materials[0] = _default_material()
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None or mat in done or mat.name.startswith(_SKIP_PREFIXES):
                continue
            if not getattr(mat, "use_nodes", False) or mat.node_tree is None:
                continue
            nt = mat.node_tree
            if nt.nodes.get(TOON_NODE_NAME) is not None:
                done.add(mat)
                continue
            out = _active_output(nt)
            if out is None or not out.inputs["Surface"].is_linked:
                continue
            link = out.inputs["Surface"].links[0]
            src_node = link.from_node
            if src_node.type in ("EMISSION", "HOLDOUT"):
                continue  # keep glowing / holdout materials untouched
            src_index = list(src_node.outputs).index(link.from_socket)

            grp = nt.nodes.new("ShaderNodeGroup")
            grp.name = TOON_NODE_NAME
            grp.label = "bRender Toon"
            grp.node_tree = ng
            grp.location = (out.location.x - 220, out.location.y + 160)
            color_node, alpha_link, alpha_value = _resolve_color_and_alpha(nt, src_node)
            col_sock, col_default = _base_color_source(color_node)
            if col_sock is None:
                col_sock = _fallback_color_socket(nt, color_node)
            if col_sock is not None:
                nt.links.new(col_sock, grp.inputs["Color"])
            elif col_default is not None:
                grp.inputs["Color"].default_value = col_default
            if alpha_link is not None:
                nt.links.new(alpha_link, grp.inputs["Alpha"])
            else:
                grp.inputs["Alpha"].default_value = alpha_value
            nt.links.new(grp.outputs["Shader"], out.inputs["Surface"])
            mat[TOON_ORIG_KEY] = {"node": src_node.name, "output": src_index}
            done.add(mat)
    return len(done)


def remove_toon_materials() -> int:
    restored = 0
    for mat in bpy.data.materials:
        if not getattr(mat, "use_nodes", False) or mat.node_tree is None:
            continue
        nt = mat.node_tree
        grp = nt.nodes.get(TOON_NODE_NAME)
        if grp is None:
            continue
        orig = mat.get(TOON_ORIG_KEY)
        out = _active_output(nt)
        if orig is not None and out is not None:
            src = nt.nodes.get(orig.get("node", ""))
            idx = int(orig.get("output", 0))
            if src is not None and idx < len(src.outputs):
                nt.links.new(src.outputs[idx], out.inputs["Surface"])
        nt.nodes.remove(grp)
        inv = nt.nodes.get(TOON_NODE_NAME + "_AlphaInv")
        if inv is not None:
            nt.nodes.remove(inv)
        if TOON_ORIG_KEY in mat:
            del mat[TOON_ORIG_KEY]
        restored += 1
    return restored


# ---------------------------------------------------------------------------
# Outlines
# ---------------------------------------------------------------------------
def _ensure_outline_material(color) -> bpy.types.Material:
    mat = bpy.data.materials.get(OUTLINE_MAT_NAME)
    if mat is None:
        mat = bpy.data.materials.new(OUTLINE_MAT_NAME)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (400, 0)
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        geo.location = (-300, 200)
        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        transp.location = (-100, 120)
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.name = "BR_OutlineEmit"
        emit.location = (-100, -60)
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.location = (180, 0)
        # The shell has flipped normals: its near side is back-facing (made transparent) and only the
        # far side shows around the silhouette -> backface culling that works in EEVEE and Cycles alike
        nt.links.new(geo.outputs["Backfacing"], mix.inputs["Fac"])
        nt.links.new(emit.outputs[0], mix.inputs[1])
        nt.links.new(transp.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        if hasattr(mat, "blend_method"):
            try:
                mat.blend_method = "HASHED"
            except Exception:
                pass
        if hasattr(mat, "surface_render_method"):
            compat.safe_set_enum(mat, "surface_render_method", ["DITHERED"])
    emit = mat.node_tree.nodes.get("BR_OutlineEmit")
    if emit is not None:
        emit.inputs["Color"].default_value = tuple(color[:3]) + (1.0,)
    mat.diffuse_color = tuple(color[:3]) + (1.0,)
    return mat


def _scene_scale(scene) -> float:
    from .space_lighting import _measure_user_scene

    _, radius, _ = _measure_user_scene(scene)
    return radius


def _clear_inverted_hull(scene) -> None:
    mat = bpy.data.materials.get(OUTLINE_MAT_NAME)
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        mod = obj.modifiers.get(OUTLINE_MOD_NAME)
        if mod is not None:
            obj.modifiers.remove(mod)
        if mat is not None and obj.data is not None:
            mats = obj.data.materials
            for i in range(len(mats) - 1, -1, -1):
                if mats[i] == mat:
                    mats.pop(index=i)


def _uses_alpha(obj) -> bool:
    """True when any material cuts out geometry with alpha (foliage cards, fences...)."""
    for slot in obj.material_slots:
        mat = slot.material
        if mat is None or not getattr(mat, "use_nodes", False) or mat.node_tree is None:
            continue
        grp = mat.node_tree.nodes.get(TOON_NODE_NAME)
        if grp is not None:
            a = grp.inputs.get("Alpha")
            if a is not None and (a.is_linked or a.default_value < 0.999):
                return True  # transparency carried into the toon shader (incl. node-group materials)
        for nd in mat.node_tree.nodes:
            if nd.type == "BSDF_TRANSPARENT" and nd.outputs[0].is_linked:
                return True
            a = nd.inputs.get("Alpha") if nd.type == "BSDF_PRINCIPLED" else None
            if a is not None and (a.is_linked or a.default_value < 0.999):
                return True
    return False


def _skip_outline(obj, cam_pos) -> bool:
    """Objects that must not get a hull: volume-only boxes, wire/bounds helpers, and anything that
    encloses the camera (sky domes, haze boxes) — the camera would sit inside the outline shell."""
    if obj.display_type in ("WIRE", "BOUNDS"):
        return True
    has_surface = False
    for slot in obj.material_slots:
        mat = slot.material
        if mat is None or mat.name == OUTLINE_MAT_NAME:
            continue
        nt = mat.node_tree if getattr(mat, "use_nodes", False) else None
        out = _active_output(nt) if nt is not None else None
        if out is None or out.inputs["Surface"].is_linked:
            has_surface = True
    if obj.material_slots and not has_surface:
        return True
    if cam_pos is not None:
        from mathutils import Vector

        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        lo = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
        hi = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
        if all(lo[i] <= cam_pos[i] <= hi[i] for i in range(3)):
            return True
    return False


def _hull_thickness(obj, cam_pos, width_factor: float) -> float:
    """Outline shell thickness from the object's distance to the camera -> roughly constant line width
    on screen (a scene-size based width made huge shells in large outdoor scenes)."""
    from mathutils import Vector

    if cam_pos is None:
        return 0.01 * width_factor
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    center = sum(corners, Vector()) / 8.0
    half_diag = max((c - center).length for c in corners)
    dist = max(1.0, (center - cam_pos).length - half_diag)
    return max(0.002, min(0.12, 0.0022 * dist * width_factor))


def _apply_inverted_hull(scene, props) -> None:
    mat = _ensure_outline_material(props.toon_outline_color)
    cam_pos = scene.camera.matrix_world.translation if scene.camera is not None else None
    for obj in target_objects(scene):
        if _uses_alpha(obj):
            continue  # an inflated shell around leaf cards renders as solid black blobs
        if _skip_outline(obj, cam_pos):
            continue
        mats = obj.data.materials
        if mat.name not in [m.name for m in mats if m is not None]:
            if len(mats) == 0:
                # Keep the object's look: an empty slot 0 would turn it grey
                mats.append(None)
            mats.append(mat)
        idx = [i for i, m in enumerate(mats) if m == mat][0]
        mod = obj.modifiers.get(OUTLINE_MOD_NAME)
        if mod is None:
            mod = obj.modifiers.new(OUTLINE_MOD_NAME, "SOLIDIFY")
        mod.thickness = _hull_thickness(obj, cam_pos, float(props.toon_outline_width))
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.use_rim = False
        mod.use_even_offset = True
        mod.material_offset = idx
        mod.material_offset_rim = idx
        mod.show_in_editmode = False


def _clear_lineart(scene) -> None:
    obj = bpy.data.objects.get(LINEART_OBJ_NAME)
    if obj is not None:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        try:
            if data is not None and data.users == 0:
                if hasattr(bpy.data, "grease_pencils_v3") and data in bpy.data.grease_pencils_v3[:]:
                    bpy.data.grease_pencils_v3.remove(data)
                else:
                    bpy.data.grease_pencils.remove(data)
        except Exception:
            pass


def _apply_lineart(scene, props, context) -> bool:
    obj = bpy.data.objects.get(LINEART_OBJ_NAME)
    if obj is None:
        prev_active = context.view_layer.objects.active if context else None
        created = False
        for op_name in ("grease_pencil_add", "gpencil_add"):
            op = getattr(bpy.ops.object, op_name, None)
            if op is None:
                continue
            try:
                with context.temp_override(scene=scene):
                    op(type="LINEART_SCENE", location=(0.0, 0.0, 0.0))
                created = True
                break
            except Exception:
                continue
        if not created:
            return False
        obj = context.view_layer.objects.active
        obj.name = LINEART_OBJ_NAME
        obj.hide_select = True
        if prev_active is not None:
            context.view_layer.objects.active = prev_active
    mods = list(getattr(obj, "modifiers", [])) + list(getattr(obj, "grease_pencil_modifiers", []))
    for mod in mods:
        if hasattr(mod, "thickness"):
            mod.thickness = max(1, int(round(25 * float(props.toon_outline_width))))
    for slot in obj.material_slots:
        gp = getattr(slot.material, "grease_pencil", None) if slot.material else None
        if gp is not None:
            gp.color = tuple(props.toon_outline_color[:3]) + (1.0,)
    return True


def _clear_freestyle(scene) -> None:
    if not scene.get(FREESTYLE_FLAG_KEY):
        return
    scene.render.use_freestyle = False
    for vl in scene.view_layers:
        fs = vl.freestyle_settings
        ls = fs.linesets.get(FREESTYLE_LINESET)
        if ls is not None:
            fs.linesets.remove(ls)
    scene[FREESTYLE_FLAG_KEY] = False


def _res_scale(scene) -> float:
    r = scene.render
    return max(0.25, r.resolution_y * r.resolution_percentage / 100.0 / 1080.0)


def _apply_freestyle(scene, props) -> None:
    scene.render.use_freestyle = True
    compat.safe_set_enum(scene.render, "line_thickness_mode", ["ABSOLUTE"])
    thickness = max(0.5, 2.0 * float(props.toon_outline_width) * _res_scale(scene))
    scene.render.line_thickness = thickness
    for vl in scene.view_layers:
        vl.use_freestyle = True
        fs = vl.freestyle_settings
        ls = fs.linesets.get(FREESTYLE_LINESET) or fs.linesets.new(FREESTYLE_LINESET)
        ls.select_by_visibility = True
        ls.select_silhouette = True
        ls.select_border = True
        ls.select_crease = True
        if ls.linestyle is None:
            ls.linestyle = bpy.data.linestyles.new(FREESTYLE_LINESET)
        ls.linestyle.color = tuple(props.toon_outline_color[:3])
        ls.linestyle.thickness = thickness
    scene[FREESTYLE_FLAG_KEY] = True


def clear_outlines(scene) -> None:
    _clear_inverted_hull(scene)
    _clear_lineart(scene)
    _clear_freestyle(scene)


def apply_outlines(scene, props, context=None) -> str:
    """Apply the selected outline method (removing the others). Returns the method actually used."""
    method = props.toon_outline_method
    if method != "INVERTED_HULL":
        _clear_inverted_hull(scene)
    if method != "LINE_ART":
        _clear_lineart(scene)
    if method != "FREESTYLE":
        _clear_freestyle(scene)

    if method == "INVERTED_HULL":
        _apply_inverted_hull(scene, props)
    elif method == "LINE_ART":
        if not _apply_lineart(scene, props, context or bpy.context):
            return "NONE"
    elif method == "FREESTYLE":
        _apply_freestyle(scene, props)
    elif method == "COMPOSITOR":
        vl = scene.view_layers[0]
        vl.use_pass_z = True
        vl.use_pass_normal = True
    return method


def update_outline_style(scene, props) -> None:
    """Live width / color update without recreating anything."""
    method = props.toon_outline_method
    if method == "INVERTED_HULL":
        _ensure_outline_material(props.toon_outline_color)
        cam_pos = scene.camera.matrix_world.translation if scene.camera is not None else None
        for obj in scene.objects:
            mod = obj.modifiers.get(OUTLINE_MOD_NAME) if obj.type == "MESH" else None
            if mod is not None:
                mod.thickness = _hull_thickness(obj, cam_pos, float(props.toon_outline_width))
    elif method == "LINE_ART" and bpy.data.objects.get(LINEART_OBJ_NAME) is not None:
        _apply_lineart(scene, props, bpy.context)
    elif method == "FREESTYLE" and scene.get(FREESTYLE_FLAG_KEY):
        _apply_freestyle(scene, props)


def remove_toon(scene) -> int:
    clear_outlines(scene)
    return remove_toon_materials()
