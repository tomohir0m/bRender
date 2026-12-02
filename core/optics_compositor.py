"""Non-destructive Real-Time Viewport Optical Pipeline (`Brender_Optics`).

Builds a dedicated Compositor NodeGroup that transforms raw CG output into a
real-camera image with zero destructive edits to existing user nodes:
1. Lens Distortion & Edge Chromatic Aberration
2. Subtle Optical Softness (removes artificial 1px CG crispness)
3. Physical Red-Orange Halation (authentic film/sensor highlight bleed)
4. Black Pro-Mist Diffusion Bloom (soft atmospheric highlight glow)
5. Camera Response Tone Grade (Lift/Gamma/Gain micro-contrast)
6. Physical Lens Vignette
7. Luminance-Weighted Film/CMOS Sensor Grain (stronger in shadows, clean in highlights)
8. Master Wet/Dry Strength slider for instant real-time A/B control
"""

from __future__ import annotations

import bpy

from . import compat

OPTICS_GROUP_NAME = "Brender_Optics_v1"
OPTICS_NODE_NAME = "Brender_Optics_Stage"


def _ensure_group_interface(ng: bpy.types.NodeTree) -> None:
    """Define clean Image in/out sockets on the optics NodeGroup."""
    if hasattr(ng, "interface"):
        has_in = any(
            getattr(it, "in_out", "") == "INPUT" and getattr(it, "name", "") == "Image"
            for it in ng.interface.items_tree
        )
        has_out = any(
            getattr(it, "in_out", "") == "OUTPUT" and getattr(it, "name", "") == "Image"
            for it in ng.interface.items_tree
        )
        if not has_in:
            ng.interface.new_socket(name="Image", in_out="INPUT", socket_type="NodeSocketColor")
        if not has_out:
            ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    else:
        if "Image" not in ng.inputs:
            ng.inputs.new("NodeSocketColor", "Image")
        if "Image" not in ng.outputs:
            ng.outputs.new("NodeSocketColor", "Image")


def _rebuild_optics_nodegroup(ng: bpy.types.NodeTree) -> None:
    ng.nodes.clear()
    _ensure_group_interface(ng)

    n = ng.nodes
    l = ng.links

    g_in = n.new("NodeGroupInput")
    g_in.name = "BR_In"
    g_in.location = (-1200, 0)

    g_out = n.new("NodeGroupOutput")
    g_out.name = "BR_Out"
    g_out.location = (1350, 0)

    # 1. Lens Distortion + Edge Chromatic Aberration
    lens = n.new("CompositorNodeLensdist")
    lens.name = "BR_LensDist"
    lens.location = (-950, 0)
    compat.safe_set_param(lens, "use_fit", ["Fit"], True)
    compat.safe_set_param(lens, "use_jitter", ["Jitter"], False)
    if hasattr(lens, "use_projector"):
        lens.use_projector = False
    l.new(g_in.outputs[0], lens.inputs[0])

    # 2. Radial Optical Lens MTF Falloff (100% tack-sharp center, subtle optical corner falloff)
    soft_blur = n.new("CompositorNodeBlur")
    soft_blur.name = "BR_SoftBlur"
    soft_blur.location = (-720, -180)
    compat.safe_set_node_enum(soft_blur, "filter_type", "Type", ["Gaussian", "GAUSS", "Fast Gaussian", "FAST_GAUSS"])
    compat.safe_set_param(soft_blur, "size_x", None, 2)
    compat.safe_set_param(soft_blur, "size_y", None, 2)
    compat.safe_set_param(soft_blur, None, ["Size"], (2.0, 2.0))
    l.new(lens.outputs[0], soft_blur.inputs[0])

    # Radial mask: center stays 100% tack-sharp (0.0), only extreme corners soften gently
    edge_mask = n.new("CompositorNodeEllipseMask")
    edge_mask.name = "BR_EdgeMask"
    edge_mask.location = (-960, -400)
    compat.set_mask_shape(edge_mask, size=(0.76, 0.72))

    edge_blur = n.new("CompositorNodeBlur")
    edge_blur.name = "BR_EdgeBlur"
    edge_blur.location = (-760, -400)
    compat.safe_set_node_enum(edge_blur, "filter_type", "Type", ["Gaussian", "GAUSS", "Fast Gaussian", "FAST_GAUSS"])
    if hasattr(edge_blur, "use_relative"):
        edge_blur.use_relative = True
    if hasattr(edge_blur, "factor_x"):
        edge_blur.factor_x = 22.0
        edge_blur.factor_y = 22.0
    else:
        compat.safe_set_param(edge_blur, "size_x", None, 140)
        compat.safe_set_param(edge_blur, "size_y", None, 140)
        compat.safe_set_param(edge_blur, None, ["Size"], (140.0, 140.0))
    l.new(edge_mask.outputs[0], edge_blur.inputs[0])

    edge_inv = compat.create_math_node(ng, "SUBTRACT", clamp=True)
    edge_inv.name = "BR_EdgeInv"
    edge_inv.location = (-580, -400)
    edge_inv.inputs[0].default_value = 1.0
    l.new(edge_blur.outputs[0], edge_inv.inputs[1])

    soft_amt = compat.create_math_node(ng, "MULTIPLY", clamp=True)
    soft_amt.name = "BR_SoftAmount"
    soft_amt.location = (-400, -340)
    soft_amt.inputs[1].default_value = 0.14
    l.new(edge_inv.outputs[0], soft_amt.inputs[0])

    soft_mix, soft_fac, soft_a, soft_b, soft_out = compat.create_color_mix_node(ng, "MIX", clamp=False)
    soft_mix.name = "BR_SoftMix"
    soft_mix.location = (-500, 0)
    l.new(soft_amt.outputs[0], soft_fac)
    l.new(lens.outputs[0], soft_a)
    l.new(soft_blur.outputs[0], soft_b)

    # 2b. Micro Aperture Diffraction Starburst on ultra-bright specular glints (threshold > 2.8)
    star_glare = n.new("CompositorNodeGlare")
    star_glare.name = "BR_StarGlare"
    star_glare.location = (-280, 220)
    compat.safe_set_node_enum(star_glare, "glare_type", "Type", ["Streaks", "STREAKS"])
    compat.safe_set_node_enum(star_glare, "quality", "Quality", ["Medium", "MEDIUM", "High", "HIGH"])
    compat.safe_set_param(star_glare, "streaks", ["Streaks"], 6)
    compat.safe_set_param(star_glare, "threshold", ["Threshold"], 8.0)
    compat.safe_set_param(star_glare, "fade", ["Fade"], 0.82)
    compat.safe_set_param(star_glare, "mix", ["Mix"], 1.0)
    compat.safe_set_param(star_glare, None, ["Strength"], 1.0)
    l.new(soft_out, star_glare.inputs[0])

    star_add, star_fac, star_a, star_b, star_out = compat.create_color_mix_node(ng, "ADD", clamp=False)
    star_add.name = "BR_StarAdd"
    star_add.location = (-80, 120)
    star_fac.default_value = 0.08
    l.new(soft_out, star_a)
    l.new(compat.glare_output_socket(star_glare), star_b)

    # 3. Physical Red-Orange Halation (only true over-bright highlights > 1.85, never midtone signs!)
    hal_glare = n.new("CompositorNodeGlare")
    hal_glare.name = "BR_HalationGlare"
    hal_glare.location = (-280, -260)
    compat.safe_set_node_enum(hal_glare, "glare_type", "Type", ["Fog Glow", "FOG_GLOW", "Bloom", "BLOOM"])
    compat.safe_set_node_enum(hal_glare, "quality", "Quality", ["Medium", "MEDIUM", "High", "HIGH"])
    compat.safe_set_param(hal_glare, "threshold", ["Threshold"], 1.85)
    compat.set_glare_size(hal_glare, 7)
    compat.safe_set_param(hal_glare, "mix", ["Mix"], 1.0)  # Glare-only output (4.x)
    compat.safe_set_param(hal_glare, None, ["Strength"], 1.0)
    l.new(star_out, hal_glare.inputs[0])

    hal_tint, hal_tfac, hal_ta, hal_tb, hal_tint_out = compat.create_color_mix_node(ng, "MULTIPLY", clamp=False)
    hal_tint.name = "BR_HalationTint"
    hal_tint.location = (-60, -260)
    hal_tfac.default_value = 1.0
    hal_tb.default_value = (1.0, 0.24, 0.08, 1.0)
    l.new(compat.glare_output_socket(hal_glare), hal_ta)

    hal_add, hal_fac, hal_a, hal_b, hal_out = compat.create_color_mix_node(ng, "ADD", clamp=False)
    hal_add.name = "BR_HalationAdd"
    hal_add.location = (140, 0)
    hal_fac.default_value = 0.12
    l.new(star_out, hal_a)
    l.new(hal_tint_out, hal_b)

    # 4. Black Pro-Mist Diffusion Bloom (high-threshold > 1.40 for real sunlit portal whiteout bloom!)
    mist_glare = n.new("CompositorNodeGlare")
    mist_glare.name = "BR_MistGlare"
    mist_glare.location = (140, -260)
    compat.safe_set_node_enum(mist_glare, "glare_type", "Type", ["Bloom", "BLOOM", "Fog Glow", "FOG_GLOW"])
    compat.safe_set_node_enum(mist_glare, "quality", "Quality", ["Medium", "MEDIUM", "High", "HIGH"])
    compat.safe_set_param(mist_glare, "threshold", ["Threshold"], 1.40)
    compat.set_glare_size(mist_glare, 8)
    compat.safe_set_param(mist_glare, "mix", ["Mix"], 1.0)
    compat.safe_set_param(mist_glare, None, ["Strength"], 1.0)
    l.new(hal_out, mist_glare.inputs[0])

    mist_add, mist_fac, mist_a, mist_b, mist_out = compat.create_color_mix_node(ng, "ADD", clamp=False)
    mist_add.name = "BR_MistAdd"
    mist_add.location = (360, 0)
    mist_fac.default_value = 0.14
    l.new(hal_out, mist_a)
    l.new(compat.glare_output_socket(mist_glare), mist_b)

    # 5. Camera Sensor Tone Grade (Lift / Gamma / Gain micro-contrast)
    grade = n.new("CompositorNodeColorBalance")
    grade.name = "BR_ColorGrade"
    grade.location = (560, 0)
    compat.safe_set_node_enum(grade, "correction_method", "Type", ["Lift/Gamma/Gain", "LIFT_GAMMA_GAIN"])
    l.new(mist_out, grade.inputs["Image"] if "Image" in grade.inputs else grade.inputs[1])

    # 6. Physical Lens Vignette (Ellipse Mask -> Gaussian Blur -> Multiply)
    vig_mask = n.new("CompositorNodeEllipseMask")
    vig_mask.name = "BR_VigMask"
    vig_mask.location = (340, -490)
    compat.set_mask_shape(vig_mask, size=(0.88, 0.84))

    vig_blur = n.new("CompositorNodeBlur")
    vig_blur.name = "BR_VigBlur"
    vig_blur.location = (540, -490)
    compat.safe_set_node_enum(vig_blur, "filter_type", "Type", ["Gaussian", "GAUSS", "Fast Gaussian", "FAST_GAUSS"])
    if hasattr(vig_blur, "use_relative"):
        vig_blur.use_relative = True
    if hasattr(vig_blur, "factor_x"):
        vig_blur.factor_x = 32.0
        vig_blur.factor_y = 32.0
    else:
        compat.safe_set_param(vig_blur, "size_x", None, 220)
        compat.safe_set_param(vig_blur, "size_y", None, 220)
        compat.safe_set_param(vig_blur, None, ["Size"], (220.0, 220.0))
    l.new(vig_mask.outputs[0], vig_blur.inputs[0])

    vig_mix, vig_fac, vig_a, vig_b, vig_out = compat.create_color_mix_node(ng, "MULTIPLY", clamp=False)
    vig_mix.name = "BR_VigMix"
    vig_mix.location = (760, 0)
    vig_fac.default_value = 0.18
    l.new(grade.outputs[0], vig_a)
    l.new(vig_blur.outputs[0], vig_b)

    # 6b. Real Cheap-Sensor / Dashcam ISP Roughness Stage (slight lens MTF softness + digital ISP over-sharpening!)
    # Leaves underlying Cycles render 100% high-res & physical while adding authentic rough real-camera texture.
    lofi_soft = n.new("CompositorNodeBlur")
    lofi_soft.name = "BR_LoFiSoft"
    lofi_soft.location = (640, 260)
    compat.safe_set_node_enum(lofi_soft, "filter_type", "Type", ["Gaussian", "GAUSS", "Fast Gaussian", "FAST_GAUSS"])
    compat.safe_set_param(lofi_soft, "size_x", None, 2)
    compat.safe_set_param(lofi_soft, "size_y", None, 2)
    compat.safe_set_param(lofi_soft, None, ["Size"], (2.0, 2.0))
    l.new(vig_out, lofi_soft.inputs[0])

    lofi_sharp = n.new("CompositorNodeFilter")
    lofi_sharp.name = "BR_LoFiSharp"
    lofi_sharp.location = (820, 260)
    compat.safe_set_node_enum(
        lofi_sharp, "filter_type", "Type", ["Box Sharpen", "Diamond Sharpen", "SHARPEN", "SHARPEN_DIAMOND"]
    )
    compat.safe_set_param(lofi_sharp, None, ["Factor", "Fac"], 0.55)
    l.new(lofi_soft.outputs[0], compat.filter_image_socket(lofi_sharp))

    lofi_mix, lofi_fac, lofi_a, lofi_b, lofi_out = compat.create_color_mix_node(ng, "MIX", clamp=False)
    lofi_mix.name = "BR_LoFiMix"
    lofi_mix.location = (900, 120)
    lofi_fac.default_value = 0.0
    l.new(vig_out, lofi_a)
    l.new(lofi_sharp.outputs[0], lofi_b)

    # 6c. CCTV IR night mode (monochrome sensor with slight green phosphor tint)
    ir_bw = compat.create_rgb_to_bw_node(ng)
    ir_bw.name = "BR_IRLuma"
    ir_bw.location = (900, 420)
    l.new(lofi_out, ir_bw.inputs[0])

    ir_tint, ir_tfac, ir_ta, ir_tb, ir_tint_out = compat.create_color_mix_node(ng, "MULTIPLY", clamp=False)
    ir_tint.name = "BR_IRTint"
    ir_tint.location = (1060, 420)
    ir_tfac.default_value = 1.0
    ir_tb.default_value = (0.88, 1.0, 0.90, 1.0)
    l.new(ir_bw.outputs[0], ir_ta)

    ir_mix, ir_fac, ir_a, ir_b, ir_out = compat.create_color_mix_node(ng, "MIX", clamp=False)
    ir_mix.name = "BR_IRMix"
    ir_mix.location = (1000, 180)
    ir_fac.default_value = 0.0
    l.new(lofi_out, ir_a)
    l.new(ir_tint_out, ir_b)
    pre_grain = ir_out

    # 7. Luminance-Weighted Physical Film / CMOS Sensor Grain (stronger in shadows!)
    grain_out_sock = pre_grain
    try:
        grain_source_sock = None
        if compat.blender_version() >= (5, 0, 0):
            noise = n.new("ShaderNodeTexNoise")
            noise.name = "BR_GrainNoise"
            noise.location = (540, -760)
            compat.safe_set_enum(noise, "noise_dimensions", ["4D", "3D"])
            compat.safe_set_param(noise, None, ["Scale"], 620.0)
            compat.safe_set_param(noise, None, ["Detail"], 3.0)
            compat.safe_set_param(noise, None, ["Roughness"], 0.65)
            w_sock = noise.inputs.get("W")
            if w_sock is not None:
                try:
                    drv = w_sock.driver_add("default_value").driver
                    drv.expression = "frame * 0.371"
                except Exception:
                    pass
            grain_source_sock = noise.outputs[0]
        else:
            # Blender 4.2 - 4.5 true per-pixel fine sensor grain (type="NOISE", never chunky CLOUDS!)
            tex = bpy.data.textures.get("Brender_FilmGrain_Tex")
            if tex is not None and tex.type != "NOISE":
                bpy.data.textures.remove(tex)
                tex = None
            if tex is None:
                tex = bpy.data.textures.new("Brender_FilmGrain_Tex", type="NOISE")
            tex_node = n.new("CompositorNodeTexture")
            tex_node.name = "BR_GrainTex"
            tex_node.texture = tex
            tex_node.location = (540, -760)
            off_sock = tex_node.inputs.get("Offset")
            if off_sock is not None:
                try:
                    drv = off_sock.driver_add("default_value", 0).driver
                    drv.expression = "(frame * 0.137) % 10.0"
                except Exception:
                    pass
            grain_source_sock = tex_node.outputs[0]

        # Compute inverted luminance weight: shadows get tactile grain, bright highlights stay clean
        rgb2bw = compat.create_rgb_to_bw_node(ng)
        rgb2bw.name = "BR_GrainLuma"
        rgb2bw.location = (540, -960)
        l.new(pre_grain, rgb2bw.inputs[0])

        inv_math = compat.create_math_node(ng, "SUBTRACT", clamp=True)
        inv_math.name = "BR_GrainShadowWeight"
        inv_math.location = (720, -960)
        inv_math.inputs[0].default_value = 1.05
        l.new(rgb2bw.outputs[0], inv_math.inputs[1])

        grain_scale = compat.create_math_node(ng, "MULTIPLY", clamp=True)
        grain_scale.name = "BR_GrainAmount"
        grain_scale.location = (890, -860)
        grain_scale.inputs[1].default_value = 0.08
        l.new(inv_math.outputs[0], grain_scale.inputs[0])

        grain_mix, grain_fac, grain_a, grain_b, grain_res = compat.create_color_mix_node(ng, "OVERLAY", clamp=False)
        grain_mix.name = "BR_GrainMix"
        grain_mix.location = (1040, 0)
        l.new(grain_scale.outputs[0], grain_fac)
        l.new(pre_grain, grain_a)
        l.new(grain_source_sock, grain_b)
        grain_out_sock = grain_res
    except Exception:
        grain_out_sock = pre_grain

    # 7b. CCTV / low-bitrate compression (macro-blocking + shadow banding)
    comp_pix = n.new("CompositorNodePixelate")
    comp_pix.name = "BR_CompPixelate"
    comp_pix.location = (1100, -420)
    compat.safe_set_param(comp_pix, "pixel_size", ["Size"], 8)
    l.new(grain_out_sock, comp_pix.inputs[0])

    comp_block, comp_bfac, comp_ba, comp_bb, comp_block_out = compat.create_color_mix_node(ng, "MIX", clamp=False)
    comp_block.name = "BR_CompBlockMix"
    comp_block.location = (1260, -300)
    comp_bfac.default_value = 0.0
    l.new(grain_out_sock, comp_ba)
    l.new(comp_pix.outputs[0], comp_bb)

    comp_post = n.new("CompositorNodePosterize")
    comp_post.name = "BR_CompPosterize"
    comp_post.location = (1260, -520)
    compat.safe_set_param(comp_post, None, ["Steps"], 24.0)
    l.new(comp_block_out, comp_post.inputs[0])

    comp_band, comp_nfac, comp_na, comp_nb, comp_out = compat.create_color_mix_node(ng, "MIX", clamp=False)
    comp_band.name = "BR_CompBandMix"
    comp_band.location = (1420, -300)
    comp_nfac.default_value = 0.0
    l.new(comp_block_out, comp_na)
    l.new(comp_post.outputs[0], comp_nb)
    grain_out_sock = comp_out

    # 8. Master Wet/Dry Realism Strength Mix
    master_mix, master_fac, master_a, master_b, master_out = compat.create_color_mix_node(ng, "MIX", clamp=False)
    master_mix.name = "BR_MasterMix"
    master_mix.location = (1150, 0)
    master_fac.default_value = 1.0
    l.new(g_in.outputs[0], master_a)
    l.new(grain_out_sock, master_b)

    # 9. Before / After split compare (left = raw render, right = bRender optics)
    cmp_mask = n.new("CompositorNodeBoxMask")
    cmp_mask.name = "BR_CompareMask"
    cmp_mask.location = (1150, -300)

    cmp_amt = compat.create_math_node(ng, "MULTIPLY", clamp=True)
    cmp_amt.name = "BR_CompareAmount"
    cmp_amt.location = (1300, -300)
    cmp_amt.inputs[1].default_value = 0.0
    l.new(cmp_mask.outputs[0], cmp_amt.inputs[0])

    cmp_mix, cmp_fac, cmp_a, cmp_b, cmp_out = compat.create_color_mix_node(ng, "MIX", clamp=False)
    cmp_mix.name = "BR_CompareMix"
    cmp_mix.location = (1400, 0)
    l.new(cmp_amt.outputs[0], cmp_fac)
    l.new(master_out, cmp_a)
    l.new(g_in.outputs[0], cmp_b)
    _set_compare_split(cmp_mask, 0.5)

    g_out.location = (1600, 0)
    l.new(cmp_out, g_out.inputs[0])


def _set_compare_split(mask_node, split: float) -> None:
    """Box mask covering the left `split` fraction of the frame (works for 4.x props and 5.x sockets)."""
    split = max(0.0, min(1.0, split))
    cx = split * 0.5
    width = max(1e-4, split)
    compat.set_mask_shape(mask_node, center=(cx, 0.5), size=(width, 2.0))


def _needs_rebuild(ng: bpy.types.NodeTree) -> bool:
    if any(name not in ng.nodes for name in ("BR_MasterMix", "BR_LoFiMix", "BR_CompareMix", "BR_IRMix", "BR_CompBandMix")):
        return True
    hal = ng.nodes.get("BR_HalationGlare")
    if hal is not None and "Glare" in hal.outputs and not hal.outputs["Glare"].is_linked:
        return True
    lofi = ng.nodes.get("BR_LoFiSharp")
    if lofi is not None and not compat.filter_image_socket(lofi).is_linked:
        return True
    return False


def ensure_optics_chain(scene: bpy.types.Scene, context=None, viewport_mode: str | None = "CAMERA") -> bpy.types.Node:
    """Attach the non-destructive `Brender_Optics` nodegroup into the scene compositor."""
    tree, is_v5 = compat.get_or_create_compositor_tree(scene)
    rl, out_node = compat.ensure_compositor_io_nodes(tree, is_v5)

    ng = bpy.data.node_groups.get(OPTICS_GROUP_NAME)
    if ng is None or ng.bl_idname != "CompositorNodeTree":
        ng = bpy.data.node_groups.new(OPTICS_GROUP_NAME, "CompositorNodeTree")
        _rebuild_optics_nodegroup(ng)
    elif _needs_rebuild(ng):
        _rebuild_optics_nodegroup(ng)

    stage = tree.nodes.get(OPTICS_NODE_NAME)
    if stage is None or stage.type != "GROUP":
        stage = tree.nodes.new("CompositorNodeGroup")
        stage.name = OPTICS_NODE_NAME
        stage.label = "Brender Optics"
        stage.node_tree = ng
        stage.location = (0, 0)
    else:
        stage.node_tree = ng

    # Splice cleanly between existing upstream node and output (non-destructive!)
    out_img_in = out_node.inputs[0]
    if not stage.inputs[0].is_linked:
        upstream_sock = None
        if out_img_in.is_linked:
            from_node = out_img_in.links[0].from_node
            if from_node != stage:
                upstream_sock = out_img_in.links[0].from_socket
        if upstream_sock is None:
            upstream_sock = rl.outputs["Image"] if "Image" in rl.outputs else rl.outputs[0]
        tree.links.new(upstream_sock, stage.inputs[0])

    # Route stage output to Composite / GroupOutput
    # Already feeding the output (directly or through the style stage) -> keep the chain intact
    if not stage.outputs[0].is_linked:
        tree.links.new(stage.outputs[0], out_img_in)

    if context is not None and viewport_mode is not None:
        compat.enable_viewport_compositor(context, viewport_mode)
    return stage


def _set_mute(nodes, name: str, muted: bool) -> None:
    nd = nodes.get(name)
    if nd is not None:
        nd.mute = bool(muted)


def sync_optics_from_props(scene: bpy.types.Scene, props, context=None) -> None:
    """Push Brender UI sliders live into the `Brender_Optics` node group."""
    vp_mode = getattr(props, "viewport_compositor", "CAMERA")
    if not bool(getattr(props, "optics_enabled", True)) and getattr(props, "render_style", "PHOTOREAL") == "PHOTOREAL":
        vp_mode = "DISABLED"
    stage = ensure_optics_chain(scene, context=context, viewport_mode=vp_mode)
    from . import exposure

    if exposure.in_osd_mode(scene):
        exposure.ensure_node(scene)
    # Toon style replaces the photographic optics entirely
    stage.mute = not bool(getattr(props, "optics_enabled", True)) or getattr(props, "render_style", "PHOTOREAL") == "TOON"
    ng = stage.node_tree
    if ng is None:
        return
    nodes = ng.nodes
    tier = getattr(props, "quality_tier", "PRODUCTION")
    glare_q = ["High", "HIGH", "Medium", "MEDIUM"] if tier == "CINEMA_ULTRA" else ["Medium", "MEDIUM", "High", "HIGH"]

    # 1. Lens distortion & chromatic aberration (subtle at low values, authentic wide-angle dashcam at 0.5-0.8!)
    dist_val = float(getattr(props, "opt_distortion", 0.08)) * 0.11
    ca_val = float(getattr(props, "opt_ca", 0.10)) * 0.032
    lens = nodes.get("BR_LensDist")
    if lens is not None:
        compat.safe_set_param(lens, "distort", ["Distortion", "Distort"], dist_val)
        compat.safe_set_param(lens, "dispersion", ["Dispersion"], ca_val)
        lens.mute = abs(dist_val) < 1e-5 and ca_val < 1e-5

    # 2. Radial Optical Lens MTF Falloff (sharp center -> gentle corner softness)
    soft_val = float(getattr(props, "opt_softness", 0.12))
    soft_amt = nodes.get("BR_SoftAmount")
    if soft_amt is not None:
        soft_amt.inputs[1].default_value = soft_val * 0.55
    _set_mute(nodes, "BR_SoftBlur", soft_val < 1e-4)
    _set_mute(nodes, "BR_EdgeBlur", soft_val < 1e-4)

    # 2b. Ultra-subtle Specular Aperture Diffraction Glints (only on extreme sunlight glints > 8.0)
    hal_in = float(getattr(props, "opt_halation", 0.16))
    mist_in = float(getattr(props, "opt_mist", 0.20))
    star_val = min(0.04, (hal_in + mist_in) * 0.04)
    star_add = nodes.get("BR_StarAdd")
    if star_add is not None:
        star_add.inputs[0].default_value = star_val
    star_glare = nodes.get("BR_StarGlare")
    if star_glare is not None:
        compat.safe_set_node_enum(star_glare, "quality", "Quality", glare_q)
        star_glare.mute = star_val < 1e-4 or tier == "LIGHTWEIGHT"

    # 3. Physical red-orange halation (restrained so whites stay crystal clean)
    hal_add = nodes.get("BR_HalationAdd")
    if hal_add is not None:
        hal_add.inputs[0].default_value = hal_in * 0.30
    hal_glare = nodes.get("BR_HalationGlare")
    if hal_glare is not None:
        compat.safe_set_node_enum(hal_glare, "quality", "Quality", glare_q)
        hal_glare.mute = hal_in < 1e-4

    # 4. Black Pro-Mist bloom (subtle highlight sheen, never muddy haze)
    mist_add = nodes.get("BR_MistAdd")
    if mist_add is not None:
        mist_add.inputs[0].default_value = mist_in * 0.24
    mist_glare = nodes.get("BR_MistGlare")
    if mist_glare is not None:
        compat.safe_set_node_enum(mist_glare, "quality", "Quality", glare_q)
        mist_glare.mute = mist_in < 1e-4

    # 5. Neutral Color-Accurate Sensor Tone Curve (micro-contrast with ZERO artificial sepia/orange cast!)
    grade = nodes.get("BR_ColorGrade")
    if grade is not None:
        c = float(getattr(props, "opt_contrast", 0.18))
        lift = 1.0 - c * 0.045
        gamma = 1.0 + c * 0.012
        gain = 1.0 + c * 0.038
        compat.safe_set_param(grade, "lift", ["Color Lift", "Lift"], (lift, lift, lift))
        compat.safe_set_param(grade, "gamma", ["Color Gamma", "Gamma"], (gamma, gamma, gamma))
        compat.safe_set_param(grade, "gain", ["Color Gain", "Gain"], (gain, gain, gain))

    # 6. Vignette (subtle optical natural falloff, never heavy dark borders)
    vig_val = float(getattr(props, "opt_vignette", 0.12))
    vig_mix = nodes.get("BR_VigMix")
    if vig_mix is not None:
        vig_mix.inputs[0].default_value = vig_val * 0.38
    _set_mute(nodes, "BR_VigBlur", vig_val < 1e-4)

    # 6b. Real Lo-Fi Sensor / Cheap-Camera ISP roughness (0.0 = pristine studio, 0.6-1.0 = dashcam/bodycam)
    lofi_val = max(0.0, min(1.0, float(getattr(props, "opt_lofi_sensor", 0.0))))
    lofi_mix = nodes.get("BR_LoFiMix")
    if lofi_mix is not None:
        lofi_mix.inputs[0].default_value = lofi_val * 0.62
    _set_mute(nodes, "BR_LoFiSoft", lofi_val < 1e-4)
    _set_mute(nodes, "BR_LoFiSharp", lofi_val < 1e-4)

    # 7. Luminance-weighted sensor grain (ultra-fine real CMOS grain, scales strongly for lo-fi/high-ISO!)
    grain_in = float(getattr(props, "opt_grain", 0.08))
    grain_amt = nodes.get("BR_GrainAmount")
    if grain_amt is not None:
        lofi_boost = 1.0 + lofi_val * 0.95
        grain_amt.inputs[1].default_value = min(0.42, grain_in * 0.15 * lofi_boost)
    _set_mute(nodes, "BR_GrainNoise", grain_in < 1e-4)
    _set_mute(nodes, "BR_GrainTex", grain_in < 1e-4)

    grain_noise = nodes.get("BR_GrainNoise")
    if grain_noise is not None:
        gs = max(0.3, float(getattr(props, "opt_grain_size", 1.0)))
        compat.safe_set_param(grain_noise, None, ["Scale"], 680.0 / gs)
    grain_tex = bpy.data.textures.get("Brender_FilmGrain_Tex")
    if grain_tex is not None and hasattr(grain_tex, "noise_scale"):
        gs = max(0.3, float(getattr(props, "opt_grain_size", 1.0)))
        grain_tex.noise_scale = 0.012 * gs

    # 8. Master wet/dry mix
    master_mix = nodes.get("BR_MasterMix")
    if master_mix is not None:
        master_mix.inputs[0].default_value = max(0.0, min(1.0, float(getattr(props, "optics_master", 1.0))))

    # 7b. CCTV IR night mode & compression (only while CCTV effects are enabled)
    cctv_on = bool(getattr(props, "cctv_enabled", False))
    ir_on = bool(cctv_on and getattr(props, "cctv_ir_night", False))
    ir_mix = nodes.get("BR_IRMix")
    if ir_mix is not None:
        ir_mix.inputs[0].default_value = 1.0 if ir_on else 0.0
    _set_mute(nodes, "BR_IRLuma", not ir_on)
    _set_mute(nodes, "BR_IRTint", not ir_on)
    comp = max(0.0, min(1.0, float(getattr(props, "cctv_compression", 0.0)))) if cctv_on else 0.0
    block_mix = nodes.get("BR_CompBlockMix")
    if block_mix is not None:
        block_mix.inputs[0].default_value = comp * 0.14  # subtle: strong blocking turns lights into mosaics
    band_mix = nodes.get("BR_CompBandMix")
    if band_mix is not None:
        band_mix.inputs[0].default_value = comp * 0.6
    comp_pix = nodes.get("BR_CompPixelate")
    if comp_pix is not None:
        res_scale = scene.render.resolution_y * scene.render.resolution_percentage / 100.0 / 1080.0
        compat.safe_set_param(comp_pix, "pixel_size", ["Size"], max(2, int(round(5 * res_scale))))
        comp_pix.mute = comp < 1e-4
    _set_mute(nodes, "BR_CompPosterize", comp < 1e-4)

    # 9. Before / After compare split
    cmp_amt = nodes.get("BR_CompareAmount")
    if cmp_amt is not None:
        cmp_amt.inputs[1].default_value = 1.0 if getattr(props, "compare_enabled", False) else 0.0
    cmp_mask = nodes.get("BR_CompareMask")
    if cmp_mask is not None:
        _set_compare_split(cmp_mask, float(getattr(props, "compare_split", 0.5)))


def rebuild_optics_fresh(scene: bpy.types.Scene, props, context=None) -> None:
    ng = bpy.data.node_groups.get(OPTICS_GROUP_NAME)
    if ng is not None:
        _rebuild_optics_nodegroup(ng)
    sync_optics_from_props(scene, props, context=context)
