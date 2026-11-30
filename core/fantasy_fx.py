"""Fantasy effects (fireflies, magic sparkles, dust motes, embers, snow, petals) built with Geometry Nodes.

Every effect is an empty mesh object whose Geometry Nodes tree scatters points inside a box that
fills the camera's view and instances a tiny glowing (or lit) shape on them. Positions are a pure
function of scene time:
    - smooth 4D-noise drift (fireflies wander, dust floats)
    - constant fall / rise that wraps around inside the box (snow and embers never run out)
Because nothing is simulated or cached, stills are filled from the first frame, any shot length works,
and motion blur is correct in both EEVEE and Cycles. Everything lives in the `Brender_FX` collection.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import bpy
from mathutils import Vector

from . import compat

FX_COLLECTION = "Brender_FX"
FX_KEY = "brender_fx_type"


@dataclass(frozen=True)
class FxType:
    id: str
    name_ja: str
    name_en: str
    color: tuple[float, float, float]
    emission: float  # 0 = lit (non-glowing) particles
    shape: str  # "SPHERE" | "PETAL"
    count: int
    size: float  # relative to the view scale
    drift: float  # noise wander amplitude (relative)
    drift_speed: float  # how fast the wander changes
    fall: float  # vertical speed (relative / s); negative = rising
    spin: float  # rotation speed (rad / s)


FX_TYPES: dict[str, FxType] = {
    "FIREFLIES": FxType("FIREFLIES", "蛍 (光る粒)", "Fireflies", (0.75, 1.0, 0.35), 8.0, "SPHERE", 140, 0.010, 0.35, 0.18, 0.0, 0.0),
    "MAGIC": FxType("MAGIC", "きらめき (青い光の粒)", "Sparkles (blue)", (0.45, 0.8, 1.0), 10.0, "SPHERE", 380, 0.005, 0.25, 0.35, -0.04, 0.0),
    "DUST": FxType("DUST", "ほこり (光に浮かぶ粒)", "Dust", (1.0, 0.95, 0.85), 0.0, "SPHERE", 900, 0.003, 0.12, 0.06, -0.005, 0.0),
    "EMBERS": FxType("EMBERS", "火の粉 (上昇)", "Embers (rising)", (1.0, 0.42, 0.08), 12.0, "SPHERE", 260, 0.005, 0.25, 0.5, -0.22, 0.0),
    "SNOW": FxType("SNOW", "雪", "Snow", (1.0, 1.0, 1.0), 0.0, "SPHERE", 1400, 0.007, 0.08, 0.2, 0.16, 0.0),
    "PETALS": FxType("PETALS", "花びら", "Petals", (1.0, 0.68, 0.78), 0.0, "PETAL", 300, 0.012, 0.25, 0.15, 0.1, 1.6),
}


def _collection(scene) -> bpy.types.Collection:
    return compat.get_or_create_collection(scene, FX_COLLECTION)


# ---------------------------------------------------------------------------
# Instance shape + material
# ---------------------------------------------------------------------------
def _instance_object(fx: FxType, col) -> bpy.types.Object:
    name = f"Brender_FX_Inst_{fx.id}"
    obj = bpy.data.objects.get(name)
    if obj is not None:
        return obj
    mesh = bpy.data.meshes.new(name)
    if fx.shape == "PETAL":
        # Elongated, slightly cupped petal (tapered toward the stem)
        verts = [(0.0, 0.0, 0.0)]
        seg = 12
        for i in range(seg):
            a = 2.0 * math.pi * i / seg
            x, y = math.cos(a), math.sin(a)
            w = 0.55 * (0.55 + 0.45 * (y + 1.0) * 0.5)
            verts.append((x * w, y, 0.25 * (x * x)))
        faces = [(0, i + 1, (i + 1) % seg + 1) for i in range(seg)]
        mesh.from_pydata(verts, [], faces)
    else:
        # Smooth little sphere (an octahedron reads as a square diamond when a particle is close)
        import bmesh

        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
        bm.to_mesh(mesh)
        bm.free()
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.hide_render = True
    obj.hide_viewport = True
    obj.hide_select = True

    mat = bpy.data.materials.new(f"Brender_FX_Mat_{fx.id}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (300, 0)
    if fx.emission > 0.0:
        sh = nt.nodes.new("ShaderNodeEmission")
        sh.name = "BR_FxEmit"
        sh.inputs["Color"].default_value = fx.color + (1.0,)
        sh.inputs["Strength"].default_value = fx.emission
    else:
        sh = nt.nodes.new("ShaderNodeBsdfPrincipled")
        sh.inputs["Base Color"].default_value = fx.color + (1.0,)
        sh.inputs["Roughness"].default_value = 0.6
        if fx.shape == "PETAL":
            sss = sh.inputs.get("Subsurface Weight") or sh.inputs.get("Subsurface")
            if sss is not None:
                sss.default_value = 0.3
    nt.links.new(sh.outputs[0], out.inputs[0])
    mesh.materials.append(mat)
    return obj


# ---------------------------------------------------------------------------
# Camera view volume (world-aligned box around the camera frustum)
# ---------------------------------------------------------------------------
def _view_box(scene):
    """Return (center, size, scale_ref) of a world-axis box covering what the camera sees."""
    from .space_lighting import _measure_user_scene

    center, radius, _ = _measure_user_scene(scene)
    cam = scene.camera
    if cam is None:
        return center, Vector((radius * 2.6,) * 3), radius
    mw = cam.matrix_world
    cam_pos = mw.translation
    forward = (mw.to_quaternion() @ Vector((0.0, 0.0, -1.0))).normalized()
    subject = center
    dof = cam.data.dof
    if dof.use_dof and dof.focus_object is not None:
        subject = dof.focus_object.matrix_world.translation
    dist = max(0.5, (subject - cam_pos).dot(forward))
    near, far = dist * 0.15, dist * 1.6
    fov = cam.data.angle if cam.data.type != "PANO" else math.radians(120.0)
    r = scene.render
    aspect = (r.resolution_y * r.pixel_aspect_y) / max(1.0, r.resolution_x * r.pixel_aspect_x)
    corners = []
    for d in (near, far):
        hw = math.tan(fov * 0.5) * d * 1.2
        hh = hw * max(aspect, 0.56) * 1.2
        for sx in (-1, 1):
            for sy in (-1, 1):
                corners.append(mw @ Vector((sx * hw, sy * hh, -d)))
    lo = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
    hi = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
    return (lo + hi) * 0.5, hi - lo, dist * 0.35


# ---------------------------------------------------------------------------
# Geometry Nodes tree
# ---------------------------------------------------------------------------
def _sock(node, name, kind=None, out=False):
    socks = node.outputs if out else node.inputs
    for s in socks:
        if s.name == name and (kind is None or s.type == kind) and getattr(s, "enabled", True):
            return s
    for s in socks:
        if s.name == name:
            return s
    raise KeyError(f"{node.bl_idname}: {name}")


def _math(n, op, loc, a=None, b=None):
    node = n.new("ShaderNodeMath")
    node.operation = op
    node.location = loc
    if a is not None:
        node.inputs[0].default_value = a
    if b is not None:
        node.inputs[1].default_value = b
    return node


def _build_tree(fx: FxType, inst_obj) -> bpy.types.NodeTree:
    ng = bpy.data.node_groups.new(f"Brender_FX_GN_{fx.id}", "GeometryNodeTree")
    if hasattr(ng, "interface"):
        ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n, l = ng.nodes, ng.links
    g_in = n.new("NodeGroupInput")
    g_in.location = (-1600, 0)
    g_out = n.new("NodeGroupOutput")
    g_out.location = (900, 0)

    # Parameters live in named Value nodes so sliders can update them live
    def value(name, v, loc):
        node = n.new("ShaderNodeValue")
        node.name = name
        node.outputs[0].default_value = v
        node.location = loc
        return node.outputs[0]

    size_x = value("BR_BoxX", 1.0, (-1600, -200))
    size_y = value("BR_BoxY", 1.0, (-1600, -280))
    size_z = value("BR_BoxZ", 1.0, (-1600, -360))
    drift_amp = value("BR_Drift", 0.1, (-1600, -440))
    drift_speed = value("BR_DriftSpeed", 0.2, (-1600, -520))
    fall = value("BR_Fall", 0.0, (-1600, -600))
    spin = value("BR_Spin", 0.0, (-1600, -680))
    inst_size = value("BR_Size", 0.01, (-1600, -760))

    time = n.new("GeometryNodeInputSceneTime")
    time.location = (-1400, 200)
    t_sec = _sock(time, "Seconds", out=True)

    box = n.new("ShaderNodeCombineXYZ")
    box.location = (-1400, -260)
    l.new(size_x, box.inputs[0])
    l.new(size_y, box.inputs[1])
    l.new(size_z, box.inputs[2])

    # Random base position inside the unit box, scaled to the view box
    rnd = n.new("FunctionNodeRandomValue")
    rnd.data_type = "FLOAT_VECTOR"
    rnd.location = (-1400, 0)
    _sock(rnd, "Min", "VECTOR").default_value = (-0.5, -0.5, -0.5)
    _sock(rnd, "Max", "VECTOR").default_value = (0.5, 0.5, 0.5)
    _sock(rnd, "Seed", "INT").default_value = sum(ord(c) for c in fx.id)
    base = n.new("ShaderNodeVectorMath")
    base.operation = "MULTIPLY"
    base.location = (-1200, 0)
    l.new(_sock(rnd, "Value", "VECTOR", out=True), base.inputs[0])
    l.new(box.outputs[0], base.inputs[1])

    # Vertical travel with wrap-around: z = floored_mod(z0 + H/2 - fall*t, H) - H/2
    sep = n.new("ShaderNodeSeparateXYZ")
    sep.location = (-1000, 0)
    l.new(base.outputs[0], sep.inputs[0])
    travel = _math(n, "MULTIPLY", (-1000, -200))
    l.new(fall, travel.inputs[0])
    l.new(t_sec, travel.inputs[1])
    half_h = _math(n, "MULTIPLY", (-1000, -360), b=0.5)
    l.new(size_z, half_h.inputs[0])
    z_shift = _math(n, "ADD", (-820, -100))
    l.new(sep.outputs[2], z_shift.inputs[0])
    l.new(half_h.outputs[0], z_shift.inputs[1])
    z_moved = _math(n, "SUBTRACT", (-660, -100))
    l.new(z_shift.outputs[0], z_moved.inputs[0])
    l.new(travel.outputs[0], z_moved.inputs[1])
    z_wrap = _math(n, "FLOORED_MODULO", (-500, -100))
    l.new(z_moved.outputs[0], z_wrap.inputs[0])
    l.new(size_z, z_wrap.inputs[1])
    z_final = _math(n, "SUBTRACT", (-340, -100))
    l.new(z_wrap.outputs[0], z_final.inputs[0])
    l.new(half_h.outputs[0], z_final.inputs[1])
    comb = n.new("ShaderNodeCombineXYZ")
    comb.location = (-180, 0)
    l.new(sep.outputs[0], comb.inputs[0])
    l.new(sep.outputs[1], comb.inputs[1])
    l.new(z_final.outputs[0], comb.inputs[2])

    # Smooth wander: 4D noise sampled at the base position, W = time
    noise = n.new("ShaderNodeTexNoise")
    noise.location = (-500, 300)
    compat.safe_set_enum(noise, "noise_dimensions", ["4D"])
    noise.inputs["Scale"].default_value = 0.6
    noise.inputs["Detail"].default_value = 1.0
    w_time = _math(n, "MULTIPLY", (-700, 360))
    l.new(t_sec, w_time.inputs[0])
    l.new(drift_speed, w_time.inputs[1])
    l.new(base.outputs[0], noise.inputs["Vector"])
    l.new(w_time.outputs[0], noise.inputs["W"])
    centered = n.new("ShaderNodeVectorMath")
    centered.operation = "SUBTRACT"
    centered.location = (-300, 300)
    l.new(noise.outputs["Color"], centered.inputs[0])
    centered.inputs[1].default_value = (0.5, 0.5, 0.5)
    wander = n.new("ShaderNodeVectorMath")
    wander.operation = "SCALE"
    wander.location = (-140, 300)
    l.new(centered.outputs[0], wander.inputs[0])
    l.new(drift_amp, _sock(wander, "Scale", "VALUE"))
    pos = n.new("ShaderNodeVectorMath")
    pos.operation = "ADD"
    pos.location = (20, 100)
    l.new(comb.outputs[0], pos.inputs[0])
    l.new(wander.outputs[0], pos.inputs[1])

    points = n.new("GeometryNodePoints")
    points.name = "BR_Points"
    points.location = (200, 100)
    _sock(points, "Count").default_value = fx.count
    l.new(pos.outputs[0], _sock(points, "Position"))

    # Instances: random size and (for petals) tumbling rotation
    obj_info = n.new("GeometryNodeObjectInfo")
    obj_info.location = (200, -200)
    obj_info.inputs["Object"].default_value = inst_obj
    rnd_s = n.new("FunctionNodeRandomValue")
    rnd_s.data_type = "FLOAT"
    rnd_s.location = (200, -400)
    _sock(rnd_s, "Min", "VALUE").default_value = 0.4
    _sock(rnd_s, "Max", "VALUE").default_value = 1.6
    _sock(rnd_s, "Seed", "INT").default_value = 7
    scale = _math(n, "MULTIPLY", (380, -400))
    l.new(_sock(rnd_s, "Value", "VALUE", out=True), scale.inputs[0])
    l.new(inst_size, scale.inputs[1])

    rnd_r = n.new("FunctionNodeRandomValue")
    rnd_r.data_type = "FLOAT_VECTOR"
    rnd_r.location = (200, -600)
    _sock(rnd_r, "Min", "VECTOR").default_value = (0.0, 0.0, 0.0)
    _sock(rnd_r, "Max", "VECTOR").default_value = (6.283, 6.283, 6.283)
    _sock(rnd_r, "Seed", "INT").default_value = 11
    spin_t = _math(n, "MULTIPLY", (200, -780))
    l.new(spin, spin_t.inputs[0])
    l.new(t_sec, spin_t.inputs[1])
    rot = n.new("ShaderNodeVectorMath")
    rot.operation = "ADD"
    rot.location = (380, -600)
    l.new(_sock(rnd_r, "Value", "VECTOR", out=True), rot.inputs[0])
    l.new(spin_t.outputs[0], rot.inputs[1])

    iop = n.new("GeometryNodeInstanceOnPoints")
    iop.location = (600, 0)
    l.new(points.outputs[0], iop.inputs["Points"])
    l.new(_sock(obj_info, "Geometry", out=True), iop.inputs["Instance"])
    l.new(scale.outputs[0], iop.inputs["Scale"])
    l.new(rot.outputs[0], iop.inputs["Rotation"])
    l.new(iop.outputs[0], g_out.inputs[0])
    return ng


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _iter_emitters(scene):
    col = bpy.data.collections.get(FX_COLLECTION)
    if col is None:
        return
    for obj in col.objects:
        if obj.get(FX_KEY):
            yield obj


def add_fx(scene: bpy.types.Scene, props, fx_id: str) -> bpy.types.Object:
    fx = FX_TYPES[fx_id]
    remove_fx(scene, fx_id)
    col = _collection(scene)
    center, size, scale_ref = _view_box(scene)

    inst = _instance_object(fx, col)
    mesh = bpy.data.meshes.new(f"Brender_FX_{fx.id}")
    emitter = bpy.data.objects.new(f"Brender_FX_{fx.id}", mesh)
    col.objects.link(emitter)
    emitter.location = center
    emitter[FX_KEY] = fx.id
    emitter["brender_fx_box"] = list(size)
    emitter["brender_fx_scale"] = scale_ref

    mod = emitter.modifiers.new("Brender_FX", "NODES")
    mod.node_group = _build_tree(fx, inst)
    sync_fx(scene, props)
    return emitter


def sync_fx(scene: bpy.types.Scene, props) -> None:
    """Live update of density / size / glow / motion for every effect in the scene."""
    for emitter in _iter_emitters(scene):
        fx = FX_TYPES.get(emitter[FX_KEY])
        mod = emitter.modifiers.get("Brender_FX")
        if fx is None or mod is None or mod.node_group is None:
            continue
        nodes = mod.node_group.nodes
        box = list(emitter.get("brender_fx_box", [1.0, 1.0, 1.0]))
        ref = float(emitter.get("brender_fx_scale", 1.0))
        speed = float(props.fx_particle_speed)

        def setv(name, v):
            nd = nodes.get(name)
            if nd is not None:
                nd.outputs[0].default_value = float(v)

        setv("BR_BoxX", box[0])
        setv("BR_BoxY", box[1])
        setv("BR_BoxZ", box[2])
        setv("BR_Drift", fx.drift * ref)
        setv("BR_DriftSpeed", fx.drift_speed * speed)
        setv("BR_Fall", fx.fall * ref * speed)
        setv("BR_Spin", fx.spin * speed)
        setv("BR_Size", fx.size * ref * float(props.fx_particle_size))
        pts = nodes.get("BR_Points")
        if pts is not None:
            # Keep the on-screen density independent of how large the view box is
            volume_factor = max(0.2, (box[0] * box[1] * box[2]) ** (1.0 / 3.0) / max(0.1, ref * 4.0))
            pts.inputs["Count"].default_value = max(1, int(fx.count * float(props.fx_particle_density) * volume_factor))
        inst = bpy.data.objects.get(f"Brender_FX_Inst_{fx.id}")
        mat = inst.data.materials[0] if inst is not None and inst.data.materials else None
        if mat is not None and mat.node_tree is not None:
            emit = mat.node_tree.nodes.get("BR_FxEmit")
            if emit is not None:
                emit.inputs["Strength"].default_value = fx.emission * float(props.fx_particle_glow)


def remove_fx(scene: bpy.types.Scene, fx_id: str | None = None) -> int:
    removed = 0
    for emitter in list(_iter_emitters(scene)):
        kind = emitter[FX_KEY]
        if fx_id is not None and kind != fx_id:
            continue
        mod = emitter.modifiers.get("Brender_FX")
        ng = mod.node_group if mod is not None else None
        mesh = emitter.data
        bpy.data.objects.remove(emitter, do_unlink=True)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        if ng is not None and ng.users == 0:
            bpy.data.node_groups.remove(ng)
        if kind not in active_fx(scene):
            inst = bpy.data.objects.get(f"Brender_FX_Inst_{kind}")
            if inst is not None:
                imesh = inst.data
                mats = list(imesh.materials) if imesh is not None else []
                bpy.data.objects.remove(inst, do_unlink=True)
                if imesh is not None and imesh.users == 0:
                    bpy.data.meshes.remove(imesh)
                for m in mats:
                    if m is not None and m.users == 0:
                        bpy.data.materials.remove(m)
        removed += 1
    return removed


def active_fx(scene) -> list[str]:
    return [e[FX_KEY] for e in _iter_emitters(scene)]
