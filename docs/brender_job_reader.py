"""Reference reader for the bRender render-job protocol (brender-job v1).

Extracts the job manifest embedded in a .blend WITHOUT Blender — pure Python, no third-party
packages for uncompressed files. Compressed .blend files (Blender 3.0+ zstd) need either
Python 3.14+ (``compression.zstd``) or the ``zstandard`` package; legacy gzip-compressed files
(Blender < 3.0) use the standard library.

Usage:
    python brender_job_reader.py job.blend            # prints the manifest as JSON
    python brender_job_reader.py job.blend --check    # exit 0 = valid job found, 2 = none, 3 = invalid

Library:
    from brender_job_reader import read_job
    manifest = read_job("job.blend")   # dict, or raises JobNotFound / JobInvalid / UnsupportedCompression

Security: the reader only scans bytes and parses JSON; it never executes anything from the file.
Treat the manifest as untrusted input and validate limits (resolution, frame count…) server-side.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
from typing import Iterator

HEAD = b"BRJOB1:"
TAIL = b":BRJOBEND"
HEADER_LEN = len(HEAD) + 8 + 1 + 64 + 1  # "BRJOB1:" + len(8 hex) + ":" + sha256(64 hex) + ":"
MAX_MANIFEST = 4 * 1024 * 1024  # refuse absurd sizes
CHUNK = 4 * 1024 * 1024

MAGIC_BLEND = b"BLENDER"
MAGIC_ZSTD = b"\x28\xb5\x2f\xfd"
MAGIC_GZIP = b"\x1f\x8b"


class JobNotFound(Exception):
    pass


class JobInvalid(Exception):
    pass


class UnsupportedCompression(Exception):
    pass


# ---------------------------------------------------------------------------
# Byte streams (plain / zstd / gzip)
# ---------------------------------------------------------------------------
def _plain_chunks(path: str) -> Iterator[bytes]:
    with open(path, "rb") as f:
        while True:
            data = f.read(CHUNK)
            if not data:
                return
            yield data


def _gzip_chunks(path: str) -> Iterator[bytes]:
    with gzip.open(path, "rb") as f:
        while True:
            data = f.read(CHUNK)
            if not data:
                return
            yield data


def _zstd_chunks(path: str) -> Iterator[bytes]:
    # Blender writes a multi-frame (seekable) zstd stream: decompress frame after frame.
    try:
        from compression import zstd as std_zstd  # Python 3.14+

        with std_zstd.open(path, "rb") as f:
            while True:
                data = f.read(CHUNK)
                if not data:
                    return
                yield data
        return
    except ImportError:
        pass
    try:
        import zstandard
    except ImportError as exc:
        raise UnsupportedCompression(
            "compressed .blend: install 'zstandard' or use Python 3.14+ (or save the job uncompressed)"
        ) from exc
    with open(path, "rb") as f:
        reader = zstandard.ZstdDecompressor().stream_reader(f, read_across_frames=True)
        while True:
            data = reader.read(CHUNK)
            if not data:
                return
            yield data


def _chunks(path: str) -> Iterator[bytes]:
    with open(path, "rb") as f:
        magic = f.read(7)
    if magic.startswith(MAGIC_BLEND):
        return _plain_chunks(path)
    if magic.startswith(MAGIC_ZSTD):
        return _zstd_chunks(path)
    if magic.startswith(MAGIC_GZIP):
        return _gzip_chunks(path)
    raise JobInvalid("not a .blend file")


# ---------------------------------------------------------------------------
# Frame scanning
# ---------------------------------------------------------------------------
def _parse_frame(buf: bytes, start: int) -> tuple[dict | None, int]:
    """Try to parse a frame at buf[start:]. Returns (manifest|None, bytes_needed_or_consumed).

    A positive second value with manifest None means "need this many bytes in buf from start"."""
    if len(buf) - start < HEADER_LEN:
        return None, HEADER_LEN
    header = buf[start:start + HEADER_LEN]
    try:
        length = int(header[7:15], 16)
    except ValueError:
        return None, -1
    if header[15:16] != b":" or header[80:81] != b":" or length > MAX_MANIFEST:
        return None, -1
    total = HEADER_LEN + length + len(TAIL)
    if len(buf) - start < total:
        return None, total
    body = buf[start + HEADER_LEN:start + HEADER_LEN + length]
    if buf[start + HEADER_LEN + length:start + total] != TAIL:
        return None, -1
    if hashlib.sha256(body).hexdigest().encode("ascii") != header[16:80]:
        raise JobInvalid("manifest checksum mismatch")
    try:
        return json.loads(body.decode("ascii")), total
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise JobInvalid(f"manifest is not valid JSON: {exc}") from exc


def find_jobs(path: str) -> list[dict]:
    """All valid manifests found in the file (normally exactly one)."""
    found: list[dict] = []
    buf = b""
    for chunk in _chunks(path):
        buf += chunk
        pos = 0
        while True:
            i = buf.find(HEAD, pos)
            if i < 0:
                # keep a tail in case the header straddles two chunks
                buf = buf[-(len(HEAD) - 1):] if len(buf) >= len(HEAD) else buf
                break
            manifest, n = _parse_frame(buf, i)
            if manifest is not None:
                found.append(manifest)
                pos = i + n
            elif n > 0:
                buf = buf[i:]  # incomplete: wait for more data
                break
            else:
                pos = i + 1  # false positive
    return found


def read_job(path: str) -> dict:
    jobs = [j for j in find_jobs(path) if j.get("protocol") == "brender-job"]
    if not jobs:
        raise JobNotFound("no brender-job manifest in this file")
    jobs.sort(key=lambda j: str(j.get("job", {}).get("created", "")))
    manifest = jobs[-1]
    if int(manifest.get("version", 0)) != 1:
        raise JobInvalid(f"unsupported protocol version {manifest.get('version')}")
    return manifest


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    try:
        manifest = read_job(argv[0])
    except JobNotFound as exc:
        print(exc, file=sys.stderr)
        return 2
    except (JobInvalid, UnsupportedCompression) as exc:
        print(exc, file=sys.stderr)
        return 3
    if "--check" not in argv:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
