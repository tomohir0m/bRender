$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root "dist"
if (-not (Test-Path $dist)) { New-Item -ItemType Directory -Path $dist | Out-Null }

$manifest = Get-Content (Join-Path $root "blender_manifest.toml") -Raw
if ($manifest -notmatch '(?m)^version\s*=\s*"([^"]+)"') { throw "version not found in blender_manifest.toml" }
$version = $Matches[1]
$zipPath = Join-Path $dist ("bRender_v{0}.zip" -f $version)
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

# Build clean Blender 4.2+/5.x Extension zip (root files inside zip directly, plus brender/ compatibility)
$staging = Join-Path $dist "_stage"
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null

Copy-Item (Join-Path $root "blender_manifest.toml") $staging
Copy-Item (Join-Path $root "__init__.py") $staging
Copy-Item (Join-Path $root "core") $staging -Recurse
Copy-Item (Join-Path $root "ui") $staging -Recurse
Get-ChildItem $staging -Recurse -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zipPath -CompressionLevel Optimal
Remove-Item $staging -Recurse -Force

$fi = Get-Item $zipPath
Write-Output ("PACKAGED: {0} ({1:N1} KB)" -f $fi.FullName, ($fi.Length / 1KB))
