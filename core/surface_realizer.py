"""Non-Destructive Micro-Surface Realizer & 1-Click Photorealism Scene Audit."""

from __future__ import annotations

import bpy

from . import compat

SURFACE_GROUP_NAME = "Brender_Surface_FX_v1"
SURFACE_NODE_NAME = "Brender_MicroRealism"


def _ensure_surface_nodegroup() -> bpy.types.NodeTree:
    ng = bpy.data.node_groups.get(SURFACE_GROUP_NAME)
    if ng is not None and ng.bl_idname == "ShaderNodeTree" and "BR_Bevel" in ng.nodes:
        return ng

    if ng is None:
        ng = bpy.data.node_groups.new(SURFACE_GROUP_NAME, "ShaderNodeTree")
    ng.nodes.clear()

    # Interface sockets
    if hasattr(ng, "interface"):
        def add_sock(name, in_out, stype, default=None):
            s = ng.interface.new_socket(name=name, in_out=in_out, socket_type=stype)
            if default is not None and hasattr(s, "default_value"):
                s.default_value = default
            return s

        add_sock("Base Color", "INPUT", "NodeSocketColor", (0.5, 0.5, 0.5, 1.0))
        add_sock("Roughness", "INPUT", "NodeSocketFloat", 0.35)
        add_sock("Normal", "INPUT", "NodeSocketVector")
        add_sock("Bevel Radius", "INPUT", "NodeSocketFloat", 0.0025)
        add_sock("Roughness Var", "INPUT", "NodeSocketFloat", 0.14)
        add_sock("Micro Bump", "INPUT", "NodeSocketFloat", 0.03)
        add_sock("Clamp Albedo", "INPUT", "NodeSocketFloat", 1.0)

        add_sock("Base Color", "OUTPUT", "NodeSocketColor")
        add_sock("Roughness", "OUTPUT", "NodeSocketFloat")
        add_sock("Normal", "OUTPUT", "NodeSocketVector")

    n = ng.nodes
    l = ng.links

    g_in = n.new("NodeGroupInput")
    g_in.location = (-900, 0)
    g_out = n.new("NodeGroupOutput")
    g_out.location = (650, 0)

    # 1. Physical Albedo Realism Clamp (clamps unnatural 0.0 black / 1.0 white into [0.025 .. 0.85])
    sep = n.new("ShaderNodeSeparateColor")
    sep.location = (-560, 260)
    l.new(g_in.outputs["Base Color"], sep.inputs[0])

    comb = n.new("ShaderNodeCombineColor")
    comb.location = (-120, 260)
    for idx, ch in enumerate(("Red", "Green", "Blue")):
        mr = n.new("ShaderNodeMapRange")
        mr.location = (-340, 340 - idx * 95)
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = 0.025
        mr.inputs["To Max"].default_value = 0.84
        l.new(sep.outputs[idx], mr.inputs["Value"])
        l.new(mr.outputs[0], comb.inputs[idx])

    col_mix, cm_fac, cm_a, cm_b, cm_out = compat.create_color_mix_node(ng, "MIX", clamp=True)
    col_mix.location = (140, 260)
    l.new(g_in.outputs["Clamp Albedo"], cm_fac)
    l.new(g_in.outputs["Base Color"], cm_a)
    l.new(comb.outputs[0], cm_b)

    # 1b. Physical Contact Micro-AO Darkening (grounds objects into surfaces & tight crevices!)
    ao = n.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.location = (140, 460)
    ao.inputs["Distance"].default_value = 0.045
    ao_pow = n.new("ShaderNodeMath")
    ao_pow.operation = "POWER"
    ao_pow.use_clamp = True
    ao_pow.location = (310, 460)
    ao_pow.inputs[1].default_value = 1.6
    l.new(ao.outputs["AO"], ao_pow.inputs[0])

    ao_mul, ao_fac, ao_a, ao_b, ao_out = compat.create_color_mix_node(ng, "MULTIPLY", clamp=True)
    ao_mul.location = (430, 260)
    ao_fac.default_value = 0.34
    l.new(cm_out, ao_a)
    l.new(ao_pow.outputs[0], ao_b)
    l.new(ao_out, g_out.inputs["Base Color"])

    # 2. Procedural Micro-Roughness Imperfections (subtle fingerprint / dust / lacquer variance)
    tc = n.new("ShaderNodeTexCoord")
    tc.location = (-860, -180)

    noise_r = n.new("ShaderNodeTexNoise")
    noise_r.location = (-600, -120)
    compat.safe_set_param(noise_r, None, ["Scale"], 18.0)
    compat.safe_set_param(noise_r, None, ["Detail"], 6.0)
    compat.safe_set_param(noise_r, None, ["Roughness"], 0.65)
    l.new(tc.outputs["Object"], noise_r.inputs["Vector"])

    # Center noise around 0 (-0.5..+0.5) * Roughness Var + base Roughness
    sub_half = n.new("ShaderNodeMath")
    sub_half.operation = "SUBTRACT"
    sub_half.location = (-380, -120)
    sub_half.inputs[1].default_value = 0.5
    l.new(noise_r.outputs[0], sub_half.inputs[0])

    mul_var = n.new("ShaderNodeMath")
    mul_var.operation = "MULTIPLY"
    mul_var.location = (-180, -120)
    l.new(sub_half.outputs[0], mul_var.inputs[0])
    l.new(g_in.outputs["Roughness Var"], mul_var.inputs[1])

    add_r = n.new("ShaderNodeMath")
    add_r.operation = "ADD"
    add_r.use_clamp = True
    add_r.location = (80, -80)
    l.new(g_in.outputs["Roughness"], add_r.inputs[0])
    l.new(mul_var.outputs[0], add_r.inputs[1])
    l.new(add_r.outputs[0], g_out.inputs["Roughness"])

    # 3. Subtle Micro Orange-Peel / Surface Undulation Bump + Cycles Physical Edge Bevel
    noise_b = n.new("ShaderNodeTexNoise")
    noise_b.location = (-600, -360)
    compat.safe_set_param(noise_b, None, ["Scale"], 42.0)
    compat.safe_set_param(noise_b, None, ["Detail"], 4.0)
    compat.safe_set_param(noise_b, None, ["Roughness"], 0.5)
    l.new(tc.outputs["Object"], noise_b.inputs["Vector"])

    bevel = n.new("ShaderNodeBevel")
    bevel.name = "BR_Bevel"
    bevel.samples = 4
    bevel.location = (-300, -420)
    l.new(g_in.outputs["Bevel Radius"], bevel.inputs["Radius"])
    l.new(g_in.outputs["Normal"], bevel.inputs["Normal"])

    bump = n.new("ShaderNodeBump")
    bump.location = (120, -340)
    bump.inputs["Distance"].default_value = 0.004
    l.new(g_in.outputs["Micro Bump"], bump.inputs["Strength"])
    l.new(noise_b.outputs[0], bump.inputs["Height"])
    l.new(bevel.outputs["Normal"], bump.inputs["Normal"])

    l.new(bump.outputs["Normal"], g_out.inputs["Normal"])
    return ng


def inject_micro_imperfections(objects, props) -> int:
    """Non-destructively inject Brender micro-bevel, roughness variance & albedo clamp."""
    ng = _ensure_surface_nodegroup()
    bevel_m = max(0.0, float(props.surf_bevel_mm)) / 1000.0
    rough_var = float(props.surf_rough_var)
    micro_bump = float(props.surf_bump)
    clamp_val = 1.0 if bool(props.surf_clamp_albedo) else 0.0

    modified_mats: set[bpy.types.Material] = set()
    for obj in objects:
        if obj.type != "MESH":
            continue
        if not obj.data.materials:
            mat = bpy.data.materials.new(name=f"{obj.name}_BrenderMat")
            mat.use_nodes = True
            obj.data.materials.append(mat)
        for mat in obj.data.materials:
            if mat is None or mat in modified_mats:
                continue
            if hasattr(mat, "use_nodes") and not mat.use_nodes:
                mat.use_nodes = True
            nt = mat.node_tree
            if nt is None:
                continue
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue

            fx = nt.nodes.get(SURFACE_NODE_NAME)
            if fx is None:
                fx = nt.nodes.new("ShaderNodeGroup")
                fx.name = SURFACE_NODE_NAME
                fx.label = "Brender Surface FX"
                fx.node_tree = ng
                fx.location = (bsdf.location.x - 280, bsdf.location.y)

                # Splice Base Color, Roughness & Normal non-destructively
                for sock_name in ("Base Color", "Roughness", "Normal"):
                    b_in = bsdf.inputs.get(sock_name)
                    fx_in = fx.inputs.get(sock_name)
                    fx_out = fx.outputs.get(sock_name)
                    if b_in is None or fx_in is None or fx_out is None:
                        continue
                    if b_in.is_linked:
                        src = b_in.links[0].from_socket
                        nt.links.new(src, fx_in)
                    elif hasattr(b_in, "default_value") and hasattr(fx_in, "default_value"):
                        fx_in.default_value = b_in.default_value
                    nt.links.new(fx_out, b_in)

            fx.inputs["Bevel Radius"].default_value = bevel_m
            fx.inputs["Roughness Var"].default_value = rough_var
            fx.inputs["Micro Bump"].default_value = micro_bump
            fx.inputs["Clamp Albedo"].default_value = clamp_val
            modified_mats.add(mat)

    return len(modified_mats)


def remove_micro_imperfections(objects) -> int:
    """Cleanly restore original shader links and remove Brender Surface FX nodes."""
    restored = 0
    seen: set[bpy.types.Material] = set()
    for obj in objects:
        if obj.type != "MESH":
            continue
        for mat in obj.data.materials:
            if mat is None or mat in seen or mat.node_tree is None:
                continue
            seen.add(mat)
            nt = mat.node_tree
            fx = nt.nodes.get(SURFACE_NODE_NAME)
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if fx is None or bsdf is None:
                continue
            for sock_name in ("Base Color", "Roughness", "Normal"):
                b_in = bsdf.inputs.get(sock_name)
                fx_in = fx.inputs.get(sock_name)
                if b_in is None or fx_in is None:
                    continue
                if fx_in.is_linked:
                    src = fx_in.links[0].from_socket
                    nt.links.new(src, b_in)
                else:
                    for lk in list(b_in.links):
                        if lk.from_node == fx:
                            nt.links.remove(lk)
                    if hasattr(fx_in, "default_value") and hasattr(b_in, "default_value"):
                        b_in.default_value = fx_in.default_value
            nt.nodes.remove(fx)
            restored += 1
    return restored


def run_realism_audit(scene: bpy.types.Scene, ja: bool = True) -> list[str]:
    """Scan the current scene for common CG giveaways and return actionable findings."""
    findings: list[str] = []

    if scene.view_settings.view_transform != "AgX":
        findings.append(
            "カラーマネジメントが AgX ではありません（ハイライトが不自然に飛びます）"
            if ja
            else "Color Management is not set to AgX (highlights may clip unnaturally)"
        )

    if scene.render.engine == "CYCLES":
        if scene.cycles.max_bounces < 8 or scene.cycles.glossy_bounces < 4:
            findings.append(
                "Cycles の光バウンス数が少なすぎます（金属・ガラス・間接光が暗くなります）"
                if ja
                else "Cycles bounce depth is too low (dark reflections / flat indirect light)"
            )
        if not scene.cycles.use_denoising:
            findings.append(
                "OIDN デノイズが OFF です" if ja else "OIDN denoising is disabled"
            )

    if scene.camera is None:
        findings.append(
            "アクティブカメラがありません" if ja else "No active camera in scene"
        )
    elif not scene.camera.data.dof.use_dof:
        findings.append(
            "カメラの被写界深度 (DoF) が OFF です（完璧すぎる CG 感の原因になります）"
            if ja
            else "Camera Depth of Field is disabled (infinite sharpness looks CG)"
        )

    bad_albedo = 0
    for mat in bpy.data.materials:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        if mat.name.startswith("Brender_"):
            continue
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        bc = bsdf.inputs.get("Base Color")
        if bc is not None and not bc.is_linked:
            c = bc.default_value
            lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
            if lum > 0.88 or lum < 0.012:
                bad_albedo += 1
    if bad_albedo > 0:
        findings.append(
            f"物理範囲外（極端な真っ白/真っ黒）のマテリアルが {bad_albedo} 件あります"
            if ja
            else f"{bad_albedo} material(s) have unphysical pure white/black Albedo"
        )

    return findings
