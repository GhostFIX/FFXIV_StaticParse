# 构建 Windows 便携包：生成 onedir 目录并复制到工作区的 deploy/windows/FFXIVStaticParse/
# 源码在 Github/backend；本地 venv / dist / build 与发布产物在工作区根目录。
$ErrorActionPreference = "Stop"
$Backend = Split-Path $PSScriptRoot -Parent          # <workspace>/Github/backend
$Github = Split-Path $Backend -Parent                # <workspace>/Github
$Workspace = Split-Path $Github -Parent              # <workspace>
$LocalBackend = Join-Path $Workspace "backend"
$Python = Join-Path $LocalBackend ".venv\Scripts\python.exe"
$PyInstaller = Join-Path $LocalBackend ".venv\Scripts\pyinstaller.exe"
$DistDir = Join-Path $LocalBackend "dist"
$WorkDir = Join-Path $LocalBackend "build"
Set-Location $Backend

if (-not (Test-Path $Python)) {
    New-Item -ItemType Directory -Force -Path $LocalBackend | Out-Null
    python -m venv (Join-Path $LocalBackend ".venv")
}
& $Python -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "依赖安装失败" }

$staticDir = (Resolve-Path "static").Path
$skillsDir = (Resolve-Path "data/skills").Path
New-Item -ItemType Directory -Force -Path $DistDir, $WorkDir | Out-Null
& $PyInstaller --noconfirm --clean --onedir --name FFXIVStaticParse `
    --distpath $DistDir --workpath $WorkDir --specpath $WorkDir `
    --add-data "$staticDir;static" `
    --add-data "$skillsDir;data/skills" `
    --hidden-import sqlalchemy.dialects.sqlite `
    --collect-all uvicorn `
    run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

$targetRoot = Join-Path $Workspace "deploy\windows"
$target = Join-Path $targetRoot "FFXIVStaticParse"
New-Item -ItemType Directory -Force -Path $targetRoot | Out-Null
if (Test-Path $target) { Remove-Item -Recurse -Force $target }
Copy-Item (Join-Path $DistDir "FFXIVStaticParse") $target -Recurse
Write-Host "OK -> $((Resolve-Path (Join-Path $target 'FFXIVStaticParse.exe')).Path)"
