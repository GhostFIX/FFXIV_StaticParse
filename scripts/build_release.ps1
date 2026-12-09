# Build the release and refresh the local release-copy testcase.
#
# Layout:
#   <workspace>/Github/        git worktree root (this repository)
#   <workspace>/backend/       local venv / tests / dist / build / runtime data
#   <workspace>/deploy/        local release zip + unpacked app
#   <workspace>/testcase/      local release-copy testcase (not in git)
#
# Release zip: <workspace>/deploy/windows/FFXIV_StaticParse-windows-x64-v<version>.zip
#
# The testcase DB is bootstrapped once from
# <workspace>/backend/tests/fixtures/downloaded_case/ffxivstaticparse.db and then retained.
# Packaging updates app files only; it never overwrites data/.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File Github\scripts\build_release.ps1
#   powershell -ExecutionPolicy Bypass -File Github\scripts\build_release.ps1 -SkipTests

param(
    [string]$Version = "",
    [switch]$SkipTests,
    [switch]$TestcaseOnly
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot          # <workspace>/Github
$Workspace = Split-Path -Parent $Root             # <workspace>
$Backend = Join-Path $Root "backend"              # source
$LocalBackend = Join-Path $Workspace "backend"    # local venv / tests / dist / build
$Python = Join-Path $LocalBackend ".venv\Scripts\python.exe"
$PyInstaller = Join-Path $LocalBackend ".venv\Scripts\pyinstaller.exe"
$DistDir = Join-Path $LocalBackend "dist"
$WorkDir = Join-Path $LocalBackend "build"
$Deploy = Join-Path $Workspace "deploy\windows"
$DeploySource = Join-Path $Root "deploy\windows"
$TestcaseRoot = Join-Path $Workspace "testcase\FFXIV_StaticParse-windows-x64"
$TestcaseData = Join-Path $TestcaseRoot "data"
$FixtureDb = Join-Path $LocalBackend "tests\fixtures\downloaded_case\ffxivstaticparse.db"
$FixtureManifest = Join-Path $LocalBackend "tests\fixtures\downloaded_case\manifest.json"

if (-not (Test-Path $Python)) { throw "Python venv not found: $Python" }
if (-not (Test-Path $PyInstaller)) { throw "PyInstaller not found: $PyInstaller" }
if (-not (Test-Path $FixtureDb)) { throw "bootstrap fixture DB missing: $FixtureDb" }

if (-not $Version) {
    Push-Location $Backend
    try {
        $Version = (& $Python -c "from app.core.config import settings; print(settings.version)").Trim()
    } finally { Pop-Location }
}
if (-not $Version) { throw "Unable to determine version" }
Write-Host "== FFXIV固定队工具 $Version =="

# Bootstrap the independent testcase DB once. Later runs preserve it.
if (-not (Test-Path (Join-Path $TestcaseData "ffxivstaticparse.db"))) {
    Write-Host "== Bootstrap testcase DB =="
    New-Item -ItemType Directory -Path $TestcaseData -Force | Out-Null
    Copy-Item $FixtureDb (Join-Path $TestcaseData "ffxivstaticparse.db")
    if (Test-Path $FixtureManifest) {
        Copy-Item $FixtureManifest (Join-Path $TestcaseData "manifest.json")
    }
}

if (-not $SkipTests) {
    Write-Host "== Run tests =="
    Push-Location $Backend
    try {
        & $Python -m pytest (Join-Path $LocalBackend "tests") -q
        if ($LASTEXITCODE -ne 0) { throw "tests failed" }
    } finally { Pop-Location }
}

Write-Host "== Build PyInstaller onedir =="
Push-Location $Backend
try {
    $staticDir = (Resolve-Path "static").Path
    $skillsDir = (Resolve-Path "data\skills").Path
    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
    New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
    & $PyInstaller `
        --noconfirm --clean --onedir --name FFXIV_StaticParse `
        --distpath $DistDir --workpath $WorkDir --specpath $WorkDir `
        --add-data "$staticDir;static" `
        --add-data "$skillsDir;data/skills" `
        --hidden-import sqlalchemy.dialects.sqlite `
        --collect-all uvicorn `
        run.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
} finally { Pop-Location }

Write-Host "== Stage deploy =="
New-Item -ItemType Directory -Path $Deploy -Force | Out-Null
Copy-Item (Join-Path $DeploySource "*") $Deploy -Force
$AppDir = Join-Path $Deploy "FFXIV_StaticParse"
if (Test-Path $AppDir) { Remove-Item $AppDir -Recurse -Force }
Copy-Item (Join-Path $DistDir "FFXIV_StaticParse") $AppDir -Recurse
Get-ChildItem $Deploy -Filter "*.zip" -ErrorAction SilentlyContinue | Remove-Item -Force

$ReleaseFiles = Get-ChildItem $Deploy -Force | Where-Object {
    $_.Name -ne "data" -and $_.Name -notlike "*.zip" -and $_.Name -ne "testcase"
}
$Zip = Join-Path $Deploy "FFXIV_StaticParse-windows-x64-v$Version.zip"
if (-not $TestcaseOnly) {
    Compress-Archive -Path ($ReleaseFiles | ForEach-Object { $_.FullName }) -DestinationPath $Zip -CompressionLevel Optimal -Force
}

Write-Host "== Sync local release-copy testcase =="
New-Item -ItemType Directory -Path $TestcaseRoot -Force | Out-Null
Get-ChildItem $TestcaseRoot -Force | Where-Object { $_.Name -ne "data" } | Remove-Item -Recurse -Force
foreach ($item in $ReleaseFiles) {
    Copy-Item $item.FullName $TestcaseRoot -Recurse -Force
}

if ($TestcaseOnly) {
    Write-Host "== Testcase only: no release zip =="
    Write-Host "== Testcase $TestcaseRoot =="
    exit 0
}

$Hash = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
Write-Host "== Built $Zip =="
Write-Host "SHA256 $Hash"
Write-Host "== Testcase $TestcaseRoot =="
exit 0
