"""1-Click Physical Lighting Spaces: Product Studio, Outdoor Nishita & Fantasy God-Ray Mist."""

from __future__ import annotations

import math
import os

import bpy
from mathutils import Vector

from . import compat
from .presets import SPACE_PRESETS

RIG_COLLECTION_NAME = "Brender_Space_Rig"
HDRI_ENV_NODE = "BR_HDRI_Env"
HDRI_MAPPING_NODE = "BR_HDRI_Mapping"
AE_BASE_KEY = "brender_ae_base"
FOG_VOLUME_NAME = "Brender_Fog_Volume"
CYCLORAMA_NAME = "Brender_Studio_Cyclorama"


def kelvin_to_rgb(kelvin: float) -> tuple[float, float, float]:
    """Convert physical color temperature (1800K - 12000K) to linear-ish RGB tint."""
    temp = max(1800.0, min(12000.0, float(kelvin))) / 100.0
    if temp <= 66.0:
        r = 1.0
        g = max(0.0, min(1.0, (99.4708025861 * math.log(temp) - 161.1195681661) / 255.0))
        if temp <= 19.0:
            b = 0.0
        else:
            b = max(0.0, min(1.0, (138.5177312231 * math.log(temp - 10.0) - 305.0447927307) / 255.0))
    else:
        r = max(0.0, min(1.0, (329.698727446 * ((temp - 60.0) ** -0.1332047592)) / 255.0))
        g = max(0.0, min(1.0, (288.1221695283 * ((temp - 60.0) ** -0.0755148492)) / 255.0))
        b = 1.0
    # Convert sRGB curve roughly to linear for Cycles lights
    return (r ** 2.2, g ** 2.2, b ** 2.2)


def clear_space_rig(scene: bpy.types.Scene) -> int:
    col = bpy.data.collections.get(RIG_COLLECTION_NAME)
    if col is None:
        return 0
    objs = list(col.objects)
    count = len(objs)
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    return count


def _measure_user_scene(scene: bpy.types.Scene) -> tuple[Vector, float, float]:
    """Compute `(center, radius, min_z)` of user meshes so studio/fog rigs auto-fit any scale."""
    rig_col = bpy.data.collections.get(RIG_COLLECTION_NAME)
    rig_set = set(rig_col.objects) if rig_col else set()

    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    found = False

    for obj in scene.objects:
        if obj.type != "MESH" or obj in rig_set:
            continue
        if not obj.bound_box:
            continue
        found = True
        for corner in obj.bound_box:
            wp = obj.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, wp.x)
            min_v.y = min(min_v.y, wp.y)
            min_v.z = min(min_v.z, wp.z)
            max_v.x = max(max_v.x, wp.x)
            max_v.y = max(max_v.y, wp.y)
            max_v.z = max(max_v.z, wp.z)

    if not found:
        return Vector((0.0, 0.0, 0.5)), 1.4, 0.0

    center = (min_v + max_v) * 0.5
    radius = max(0.35, (max_v - min_v).length * 0.5)
    return center, radius, min_v.z


def _ensure_world_nodes(scene: bpy.types.Scene):
    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("Brender_World")
        scene.world = world
    if hasattr(world, "use_nodes") and not world.use_nodes:
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.name = "BR_WorldOut"
    out.location = (450, 0)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.name = "BR_WorldBG"
    bg.location = (200, 0)
    nt.links.new(bg.outputs[0], out.inputs[0])
    return nt, bg, out


def _aim_object_at(obj: bpy.types.Object, target_pos: Vector) -> None:
    direction = target_pos - obj.location
    if direction.length > 1e-5:
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _create_area_light(
    col: bpy.types.Collection,
    name: str,
    loc: Vector,
    aim_at: Vector,
    energy: float,
    size_x: float,
    size_y: float,
    color: tuple[float, float, float],
    spread_deg: float = 95.0,
    softbox_gradient: bool = True,
) -> bpy.types.Object:
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.shape = "RECTANGLE"
    ld.size = size_x
    ld.size_y = size_y
    ld.energy = energy
    ld.color = color
    if hasattr(ld, "spread"):
        ld.spread = math.radians(spread_deg)

    # Real photographic softbox radial hotspot falloff (eliminates harsh CGI rectangle reflections!)
    if softbox_gradient and hasattr(ld, "use_nodes"):
        ld.use_nodes = True
        nt = ld.node_tree
        em = next((n for n in nt.nodes if n.type == "EMISSION"), None)
        if em is not None:
            geom = nt.nodes.new("ShaderNodeNewGeometry")
            geom.location = (-700, 0)
            # Area light parametric UV is centered on [0..1] -> remap to [-1..1]
            sub = nt.nodes.new("ShaderNodeVectorMath")
            sub.operation = "SUBTRACT"
            sub.location = (-500, 0)
            sub.inputs[1].default_value = (0.5, 0.5, 0.0)
            nt.links.new(geom.outputs["Parametric"], sub.inputs[0])

            length = nt.nodes.new("ShaderNodeVectorMath")
            length.operation = "LENGTH"
            length.location = (-320, 0)
            nt.links.new(sub.outputs[0], length.inputs[0])

            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.interpolation_type = "SMOOTHSTEP"
            mr.location = (-140, 0)
            mr.inputs["From Min"].default_value = 0.08
            mr.inputs["From Max"].default_value = 0.62
            mr.inputs["To Min"].default_value = 1.25
            mr.inputs["To Max"].default_value = 0.12
            nt.links.new(length.outputs["Value"], mr.inputs["Value"])
            nt.links.new(mr.outputs[0], em.inputs["Strength"])

    lo = bpy.data.objects.new(name, ld)
    lo.location = loc
    _aim_object_at(lo, aim_at)
    col.objects.link(lo)
    return lo


def _create_negative_fill_flag(
    col: bpy.types.Collection,
    name: str,
    loc: Vector,
    aim_at: Vector,
    size_x: float,
    size_y: float,
) -> bpy.types.Object:
    """Real studio black velvet flag (Negative Fill) — carves crisp dark obsidian edges on glass & metal!"""
    hx, hy = size_x * 0.5, size_y * 0.5
    verts = [(-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    _aim_object_at(obj, aim_at)
    obj.visible_camera = False  # Never blocks camera view, purely shapes glossy reflections!
    col.objects.link(obj)

    mat = bpy.data.materials.get("Brender_NegFill_Velvet")
    if mat is None:
        mat = bpy.data.materials.new("Brender_NegFill_Velvet")
        mat.use_nodes = True
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = (0.008, 0.008, 0.009, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.98
    obj.data.materials.append(mat)
    return obj


def _setup_studio_reflection_world(scene: bpy.types.Scene, dark: bool) -> None:
    """Procedural multi-strip photography studio reflection dome (zero external HDRI files needed!)."""
    nt, bg, out = _ensure_world_nodes(scene)
    # Camera sees calm neutral studio tone; Glossy/Transmission rays see rich curved studio reflector strips!
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (-200, 260)

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-960, -140)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-760, -140)
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])

    # Soft studio vertical gradient (warm subtle overhead skylight + grounded dark floor)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-520, -140)
    elts = ramp.color_ramp.elements
    if dark:
        elts[0].position = 0.0
        elts[0].color = (0.008, 0.009, 0.011, 1.0)
        elts[1].position = 0.58
        elts[1].color = (0.045, 0.048, 0.055, 1.0)
        e2 = ramp.color_ramp.elements.new(0.86)
        e2.color = (0.28, 0.27, 0.25, 1.0)  # Soft overhead studio ceiling scrim for natural top reflections!
        e3 = ramp.color_ramp.elements.new(1.0)
        e3.color = (0.14, 0.145, 0.16, 1.0)
    else:
        elts[0].position = 0.0
        elts[0].color = (0.12, 0.12, 0.125, 1.0)
        elts[1].position = 0.55
        elts[1].color = (0.34, 0.345, 0.36, 1.0)
        e2 = ramp.color_ramp.elements.new(0.88)
        e2.color = (0.78, 0.76, 0.73, 1.0)
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])

    bg_refl = nt.nodes.new("ShaderNodeBackground")
    bg_refl.location = (0, -140)
    bg_refl.inputs["Strength"].default_value = 0.65 if dark else 0.85
    nt.links.new(ramp.outputs["Color"], bg_refl.inputs["Color"])

    # Camera background (clean moody dark or clean white studio)
    bg.inputs["Color"].default_value = (0.016, 0.017, 0.020, 1.0) if dark else (0.18, 0.18, 0.185, 1.0)
    bg.inputs["Strength"].default_value = 0.35 if dark else 0.65

    mix_s = nt.nodes.new("ShaderNodeMixShader")
    mix_s.location = (260, 40)
    nt.links.new(lp.outputs["Is Camera Ray"], mix_s.inputs["Fac"])
    nt.links.new(bg_refl.outputs[0], mix_s.inputs[1])
    nt.links.new(bg.outputs[0], mix_s.inputs[2])
    nt.links.new(mix_s.outputs[0], out.inputs[0])


def _create_cyclorama(
    col: bpy.types.Collection,
    center: Vector,
    radius: float,
    min_z: float,
    dark: bool,
) -> bpy.types.Object:
    """Create a smooth seamless studio backdrop sweep sized automatically to the product."""
    w = radius * 6.5
    depth = radius * 6.0
    height = radius * 4.8
    curve_r = radius * 1.4

    # Build L-profile with smooth quarter-circle cove fillet
    profile_yz: list[tuple[float, float]] = [(-depth * 0.55, 0.0)]
    segs = 10
    back_y = depth * 0.45
    for i in range(segs + 1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * (i / segs)
        py = (back_y - curve_r) + math.cos(ang) * curve_r
        pz = curve_r + math.sin(ang) * curve_r
        profile_yz.append((py, pz))
    profile_yz.append((back_y, height))

    verts = []
    faces = []
    for py, pz in profile_yz:
        verts.append((-w * 0.5, py, pz))
        verts.append((w * 0.5, py, pz))
    for i in range(len(profile_yz) - 1):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))

    mesh = bpy.data.meshes.new(CYCLORAMA_NAME)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(CYCLORAMA_NAME, mesh)
    obj.location = Vector((center.x, center.y, min_z - 0.001))
    col.objects.link(obj)

    mat = bpy.data.materials.get("Brender_Studio_Cyclo_Mat")
    if mat is None:
        mat = bpy.data.materials.new("Brender_Studio_Cyclo_Mat")
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None:
        base_col = (0.032, 0.034, 0.038, 1.0) if dark else (0.76, 0.755, 0.74, 1.0)
        bsdf.inputs["Base Color"].default_value = base_col
        bsdf.inputs["Roughness"].default_value = 0.58 if dark else 0.78
    obj.data.materials.append(mat)
    return obj


def _create_fog_domain(
    col: bpy.types.Collection,
    center: Vector,
    radius: float,
    density: float,
    anisotropy: float,
    tint: tuple[float, float, float],
    fantasy_noise: bool,
) -> bpy.types.Object:
    """Bounded Volumetric Mist & God-Ray box (fast, clean, never blocks distant sky!)."""
    span = max(14.0, radius * 8.0)
    verts = [
        (-span, -span, -span * 0.4),
        (span, -span, -span * 0.4),
        (span, span, -span * 0.4),
        (-span, span, -span * 0.4),
        (-span, -span, span * 0.8),
        (span, -span, span * 0.8),
        (span, span, span * 0.8),
        (-span, span, span * 0.8),
    ]
    faces = [
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    ]
    mesh = bpy.data.meshes.new(FOG_VOLUME_NAME)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(FOG_VOLUME_NAME, mesh)
    obj.location = center
    obj.display_type = "WIRE"
    obj.hide_select = False
    col.objects.link(obj)

    mat = bpy.data.materials.get("Brender_Fog_Mat")
    if mat is None:
        mat = bpy.data.materials.new("Brender_Fog_Mat")
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    vol = nt.nodes.new("ShaderNodeVolumeScatter")
    vol.name = "BR_FogScatter"
    vol.location = (260, 0)
    vol.inputs["Color"].default_value = (tint[0], tint[1], tint[2], 1.0)
    vol.inputs["Density"].default_value = max(0.0, density)
    vol.inputs["Anisotropy"].default_value = max(-0.9, min(0.92, anisotropy))
    nt.links.new(vol.outputs[0], out.inputs["Volume"])

    if fantasy_noise:
        # Organic 3D mist pockets so God Rays slice dynamically through air!
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-480, 0)
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.name = "BR_FogNoise"
        noise.location = (-260, 0)
        compat.safe_set_param(noise, None, ["Scale"], 0.14)
        compat.safe_set_param(noise, None, ["Detail"], 4.0)
        compat.safe_set_param(noise, None, ["Roughness"], 0.62)
        nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

        map_r = nt.nodes.new("ShaderNodeMapRange")
        map_r.name = "BR_FogRange"
        map_r.location = (-40, 0)
        map_r.inputs["From Min"].default_value = 0.34
        map_r.inputs["From Max"].default_value = 0.72
        map_r.inputs["To Min"].default_value = max(0.0, density * 0.32)
        map_r.inputs["To Max"].default_value = max(0.0, density * 1.45)
        nt.links.new(noise.outputs[0], map_r.inputs["Value"])
        nt.links.new(map_r.outputs[0], vol.inputs["Density"])

    obj.data.materials.append(mat)
    return obj


def _create_window_gobo_rig(
    col: bpy.types.Collection,
    center: Vector,
    radius: float,
    min_z: float,
    sun_elev_deg: float,
    sun_rot_deg: float,
    color_temp_k: float,
    key_power: float,
) -> None:
    """Natural afternoon window sunlight + organic botanical gobo shadow caster + limewash plaster wall."""
    # 1. Textured Limewash Plaster Back Wall (catches raking natural window shadows!)
    wall_w = radius * 16.0
    wall_h = radius * 11.0
    wall_y = center.y + radius * 3.8
    hx = wall_w * 0.5
    verts = [
        (-hx, 0.0, 0.0),
        (hx, 0.0, 0.0),
        (hx, 0.0, wall_h),
        (-hx, 0.0, wall_h),
    ]
    wmesh = bpy.data.meshes.new("Brender_Plaster_Wall")
    wmesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    wmesh.update()
    wall = bpy.data.objects.new("Brender_Plaster_Wall", wmesh)
    wall.location = Vector((center.x, wall_y, min_z - radius * 1.2))
    col.objects.link(wall)

    pmat = bpy.data.materials.get("Brender_Limewash_Wall_Mat")
    if pmat is None:
        pmat = bpy.data.materials.new("Brender_Limewash_Wall_Mat")
    pmat.use_nodes = True
    nt = pmat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (620, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (340, 0)
    bsdf.inputs["Roughness"].default_value = 0.86

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-740, 0)
    # Broad limewash plaster brush clouds
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.location = (-480, 140)
    n1.inputs["Scale"].default_value = 3.2
    n1.inputs["Detail"].default_value = 8.0
    n1.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], n1.inputs["Vector"])

    # Fine mineral sand grit
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.location = (-480, -140)
    n2.inputs["Scale"].default_value = 58.0
    n2.inputs["Detail"].default_value = 10.0
    n2.inputs["Roughness"].default_value = 0.72
    nt.links.new(tc.outputs["Object"], n2.inputs["Vector"])

    mix_c, mf, ma, mb, mout = compat.create_color_mix_node(nt, "MIX", clamp=True)
    mix_c.location = (-120, 180)
    ma.default_value = (0.58, 0.575, 0.560, 1.0)  # Clean architectural pale mineral plaster shadow
    mb.default_value = (0.76, 0.755, 0.738, 1.0)  # Bright sunlit limewash off-white highlight
    nt.links.new(n1.outputs[0], mf)
    nt.links.new(mout, bsdf.inputs["Base Color"])

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-120, -20)
    mr.inputs["From Min"].default_value = 0.25
    mr.inputs["From Max"].default_value = 0.75
    mr.inputs["To Min"].default_value = 0.74
    mr.inputs["To Max"].default_value = 0.94
    nt.links.new(n1.outputs[0], mr.inputs["Value"])
    nt.links.new(mr.outputs[0], bsdf.inputs["Roughness"])

    b1 = nt.nodes.new("ShaderNodeBump")
    b1.location = (-140, -220)
    b1.inputs["Strength"].default_value = 0.14
    b1.inputs["Distance"].default_value = 0.004
    nt.links.new(n1.outputs[0], b1.inputs["Height"])

    b2 = nt.nodes.new("ShaderNodeBump")
    b2.location = (90, -220)
    b2.inputs["Strength"].default_value = 0.09
    b2.inputs["Distance"].default_value = 0.001
    nt.links.new(n2.outputs[0], b2.inputs["Height"])
    nt.links.new(b1.outputs["Normal"], b2.inputs["Normal"])
    nt.links.new(b2.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    wall.data.materials.append(pmat)

    # 2. Large Architectural Daylight Window Softbox (creates authentic graduated glass/metal reflections!)
    scale_p = (radius / 1.4) ** 2
    base_kp = max(0.5, key_power)
    win_soft = _create_area_light(
        col,
        "Brender_Window_Softbox",
        center + Vector((radius * 2.6, -radius * 2.1, radius * 2.0)),
        center,
        energy=145.0 * scale_p,
        size_x=radius * 2.2,
        size_y=radius * 3.8,
        color=kelvin_to_rgb(6000.0),  # Crisp pure daylight window skylight
        spread_deg=92.0,
        softbox_gradient=True,
    )
    win_soft["brender_scale_p"] = (145.0 / base_kp) * scale_p

    # 2b. Cool North-Sky Ambient Fill (lifts shadows naturally without muddy warmth)
    sky_fill = _create_area_light(
        col,
        "Brender_Fill_Softbox",
        center + Vector((-radius * 3.8, -radius * 1.8, radius * 2.4)),
        center,
        energy=115.0 * scale_p,
        size_x=radius * 5.2,
        size_y=radius * 4.2,
        color=kelvin_to_rgb(7400.0),  # Subtle cool skylight shadow fill
        spread_deg=118.0,
        softbox_gradient=True,
    )
    sky_fill["brender_scale_p"] = (115.0 / base_kp) * scale_p

    # 2c. Physical Negative-Fill Black Flag (carves razor-crisp dark refractive rim edges into clear glass!)
    _create_negative_fill_flag(
        col,
        "Brender_NegativeFill_Left",
        center + Vector((-radius * 2.4, radius * 0.35, radius * 0.65)),
        center,
        size_x=radius * 1.8,
        size_y=radius * 3.2,
    )

    # 3. Crisp Natural Daylight Sunbeam (pure sunlit white with soft natural penumbra)
    sun_d = bpy.data.lights.new("Brender_Window_Sun", type="SUN")
    sun_d.energy = max(1.0, key_power)
    sun_d.angle = math.radians(1.8)
    sun_d.color = kelvin_to_rgb(color_temp_k)
    sun_o = bpy.data.objects.new("Brender_Window_Sun", sun_d)
    sun_o.rotation_euler = (
        math.radians(90.0 - sun_elev_deg),
        0.0,
        math.radians(sun_rot_deg),
    )
    col.objects.link(sun_o)

    # 4. Physical Window Mullion + Organic Leaf-Shadow Gobo Card (casts real dappled sunlight!)
    sun_dir = (sun_o.matrix_world.to_quaternion() @ Vector((0.0, 0.0, 1.0))).normalized()
    gobo_pos = center + sun_dir * (radius * 5.5)
    gs = radius * 4.6
    gverts = [(-gs, -gs, 0.0), (gs, -gs, 0.0), (gs, gs, 0.0), (-gs, gs, 0.0)]
    gmesh = bpy.data.meshes.new("Brender_Window_Gobo")
    gmesh.from_pydata(gverts, [], [(0, 1, 2, 3)])
    gmesh.update()
    gobo = bpy.data.objects.new("Brender_Window_Gobo", gmesh)
    gobo.location = gobo_pos
    _aim_object_at(gobo, center)
    gobo.visible_camera = False
    gobo.visible_glossy = False
    gobo.visible_diffuse = False
    gobo.visible_transmission = False
    gobo.visible_shadow = True
    col.objects.link(gobo)

    gmat = bpy.data.materials.get("Brender_Window_Gobo_Mat")
    if gmat is None:
        gmat = bpy.data.materials.new("Brender_Window_Gobo_Mat")
    gmat.use_nodes = True
    gnt = gmat.node_tree
    gnt.nodes.clear()
    gout = gnt.nodes.new("ShaderNodeOutputMaterial")
    gout.location = (540, 0)
    transp = gnt.nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (100, 100)
    opaque = gnt.nodes.new("ShaderNodeBsdfDiffuse")
    opaque.location = (100, -100)
    opaque.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)

    gtc = gnt.nodes.new("ShaderNodeTexCoord")
    gtc.location = (-740, 0)
    # Organic leaf canopy shadows + window bar band
    gn = gnt.nodes.new("ShaderNodeTexNoise")
    gn.location = (-460, 80)
    gn.inputs["Scale"].default_value = 3.8
    gn.inputs["Detail"].default_value = 4.0
    gn.inputs["Roughness"].default_value = 0.55
    gnt.links.new(gtc.outputs["Generated"], gn.inputs["Vector"])

    # Keep central sunbeam bright while dappling the surrounding wall & table!
    gsep = gnt.nodes.new("ShaderNodeSeparateXYZ")
    gsep.location = (-460, -160)
    gnt.links.new(gtc.outputs["Generated"], gsep.inputs[0])

    # Distance from center (0.5, 0.5) so product hero catches a crisp shaft of sunlight
    gsub = gnt.nodes.new("ShaderNodeVectorMath")
    gsub.operation = "DISTANCE"
    gsub.location = (-260, -160)
    gsub.inputs[1].default_value = (0.52, 0.48, 0.0)
    gnt.links.new(gtc.outputs["Generated"], gsub.inputs[0])

    gadd = gnt.nodes.new("ShaderNodeMath")
    gadd.operation = "SUBTRACT"
    gadd.location = (-80, 20)
    gnt.links.new(gn.outputs[0], gadd.inputs[0])
    # Boost transmission near hero center so bottle gets direct sun shaft
    gmul = gnt.nodes.new("ShaderNodeMath")
    gmul.operation = "MULTIPLY"
    gmul.location = (-260, -20)
    gmul.inputs[1].default_value = 0.65
    gnt.links.new(gsub.outputs["Value"], gmul.inputs[0])
    gnt.links.new(gmul.outputs[0], gadd.inputs[1])

    gramp = gnt.nodes.new("ShaderNodeMapRange")
    gramp.interpolation_type = "SMOOTHSTEP"
    gramp.location = (100, 240)
    gramp.inputs["From Min"].default_value = 0.14
    gramp.inputs["From Max"].default_value = 0.46
    gramp.inputs["To Min"].default_value = 0.0
    gramp.inputs["To Max"].default_value = 1.0
    gnt.links.new(gadd.outputs[0], gramp.inputs["Value"])

    gmix = gnt.nodes.new("ShaderNodeMixShader")
    gmix.location = (320, 0)
    gnt.links.new(gramp.outputs[0], gmix.inputs["Fac"])
    gnt.links.new(opaque.outputs[0], gmix.inputs[1])
    gnt.links.new(transp.outputs[0], gmix.inputs[2])
    gnt.links.new(gmix.outputs[0], gout.inputs["Surface"])
    gobo.data.materials.append(gmat)


def _setup_hdri_world(scene: bpy.types.Scene, props) -> None:
    """Real HDRI environment lighting with live rotation & strength."""
    path = bpy.path.abspath(getattr(props, "hdri_path", "") or "")
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(path)
    nt, bg, _ = _ensure_world_nodes(scene)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-700, 0)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.name = HDRI_MAPPING_NODE
    mapping.location = (-500, 0)
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.name = HDRI_ENV_NODE
    env.location = (-250, 0)
    env.image = bpy.data.images.load(path, check_existing=True)
    nt.links.new(tc.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    _apply_hdri_live(nt, bg, props)


def _apply_hdri_live(nt, bg, props) -> None:
    mapping = nt.nodes.get(HDRI_MAPPING_NODE)
    if mapping is not None:
        rot = mapping.inputs.get("Rotation")
        if rot is not None:
            rot.default_value = (0.0, 0.0, math.radians(float(getattr(props, "hdri_rotation", 0.0))))
    if bg is not None:
        bg.inputs["Strength"].default_value = max(0.0, float(getattr(props, "hdri_strength", 1.0)))


def build_space_rig(scene: bpy.types.Scene, props, is_ja: bool = True) -> str:
    """Build the selected physical lighting & atmosphere space preset."""
    preset_id = getattr(props, "space_preset", "STUDIO_CLEAN")
    sp = SPACE_PRESETS.get(preset_id, SPACE_PRESETS["STUDIO_CLEAN"])

    if preset_id == "HDRI_ENVIRONMENT":
        hdri = bpy.path.abspath(getattr(props, "hdri_path", "") or "")
        if not hdri or not os.path.isfile(hdri):
            raise FileNotFoundError(hdri)

    # Populate UI sliders from preset
    props.exposure_ev = sp.exposure_ev
    props.color_temp_k = sp.color_temp_k
    props.key_power = sp.key_power
    props.sun_elevation = sp.sun_elevation_deg
    props.sun_rotation = sp.sun_rotation_deg
    props.fog_density = sp.fog_density
    props.fog_anisotropy = sp.fog_anisotropy

    clear_space_rig(scene)
    col = compat.get_or_create_collection(scene, RIG_COLLECTION_NAME)
    center, radius, min_z = _measure_user_scene(scene)
    key_rgb = kelvin_to_rgb(sp.color_temp_k)

    if preset_id == "HDRI_ENVIRONMENT":
        _setup_hdri_world(scene, props)
    elif preset_id == "WINDOW_GOBO_SUN":
        # Clean bright daylight room bounce + graduated architectural window + crisp sunbeam + dappled gobo!
        _, bg, _ = _ensure_world_nodes(scene)
        bg.inputs["Color"].default_value = (0.44, 0.47, 0.52, 1.0)  # Clean cool-neutral daylight room bounce
        bg.inputs["Strength"].default_value = 0.34
        _create_window_gobo_rig(
            col,
            center,
            radius,
            min_z,
            sun_elev_deg=sp.sun_elevation_deg,
            sun_rot_deg=sp.sun_rotation_deg,
            color_temp_k=sp.color_temp_k,
            key_power=sp.key_power,
        )
        _create_negative_fill_flag(
            col,
            "Brender_NegativeFill_Right",
            center + Vector((radius * 2.1, -radius * 0.4, radius * 0.9)),
            center,
            size_x=radius * 1.6,
            size_y=radius * 2.5,
        )
    elif preset_id in ("STUDIO_CLEAN", "STUDIO_DRAMATIC"):
        dark = preset_id == "STUDIO_DRAMATIC"
        _create_cyclorama(col, center, radius, min_z, dark=dark)

        # Procedural Studio Reflection Dome (silky overhead scrim + dark grounded bounce!)
        _setup_studio_reflection_world(scene, dark=dark)

        scale_p = (radius / 1.4) ** 2
        key_e = sp.key_power * scale_p
        # 1. Key Gradient Softbox (45° side-front high)
        k_obj = _create_area_light(
            col,
            "Brender_Key_Softbox",
            center + Vector((radius * 2.2, -radius * 2.0, radius * 2.1)),
            center,
            energy=key_e,
            size_x=radius * 2.0,
            size_y=radius * 1.4,
            color=key_rgb,
            spread_deg=68.0 if dark else 92.0,
            softbox_gradient=True,
        )
        k_obj["brender_scale_p"] = scale_p
        # 2. Cool Soft Fill (opposite side)
        f_ratio = 0.16 if dark else 0.40
        f_obj = _create_area_light(
            col,
            "Brender_Fill_Softbox",
            center + Vector((-radius * 2.6, -radius * 1.4, radius * 1.3)),
            center,
            energy=key_e * f_ratio,
            size_x=radius * 2.8,
            size_y=radius * 2.0,
            color=kelvin_to_rgb(sp.color_temp_k + 1200.0),
            spread_deg=110.0,
            softbox_gradient=True,
        )
        f_obj["brender_scale_p"] = scale_p * f_ratio
        # 3. Crisp Rim / Edge Strip Light (carves product silhouette!)
        r_ratio = 1.05 if dark else 0.58
        r_obj = _create_area_light(
            col,
            "Brender_Rim_Strip",
            center + Vector((-radius * 1.45, radius * 2.1, radius * 1.85)),
            center,
            energy=key_e * r_ratio,
            size_x=radius * 0.52,
            size_y=radius * 2.6,
            color=kelvin_to_rgb(sp.color_temp_k - 450.0),
            spread_deg=52.0,
            softbox_gradient=True,
        )
        r_obj["brender_scale_p"] = scale_p * r_ratio
        # 4. Studio Negative-Fill Black Velvet Flag (carves razor-sharp obsidian glass/metal contours!)
        _create_negative_fill_flag(
            col,
            "Brender_NegativeFill_Right",
            center + Vector((radius * 1.75, -radius * 0.25, radius * 0.85)),
            center,
            size_x=radius * 1.3,
            size_y=radius * 2.2,
        )
        if dark and sp.fog_density > 0.0:
            _create_fog_domain(
                col,
                center,
                radius,
                density=sp.fog_density,
                anisotropy=sp.fog_anisotropy,
                tint=(0.82, 0.88, 1.0),
                fantasy_noise=False,
            )

    elif preset_id in ("OUTDOOR_DAYLIGHT", "OUTDOOR_GOLDEN"):
        nt, bg, _ = _ensure_world_nodes(scene)
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.name = "BR_NishitaSky"
        sky.location = (-120, 0)
        compat.safe_set_enum(sky, "sky_type", ["NISHITA", "MULTIPLE_SCATTERING", "SINGLE_SCATTERING"])
        if hasattr(sky, "sun_disc"):
            sky.sun_disc = True
        if hasattr(sky, "sun_size"):
            sky.sun_size = math.radians(0.545)
        if hasattr(sky, "sun_elevation"):
            sky.sun_elevation = math.radians(sp.sun_elevation_deg)
        if hasattr(sky, "sun_rotation"):
            sky.sun_rotation = math.radians(sp.sun_rotation_deg)
        if hasattr(sky, "air_density"):
            sky.air_density = 1.4 if preset_id == "OUTDOOR_GOLDEN" else 1.05
        if hasattr(sky, "dust_density"):
            sky.dust_density = 2.6 if preset_id == "OUTDOOR_GOLDEN" else 1.1
        if hasattr(sky, "ozone_density"):
            sky.ozone_density = 1.6
        nt.links.new(sky.outputs[0], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = sp.key_power

        if sp.fog_density > 0.0:
            tint = (1.0, 0.86, 0.70) if preset_id == "OUTDOOR_GOLDEN" else (0.86, 0.92, 1.0)
            _create_fog_domain(
                col,
                center,
                radius,
                density=sp.fog_density,
                anisotropy=sp.fog_anisotropy,
                tint=tint,
                fantasy_noise=False,
            )

    elif preset_id == "FANTASY_GODRAYS":
        # Physical Nishita twilight sky + strong directional God-Ray Sun + 3D Noise Mist!
        nt, bg, _ = _ensure_world_nodes(scene)
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.name = "BR_NishitaSky"
        sky.location = (-120, 0)
        compat.safe_set_enum(sky, "sky_type", ["NISHITA", "MULTIPLE_SCATTERING"])
        if hasattr(sky, "sun_disc"):
            sky.sun_disc = False  # Dedicated crisp Sun lamp drives volumetric shafts cleanly
        if hasattr(sky, "sun_elevation"):
            sky.sun_elevation = math.radians(sp.sun_elevation_deg)
        if hasattr(sky, "sun_rotation"):
            sky.sun_rotation = math.radians(sp.sun_rotation_deg)
        if hasattr(sky, "dust_density"):
            sky.dust_density = 3.2
        if hasattr(sky, "ozone_density"):
            sky.ozone_density = 2.4
        nt.links.new(sky.outputs[0], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.45

        sun_d = bpy.data.lights.new("Brender_GodRay_Sun", type="SUN")
        sun_d.energy = 6.5 * sp.key_power
        sun_d.angle = math.radians(0.8)
        sun_d.color = kelvin_to_rgb(sp.color_temp_k)
        sun_o = bpy.data.objects.new("Brender_GodRay_Sun", sun_d)
        sun_o.rotation_euler = (
            math.radians(90.0 - sp.sun_elevation_deg),
            0.0,
            math.radians(sp.sun_rotation_deg),
        )
        col.objects.link(sun_o)

        _create_fog_domain(
            col,
            center,
            radius,
            density=sp.fog_density,
            anisotropy=sp.fog_anisotropy,
            tint=(1.0, 0.90, 0.78),
            fantasy_noise=True,
        )

    else:  # FANTASY_NIGHT_MIST
        _, bg, _ = _ensure_world_nodes(scene)
        bg.inputs["Color"].default_value = (0.012, 0.025, 0.055, 1.0)
        bg.inputs["Strength"].default_value = 0.55

        moon_d = bpy.data.lights.new("Brender_Moon_Key", type="SUN")
        moon_d.energy = 1.8
        moon_d.angle = math.radians(1.5)
        moon_d.color = kelvin_to_rgb(sp.color_temp_k)
        moon_o = bpy.data.objects.new("Brender_Moon_Key", moon_d)
        moon_o.rotation_euler = (
            math.radians(90.0 - sp.sun_elevation_deg),
            0.0,
            math.radians(sp.sun_rotation_deg),
        )
        col.objects.link(moon_o)

        # Bioluminescent cyan-emerald mist accent light
        scale_p = (radius / 1.4) ** 2
        _create_area_light(
            col,
            "Brender_Biolum_Accent",
            center + Vector((radius * 1.8, -radius * 1.5, radius * 0.6)),
            center,
            energy=sp.key_power * scale_p,
            size_x=radius * 1.6,
            size_y=radius * 1.0,
            color=(0.18, 0.92, 0.85),
            spread_deg=110.0,
        )

        _create_fog_domain(
            col,
            center,
            radius,
            density=sp.fog_density,
            anisotropy=sp.fog_anisotropy,
            tint=(0.45, 0.72, 1.0),
            fantasy_noise=True,
        )

    set_exposure(scene, sp.exposure_ev)
    return sp.name_ja if is_ja else sp.name_en


def set_exposure(scene: bpy.types.Scene, ev: float) -> None:
    """Set exposure; if an AE bake exists, shift its whole curve so the slider keeps working."""
    fc = compat.find_fcurve(scene, "view_settings.exposure", 0)
    if fc is None:
        scene.view_settings.exposure = ev
        return
    base = float(scene.get(AE_BASE_KEY, ev))
    delta = ev - base
    if abs(delta) > 1e-6:
        for kp in fc.keyframe_points:
            kp.co.y += delta
            kp.handle_left.y += delta
            kp.handle_right.y += delta
        fc.update()
    scene[AE_BASE_KEY] = ev


def sync_space_live(scene: bpy.types.Scene, props) -> None:
    """Live-update exposure, color temp, key power, sun angle & fog sliders without rebuilding rig."""
    set_exposure(scene, float(props.exposure_ev))
    rgb = kelvin_to_rgb(float(props.color_temp_k))

    # Update Sky / HDRI nodes if present
    if scene.world and scene.world.node_tree:
        wnt = scene.world.node_tree
        if wnt.nodes.get(HDRI_ENV_NODE) is not None:
            _apply_hdri_live(wnt, wnt.nodes.get("BR_WorldBG"), props)
        sky = wnt.nodes.get("BR_NishitaSky")
        if sky is not None:
            if hasattr(sky, "sun_elevation"):
                sky.sun_elevation = math.radians(float(props.sun_elevation))
            if hasattr(sky, "sun_rotation"):
                sky.sun_rotation = math.radians(float(props.sun_rotation))

    # Update Brender studio lights preserving physical scene-scale factor!
    for lname, temp_off in (
        ("Brender_Key_Softbox", 0.0),
        ("Brender_Window_Softbox", 250.0),
        ("Brender_Fill_Softbox", 1400.0),
        ("Brender_Rim_Strip", -400.0),
    ):
        lobj = bpy.data.objects.get(lname)
        if lobj and lobj.type == "LIGHT":
            sc = float(lobj.get("brender_scale_p", 1.0))
            lobj.data.energy = float(props.key_power) * sc
            lobj.data.color = kelvin_to_rgb(float(props.color_temp_k) + temp_off)

    sun_obj = (
        bpy.data.objects.get("Brender_Window_Sun")
        or bpy.data.objects.get("Brender_GodRay_Sun")
        or bpy.data.objects.get("Brender_Moon_Key")
    )
    if sun_obj and sun_obj.type == "LIGHT":
        sun_obj.rotation_euler = (
            math.radians(90.0 - float(props.sun_elevation)),
            0.0,
            math.radians(float(props.sun_rotation)),
        )
        sun_obj.data.color = rgb
        if sun_obj.name == "Brender_Window_Sun":
            sun_obj.data.energy = max(0.2, float(props.key_power))

    # Update Fog volume density & anisotropy
    fog_mat = bpy.data.materials.get("Brender_Fog_Mat")
    if fog_mat and fog_mat.node_tree:
        vol = fog_mat.node_tree.nodes.get("BR_FogScatter")
        if vol is not None:
            vol.inputs["Anisotropy"].default_value = max(-0.9, min(0.92, float(props.fog_anisotropy)))
            map_r = fog_mat.node_tree.nodes.get("BR_FogRange")
            dens = max(0.0, float(props.fog_density))
            if map_r is not None:
                map_r.inputs["To Min"].default_value = dens * 0.32
                map_r.inputs["To Max"].default_value = dens * 1.45
            else:
                vol.inputs["Density"].default_value = dens
