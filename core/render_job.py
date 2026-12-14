"""bRender render-job protocol (`brender-job`, version 1).

Embeds everything a render server needs into the .blend itself, so uploading one file is enough:
which scene / cameras / frames to render, engine and quality settings, output format, the full
bRender look, requirements and an asset report.

Storage
    The manifest is minified ASCII JSON wrapped in a self-describing frame and stored as the scene
    custom property ``brender_job``::

        BRJOB1:<len 8 hex>:<sha256 64 hex>:<json>:BRJOBEND

    IDProperty strings are written to the .blend as one contiguous byte run, so a server can find
    the frame by scanning the file bytes — no Blender needed (decompress first when the .blend was
    saved with compression; see docs/render-job-protocol.md and docs/brender_job_reader.py).

Worker side
    ``blender -b job.blend --python-expr "import <pkg>.core.render_job as j; j.run_cli()" -- --task 0 --out DIR``
    applies the job to the scene (``apply_job``) and renders the requested task / frame chunk.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone

import bpy

from . import compat

PROTOCOL = "brender-job"
VERSION = 1
PROP_KEY = "brender_job"
FRAME_HEAD = "BRJOB1"
FRAME_TAIL = "BRJOBEND"
_SKIP_IMAGE_TYPES = {"RENDER_RESULT", "COMPOSITING", "VIEWER"}
_ESSENTIALS_BASENAMES = {
    "geometry_nodes_essentials.blend",
    "smooth_by_angle.blend",
    "procedural_hair_node_assets.blend",
    "compositing_nodes_essentials.blend",
    "shader_nodes_essentials.blend",
}
_RENDER_DATA_COLLS = (
    "objects",
    "meshes",
    "materials",
    "node_groups",
    "collections",
    "worlds",
    "lights",
    "cameras",
    "images",
    "actions",
    "armatures",
    "curves",
    "fonts",
    "sounds",
    "volumes",
)


# ---------------------------------------------------------------------------
# Framing
# ---------------------------------------------------------------------------
def encode_frame(manifest: dict) -> str:
    body = json.dumps(manifest, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    raw = body.encode("ascii")
    return f"{FRAME_HEAD}:{len(raw):08x}:{hashlib.sha256(raw).hexdigest()}:{body}:{FRAME_TAIL}"


def decode_frame(text: str) -> dict:
    head, length_hex, digest, rest = text.split(":", 3)
    if head != FRAME_HEAD:
        raise ValueError("not a brender-job frame")
    length = int(length_hex, 16)
    body = rest[:length]
    if rest[length:] != ":" + FRAME_TAIL:
        raise ValueError("frame length mismatch")
    if hashlib.sha256(body.encode("ascii")).hexdigest() != digest:
        raise ValueError("frame checksum mismatch")
    return json.loads(body)


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------
def addon_version() -> str:
    try:
        from .. import bl_info

        return ".".join(str(v) for v in bl_info["version"])
    except Exception:
        return "0.0.0"


def blender_version() -> str:
    return ".".join(str(v) for v in bpy.app.version[:3])


# ---------------------------------------------------------------------------
# Asset pre-flight
# ---------------------------------------------------------------------------
def _abs(path: str, lib=None) -> str:
    return os.path.normpath(bpy.path.abspath(path, library=lib)) if path else ""


def _strip_blend_suffix(name: str) -> str:
    """'geometry_nodes_essentials.blend.001' -> 'geometry_nodes_essentials.blend'."""
    return re.sub(r"\.\d{3,}$", "", (name or "").lower())


def _is_builtin_essentials_library(lib) -> bool:
    """True for Blender's built-in Essentials asset libraries (Smooth by Angle, Hair, Brushes, etc.)."""
    fp = (getattr(lib, "filepath", "") or "").replace("\\", "/").lower()
    if "/datafiles/assets/" in fp:
        return True
    base = _strip_blend_suffix(os.path.basename(fp) or getattr(lib, "name", ""))
    if base in _ESSENTIALS_BASENAMES:
        return True
    if base.startswith("essentials_brushes-") and base.endswith(".blend"):
        return True
    return base.endswith("_essentials.blend")


def _find_builtin_asset_blends() -> list[str]:
    roots = []
    for scope in ("LOCAL", "SYSTEM"):
        try:
            r = bpy.utils.resource_path(scope)
            if r:
                d = os.path.join(r, "datafiles", "assets")
                if os.path.isdir(d) and d not in roots:
                    roots.append(d)
        except Exception:
            pass
    found = []
    for root in roots:
        for dirpath, _dirs, files in os.walk(root):
            for fname in sorted(files):
                low = fname.lower()
                if low.endswith(".blend") and not low.startswith("essentials_brushes-"):
                    found.append(os.path.join(dirpath, fname))
    return found


def _load_local_builtin_node_group(name: str):
    """Append a local copy of a built-in Essentials node group (e.g. 'Smooth by Angle') if available."""
    for blend_path in _find_builtin_asset_blends():
        try:
            with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
                if name in data_from.node_groups:
                    data_to.node_groups = [name]
                else:
                    continue
            if data_to.node_groups:
                return data_to.node_groups[0]
        except Exception:
            continue
    return None


def _builtin_has_node_group(name: str) -> bool:
    for blend_path in _find_builtin_asset_blends():
        try:
            with bpy.data.libraries.load(blend_path, link=False) as (data_from, _data_to):
                if name in data_from.node_groups:
                    return True
        except Exception:
            continue
    return False


def _library_used_ids(lib) -> list[tuple[str, object]]:
    used = []
    for coll_name in _RENDER_DATA_COLLS:
        coll = getattr(bpy.data, coll_name, None)
        if coll is None:
            continue
        for idb in coll:
            if idb.library == lib and idb.users > 0:
                used.append((coll_name, idb))
    return used


def _essentials_can_be_localized(lib) -> bool:
    """True when all active datablocks from this Essentials library can be embedded locally in job.blend."""
    used = _library_used_ids(lib)
    if not used:
        return True
    for coll_name, idb in used:
        if coll_name != "node_groups":
            return False
        if getattr(idb, "is_missing", False) and not _builtin_has_node_group(idb.name):
            return False
    return True


def _iter_local_node_trees(skip_trees: set):
    for ng in bpy.data.node_groups:
        if ng.library is None and ng not in skip_trees:
            yield ng
    for coll in (bpy.data.materials, bpy.data.worlds, bpy.data.lights):
        for item in coll:
            nt = getattr(item, "node_tree", None)
            if item.library is None and nt is not None:
                yield nt
    for sc in bpy.data.scenes:
        if sc.library is not None:
            continue
        for attr in ("node_tree", "compositing_node_group"):
            nt = getattr(sc, attr, None)
            if nt is not None:
                yield nt


def localize_essentials(permanent: bool = False) -> dict:
    """Replace linked Blender Essentials node groups (e.g. Shade Auto Smooth's 'Smooth by Angle')
    with local copies so job.blend has zero OS/version-specific links to geometry_nodes_essentials.blend.

    When `permanent=False`, returns a state dict for `restore_essentials()` so the open file stays unchanged.
    """
    copies: dict[object, object] = {}
    swaps: list[tuple[object, str, object]] = []
    fake_users: list[tuple[object, bool]] = []

    def get_local(ng):
        if ng is None or ng.library is None or not _is_builtin_essentials_library(ng.library):
            return None
        if ng in copies:
            return copies[ng]
        if getattr(ng, "is_missing", False):
            local_ng = _load_local_builtin_node_group(ng.name)
            if local_ng is None:
                return None
        else:
            local_ng = ng.copy()
        copies[ng] = local_ng
        # Recursively localize nested Essentials node groups inside the copy
        for node in getattr(local_ng, "nodes", ()):
            sub = getattr(node, "node_tree", None)
            if sub is not None:
                sub_local = get_local(sub)
                if sub_local is not None:
                    node.node_tree = sub_local
        if ng.use_fake_user:
            fake_users.append((ng, True))
            ng.use_fake_user = False
        return local_ng

    for obj in bpy.data.objects:
        if obj.library is not None:
            continue
        for mod in getattr(obj, "modifiers", ()):
            if mod.type == "NODES" and getattr(mod, "node_group", None) is not None:
                local_ng = get_local(mod.node_group)
                if local_ng is not None:
                    if not permanent:
                        swaps.append((mod, "node_group", mod.node_group))
                    mod.node_group = local_ng

    skip = set(copies.values())
    for nt in list(_iter_local_node_trees(skip)):
        for node in getattr(nt, "nodes", ()):
            sub = getattr(node, "node_tree", None)
            if sub is not None:
                local_ng = get_local(sub)
                if local_ng is not None:
                    if not permanent:
                        swaps.append((node, "node_tree", sub))
                    node.node_tree = local_ng

    return {"copies": list(copies.values()), "swaps": swaps, "fake_users": fake_users}


def restore_essentials(state: dict) -> None:
    """Undo `localize_essentials(permanent=False)` so the user's open file is untouched."""
    for owner, attr, orig in state.get("swaps", ()):
        try:
            setattr(owner, attr, orig)
        except Exception:
            pass
    for ng, orig_fake in state.get("fake_users", ()):
        try:
            ng.use_fake_user = orig_fake
        except Exception:
            pass
    for local_ng in state.get("copies", ()):
        try:
            bpy.data.node_groups.remove(local_ng)
        except Exception:
            pass


def _library_file_exists(lib) -> bool:
    # is_archive: 素材ライブラリの「パック」で取り込んだもの（Blender 5.x）。中身はこのファイル内にある
    return (
        lib.packed_file is not None
        or getattr(lib, "is_archive", False)
        or os.path.isfile(_abs(lib.filepath))
    )


def libraries_to_embed() -> list:
    """他の .blend からリンクした素材（アセットブラウザの「リンク」など）のうち、ジョブ用ファイルに取り込めるもの。"""
    libs = []
    for lib in bpy.data.libraries:
        if not _library_used_ids(lib):
            continue
        if _is_builtin_essentials_library(lib) and _essentials_can_be_localized(lib):
            continue
        if _library_file_exists(lib):
            libs.append(lib)
    return libs


def check_assets(embed_links: bool = True) -> dict:
    """Report everything that would be missing on a render server.

    embed_links: リンク先の .blend が手元にあれば save_job_copy() が取り込むので、問題として数えない。"""
    unpacked, missing = [], []
    for img in bpy.data.images:
        if img.type in _SKIP_IMAGE_TYPES or img.source not in {"FILE", "SEQUENCE", "MOVIE", "TILED"}:
            continue
        if img.packed_file is not None or img.packed_files:
            continue
        path = _abs(img.filepath, img.library)
        (unpacked if os.path.exists(path) else missing).append(img.name)
    fonts = [f.name for f in bpy.data.fonts if f.filepath != "<builtin>" and f.packed_file is None]
    sounds = [s.name for s in bpy.data.sounds if s.packed_file is None]
    libraries = []
    for lib in bpy.data.libraries:
        if lib.packed_file is not None and not embed_links:
            continue
        if not _library_used_ids(lib):
            continue  # orphan / brush-only library: Blender won't need it on the server
        if _is_builtin_essentials_library(lib) and _essentials_can_be_localized(lib):
            continue  # automatically embedded locally into job.blend by save_job_copy()
        if embed_links and _library_file_exists(lib):
            continue  # save_job_copy() がジョブ用ファイルに取り込む
        libraries.append(lib.name)
    caches = [c.name for c in bpy.data.cache_files]
    volumes = [v.name for v in bpy.data.volumes if v.packed_file is None]
    disk_caches = []
    for obj in bpy.data.objects:
        for mod in getattr(obj, "modifiers", []):
            if mod.type == "FLUID" and getattr(mod, "fluid_type", "") == "DOMAIN":
                disk_caches.append(f"{obj.name}:{mod.name}")
    return {
        "unpacked_images": sorted(unpacked),
        "missing_images": sorted(missing),
        "unpacked_fonts": sorted(fonts),
        "unpacked_sounds": sorted(sounds),
        "linked_libraries": sorted(libraries),
        "cache_files": sorted(caches),
        "unpacked_volumes": sorted(volumes),
        "disk_caches": sorted(disk_caches),
    }


def blocking_issues(report: dict, tasks: list) -> list[str]:
    """Problems that would make the server render wrong / fail (empty list = OK)."""
    issues = []
    if report["missing_images"]:
        issues.append(f"missing images: {', '.join(report['missing_images'][:5])}")
    for key in ("linked_libraries", "cache_files", "unpacked_volumes", "disk_caches"):
        if report[key]:
            issues.append(f"{key.replace('_', ' ')}: {', '.join(report[key][:5])}")
    if not tasks:
        issues.append("no render task (no camera)")
    return issues


def pack_resources() -> list:
    """Pack external images / fonts / sounds. Returns the items packed so they can be restored."""
    packed = []
    for img in bpy.data.images:
        if img.type in _SKIP_IMAGE_TYPES or img.source not in {"FILE", "TILED"} or img.library is not None:
            continue
        if img.packed_file is None and os.path.exists(_abs(img.filepath)):
            try:
                img.pack()
                packed.append(img)
            except RuntimeError:
                pass
    for coll in (bpy.data.fonts, bpy.data.sounds):
        for item in coll:
            if getattr(item, "filepath", "<builtin>") == "<builtin>" or item.packed_file is not None:
                continue
            if os.path.exists(_abs(item.filepath)):
                try:
                    item.pack()
                    packed.append(item)
                except RuntimeError:
                    pass
    return packed


def restore_packing(items: list) -> None:
    """Undo `pack_resources` on the open file without touching the original files on disk."""
    for item in items:
        try:
            item.unpack(method="USE_ORIGINAL")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------
def _json_value(v):
    if isinstance(v, float):
        return round(v, 6)  # drop float32 noise (0.6499999761 -> 0.65)
    if isinstance(v, (str, int, bool)) or v is None:
        return v
    try:
        return [_json_value(x) for x in v]
    except TypeError:
        return str(v)


def brender_snapshot(props) -> dict:
    from .presets import EXPORTABLE_PROPS

    return {k: _json_value(getattr(props, k)) for k in EXPORTABLE_PROPS if hasattr(props, k)}


def collect_tasks(scene, props) -> list[dict]:
    frames = [scene.frame_start, scene.frame_end, scene.frame_step]
    tasks = []
    if props.job_source == "QUEUE":
        for it in props.queue:
            if it.enabled and it.camera is not None:
                tasks.append(_task(len(tasks), it.camera.name, "animation" if it.mode == "VIDEO" else "still", scene, frames))
    elif scene.camera is not None:
        tasks.append(_task(0, scene.camera.name, props.job_type.lower(), scene, frames))
    return tasks


def _task(i, cam_name, kind, scene, frames):
    t = {"id": f"t{i + 1}", "camera": cam_name, "type": kind}
    if kind == "still":
        t["frame"] = scene.frame_current
    else:
        t["frames"] = list(frames)
    return t


# サーバーでの画質。ノイズ除去を前提に、サンプル数とノイズの許容値を抑えて速く仕上げる。
SERVER_QUALITY = {
    "STANDARD": {"samples": 128, "adaptive_threshold": 0.02, "caustics": False},
    "FAST": {"samples": 64, "adaptive_threshold": 0.05, "caustics": False},
}
# 目安の計算用（実測：T4 で 1920x1080・256spp・コースティクス・モーションブラーの重いシーンが約 180 秒/フレーム）
_SECONDS_PER_UNIT = {"T4": 0.174, "RTX 4090": 0.025}


def server_render_settings(scene, props) -> dict:
    """サーバーで使うサンプル数・ノイズの許容値・コースティクス（Cycles のとき）。"""
    if scene.render.engine != "CYCLES":
        return {}
    c = scene.cycles
    current = {
        "samples": int(c.samples),
        "adaptive_threshold": round(float(getattr(c, "adaptive_threshold", 0.01) or 0.01), 4),
        "caustics": bool(getattr(c, "caustics_reflective", False) or getattr(c, "caustics_refractive", False)),
    }
    quality = SERVER_QUALITY.get(getattr(props, "job_quality", "STANDARD"))
    if quality is None:
        return current
    return {
        "samples": min(current["samples"], quality["samples"]),
        "adaptive_threshold": max(current["adaptive_threshold"], quality["adaptive_threshold"]),
        "caustics": current["caustics"] and quality["caustics"],
    }


def estimate_job(scene, props) -> dict | None:
    """おおよその所要時間（シーンの重さで大きく変わる目安）。"""
    if scene.render.engine != "CYCLES":
        return None
    tasks = collect_tasks(scene, props)
    frames = sum(
        (t["frames"][1] - t["frames"][0]) // max(1, t["frames"][2]) + 1 if t["type"] == "animation" else 1 for t in tasks
    )
    if not frames:
        return None
    r = scene.render
    megapixels = r.resolution_x * r.resolution_y * (r.resolution_percentage / 100) ** 2 / 1_000_000
    settings = server_render_settings(scene, props)
    unit = megapixels * settings["samples"] * (1.5 if r.use_motion_blur else 1.0) * (1.3 if settings["caustics"] else 1.0)
    # ノイズの許容値が緩いほど早く打ち切られる（0.01 を基準に、緩いほど短くなる）
    unit *= min(1.0, (0.01 / max(0.001, settings["adaptive_threshold"])) ** 0.5)
    t4 = frames * unit * _SECONDS_PER_UNIT["T4"] / 60
    fast = frames * unit * _SECONDS_PER_UNIT["RTX 4090"] / 60

    def fmt(minutes: float, ja: bool) -> str:
        if minutes >= 90:
            return f"約 {minutes / 60:.1f} 時間" if ja else f"~{minutes / 60:.1f} h"
        return f"約 {max(1, round(minutes))} 分" if ja else f"~{max(1, round(minutes))} min"

    return {
        "minutes_t4": t4,
        "minutes_fast": fast,
        "heavy": t4 > 120,
        "label_ja": f"目安: {fmt(fast, True)} (速い GPU) / {fmt(t4, True)} (T4)・{frames} フレーム・{settings['samples']} spp",
        "label_en": f"Estimate: {fmt(fast, False)} (fast GPU) / {fmt(t4, False)} (T4), {frames} frames, {settings['samples']} spp",
    }


def build_manifest(scene, props, asset_report: dict | None = None, packed: bool = False) -> dict:
    r = scene.render
    engine = r.engine
    tasks = collect_tasks(scene, props)
    samples = None
    cycles_settings = server_render_settings(scene, props)
    if engine == "CYCLES":
        samples = cycles_settings["samples"]
    elif hasattr(scene, "eevee"):
        samples = int(getattr(scene.eevee, "taa_render_samples", 0))
    frames_total = sum(
        (t["frames"][1] - t["frames"][0]) // max(1, t["frames"][2]) + 1 if t["type"] == "animation" else 1
        for t in tasks
    )
    report = asset_report or check_assets()
    vfmt = props.video_format
    output = {
        "image_format": "PNG",
        "color_depth": "16" if vfmt == "PNG_SEQ" else "8",
        "name_template": props.output_name,
        "auto_version": bool(props.output_auto_version),
        "video": None if vfmt == "PNG_SEQ" else {
            "preset": vfmt,
            "container": "mov" if vfmt == "PRORES_HQ" else "mp4",
            "codec": "prores_hq" if vfmt == "PRORES_HQ" else "h264",
        },
    }
    return {
        "protocol": PROTOCOL,
        "version": VERSION,
        "job": {
            "id": str(uuid.uuid4()),
            "name": props.job_name.strip() or bpy.path.display_name_from_filepath(bpy.data.filepath) or scene.name,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "client": {"brender": addon_version(), "blender": blender_version()},
        },
        "scene": scene.name,
        "tasks": tasks,
        "render": {
            "engine": engine,
            "device": "GPU" if props.job_require_gpu else "ANY",
            "samples": samples,
            "resolution": [r.resolution_x, r.resolution_y, r.resolution_percentage],
            "fps": r.fps / (r.fps_base or 1.0),
            "denoise": bool(getattr(scene.cycles, "use_denoising", False)) if engine == "CYCLES" else None,
            "motion_blur": bool(r.use_motion_blur),
            "film_transparent": bool(r.film_transparent),
            # Cycles のとき：サーバーでの画質（追加項目。古い作業マシンは無視する）
            "quality": getattr(props, "job_quality", "STANDARD") if engine == "CYCLES" else None,
            "adaptive_threshold": cycles_settings.get("adaptive_threshold"),
            "caustics": cycles_settings.get("caustics"),
        },
        "output": output,
        "brender": brender_snapshot(props),
        "requirements": {
            "blender_min": ".".join(str(v) for v in bpy.app.version[:2]),
            "brender_min": addon_version(),
            "gpu": bool(props.job_require_gpu),
            "vram_gb": int(props.job_vram_gb),
        },
        "assets": {"packed": bool(packed), **report},
        "stats": {"frames_total": frames_total, "objects": len(scene.objects)},
    }


# ---------------------------------------------------------------------------
# Embed / read inside Blender
# ---------------------------------------------------------------------------
def embed(scene, manifest: dict) -> str:
    frame = encode_frame(manifest)
    scene[PROP_KEY] = frame
    return frame


def remove(scene) -> bool:
    if PROP_KEY in scene:
        del scene[PROP_KEY]
        return True
    return False


def read_from_file_data() -> tuple[bpy.types.Scene, dict] | tuple[None, None]:
    for sc in bpy.data.scenes:
        text = sc.get(PROP_KEY)
        if isinstance(text, str) and text.startswith(FRAME_HEAD):
            return sc, decode_frame(text)
    return None, None


def save_job_copy(context, filepath: str) -> dict:
    """Pre-flight, pack, localize built-in Essentials assets, embed and save a *copy* for the render server.

    The open file is left as it was (packing & localization are undone, the job property removed)."""
    scene = context.scene
    props = scene.brender
    pack = bool(props.job_pack)
    compress = bool(props.job_compress)
    packed_items = pack_resources() if pack else []
    essentials_state = localize_essentials(permanent=False)
    try:
        embed_links = bool(libraries_to_embed())
        manifest = build_manifest(scene, props, check_assets(embed_links=True), packed=pack)
        embed(scene, manifest)
        bpy.ops.wm.save_as_mainfile(filepath=filepath, copy=True, compress=compress, relative_remap=True)
        if embed_links and not _embed_linked_data(filepath, pack=pack, compress=compress):
            # 取り込めなかったときは、リンクのまま保存し直し、足りない素材として正直に記録する
            manifest = build_manifest(scene, props, check_assets(embed_links=False), packed=pack)
            embed(scene, manifest)
            bpy.ops.wm.save_as_mainfile(filepath=filepath, copy=True, compress=compress, relative_remap=True)
    finally:
        remove(scene)
        restore_essentials(essentials_state)
        restore_packing(packed_items)
    return manifest


# 保存したジョブ用ファイルを別の Blender（バックグラウンド）で開き、リンクした素材をファイル内に取り込んで同梱する。
# 開いているファイルは変えない。リンク先の画像のパスは、取り込むときに Blender がこのファイル基準に直す。
_EMBED_SCRIPT = r"""
import bpy, json, sys
args = sys.argv[sys.argv.index("--") + 1:]
path, pack, compress = args[0], args[1] == "1", args[2] == "1"
skip = {"libraries", "window_managers", "workspaces", "screens"}


def linked():
    found = []
    for name in dir(bpy.data):
        coll = getattr(bpy.data, name, None)
        if name not in skip and isinstance(coll, bpy.types.bpy_prop_collection):
            found += [idb for idb in coll if getattr(idb, "library", None) is not None and getattr(idb, "users", 0) > 0]
    return found


try:
    bpy.ops.object.make_local(type="ALL")
except Exception:
    pass
for _ in range(5):  # 取り込んだ ID がほかのリンクした ID から使われていると、まだ残ることがある
    rest = linked()
    if not rest:
        break
    for idb in rest:
        try:
            idb.make_local()
        except Exception:
            pass
if pack:
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
left = sorted({idb.library.name for idb in linked()})
bpy.ops.wm.save_as_mainfile(filepath=path, compress=compress, relative_remap=True)
print("BRENDER_EMBED " + json.dumps({"left": left}))
"""


def _embed_linked_data(filepath: str, *, pack: bool, compress: bool) -> bool:
    import subprocess

    cmd = [
        bpy.app.binary_path, "-b", "--factory-startup", "--disable-autoexec", filepath,
        "--python-expr", _EMBED_SCRIPT, "--", filepath, "1" if pack else "0", "1" if compress else "0",
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=1800, creationflags=flags)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"bRender: could not embed linked data: {type(exc).__name__}")
        return False
    match = re.search(r"^BRENDER_EMBED (\{.*\})$", result.stdout or "", re.MULTILINE)
    if result.returncode != 0 or match is None:
        print(f"bRender: could not embed linked data (exit {result.returncode})")
        return False
    left = json.loads(match.group(1)).get("left") or []
    if left:
        print(f"bRender: linked data left in the job file: {', '.join(left[:5])}")
    return not left


# ---------------------------------------------------------------------------
# Server / worker side (runs inside Blender with bRender installed)
# ---------------------------------------------------------------------------
def apply_job(manifest: dict, task_index: int = 0) -> bpy.types.Scene:
    """Configure the file for one task of the job. Returns the scene to render."""
    if manifest.get("protocol") != PROTOCOL or int(manifest.get("version", 0)) > VERSION:
        raise ValueError("unsupported job protocol / version")
    # Repair any broken/cross-version built-in Essentials links (e.g. Shade Auto Smooth from older job files)
    localize_essentials(permanent=True)
    scene = bpy.data.scenes.get(manifest["scene"]) or bpy.context.scene
    if bpy.context.window is not None:
        bpy.context.window.scene = scene
    task = manifest["tasks"][task_index]

    # bRender look first (it may change engine / resolution through its own callbacks)
    props = scene.brender
    for key, val in manifest.get("brender", {}).items():
        if hasattr(props, key):
            try:
                setattr(props, key, val)
            except Exception:
                pass

    cam = bpy.data.objects.get(task["camera"])
    if cam is not None:
        scene.camera = cam
    rnd = manifest["render"]
    r = scene.render
    r.engine = rnd["engine"]
    r.resolution_x, r.resolution_y, r.resolution_percentage = rnd["resolution"]
    if rnd.get("samples") is not None:
        if rnd["engine"] == "CYCLES":
            scene.cycles.samples = rnd["samples"]
        elif hasattr(scene, "eevee"):
            scene.eevee.taa_render_samples = rnd["samples"]
    if rnd["engine"] == "CYCLES" and rnd.get("denoise") is not None:
        scene.cycles.use_denoising = rnd["denoise"]
    if rnd["engine"] == "CYCLES":
        c = scene.cycles
        if rnd.get("adaptive_threshold") is not None:
            c.use_adaptive_sampling = True
            c.adaptive_threshold = float(rnd["adaptive_threshold"])
        if rnd.get("caustics") is False:
            if hasattr(c, "caustics_reflective"):
                c.caustics_reflective = False
            if hasattr(c, "caustics_refractive"):
                c.caustics_refractive = False
    if task["type"] == "still":
        scene.frame_set(task["frame"])
    else:
        scene.frame_start, scene.frame_end, scene.frame_step = task["frames"]
    img = r.image_settings
    # The saved .blend may still be set to video (FFmpeg) output; on Blender 5.0+ the
    # media type must switch to IMAGE before an image file format can be assigned.
    image_format = manifest["output"].get("image_format", "PNG")
    if compat.set_file_format(img, [image_format]) != image_format:
        raise RuntimeError(f"cannot set output image format {image_format!r}")
    img.color_depth = manifest["output"].get("color_depth", "8")
    r.use_overwrite = False
    r.use_placeholder = True
    return scene


def run_cli() -> None:
    """Worker entry point. Args after `--`:
    --task N (default 0)  --out DIR (required)  [--frames START-END]  [--gpu OPTIX|CUDA|HIP|METAL|ONEAPI]"""
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    def opt(name, default=None):
        return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default

    _, manifest = read_from_file_data()
    if manifest is None:
        raise SystemExit("no brender-job manifest in this file")
    task_index = int(opt("--task", 0))
    scene = apply_job(manifest, task_index)
    task = manifest["tasks"][task_index]
    out_dir = opt("--out")
    if not out_dir:
        raise SystemExit("--out is required")
    os.makedirs(out_dir, exist_ok=True)
    gpu = opt("--gpu")
    if gpu and scene.render.engine == "CYCLES":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = gpu
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == gpu
        scene.cycles.device = "GPU"
    # カメラ名の「#」は Blender がフレーム番号に置き換え、「'」「/」などはファイル名やログの読み取りを壊すので、使える文字だけにする
    camera = re.sub(r"[^\w.-]+", "_", task["camera"]).strip("._") or "camera"
    base = os.path.join(out_dir, f"{task['id']}_{camera}")
    if task["type"] == "still":
        scene.render.filepath = base + ".png"
        bpy.ops.render.render(write_still=True)
    else:
        rng = opt("--frames")
        if rng:
            a, b = (int(x) for x in rng.split("-"))
            scene.frame_start, scene.frame_end = a, b
        scene.render.filepath = base + "_####"
        bpy.ops.render.render(animation=True)
