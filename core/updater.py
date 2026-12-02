"""Self-updater and Blender extension repository helper for bRender.

Supports both:
- Built-in update check & one-click (or automatic) install from GitHub Releases / Pages index.
- One-click registration of the static Blender extension repository (`index.json`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bpy

from . import i18n

REPO_SLUG = "tomohir0m/bRender"
REPO_URL = f"https://github.com/{REPO_SLUG}"
EXTENSION_ID = "brender"
EXTENSION_REPO_MODULE = "brender_repo"
EXTENSION_REPO_NAME = "bRender"
EXTENSION_REPO_URL = "https://tomohir0m.github.io/bRender/index.json"
RELEASES_API_URL = f"https://api.github.com/repos/{REPO_SLUG}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{REPO_SLUG}/releases/latest"

_ALLOWED_DOWNLOAD_PREFIXES = (
    f"https://github.com/{REPO_SLUG}/releases/download/",
    "https://tomohir0m.github.io/bRender/",
)
_MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
_HTTP_TIMEOUT_SECONDS = 15
_DOWNLOAD_TIMEOUT_SECONDS = 60
_USER_AGENT = "bRender-Updater/1"
_VERSION_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)\s*$")
_MANIFEST_VER_RE = re.compile(r'(?m)^version\s*=\s*"([^"]+)"')
_MANIFEST_ID_RE = re.compile(r'(?m)^id\s*=\s*"([^"]+)"')


@dataclass
class ReleaseInfo:
    version: str
    download_url: str
    release_url: str = RELEASES_PAGE_URL
    sha256: str = ""
    source: str = ""


@dataclass
class UpdaterState:
    status: str = "idle"  # idle | checking | up_to_date | update_available | installing | updated | error | offline
    current_version: str = ""
    latest: ReleaseInfo | None = None
    updated_version: str = ""
    error_ja: str = ""
    error_en: str = ""
    last_checked_at: float = 0.0
    restart_required: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


_LOCK = threading.Lock()
_STATE = UpdaterState()
_STARTUP_TIMER_ACTIVE = False
_AUTO_INSTALL_TRIGGERED = False


def parse_version(text: str) -> tuple[int, ...]:
    """Parse a semantic version string such as '0.5.4' or 'v0.5.5' into an int tuple."""
    match = _VERSION_RE.match(str(text or ""))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer_version(candidate: str, current: str) -> bool:
    cand = parse_version(candidate)
    curr = parse_version(current)
    if not cand or not curr:
        return False
    width = max(len(cand), len(curr))
    cand_pad = cand + (0,) * (width - len(cand))
    curr_pad = curr + (0,) * (width - len(curr))
    return cand_pad > curr_pad


def get_current_version() -> str:
    """Read the installed extension version from blender_manifest.toml (fallback: bl_info)."""
    manifest_path = Path(__file__).resolve().parent.parent / "blender_manifest.toml"
    try:
        text = manifest_path.read_text(encoding="utf-8")
        match = _MANIFEST_VER_RE.search(text)
        if match:
            return match.group(1).strip()
    except OSError:
        pass
    try:
        from .. import bl_info

        ver = bl_info.get("version")
        if ver:
            return ".".join(str(x) for x in ver)
    except Exception:
        pass
    return "0.0.0"


def get_install_target() -> tuple[str, str]:
    """Return `(repo_module, pkg_id)` for this extension, or `('', '')` if legacy add-on."""
    addon_id = str(i18n.ADDON_ID or "")
    parts = addon_id.split(".")
    if len(parts) >= 3 and parts[0] == "bl_ext":
        return parts[1], parts[2]
    return "", ""


def is_online_access_allowed() -> bool:
    return bool(getattr(bpy.app, "online_access", True))


def is_allowed_download_url(url: str) -> bool:
    text = str(url or "").strip()
    return any(text.startswith(prefix) for prefix in _ALLOWED_DOWNLOAD_PREFIXES)


def get_state_snapshot() -> UpdaterState:
    with _LOCK:
        return UpdaterState(
            status=_STATE.status,
            current_version=_STATE.current_version or get_current_version(),
            latest=_STATE.latest,
            updated_version=_STATE.updated_version,
            error_ja=_STATE.error_ja,
            error_en=_STATE.error_en,
            last_checked_at=_STATE.last_checked_at,
            restart_required=_STATE.restart_required,
        )


def tag_redraw() -> None:
    try:
        wm = bpy.context.window_manager
        if wm is None:
            return
        for win in wm.windows:
            for area in win.screen.areas:
                if area.type in ("VIEW_3D", "PREFERENCES"):
                    area.tag_redraw()
    except Exception:
        pass


_tag_redraw = tag_redraw


def _cache_file_path() -> Path | None:
    try:
        if hasattr(bpy.utils, "extension_path_user") and __package__:
            base = Path(bpy.utils.extension_path_user(__package__, path="", create=True))
            return base / "update_check.json"
    except Exception:
        pass
    try:
        cfg = bpy.utils.user_resource("CONFIG", path="brender", create=True)
        if cfg:
            return Path(cfg) / "update_check.json"
    except Exception:
        pass
    return None


def _read_last_checked() -> float:
    path = _cache_file_path()
    if path is None or not path.exists():
        return 0.0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return float(data.get("last_checked_at") or 0.0)
    except Exception:
        return 0.0


def _write_last_checked(ts: float, latest_version: str = "") -> None:
    path = _cache_file_path()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"last_checked_at": ts, "latest_version": latest_version}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def _fetch_json(url: str, timeout: int = _HTTP_TIMEOUT_SECONDS) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json, application/vnd.github+json",
            "User-Agent": _USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(2 * 1024 * 1024)
    return json.loads(raw.decode("utf-8"))


def parse_pages_index(payload: dict[str, Any], index_url: str = EXTENSION_REPO_URL) -> ReleaseInfo | None:
    """Select the newest compatible `brender` release entry from a Blender extension `index.json`."""
    entries = payload.get("data")
    if not isinstance(entries, list):
        return None
    base_url = index_url.rsplit("/", 1)[0] + "/"
    best: ReleaseInfo | None = None
    for item in entries:
        if not isinstance(item, dict):
            continue
        if item.get("id") != EXTENSION_ID:
            continue
        version = str(item.get("version") or "").strip()
        archive_url = str(item.get("archive_url") or "").strip()
        if not parse_version(version) or not archive_url:
            continue
        if archive_url.startswith("./"):
            archive_url = base_url + archive_url[2:]
        elif archive_url.startswith("/"):
            continue
        if not is_allowed_download_url(archive_url):
            continue
        archive_hash = str(item.get("archive_hash") or "").strip()
        sha256 = archive_hash.split(":", 1)[1].strip().lower() if archive_hash.startswith("sha256:") else ""
        release_url = f"https://github.com/{REPO_SLUG}/releases/tag/v{version}"
        candidate = ReleaseInfo(
            version=version,
            download_url=archive_url,
            release_url=release_url,
            sha256=sha256,
            source="extension_repo",
        )
        if best is None or is_newer_version(candidate.version, best.version):
            best = candidate
    return best


def parse_github_release(payload: dict[str, Any]) -> ReleaseInfo | None:
    """Parse GitHub `/releases/latest` JSON into `ReleaseInfo`."""
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    version = tag.lstrip("vV")
    if not parse_version(version):
        return None
    assets = payload.get("assets") or []
    asset = next(
        (
            a
            for a in assets
            if isinstance(a, dict)
            and str(a.get("name") or "").lower().endswith(".zip")
            and is_allowed_download_url(str(a.get("browser_download_url") or ""))
        ),
        None,
    )
    if asset is None:
        return None
    digest = str(asset.get("digest") or "").strip()
    sha256 = digest.split(":", 1)[1].strip().lower() if digest.startswith("sha256:") else ""
    html_url = str(payload.get("html_url") or RELEASES_PAGE_URL)
    if not html_url.startswith(f"https://github.com/{REPO_SLUG}/"):
        html_url = RELEASES_PAGE_URL
    return ReleaseInfo(
        version=version,
        download_url=str(asset["browser_download_url"]),
        release_url=html_url,
        sha256=sha256,
        source="github_release",
    )


def fetch_latest_release(fetcher=None, *, prefer_fresh: bool = False) -> ReleaseInfo:
    """Fetch the latest bRender release, preferring the static extension index with GitHub Releases fallback."""
    fetch = fetcher or _fetch_json
    errors: list[str] = []

    # 1. Try GitHub Pages static extension index first (no GitHub API rate limits + SHA-256 hash)
    pages_release: ReleaseInfo | None = None
    try:
        pages_release = parse_pages_index(fetch(EXTENSION_REPO_URL))
    except Exception as exc:
        errors.append(f"index:{type(exc).__name__}")

    # 2. Try GitHub Releases API when index is unavailable or when user requested a manual fresh check
    gh_release: ReleaseInfo | None = None
    if pages_release is None or prefer_fresh:
        try:
            gh_release = parse_github_release(fetch(RELEASES_API_URL))
        except Exception as exc:
            errors.append(f"release:{type(exc).__name__}")

    if pages_release is not None and gh_release is not None:
        release = gh_release if is_newer_version(gh_release.version, pages_release.version) else pages_release
    else:
        release = pages_release or gh_release
    if release is None:
        raise RuntimeError(", ".join(errors) if errors else "no_release_found")
    return release


def _check_worker(force: bool, auto_install: bool) -> None:
    current = get_current_version()
    try:
        latest = fetch_latest_release(prefer_fresh=force)
        now = time.time()
        _write_last_checked(now, latest.version)
        newer = is_newer_version(latest.version, current)
        with _LOCK:
            _STATE.current_version = current
            _STATE.latest = latest
            _STATE.last_checked_at = now
            _STATE.error_ja = ""
            _STATE.error_en = ""
            if _STATE.restart_required and _STATE.updated_version and not is_newer_version(latest.version, _STATE.updated_version):
                _STATE.status = "updated"
            elif newer:
                _STATE.status = "update_available"
            else:
                _STATE.status = "up_to_date"

        def _finish_on_main():
            global _AUTO_INSTALL_TRIGGERED
            _tag_redraw()
            if newer and auto_install and not _AUTO_INSTALL_TRIGGERED and not bpy.app.background:
                _AUTO_INSTALL_TRIGGERED = True
                ok, _, _ = start_update_install()
                if ok:
                    _tag_redraw()
            return None

        bpy.app.timers.register(_finish_on_main, first_interval=0.1)
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        with _LOCK:
            _STATE.current_version = current
            _STATE.status = "error" if force else "idle"
            _STATE.error_ja = f"更新の確認に失敗しました ({err})"
            _STATE.error_en = f"Update check failed ({err})"
        bpy.app.timers.register(lambda: (_tag_redraw(), None)[1], first_interval=0.1)


def start_update_check(*, force: bool = False, auto_install: bool = False) -> tuple[bool, str, str]:
    """Start an asynchronous update check in a daemon thread."""
    if bpy.app.background:
        return False, "バックグラウンド実行中は更新確認を行いません", "Update check is skipped in background mode"

    if not is_online_access_allowed():
        with _LOCK:
            _STATE.current_version = get_current_version()
            _STATE.status = "offline"
            _STATE.error_ja = "Blender のオンラインアクセスが無効です"
            _STATE.error_en = "Blender Online Access is disabled"
        _tag_redraw()
        return (
            False,
            "Blender のオンラインアクセスが無効です（プリファレンス → システム → オンラインアクセスを許可）",
            "Blender Online Access is disabled (Preferences > System > Allow Online Access)",
        )

    with _LOCK:
        if _STATE.status in ("checking", "installing"):
            return False, "現在処理中です", "Already running"
        _STATE.current_version = get_current_version()
        _STATE.status = "checking"
        _STATE.error_ja = ""
        _STATE.error_en = ""

    _tag_redraw()
    thread = threading.Thread(
        target=_check_worker,
        args=(force, auto_install),
        name="bRender-UpdateCheck",
        daemon=True,
    )
    thread.start()
    return True, "更新を確認しています…", "Checking for updates..."


def _download_and_validate_zip(release: ReleaseInfo, dest_dir: Path) -> Path:
    """Download the release archive, verify SHA-256 (if provided) and ZIP structure, normalizing paths."""
    if not is_allowed_download_url(release.download_url):
        raise ValueError("Disallowed download URL")

    raw_path = dest_dir / f"bRender_v{release.version}_raw.zip"
    req = urllib.request.Request(release.download_url, headers={"User-Agent": _USER_AGENT})
    hasher = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(req, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as resp, raw_path.open("wb") as out:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > _MAX_ARCHIVE_BYTES:
                raise ValueError("Archive exceeds size limit")
            hasher.update(chunk)
            out.write(chunk)

    if release.sha256 and hasher.hexdigest().lower() != release.sha256.lower():
        raise ValueError("SHA-256 checksum mismatch")

    clean_path = dest_dir / f"bRender_v{release.version}.zip"
    found_manifest = False
    with zipfile.ZipFile(raw_path, "r") as src, zipfile.ZipFile(clean_path, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            name = info.filename.replace("\\", "/").lstrip("/")
            if not name or name.endswith("/"):
                continue
            parts = Path(name).parts
            if ".." in parts:
                raise ValueError("Unsafe path in archive")
            data = src.read(info.filename)
            if name == "blender_manifest.toml":
                manifest_text = data.decode("utf-8", errors="replace")
                id_match = _MANIFEST_ID_RE.search(manifest_text)
                if not id_match or id_match.group(1).strip() != EXTENSION_ID:
                    raise ValueError("Archive manifest ID mismatch")
                found_manifest = True
            dst.writestr(name, data)

    if not found_manifest:
        raise ValueError("blender_manifest.toml not found in archive")
    return clean_path


def _find_extension_repo(module_name: str):
    try:
        for repo in bpy.context.preferences.extensions.repos:
            if repo.module == module_name:
                return repo
    except Exception:
        pass
    return None


def is_extension_repo_registered() -> bool:
    """Return True if the static bRender Blender extension repository is already configured."""
    try:
        for repo in bpy.context.preferences.extensions.repos:
            if repo.remote_url.rstrip("/") == EXTENSION_REPO_URL.rstrip("/") or repo.module == EXTENSION_REPO_MODULE:
                return True
    except Exception:
        pass
    return False


def register_extension_repo() -> tuple[bool, str, str]:
    """Register `https://tomohir0m.github.io/bRender/index.json` as a Blender remote extension repository."""
    if not hasattr(bpy.context.preferences, "extensions"):
        return False, "この Blender バージョンはエクステンションリポジトリに対応していません", "Extension repositories require Blender 4.2+"

    repos = bpy.context.preferences.extensions.repos
    existing = next(
        (r for r in repos if r.remote_url.rstrip("/") == EXTENSION_REPO_URL.rstrip("/") or r.module == EXTENSION_REPO_MODULE),
        None,
    )
    if existing is not None:
        existing.remote_url = EXTENSION_REPO_URL
        if hasattr(existing, "use_remote_url"):
            existing.use_remote_url = True
        if hasattr(existing, "enabled"):
            existing.enabled = True
        if hasattr(existing, "use_sync_on_startup"):
            existing.use_sync_on_startup = True
        repo = existing
        created = False
    else:
        repo = repos.new(
            name=EXTENSION_REPO_NAME,
            module=EXTENSION_REPO_MODULE,
            remote_url=EXTENSION_REPO_URL,
            source="USER",
        )
        if hasattr(repo, "use_remote_url"):
            repo.use_remote_url = True
        if hasattr(repo, "enabled"):
            repo.enabled = True
        if hasattr(repo, "use_sync_on_startup"):
            repo.use_sync_on_startup = True
        created = True

    try:
        bpy.ops.wm.save_userpref()
    except Exception:
        pass

    if is_online_access_allowed():
        try:
            bpy.ops.extensions.repo_sync(repo_directory=repo.directory)
        except Exception:
            pass

    if created:
        return (
            True,
            "Blender 標準の bRender リポジトリを登録しました（エクステンション画面から更新できます）",
            "Registered the bRender extension repository (updates are now available in Preferences > Get Extensions)",
        )
    return (
        True,
        "Blender 標準の bRender リポジトリ設定を更新しました",
        "Updated the bRender extension repository settings",
    )


def _mark_updated_state(target_mod, release: ReleaseInfo) -> None:
    try:
        with target_mod._LOCK:
            target_mod._STATE.current_version = target_mod.get_current_version()
            target_mod._STATE.latest = target_mod.ReleaseInfo(
                version=release.version,
                download_url=release.download_url,
                release_url=release.release_url,
                sha256=release.sha256,
                source=release.source,
            )
            target_mod._STATE.updated_version = release.version
            target_mod._STATE.restart_required = True
            target_mod._STATE.status = "updated"
            target_mod._STATE.error_ja = ""
            target_mod._STATE.error_en = ""
        target_mod.tag_redraw()
    except Exception:
        pass


def _apply_downloaded_update(release: ReleaseInfo, zip_path: Path, tmp_dir: Path) -> None:
    """Install a pre-downloaded release zip from a timer (outside any operator call stack).

    Running `package_install_files(..., overwrite=True)` directly inside our own
    operator's `execute()` unregisters that operator mid-flight and crashes Blender
    with a use-after-free when `execute()` returns. Running here via `bpy.app.timers`
    avoids that completely.
    """
    mod_name = __name__
    self_mod = sys.modules.get(mod_name)
    try:
        repo_module, pkg_id = get_install_target()
        wm = getattr(bpy.context, "window_manager", None)
        win = wm.windows[0] if wm is not None and len(wm.windows) > 0 else None
        ctx_mgr = bpy.context.temp_override(window=win) if win is not None else nullcontext()

        installed = False
        with ctx_mgr:
            if repo_module and pkg_id:
                repo = _find_extension_repo(repo_module)
                if repo is not None and getattr(repo, "use_remote_url", False):
                    try:
                        bpy.ops.extensions.repo_sync(repo_directory=repo.directory)
                        res = bpy.ops.extensions.package_install(
                            repo_directory=repo.directory,
                            pkg_id=pkg_id,
                            enable_on_install=True,
                        )
                        if "FINISHED" in res:
                            installed = True
                    except Exception:
                        installed = False

            if not installed:
                if repo_module and hasattr(bpy.ops, "extensions"):
                    target_repo = repo_module
                    repo = _find_extension_repo(target_repo)
                    if repo is None or getattr(repo, "use_remote_url", False):
                        target_repo = "user_default"
                    res = bpy.ops.extensions.package_install_files(
                        filepath=str(zip_path),
                        repo=target_repo,
                        enable_on_install=True,
                        overwrite=True,
                    )
                    if "FINISHED" not in res:
                        raise RuntimeError(f"package_install_files returned {res}")
                else:
                    res = bpy.ops.preferences.addon_install(filepath=str(zip_path), overwrite=True)
                    if "FINISHED" not in res:
                        raise RuntimeError(f"addon_install returned {res}")

        reloaded_mod = sys.modules.get(mod_name)
        seen: set[int] = set()
        for mod in (self_mod, reloaded_mod):
            if mod is not None and id(mod) not in seen:
                seen.add(id(mod))
                _mark_updated_state(mod, release)
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        with _LOCK:
            _STATE.status = "error"
            _STATE.error_ja = f"更新に失敗しました ({err})"
            _STATE.error_en = f"Update failed ({err})"
        _tag_redraw()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _install_worker(release: ReleaseInfo | None) -> None:
    tmp_dir: Path | None = None
    try:
        if release is None:
            release = fetch_latest_release(prefer_fresh=True)
        current = get_current_version()
        if not is_newer_version(release.version, current):
            with _LOCK:
                _STATE.current_version = current
                _STATE.latest = release
                _STATE.status = "up_to_date"
                _STATE.error_ja = ""
                _STATE.error_en = ""
            bpy.app.timers.register(lambda: (_tag_redraw(), None)[1], first_interval=0.1)
            return

        tmp_dir = Path(tempfile.mkdtemp(prefix="brender_update_"))
        zip_path = _download_and_validate_zip(release, tmp_dir)
        scheduled_dir = tmp_dir
        tmp_dir = None  # Ownership transferred to _apply_downloaded_update

        def _run_apply():
            _apply_downloaded_update(release, zip_path, scheduled_dir)
            return None

        bpy.app.timers.register(_run_apply, first_interval=0.1)
    except Exception as exc:
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        err = f"{type(exc).__name__}: {exc}"
        with _LOCK:
            _STATE.status = "error"
            _STATE.error_ja = f"更新に失敗しました ({err})"
            _STATE.error_en = f"Update failed ({err})"
        bpy.app.timers.register(lambda: (_tag_redraw(), None)[1], first_interval=0.1)


def start_update_install() -> tuple[bool, str, str]:
    """Download the latest bRender release asynchronously and install it safely via a main-thread timer."""
    if bpy.app.background:
        return False, "バックグラウンド実行中は更新できません", "Cannot install updates in background mode"

    if not is_online_access_allowed():
        return (
            False,
            "Blender のオンラインアクセスが無効です（プリファレンス → システム → オンラインアクセスを許可）",
            "Blender Online Access is disabled (Preferences > System > Allow Online Access)",
        )

    with _LOCK:
        if _STATE.status in ("checking", "installing"):
            return False, "現在処理中です", "Already running"
        release = _STATE.latest
        _STATE.status = "installing"
        _STATE.error_ja = ""
        _STATE.error_en = ""

    _tag_redraw()
    thread = threading.Thread(
        target=_install_worker,
        args=(release,),
        name="bRender-UpdateInstall",
        daemon=True,
    )
    thread.start()
    return True, "更新をダウンロードしています…", "Downloading update..."


def install_latest_update() -> tuple[bool, str, str]:
    """Alias for `start_update_install()` kept for backward compatibility."""
    return start_update_install()


def _startup_check_timer():
    global _STARTUP_TIMER_ACTIVE
    _STARTUP_TIMER_ACTIVE = False
    if bpy.app.background:
        return None
    prefs = i18n.get_prefs()
    if prefs is None or not getattr(prefs, "auto_check_updates", True):
        return None
    auto_install = bool(getattr(prefs, "auto_install_updates", False))
    start_update_check(force=False, auto_install=auto_install)
    return None


def register_handlers() -> None:
    global _STARTUP_TIMER_ACTIVE, _AUTO_INSTALL_TRIGGERED
    last_ts = _read_last_checked()
    with _LOCK:
        _STATE.current_version = get_current_version()
        if last_ts > _STATE.last_checked_at:
            _STATE.last_checked_at = last_ts
    _AUTO_INSTALL_TRIGGERED = False
    if bpy.app.background:
        return
    if not bpy.app.timers.is_registered(_startup_check_timer):
        bpy.app.timers.register(_startup_check_timer, first_interval=3.0)
        _STARTUP_TIMER_ACTIVE = True


def unregister_handlers() -> None:
    global _STARTUP_TIMER_ACTIVE
    if bpy.app.timers.is_registered(_startup_check_timer):
        bpy.app.timers.unregister(_startup_check_timer)
    _STARTUP_TIMER_ACTIVE = False
