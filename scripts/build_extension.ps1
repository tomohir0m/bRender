$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root "dist"
if (-not (Test-Path $dist)) { New-Item -ItemType Directory -Path $dist | Out-Null }

$manifest = Get-Content (Join-Path $root "blender_manifest.toml") -Raw
if ($manifest -notmatch '(?m)^version\s*=\s*"([^"]+)"') { throw "version not found in blender_manifest.toml" }
$version = $Matches[1]
$zipPath = Join-Path $dist ("bRender_v{0}.zip" -f $version)
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

# Build clean cross-platform (Windows / macOS / Linux) Blender 4.2+/5.x Extension zip.
# NOTE: PowerShell 5.1 Compress-Archive writes Windows backslashes ('\') into ZIP entries,
# which breaks extraction & module imports on macOS/Linux. Always write POSIX '/' paths!
$staging = Join-Path $dist "_stage"
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null

Copy-Item (Join-Path $root "blender_manifest.toml") $staging
Copy-Item (Join-Path $root "__init__.py") $staging
Copy-Item (Join-Path $root "core") $staging -Recurse
Copy-Item (Join-Path $root "ui") $staging -Recurse
Get-ChildItem $staging -Recurse -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem $staging -Recurse -Filter "*.pyc" | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem $staging -Recurse -Filter ".DS_Store" | Remove-Item -Force -ErrorAction SilentlyContinue

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$stagingFull = (Resolve-Path $staging).Path.TrimEnd('\', '/')
$fs = [System.IO.File]::Open($zipPath, [System.IO.FileMode]::Create)
try {
    $archive = New-Object System.IO.Compression.ZipArchive($fs, [System.IO.Compression.ZipArchiveMode]::Create, $false)
    try {
        # Emit explicit POSIX directory entries first so macOS/Linux extractors always create subdirectories
        $dirs = Get-ChildItem $staging -Recurse -Directory | Sort-Object FullName
        foreach ($d in $dirs) {
            $rel = $d.FullName.Substring($stagingFull.Length + 1).Replace('\', '/') + '/'
            $entry = $archive.CreateEntry($rel)
            # Unix directory permissions (0o40755 << 16)
            $entry.ExternalAttributes = (0x41ED -shl 16)
        }
        $files = Get-ChildItem $staging -Recurse -File | Sort-Object FullName
        foreach ($f in $files) {
            $rel = $f.FullName.Substring($stagingFull.Length + 1).Replace('\', '/')
            $entry = $archive.CreateEntry($rel, [System.IO.Compression.CompressionLevel]::Optimal)
            # Unix regular file permissions (0o100644 << 16)
            $entry.ExternalAttributes = (0x81A4 -shl 16)
            $inStream = [System.IO.File]::OpenRead($f.FullName)
            try {
                $outStream = $entry.Open()
                try {
                    $inStream.CopyTo($outStream)
                } finally {
                    $outStream.Dispose()
                }
            } finally {
                $inStream.Dispose()
            }
        }
    } finally {
        $archive.Dispose()
    }
} finally {
    $fs.Dispose()
}

Remove-Item $staging -Recurse -Force

# Verify POSIX path hygiene (no backslashes allowed anywhere in entry names)
$verifyArchive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    foreach ($e in $verifyArchive.Entries) {
        if ($e.FullName.Contains('\')) {
            throw "Invalid Windows backslash path in ZIP entry: $($e.FullName)"
        }
    }
    $entryCount = $verifyArchive.Entries.Count
} finally {
    $verifyArchive.Dispose()
}

$fi = Get-Item $zipPath
Write-Output ("PACKAGED: {0} ({1:N1} KB, {2} POSIX entries)" -f $fi.FullName, ($fi.Length / 1KB), $entryCount)
