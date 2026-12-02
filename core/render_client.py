"""Direct render-server API client for bRender (`/render/api/v1`).

Handles:
- Bearer token authentication against Engawa Portal (`/render/api/v1/*`)
- Capabilities discovery (`GET /capabilities`)
- Job creation, single & multipart streaming presigned uploads with progress, and submit
- Background polling for active jobs (`GET /jobs`) and automatic output download on completion
- Cancel / retry / manual download actions without blocking Blender's UI thread
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bpy

from . import i18n, updater

DEFAULT_SERVER_URL = "https://engawa.site"
API_PREFIX = "/render/api/v1"
_USER_AGENT = "bRender-Client/1"
_API_TIMEOUT_SECONDS = 20
_UPLOAD_TIMEOUT_SECONDS = 300
_DOWNLOAD_TIMEOUT_SECONDS = 300
_STREAM_CHUNK_BYTES = 256 * 1024
_POLL_INTERVAL_SECONDS = 5.0
_MAX_JOBS_DISPLAY = 6
_LOCAL_HTTP_HOSTS = {"localhost", "127.0.0.1", "::1"}
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass
class ClientState:
    busy: str = "idle"  # idle | testing | uploading | refreshing | downloading
    connected: bool = False
    capabilities: dict[str, Any] = field(default_factory=dict)
    jobs: list[dict[str, Any]] = field(default_factory=list)
    active_job_id: str = ""
    upload_label: str = ""
    upload_sent: int = 0
    upload_total: int = 0
    download_label: str = ""
    download_received: int = 0
    download_total: int = 0
    downloaded_files: dict[str, list[str]] = field(default_factory=dict)
    last_saved_dir: str = ""
    last_message_ja: str = ""
    last_message_en: str = ""
    last_error_ja: str = ""
    last_error_en: str = ""
    last_synced_at: float = 0.0


_LOCK = threading.Lock()
_STATE = ClientState()
_POLL_ACTIVE = False
_AUTO_DOWNLOAD_SEEN: set[str] = set()
_DEFAULT_DOWNLOAD_DIR_NAME = "bRender_Server_Outputs"
_PENDING_STATUSES = {"uploading", "validating", "queued", "starting", "rendering", "encoding"}


class RenderClientError(Exception):
    def __init__(self, ja: str, en: str, code: str = "", status: int = 0) -> None:
        super().__init__(en)
        self.ja = ja
        self.en = en
        self.code = code
        self.status = status


def normalize_server_url(raw: str) -> str:
    """Validate and normalize the render server base URL (HTTPS required, localhost HTTP allowed)."""
    text = str(raw or "").strip() or DEFAULT_SERVER_URL
    if "://" not in text:
        text = "https://" + text
    parsed = urllib.parse.urlsplit(text)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if not host:
        raise RenderClientError("サーバー URL が正しくありません", "Invalid server URL", "invalid_url")
    if scheme == "http" and host not in _LOCAL_HTTP_HOSTS:
        raise RenderClientError(
            "安全のためサーバー URL は https:// を指定してください",
            "Server URL must use https:// (http:// is only allowed for localhost)",
            "insecure_url",
        )
    if scheme not in ("https", "http"):
        raise RenderClientError("サーバー URL は https:// で指定してください", "Server URL must use https://", "invalid_url")
    path = (parsed.path or "").rstrip("/")
    for suffix in ("/render/api/v1", "/render"):
        if path.endswith(suffix):
            path = path[: -len(suffix)].rstrip("/")
    netloc = parsed.netloc
    return f"{scheme}://{netloc}{path}"


def validate_transfer_url(url: str) -> urllib.parse.SplitResult:
    parsed = urllib.parse.urlsplit(str(url or "").strip())
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if not host or scheme not in ("https", "http"):
        raise RenderClientError("転送先 URL が正しくありません", "Invalid transfer URL", "invalid_url")
    if scheme == "http" and host not in _LOCAL_HTTP_HOSTS:
        raise RenderClientError("安全でない転送先 URL は拒否されました", "Refused insecure transfer URL", "insecure_url")
    return parsed


def sanitize_filename(name: str, fallback: str = "output.bin") -> str:
    base = os.path.basename(str(name or "").replace("\\", "/")).strip()
    if not base or base in (".", ".."):
        base = fallback
    cleaned = _SAFE_FILENAME_RE.sub("_", base).lstrip(".")
    return cleaned[:120] or fallback


def resolve_output_dir(scene_output_dir: str = "") -> Path:
    raw = str(scene_output_dir or "").strip()
    if raw:
        try:
            abs_dir = bpy.path.abspath(raw)
        except Exception:
            abs_dir = raw
        if abs_dir and not abs_dir.startswith("//"):
            return Path(abs_dir)
    home = Path.home()
    for candidate in (home / "Desktop", home / "Documents", home):
        if candidate.exists():
            return candidate / _DEFAULT_DOWNLOAD_DIR_NAME
    return Path.cwd() / _DEFAULT_DOWNLOAD_DIR_NAME


def _unique_path(directory: Path, filename: str) -> Path:
    safe = sanitize_filename(filename)
    path = directory / safe
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for idx in range(1, 1000):
        cand = directory / f"{stem}_{idx}{suffix}"
        if not cand.exists():
            return cand
    return directory / f"{stem}_{int(time.time())}{suffix}"


def _read_creds(context=None) -> tuple[str, str, bool]:
    prefs = i18n.get_prefs(context)
    if prefs is None:
        return DEFAULT_SERVER_URL, "", True
    url = str(getattr(prefs, "server_url", "") or DEFAULT_SERVER_URL).strip()
    token = str(getattr(prefs, "server_api_token", "") or "").strip()
    auto_dl = bool(getattr(prefs, "server_auto_download", True))
    return url, token, auto_dl


def is_configured(context=None) -> bool:
    _, token, _ = _read_creds(context)
    return bool(token)


def get_api_key_page_url(context=None) -> str:
    raw, _, _ = _read_creds(context)
    try:
        base = normalize_server_url(raw)
    except RenderClientError:
        base = DEFAULT_SERVER_URL
    return f"{base}/settings#personal-api"


def get_render_page_url(context=None, job_id: str = "") -> str:
    raw, _, _ = _read_creds(context)
    try:
        base = normalize_server_url(raw)
    except RenderClientError:
        base = DEFAULT_SERVER_URL
    return f"{base}/render"


def get_state_snapshot() -> ClientState:
    with _LOCK:
        return ClientState(
            busy=_STATE.busy,
            connected=_STATE.connected,
            capabilities=dict(_STATE.capabilities),
            jobs=[dict(j) for j in _STATE.jobs],
            active_job_id=_STATE.active_job_id,
            upload_label=_STATE.upload_label,
            upload_sent=_STATE.upload_sent,
            upload_total=_STATE.upload_total,
            download_label=_STATE.download_label,
            download_received=_STATE.download_received,
            download_total=_STATE.download_total,
            downloaded_files={k: list(v) for k, v in _STATE.downloaded_files.items()},
            last_saved_dir=_STATE.last_saved_dir,
            last_message_ja=_STATE.last_message_ja,
            last_message_en=_STATE.last_message_en,
            last_error_ja=_STATE.last_error_ja,
            last_error_en=_STATE.last_error_en,
            last_synced_at=_STATE.last_synced_at,
        )


def _schedule_redraw() -> None:
    if bpy.app.background:
        return
    try:
        bpy.app.timers.register(lambda: (updater.tag_redraw(), None)[1], first_interval=0.05)
    except Exception:
        pass


def _parse_api_error(status: int, body_bytes: bytes) -> RenderClientError:
    code = ""
    msg_server = ""
    try:
        payload = json.loads(body_bytes.decode("utf-8", errors="replace"))
        err = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(err, dict):
            code = str(err.get("code") or "")
            msg_server = str(err.get("message") or "")
    except Exception:
        pass
    if status == 401:
        return RenderClientError(
            "API キーが無効です。設定タブで正しい API キーを入力してください",
            "Invalid API key. Please check your API key in Settings",
            code or "unauthorized",
            status,
        )
    if status == 403:
        return RenderClientError(
            msg_server or "権限がありません（API キーに jobs:read / jobs:write / outputs:read が必要です）",
            "Permission denied (API key needs jobs:read, jobs:write, outputs:read scopes)",
            code or "forbidden",
            status,
        )
    if status == 429:
        return RenderClientError(
            msg_server or "上限に達しています。しばらく待ってから再試行してください",
            "Rate limit or job quota exceeded. Please try again later",
            code or "quota_exceeded",
            status,
        )
    ja = msg_server or f"サーバーエラー (HTTP {status})"
    en = f"Server error (HTTP {status}: {code or 'error'})"
    return RenderClientError(ja, en, code, status)


def api_request(
    base_url: str,
    token: str,
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    idempotency_key: str = "",
    timeout: int = _API_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Perform an authenticated JSON request to `/render/api/v1`."""
    base = normalize_server_url(base_url)
    url = f"{base}{API_PREFIX}{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": _USER_AGENT,
    }
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(4 * 1024 * 1024)
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = b""
        try:
            err_body = exc.read(64 * 1024)
        except Exception:
            pass
        raise _parse_api_error(int(exc.code), err_body) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        raise RenderClientError(
            f"サーバーに接続できません ({type(reason).__name__})",
            f"Could not connect to server ({type(reason).__name__})",
            "network_error",
        ) from exc


def _stream_put_slice(
    url: str,
    filepath: Path,
    offset: int,
    length: int,
    headers: dict[str, str] | None = None,
    on_chunk=None,
) -> str:
    """Stream a file slice via HTTP(S) PUT and return the response ETag header."""
    parsed = validate_transfer_url(url)
    host = parsed.hostname or ""
    port = parsed.port
    target = parsed.path or "/"
    if parsed.query:
        target = f"{target}?{parsed.query}"

    if parsed.scheme == "https":
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(
            host, port or 443, timeout=_UPLOAD_TIMEOUT_SECONDS, context=ssl.create_default_context()
        )
    else:
        conn = http.client.HTTPConnection(host, port or 80, timeout=_UPLOAD_TIMEOUT_SECONDS)

    try:
        conn.putrequest("PUT", target)
        send_headers = {"User-Agent": _USER_AGENT, "Content-Length": str(length)}
        for k, v in (headers or {}).items():
            send_headers[str(k)] = str(v)
        for k, v in send_headers.items():
            conn.putheader(k, v)
        conn.endheaders()

        remaining = length
        with filepath.open("rb") as fh:
            fh.seek(offset)
            while remaining > 0:
                chunk = fh.read(min(_STREAM_CHUNK_BYTES, remaining))
                if not chunk:
                    raise RenderClientError("アップロード中にファイルの読み取りに失敗しました", "Unexpected EOF during upload")
                conn.send(chunk)
                remaining -= len(chunk)
                if on_chunk is not None:
                    on_chunk(len(chunk))

        resp = conn.getresponse()
        resp.read(16 * 1024)
        if resp.status >= 400:
            raise RenderClientError(
                f"ファイルのアップロードに失敗しました (HTTP {resp.status})",
                f"File upload failed (HTTP {resp.status})",
                "upload_failed",
                resp.status,
            )
        return str(resp.getheader("ETag") or "").strip()
    except RenderClientError:
        raise
    except Exception as exc:
        raise RenderClientError(
            f"アップロード中に通信エラーが発生しました ({type(exc).__name__})",
            f"Network error during upload ({type(exc).__name__})",
            "upload_error",
        ) from exc
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def upload_and_submit(
    base_url: str,
    token: str,
    filepath: Path,
    *,
    filename: str,
    label: str = "",
    speed: str = "normal",
    encode_video: bool = True,
    on_progress=None,
) -> dict[str, Any]:
    """Create a job on the server, upload `.blend` (single or multipart), and submit it."""
    size = filepath.stat().st_size
    if size <= 0:
        raise RenderClientError("送信する .blend ファイルが空です", "Job .blend file is empty", "empty_file")
    sha256 = _sha256_file(filepath)
    options: dict[str, Any] = {"speed": speed, "encode_video": bool(encode_video)}
    if label:
        options["label"] = label[:100]

    created = api_request(
        base_url,
        token,
        "POST",
        "/jobs",
        body={"filename": filename, "size": size, "sha256": sha256, "options": options},
        idempotency_key=f"brender-create-{uuid.uuid4().hex}",
    )
    job_id = str(created.get("job_id") or "")
    upload = created.get("upload") if isinstance(created.get("upload"), dict) else {}
    if not job_id or not upload:
        raise RenderClientError("サーバーからアップロード情報を取得できませんでした", "Server did not return upload instructions")

    sent_total = 0

    def _bump(n: int) -> None:
        nonlocal sent_total
        sent_total += n
        if on_progress is not None:
            on_progress(sent_total, size)

    try:
        method = str(upload.get("method") or "single")
        submit_body: dict[str, Any] = {}
        if method == "single":
            headers = upload.get("headers") if isinstance(upload.get("headers"), dict) else {}
            _stream_put_slice(str(upload.get("url") or ""), filepath, 0, size, headers=headers, on_chunk=_bump)
        elif method == "multipart":
            part_size = int(upload.get("part_size") or 0)
            parts = upload.get("parts") or []
            if part_size <= 0 or not parts:
                raise RenderClientError("分割アップロード情報が不正です", "Invalid multipart upload specification")
            completed_parts = []
            for part in parts:
                num = int(part["number"])
                offset = (num - 1) * part_size
                length = min(part_size, size - offset)
                if length <= 0:
                    continue
                etag = _stream_put_slice(str(part["url"]), filepath, offset, length, on_chunk=_bump)
                completed_parts.append({"number": num, "etag": etag})
            submit_body = {"parts": completed_parts}
        else:
            raise RenderClientError(f"未対応のアップロード方式です: {method}", f"Unsupported upload method: {method}")

        return api_request(
            base_url,
            token,
            "POST",
            f"/jobs/{urllib.parse.quote(job_id)}/submit",
            body=submit_body,
            idempotency_key=f"brender-submit-{uuid.uuid4().hex}",
        )
    except Exception:
        # Best-effort cleanup of an abandoned uploading job
        try:
            api_request(base_url, token, "POST", f"/jobs/{urllib.parse.quote(job_id)}/cancel", body={})
        except Exception:
            pass
        raise


def select_outputs_to_download(outputs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Choose the primary user-facing output(s): video/still first, otherwise archive/frames."""
    if not outputs:
        return []
    primaries = [o for o in outputs if o.get("kind") in ("video", "still")]
    if primaries:
        return primaries
    archives = [o for o in outputs if o.get("kind") == "archive"]
    if archives:
        return archives[:1]
    frames = [o for o in outputs if o.get("kind") == "frames"]
    return frames or outputs[:1]


def download_job_outputs(
    base_url: str,
    token: str,
    job_id: str,
    output_dir: Path,
    on_progress=None,
) -> list[str]:
    """Fetch output URLs for `job_id` and save the primary output file(s) into `output_dir`."""
    data = api_request(base_url, token, "GET", f"/jobs/{urllib.parse.quote(job_id)}/outputs")
    items = data.get("outputs") if isinstance(data.get("outputs"), list) else []
    targets = select_outputs_to_download(items)
    if not targets:
        raise RenderClientError("ダウンロードできる出力ファイルがありません", "No downloadable output files found", "no_outputs")

    output_dir.mkdir(parents=True, exist_ok=True)
    total_expected = sum(int(it.get("size") or 0) for it in targets)
    received_total = 0
    saved_paths: list[str] = []

    for item in targets:
        url = str(item.get("url") or item.get("archive_url") or "").strip()
        if not url:
            continue
        validate_transfer_url(url)
        name = sanitize_filename(str(item.get("name") or f"{job_id}.bin"), fallback=f"{job_id}.bin")
        dest = _unique_path(output_dir, name)
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as resp, tmp.open("wb") as out:
                while True:
                    chunk = resp.read(_STREAM_CHUNK_BYTES)
                    if not chunk:
                        break
                    out.write(chunk)
                    received_total += len(chunk)
                    if on_progress is not None:
                        on_progress(name, received_total, total_expected)
            os.replace(tmp, dest)
            saved_paths.append(str(dest))
        except Exception as exc:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            if isinstance(exc, RenderClientError):
                raise
            raise RenderClientError(
                f"出力のダウンロードに失敗しました ({type(exc).__name__})",
                f"Output download failed ({type(exc).__name__})",
                "download_failed",
            ) from exc

    if not saved_paths:
        raise RenderClientError("ダウンロードできる出力 URL がありませんでした", "No output URLs available", "no_outputs")
    return saved_paths


def _has_pending_jobs(jobs: list[dict[str, Any]]) -> bool:
    for j in jobs:
        if not j.get("terminal") and str(j.get("status") or "") in _PENDING_STATUSES:
            return True
    return False


def _ensure_poll_timer() -> None:
    global _POLL_ACTIVE
    if bpy.app.background:
        return
    if not bpy.app.timers.is_registered(_poll_timer):
        bpy.app.timers.register(_poll_timer, first_interval=_POLL_INTERVAL_SECONDS)
        _POLL_ACTIVE = True


def _poll_timer():
    global _POLL_ACTIVE
    if bpy.app.background:
        _POLL_ACTIVE = False
        return None
    snap = get_state_snapshot()
    if not is_configured() or not updater.is_online_access_allowed():
        _POLL_ACTIVE = False
        return None
    if snap.busy != "idle":
        return _POLL_INTERVAL_SECONDS
    if not _has_pending_jobs(snap.jobs):
        _POLL_ACTIVE = False
        return None
    start_refresh_jobs(silent=True)
    return _POLL_INTERVAL_SECONDS


def _check_online_and_creds(context=None) -> tuple[str, str, bool]:
    if not updater.is_online_access_allowed():
        raise RenderClientError(
            "Blender のオンラインアクセスが無効です（プリファレンス → システム → オンラインアクセスを許可）",
            "Blender Online Access is disabled (Preferences > System > Allow Online Access)",
            "offline",
        )
    raw_url, token, auto_dl = _read_creds(context)
    if not token:
        raise RenderClientError(
            "API キーが未設定です。設定タブで Engawa の個人 API キーを入力してください",
            "API key is not set. Enter your personal API key in the Settings tab",
            "no_token",
        )
    base_url = normalize_server_url(raw_url)
    return base_url, token, auto_dl


def start_test_connection(context=None) -> tuple[bool, str, str]:
    try:
        base_url, token, _ = _check_online_and_creds(context)
    except RenderClientError as exc:
        with _LOCK:
            _STATE.connected = False
            _STATE.last_error_ja = exc.ja
            _STATE.last_error_en = exc.en
        _schedule_redraw()
        return False, exc.ja, exc.en

    with _LOCK:
        if _STATE.busy != "idle":
            return False, "別のサーバー処理を実行中です", "Another server operation is in progress"
        _STATE.busy = "testing"
        _STATE.last_error_ja = ""
        _STATE.last_error_en = ""
    _schedule_redraw()

    def _worker() -> None:
        try:
            caps = api_request(base_url, token, "GET", "/capabilities")
            listed = api_request(base_url, token, "GET", f"/jobs?limit={_MAX_JOBS_DISPLAY}")
            jobs_list = listed.get("jobs") if isinstance(listed.get("jobs"), list) else []
            bl_ver = ", ".join(caps.get("blender") or []) or "-"
            br_ver = ", ".join(caps.get("brender") or []) or "-"
            with _LOCK:
                _STATE.connected = True
                _STATE.capabilities = caps
                _STATE.jobs = jobs_list
                _STATE.last_synced_at = time.time()
                _STATE.last_message_ja = f"接続成功 (Blender {bl_ver} / bRender {br_ver})"
                _STATE.last_message_en = f"Connected (Blender {bl_ver} / bRender {br_ver})"
                _STATE.last_error_ja = ""
                _STATE.last_error_en = ""
                _STATE.busy = "idle"
            if _has_pending_jobs(jobs_list):
                bpy.app.timers.register(lambda: (_ensure_poll_timer(), None)[1], first_interval=0.1)
        except RenderClientError as exc:
            with _LOCK:
                _STATE.connected = False
                _STATE.last_error_ja = exc.ja
                _STATE.last_error_en = exc.en
                _STATE.busy = "idle"
        except Exception as exc:
            with _LOCK:
                _STATE.connected = False
                _STATE.last_error_ja = f"接続エラー ({type(exc).__name__})"
                _STATE.last_error_en = f"Connection error ({type(exc).__name__})"
                _STATE.busy = "idle"
        finally:
            _schedule_redraw()

    threading.Thread(target=_worker, name="bRender-ServerTest", daemon=True).start()
    return True, "サーバーへ接続確認しています…", "Testing server connection..."


def start_refresh_jobs(context=None, *, silent: bool = False) -> tuple[bool, str, str]:
    try:
        base_url, token, auto_dl = _check_online_and_creds(context)
    except RenderClientError as exc:
        if not silent:
            with _LOCK:
                _STATE.last_error_ja = exc.ja
                _STATE.last_error_en = exc.en
            _schedule_redraw()
        return False, exc.ja, exc.en

    out_dir_raw = ""
    try:
        sc = (context or bpy.context).scene
        if sc is not None and hasattr(sc, "brender"):
            out_dir_raw = sc.brender.output_dir
    except Exception:
        pass
    out_dir = resolve_output_dir(out_dir_raw)

    with _LOCK:
        if _STATE.busy != "idle":
            return False, "別のサーバー処理を実行中です", "Another server operation is in progress"
        _STATE.busy = "refreshing"
        if not silent:
            _STATE.last_error_ja = ""
            _STATE.last_error_en = ""
    if not silent:
        _schedule_redraw()

    def _worker() -> None:
        auto_dl_target = ""
        try:
            listed = api_request(base_url, token, "GET", f"/jobs?limit={_MAX_JOBS_DISPLAY}")
            jobs_list = listed.get("jobs") if isinstance(listed.get("jobs"), list) else []
            with _LOCK:
                prev_active = _STATE.active_job_id
                _STATE.connected = True
                _STATE.jobs = jobs_list
                _STATE.last_synced_at = time.time()
                if not silent:
                    _STATE.last_error_ja = ""
                    _STATE.last_error_en = ""
                _STATE.busy = "idle"
                # Trigger automatic download once when our tracked job finishes
                if auto_dl and prev_active and prev_active not in _AUTO_DOWNLOAD_SEEN:
                    matched = next((j for j in jobs_list if j.get("job_id") == prev_active), None)
                    if matched and matched.get("status") == "completed" and matched.get("outputs"):
                        _AUTO_DOWNLOAD_SEEN.add(prev_active)
                        auto_dl_target = prev_active
            if _has_pending_jobs(jobs_list):
                bpy.app.timers.register(lambda: (_ensure_poll_timer(), None)[1], first_interval=0.1)
            if auto_dl_target:
                bpy.app.timers.register(
                    lambda jid=auto_dl_target, d=out_dir: (start_download_job(jid, output_dir=d), None)[1],
                    first_interval=0.2,
                )
        except RenderClientError as exc:
            with _LOCK:
                if not silent:
                    _STATE.last_error_ja = exc.ja
                    _STATE.last_error_en = exc.en
                _STATE.busy = "idle"
        except Exception as exc:
            with _LOCK:
                if not silent:
                    _STATE.last_error_ja = f"一覧取得に失敗しました ({type(exc).__name__})"
                    _STATE.last_error_en = f"Failed to fetch jobs ({type(exc).__name__})"
                _STATE.busy = "idle"
        finally:
            _schedule_redraw()

    threading.Thread(target=_worker, name="bRender-ServerRefresh", daemon=True).start()
    return True, "ジョブ一覧を更新しています…", "Refreshing jobs..."


def start_submit_job(
    temp_blend_path: Path,
    *,
    filename: str,
    label: str,
    speed: str = "normal",
    encode_video: bool = True,
    context=None,
) -> tuple[bool, str, str]:
    try:
        base_url, token, _ = _check_online_and_creds(context)
    except RenderClientError as exc:
        try:
            temp_blend_path.unlink(missing_ok=True)
        except OSError:
            pass
        with _LOCK:
            _STATE.last_error_ja = exc.ja
            _STATE.last_error_en = exc.en
        _schedule_redraw()
        return False, exc.ja, exc.en

    total_bytes = temp_blend_path.stat().st_size if temp_blend_path.exists() else 0
    with _LOCK:
        if _STATE.busy != "idle":
            try:
                temp_blend_path.unlink(missing_ok=True)
            except OSError:
                pass
            return False, "別のサーバー処理を実行中です", "Another server operation is in progress"
        _STATE.busy = "uploading"
        _STATE.upload_label = label or filename
        _STATE.upload_sent = 0
        _STATE.upload_total = total_bytes
        _STATE.last_error_ja = ""
        _STATE.last_error_en = ""
        _STATE.last_message_ja = "アップロードを準備しています…"
        _STATE.last_message_en = "Preparing upload..."
    _schedule_redraw()

    def _on_progress(sent: int, total: int) -> None:
        with _LOCK:
            _STATE.upload_sent = sent
            _STATE.upload_total = total
        _schedule_redraw()

    def _worker() -> None:
        try:
            submitted = upload_and_submit(
                base_url,
                token,
                temp_blend_path,
                filename=filename,
                label=label,
                speed=speed,
                encode_video=encode_video,
                on_progress=_on_progress,
            )
            job_id = str(submitted.get("job_id") or "")
            listed = api_request(base_url, token, "GET", f"/jobs?limit={_MAX_JOBS_DISPLAY}")
            jobs_list = listed.get("jobs") if isinstance(listed.get("jobs"), list) else []
            with _LOCK:
                _STATE.connected = True
                _STATE.active_job_id = job_id
                _STATE.jobs = jobs_list
                _STATE.last_synced_at = time.time()
                _STATE.upload_sent = 0
                _STATE.upload_total = 0
                _STATE.upload_label = ""
                _STATE.last_message_ja = f"送信しました ({job_id})"
                _STATE.last_message_en = f"Submitted ({job_id})"
                _STATE.last_error_ja = ""
                _STATE.last_error_en = ""
                _STATE.busy = "idle"
            bpy.app.timers.register(lambda: (_ensure_poll_timer(), None)[1], first_interval=0.1)
        except RenderClientError as exc:
            with _LOCK:
                _STATE.upload_sent = 0
                _STATE.upload_total = 0
                _STATE.upload_label = ""
                _STATE.last_error_ja = exc.ja
                _STATE.last_error_en = exc.en
                _STATE.busy = "idle"
        except Exception as exc:
            with _LOCK:
                _STATE.upload_sent = 0
                _STATE.upload_total = 0
                _STATE.upload_label = ""
                _STATE.last_error_ja = f"送信に失敗しました ({type(exc).__name__})"
                _STATE.last_error_en = f"Submit failed ({type(exc).__name__})"
                _STATE.busy = "idle"
        finally:
            try:
                temp_blend_path.unlink(missing_ok=True)
            except OSError:
                pass
            _schedule_redraw()

    threading.Thread(target=_worker, name="bRender-ServerSubmit", daemon=True).start()
    return True, "レンダーサーバーへ送信しています…", "Uploading to render server..."


def start_job_action(job_id: str, action: str, context=None) -> tuple[bool, str, str]:
    """Run 'cancel' or 'retry' for `job_id` in a background thread."""
    if action not in ("cancel", "retry"):
        return False, "不明な操作です", "Unknown action"
    try:
        base_url, token, _ = _check_online_and_creds(context)
    except RenderClientError as exc:
        with _LOCK:
            _STATE.last_error_ja = exc.ja
            _STATE.last_error_en = exc.en
        _schedule_redraw()
        return False, exc.ja, exc.en

    def _worker() -> None:
        try:
            api_request(base_url, token, "POST", f"/jobs/{urllib.parse.quote(job_id)}/{action}", body={})
            listed = api_request(base_url, token, "GET", f"/jobs?limit={_MAX_JOBS_DISPLAY}")
            jobs_list = listed.get("jobs") if isinstance(listed.get("jobs"), list) else []
            with _LOCK:
                _STATE.jobs = jobs_list
                _STATE.last_synced_at = time.time()
                if action == "retry":
                    _STATE.active_job_id = job_id
                    _AUTO_DOWNLOAD_SEEN.discard(job_id)
                    _STATE.last_message_ja = f"再実行を依頼しました ({job_id})"
                    _STATE.last_message_en = f"Retry requested ({job_id})"
                else:
                    _STATE.last_message_ja = f"停止を依頼しました ({job_id})"
                    _STATE.last_message_en = f"Cancel requested ({job_id})"
                _STATE.last_error_ja = ""
                _STATE.last_error_en = ""
            if _has_pending_jobs(jobs_list):
                bpy.app.timers.register(lambda: (_ensure_poll_timer(), None)[1], first_interval=0.1)
        except RenderClientError as exc:
            with _LOCK:
                _STATE.last_error_ja = exc.ja
                _STATE.last_error_en = exc.en
        except Exception as exc:
            with _LOCK:
                _STATE.last_error_ja = f"操作に失敗しました ({type(exc).__name__})"
                _STATE.last_error_en = f"Action failed ({type(exc).__name__})"
        finally:
            _schedule_redraw()

    threading.Thread(target=_worker, name=f"bRender-Server-{action}", daemon=True).start()
    ja = "ジョブを停止しています…" if action == "cancel" else "ジョブを再実行しています…"
    en = "Canceling job..." if action == "cancel" else "Retrying job..."
    return True, ja, en


def start_download_job(job_id: str, *, output_dir: Path | None = None, context=None) -> tuple[bool, str, str]:
    try:
        base_url, token, _ = _check_online_and_creds(context)
    except RenderClientError as exc:
        with _LOCK:
            _STATE.last_error_ja = exc.ja
            _STATE.last_error_en = exc.en
        _schedule_redraw()
        return False, exc.ja, exc.en

    if output_dir is None:
        raw_out = ""
        try:
            sc = (context or bpy.context).scene
            if sc is not None and hasattr(sc, "brender"):
                raw_out = sc.brender.output_dir
        except Exception:
            pass
        output_dir = resolve_output_dir(raw_out)

    with _LOCK:
        if _STATE.busy != "idle":
            return False, "別のサーバー処理を実行中です", "Another server operation is in progress"
        _STATE.busy = "downloading"
        _STATE.download_label = job_id
        _STATE.download_received = 0
        _STATE.download_total = 0
        _STATE.last_error_ja = ""
        _STATE.last_error_en = ""
    _schedule_redraw()

    def _on_progress(name: str, rec: int, total: int) -> None:
        with _LOCK:
            _STATE.download_label = name
            _STATE.download_received = rec
            _STATE.download_total = total
        _schedule_redraw()

    def _worker() -> None:
        try:
            paths = download_job_outputs(base_url, token, job_id, output_dir, on_progress=_on_progress)
            names = ", ".join(os.path.basename(p) for p in paths)
            with _LOCK:
                _STATE.downloaded_files[job_id] = paths
                _STATE.last_saved_dir = str(output_dir)
                _STATE.download_label = ""
                _STATE.download_received = 0
                _STATE.download_total = 0
                _STATE.last_message_ja = f"保存完了: {names}"
                _STATE.last_message_en = f"Saved: {names}"
                _STATE.last_error_ja = ""
                _STATE.last_error_en = ""
                _STATE.busy = "idle"
        except RenderClientError as exc:
            with _LOCK:
                _STATE.download_label = ""
                _STATE.download_received = 0
                _STATE.download_total = 0
                _STATE.last_error_ja = exc.ja
                _STATE.last_error_en = exc.en
                _STATE.busy = "idle"
        except Exception as exc:
            with _LOCK:
                _STATE.download_label = ""
                _STATE.download_received = 0
                _STATE.download_total = 0
                _STATE.last_error_ja = f"ダウンロードに失敗しました ({type(exc).__name__})"
                _STATE.last_error_en = f"Download failed ({type(exc).__name__})"
                _STATE.busy = "idle"
        finally:
            _schedule_redraw()

    threading.Thread(target=_worker, name="bRender-ServerDownload", daemon=True).start()
    return True, "出力をダウンロードしています…", "Downloading outputs..."


def unregister_handlers() -> None:
    global _POLL_ACTIVE
    if bpy.app.timers.is_registered(_poll_timer):
        bpy.app.timers.unregister(_poll_timer)
    _POLL_ACTIVE = False
