"""Render-style compositor stage (`Brender_Style_v1`), chained right after the optics stage.

Toon:     painterly (Kuwahara), posterize, comic ink (B/W), depth/normal edge lines
Fantasy:  dreamy glow, soft diffusion, saturation, split-tone grade, colored vignette
The stage is muted while the render style is Photoreal, so it never touches photoreal output.
"""

from __future__ import annotations

import bpy

from . import compat
from .optics_compositor import OPTICS_NODE_NAME

STYLE_GROUP_NAME = "Brender_Style_v1"
STYLE_NODE_NAME = "Brender_Style_Stage"
_REQUIRED = ("BR_KuwaharaMix", "BR_PosterMix", "BR_ComicMix", "BR_EdgeMix", "BR_GlowAdd", "BR_VigMixFx", "BR_FxSatScale")


def _ensure_interface(ng) -> None:
    wanted_in = (("Image", "NodeSocketColor"), ("Normal", "NodeSocketVector"), ("Depth", "NodeSocketFloat"))
    if hasattr(ng, "interface"):
        ng.interface.clear()
        for name, stype in wanted_in:
            ng.interface.new_socket(name=name, in_out="INPUT", socket_type=stype)
        ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    else:  # pragma: no cover - pre-4.0 API
        for name, stype in wanted_in:
            ng.inputs.new(stype, name)
        ng.outputs.new("NodeSocketColor", "Image")


def _mix(ng, name, blend, loc, fac=0.0):
    node, f, a, b, out = compat.create_color_mix_node(ng, blend, clamp=False)
    node.name = name
    node.location = loc
    f.default_value = fac
    return node, f, a, b, out


def _blur(n, name, loc, relative: float):
    blur = n.new("CompositorNodeBlur")
    blur.name = name
    blur.location = loc
    compat.safe_set_node_enum(blur, "filter_type", "Type", ["Gaussian", "GAUSS", "Fast Gaussian", "FAST_GAUSS"])
    if hasattr(blur, "use_relative"):
        blur.use_relative = True
    if hasattr(blur, "factor_x"):
        blur.factor_x = relative
        blur.factor_y = relative
    else:
        px = relative * 10.0
        compat.safe_set_param(blur, "size_x", None, int(px))
        compat.safe_set_param(blur, "size_y", None, int(px))
        compat.safe_set_param(blur, None, ["Size"], (px, px))
    return blur


def _rebuild(ng) -> None:
    ng.nodes.clear()
    _ensure_interface(ng)
    n, l = ng.nodes, ng.links
    g_in = n.new("NodeGroupInput")
    g_in.location = (-1600, 0)
    g_out = n.new("NodeGroupOutput")
    g_out.location = (2400, 0)
    img = g_in.outputs["Image"]

    # --- Toon: painterly Kuwahara ---------------------------------------------------------
    kuw = n.new("CompositorNodeKuwahara")
    kuw.name = "BR_Kuwahara"
    kuw.location = (-1400, 260)
    compat.safe_set_node_enum(kuw, "variation", "Type", ["Anisotropic", "ANISOTROPIC", "Classic", "CLASSIC"])
    compat.safe_set_param(kuw, "size", ["Size"], 6)
    l.new(img, kuw.inputs[0])
    _, _, a, b, kuw_out = _mix(ng, "BR_KuwaharaMix", "MIX", (-1200, 0))
    l.new(img, a)
    l.new(kuw.outputs[0], b)

    # --- Toon: posterize --------------------------------------------------------------------
    post = n.new("CompositorNodePosterize")
    post.name = "BR_Posterize"
    post.location = (-1000, 260)
    compat.safe_set_param(post, None, ["Steps"], 6.0)
    l.new(kuw_out, post.inputs[0])
    _, _, a, b, post_out = _mix(ng, "BR_PosterMix", "MIX", (-800, 0))
    l.new(kuw_out, a)
    l.new(post.outputs[0], b)

    # --- Toon: comic ink (high-contrast monochrome) ----------------------------------------
    bw = compat.create_rgb_to_bw_node(ng)
    bw.location = (-800, 300)
    l.new(post_out, bw.inputs[0])
    ink = n.new("CompositorNodePosterize")
    ink.name = "BR_ComicInk"
    ink.location = (-640, 300)
    compat.safe_set_param(ink, None, ["Steps"], 3.0)
    l.new(bw.outputs[0], ink.inputs[0])
    _, _, a, b, comic_out = _mix(ng, "BR_ComicMix", "MIX", (-440, 0))
    l.new(post_out, a)
    l.new(ink.outputs[0], b)

    # --- Toon: depth / normal edge lines ------------------------------------------------------
    nrm_edge = n.new("CompositorNodeFilter")
    nrm_edge.location = (-1200, -400)
    compat.safe_set_node_enum(nrm_edge, "filter_type", "Type", ["Sobel", "SOBEL"])
    l.new(g_in.outputs["Normal"], compat.filter_image_socket(nrm_edge))
    nrm_bw = compat.create_rgb_to_bw_node(ng)
    nrm_bw.location = (-1020, -400)
    l.new(nrm_edge.outputs[0], nrm_bw.inputs[0])
    nrm_cut = compat.create_math_node(ng, "GREATER_THAN")
    nrm_cut.name = "BR_EdgeNormalCut"
    nrm_cut.location = (-860, -400)
    nrm_cut.inputs[1].default_value = 0.6
    l.new(nrm_bw.outputs[0], nrm_cut.inputs[0])

    dep_norm = n.new("CompositorNodeNormalize")
    dep_norm.location = (-1380, -620)
    l.new(g_in.outputs["Depth"], dep_norm.inputs[0])
    dep_edge = n.new("CompositorNodeFilter")
    dep_edge.location = (-1200, -620)
    compat.safe_set_node_enum(dep_edge, "filter_type", "Type", ["Sobel", "SOBEL"])
    l.new(dep_norm.outputs[0], compat.filter_image_socket(dep_edge))
    dep_bw = compat.create_rgb_to_bw_node(ng)
    dep_bw.location = (-1020, -620)
    l.new(dep_edge.outputs[0], dep_bw.inputs[0])
    dep_cut = compat.create_math_node(ng, "GREATER_THAN")
    dep_cut.name = "BR_EdgeDepthCut"
    dep_cut.location = (-860, -620)
    dep_cut.inputs[1].default_value = 0.08
    l.new(dep_bw.outputs[0], dep_cut.inputs[0])

    edge_max = compat.create_math_node(ng, "MAXIMUM")
    edge_max.location = (-700, -500)
    l.new(nrm_cut.outputs[0], edge_max.inputs[0])
    l.new(dep_cut.outputs[0], edge_max.inputs[1])
    dilate = n.new("CompositorNodeDilateErode")
    dilate.name = "BR_EdgeDilate"
    dilate.location = (-540, -500)
    compat.safe_set_node_enum(dilate, "mode", "Type", ["Distance", "DISTANCE", "Steps", "STEP"])
    compat.safe_set_param(dilate, "distance", ["Size"], 0)
    l.new(edge_max.outputs[0], dilate.inputs[0])
    edge_amt = compat.create_math_node(ng, "MULTIPLY", clamp=True)
    edge_amt.name = "BR_EdgeAmount"
    edge_amt.location = (-380, -500)
    edge_amt.inputs[1].default_value = 0.0
    l.new(dilate.outputs[0], edge_amt.inputs[0])
    _, ef, a, b, edge_out = _mix(ng, "BR_EdgeMix", "MIX", (-200, 0))
    l.new(edge_amt.outputs[0], ef)
    l.new(comic_out, a)
    b.default_value = (0.02, 0.02, 0.03, 1.0)

    # --- Fantasy: dreamy glow -----------------------------------------------------------------
    glow = n.new("CompositorNodeGlare")
    glow.name = "BR_FxGlow"
    glow.location = (0, 300)
    compat.safe_set_node_enum(glow, "glare_type", "Type", ["Fog Glow", "FOG_GLOW", "Bloom", "BLOOM"])
    compat.safe_set_node_enum(glow, "quality", "Quality", ["Medium", "MEDIUM", "High", "HIGH"])
    compat.safe_set_param(glow, "threshold", ["Threshold"], 0.7)
    compat.set_glare_size(glow, 8)
    compat.safe_set_param(glow, "mix", ["Mix"], 1.0)
    compat.safe_set_param(glow, None, ["Strength"], 1.0)
    l.new(edge_out, glow.inputs[0])
    _, _, a, b, glow_out = _mix(ng, "BR_GlowAdd", "ADD", (200, 0))
    l.new(edge_out, a)
    l.new(compat.glare_output_socket(glow), b)

    # --- Fantasy: soft diffusion (screen-blended blur) -----------------------------------------
    diff_blur = _blur(n, "BR_FxDiffuseBlur", (400, 300), 3.0)
    l.new(glow_out, diff_blur.inputs[0])
    _, _, a, b, diff_out = _mix(ng, "BR_DiffuseMix", "LIGHTEN", (600, 0))
    l.new(glow_out, a)
    l.new(diff_blur.outputs[0], b)

    # --- Fantasy: saturation (HDR-safe: bw + (img - bw) * s; HueSat shifts hue on values > 1) ---------
    sat_bw = compat.create_rgb_to_bw_node(ng)
    sat_bw.location = (700, 220)
    l.new(diff_out, sat_bw.inputs[0])
    _, _, a, b, sat_diff = _mix(ng, "BR_FxSatDiff", "SUBTRACT", (760, 0), fac=1.0)
    l.new(diff_out, a)
    l.new(sat_bw.outputs[0], b)
    _, _, a, b, sat_scaled = _mix(ng, "BR_FxSatScale", "MULTIPLY", (860, 0), fac=1.0)
    l.new(sat_diff, a)
    b.default_value = (1.0, 1.0, 1.0, 1.0)
    _, _, a, b, sat_out = _mix(ng, "BR_FxSatAdd", "ADD", (960, 0), fac=1.0)
    l.new(sat_scaled, a)
    l.new(sat_bw.outputs[0], b)

    # --- Fantasy: split-tone grade ---------------------------------------------------------------
    grade = n.new("CompositorNodeColorBalance")
    grade.name = "BR_FxGrade"
    grade.location = (1000, 0)
    compat.safe_set_node_enum(grade, "correction_method", "Type", ["Lift/Gamma/Gain", "LIFT_GAMMA_GAIN"])
    l.new(sat_out, grade.inputs["Image"] if "Image" in grade.inputs else grade.inputs[1])

    # --- Fantasy: colored vignette --------------------------------------------------------------
    vmask = n.new("CompositorNodeEllipseMask")
    vmask.location = (1000, -400)
    compat.set_mask_shape(vmask, size=(0.9, 0.85))
    vblur = _blur(n, "BR_FxVigBlur", (1180, -400), 30.0)
    l.new(vmask.outputs[0], vblur.inputs[0])
    vinv = compat.create_math_node(ng, "SUBTRACT", clamp=True)
    vinv.location = (1360, -400)
    vinv.inputs[0].default_value = 1.0
    l.new(vblur.outputs[0], vinv.inputs[1])
    vamt = compat.create_math_node(ng, "MULTIPLY", clamp=True)
    vamt.name = "BR_FxVigAmount"
    vamt.location = (1520, -400)
    vamt.inputs[1].default_value = 0.0
    l.new(vinv.outputs[0], vamt.inputs[0])
    _, vf, a, b, vig_out = _mix(ng, "BR_VigMixFx", "MIX", (1700, 0))
    l.new(vamt.outputs[0], vf)
    l.new(grade.outputs[0], a)

    l.new(vig_out, g_out.inputs[0])


def _needs_rebuild(ng: bpy.types.NodeTree) -> bool:
    if any(name not in ng.nodes for name in _REQUIRED):
        return True
    glow = ng.nodes.get("BR_FxGlow")
    if glow is not None and "Glare" in glow.outputs and not glow.outputs["Glare"].is_linked:
        return True
    return False


def ensure_style_chain(scene: bpy.types.Scene) -> bpy.types.Node:
    tree, is_v5 = compat.get_or_create_compositor_tree(scene)
    rl, out_node = compat.ensure_compositor_io_nodes(tree, is_v5)

    ng = bpy.data.node_groups.get(STYLE_GROUP_NAME)
    if ng is None or ng.bl_idname != "CompositorNodeTree":
        ng = bpy.data.node_groups.new(STYLE_GROUP_NAME, "CompositorNodeTree")
        _rebuild(ng)
    elif _needs_rebuild(ng):
        _rebuild(ng)

    stage = tree.nodes.get(STYLE_NODE_NAME)
    if stage is None or stage.type != "GROUP":
        stage = tree.nodes.new("CompositorNodeGroup")
        stage.name = STYLE_NODE_NAME
        stage.label = "Brender Style"
        stage.location = (300, 0)
    stage.node_tree = ng

    out_in = out_node.inputs[0]
    # Insert between whatever feeds the output (normally the optics stage) and the output
    if not stage.outputs[0].is_linked:
        upstream = out_in.links[0].from_socket if out_in.is_linked else None
        if upstream is None:
            optics = tree.nodes.get(OPTICS_NODE_NAME)
            upstream = optics.outputs[0] if optics is not None else rl.outputs[0]
        tree.links.new(upstream, stage.inputs["Image"])
        tree.links.new(stage.outputs[0], out_in)

    # Normal / Depth passes for compositor edge lines (sockets only exist when passes are enabled)
    for sock_name, pass_names in (("Normal", ("Normal",)), ("Depth", ("Depth", "Z"))):
        target = stage.inputs.get(sock_name)
        if target is None or target.is_linked:
            continue
        src = next((rl.outputs[p] for p in pass_names if p in rl.outputs and rl.outputs[p].enabled), None)
        if src is not None:
            tree.links.new(src, target)
    return stage


def _lgg_from_tints(shadow, highlight, strength):
    """Split-tone as per-channel gamma (shadows) + gain (highlights). Lift is kept neutral: with
    scene-linear HDR input (e.g. a lantern core at 50) lift goes negative and flips hues to cyan."""
    gamma = tuple(1.0 + (c - 0.5) * 0.30 * strength for c in shadow[:3])
    gain = tuple(1.0 + (c - 0.5) * 0.45 * strength for c in highlight[:3])
    return gamma, gain


def sync_style(scene: bpy.types.Scene, props) -> None:
    style = getattr(props, "render_style", "PHOTOREAL")
    if style == "PHOTOREAL" and bpy.data.node_groups.get(STYLE_GROUP_NAME) is None:
        return  # nothing to mute yet; never create the stage for photoreal-only users
    stage = ensure_style_chain(scene)
    stage.mute = style == "PHOTOREAL"
    from . import exposure

    if exposure.in_osd_mode(scene):
        exposure.ensure_node(scene)
    nodes = stage.node_tree.nodes
    toon = style == "TOON"
    fantasy = style == "FANTASY"

    def set_fac(name, value):
        nd = nodes.get(name)
        if nd is not None:
            nd.inputs[0].default_value = max(0.0, min(1.0, float(value)))

    def set_mute(name, muted: bool):
        nd = nodes.get(name)
        if nd is not None:
            nd.mute = bool(muted)

    # Toon post (mute heavy filters like Kuwahara whenever their strength is 0!)
    kuw_fac = float(props.toon_painterly) if toon else (float(props.fx_painterly) if fantasy else 0.0)
    set_fac("BR_KuwaharaMix", kuw_fac)
    res_scale = max(0.25, scene.render.resolution_y * scene.render.resolution_percentage / 100.0 / 1080.0)
    kuw = nodes.get("BR_Kuwahara")
    if kuw is not None:
        compat.safe_set_param(kuw, "size", ["Size"], max(2, int(round(props.toon_painterly_size * res_scale))))
        kuw.mute = kuw_fac < 1e-4
    post_fac = float(props.toon_posterize) if toon else 0.0
    set_fac("BR_PosterMix", post_fac)
    set_mute("BR_Posterize", post_fac < 1e-4)
    comic_fac = float(props.toon_comic) if toon else 0.0
    set_fac("BR_ComicMix", comic_fac)
    set_mute("BR_ComicInk", comic_fac < 1e-4)
    edges_on = toon and props.toon_outline_method == "COMPOSITOR"
    amt = nodes.get("BR_EdgeAmount")
    if amt is not None:
        amt.inputs[1].default_value = 1.0 if edges_on else 0.0
    dil = nodes.get("BR_EdgeDilate")
    if dil is not None:
        compat.safe_set_param(dil, "distance", ["Size"], max(0, int(round(props.toon_outline_width * res_scale)) - 1))
        dil.mute = not edges_on
    edge_mix = nodes.get("BR_EdgeMix")
    if edge_mix is not None:
        socks = [s for s in edge_mix.inputs if s.type == "RGBA"]
        if len(socks) >= 2:
            socks[1].default_value = tuple(props.toon_outline_color[:3]) + (1.0,)

    # Fantasy grade
    glow_fac = float(props.fx_glow) * 0.6 if fantasy else 0.0
    set_fac("BR_GlowAdd", glow_fac)
    glow = nodes.get("BR_FxGlow")
    if glow is not None:
        compat.safe_set_param(glow, "threshold", ["Threshold"], float(props.fx_glow_threshold))
        tier = getattr(props, "quality_tier", "PRODUCTION")
        glare_q = ["High", "HIGH", "Medium", "MEDIUM"] if tier == "CINEMA_ULTRA" else ["Medium", "MEDIUM", "High", "HIGH"]
        compat.safe_set_node_enum(glow, "quality", "Quality", glare_q)
        glow.mute = glow_fac < 1e-4
    diff_fac = float(props.fx_diffusion) * 0.5 if fantasy else 0.0
    set_fac("BR_DiffuseMix", diff_fac)
    set_mute("BR_FxDiffuseBlur", diff_fac < 1e-4)
    diff_mix = nodes.get("BR_DiffuseMix")
    if diff_mix is not None:
        # Screen blend assumes 0..1 values and flips hues on HDR highlights; Lighten (max) is HDR-safe
        compat.safe_set_enum(diff_mix, "blend_type", ["LIGHTEN"])
    sat_scale = nodes.get("BR_FxSatScale")
    if sat_scale is not None:
        sv = float(props.fx_saturation) if fantasy else 1.0
        socks = [s for s in sat_scale.inputs if s.type == "RGBA"]
        if len(socks) >= 2:
            socks[1].default_value = (sv, sv, sv, 1.0)
    grade = nodes.get("BR_FxGrade")
    if grade is not None:
        if fantasy:
            gamma, gain = _lgg_from_tints(props.fx_shadow_tint, props.fx_highlight_tint, 1.0)
        else:
            gamma, gain = (1.0, 1.0, 1.0), (1.0, 1.0, 1.0)
        compat.safe_set_param(grade, "lift", ["Color Lift", "Lift"], (1.0, 1.0, 1.0))
        compat.safe_set_param(grade, "gamma", ["Color Gamma", "Gamma"], gamma)
        compat.safe_set_param(grade, "gain", ["Color Gain", "Gain"], gain)
    vig_fac = float(props.fx_vignette) if fantasy else 0.0
    vamt = nodes.get("BR_FxVigAmount")
    if vamt is not None:
        vamt.inputs[1].default_value = vig_fac
    set_mute("BR_FxVigBlur", vig_fac < 1e-4)
    vmix = nodes.get("BR_VigMixFx")
    if vmix is not None:
        socks = [s for s in vmix.inputs if s.type == "RGBA"]
        if len(socks) >= 2:
            socks[1].default_value = tuple(props.fx_vignette_color[:3]) + (1.0,)
