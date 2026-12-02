"""Generate a Blender 4.2+ static extension repository (`index.json` and `index.html`).

Produces output compatible with `blender --command extension server-generate` without
requiring a full Blender binary in CI.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import tomllib
import zipfile
from pathlib import Path
from typing import Any

_MANIFEST_FIELDS = (
    "schema_version",
    "id",
    "name",
    "tagline",
    "version",
    "type",
    "maintainer",
    "license",
    "blender_version_min",
    "blender_version_max",
    "website",
    "copyright",
    "permissions",
    "tags",
    "platforms",
)
_VER_RE = re.compile(r"^v?(\d+(?:\.\d+)*)$")


def _version_key(version: str) -> tuple[int, ...]:
    match = _VER_RE.match(str(version or "").strip())
    if not match:
        return (0,)
    return tuple(int(p) for p in match.group(1).split("."))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(256 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _read_manifest_from_zip(zip_path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path, "r") as zf:
        target = None
        for info in zf.infolist():
            norm = info.filename.replace("\\", "/").lstrip("/")
            if norm == "blender_manifest.toml":
                target = info
                break
        if target is None:
            raise ValueError(f"blender_manifest.toml not found in {zip_path.name}")
        raw = zf.read(target.filename)
    return tomllib.loads(raw.decode("utf-8"))


def build_package_entry(zip_path: Path, archive_url: str | None = None) -> dict[str, Any]:
    manifest = _read_manifest_from_zip(zip_path)
    entry: dict[str, Any] = {}
    for key in _MANIFEST_FIELDS:
        if key in manifest:
            entry[key] = manifest[key]
    for required in ("schema_version", "id", "name", "tagline", "version", "type", "maintainer", "license", "blender_version_min"):
        if required not in entry:
            raise ValueError(f"Missing required manifest field '{required}' in {zip_path.name}")
    entry["archive_url"] = archive_url or f"./{zip_path.name}"
    entry["archive_size"] = zip_path.stat().st_size
    entry["archive_hash"] = f"sha256:{_sha256_file(zip_path)}"
    return entry


def generate_repo(repo_dir: Path, repo_url: str = "https://tomohir0m.github.io/bRender/index.json") -> dict[str, Any]:
    zips = sorted(p for p in repo_dir.iterdir() if p.is_file() and p.suffix.lower() == ".zip")
    entries = [build_package_entry(z) for z in zips]
    entries.sort(key=lambda e: (str(e.get("id", "")), _version_key(str(e.get("version", "")))), reverse=True)

    payload: dict[str, Any] = {
        "version": "v1",
        "blocklist": [],
        "data": entries,
    }
    index_json = repo_dir / "index.json"
    index_json.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")

    rows = []
    for item in entries:
        ver = html.escape(str(item["version"]))
        name = html.escape(str(item["name"]))
        tagline = html.escape(str(item["tagline"]))
        url = html.escape(str(item["archive_url"]))
        size_kb = item["archive_size"] / 1024.0
        rows.append(
            f"<li><strong>{name}</strong> v{ver} — {tagline} "
            f'(<a href="{url}">download zip</a>, {size_kb:.1f} KB)</li>'
        )
    escaped_repo_url = html.escape(repo_url)
    html_text = f"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>bRender — Blender Extension Repository</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 720px; margin: 40px auto; padding: 0 20px; line-height: 1.6; color: #1f2328; }}
    code {{ background: #f6f8fa; padding: 2px 6px; border-radius: 4px; }}
    pre {{ background: #f6f8fa; padding: 12px 16px; border-radius: 6px; overflow-x: auto; }}
  </style>
</head>
<body>
  <h1>bRender — Blender Extension Repository</h1>
  <p>Blender 4.2 以降の「エクステンション」から bRender を自動アップデートするための静的リポジトリです。</p>
  <h2>Blender への登録手順</h2>
  <ol>
    <li>Blender で <code>編集 → プリファレンス → システム → ネットワーク → オンラインアクセスを許可</code> をオンにします。</li>
    <li><code>プリファレンス → エクステンション → リポジトリ → + → リモートリポジトリを追加</code> を開きます。</li>
    <li>URL に次を入力します：</li>
  </ol>
  <pre>{escaped_repo_url}</pre>
  <p>「起動時に更新を確認」をオンにして追加すると、Blender のエクステンション画面から最新版の bRender をワンクリックで更新できます。</p>
  <h2>公開パッケージ</h2>
  <ul>
    {"".join(rows) if rows else "<li>パッケージがありません</li>"}
  </ul>
</body>
</html>
"""
    (repo_dir / "index.html").write_text(html_text, encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Blender extension static repository index.")
    parser.add_argument("--repo-dir", required=True, type=Path, help="Directory containing extension .zip archive(s).")
    parser.add_argument(
        "--repo-url",
        default="https://tomohir0m.github.io/bRender/index.json",
        help="Public index.json URL shown in index.html.",
    )
    args = parser.parse_args()
    payload = generate_repo(args.repo_dir, repo_url=args.repo_url)
    print(f"Generated {args.repo_dir / 'index.json'} with {len(payload['data'])} package(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
