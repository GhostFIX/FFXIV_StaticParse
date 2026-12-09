@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
set "TARGET=%~dp0启动 FFXIV_StaticParse.bat"
set "LNKNAME=FFXIV_StaticParse.lnk"

echo === FFXIV_StaticParse 开机自启 ===

if not exist "%TARGET%" (
  echo [ERROR] 找不到 "启动 FFXIV_StaticParse.bat"（应与本文件在同一目录）。
  pause
  exit /b 1
)

rem 1) 启动文件夹快捷方式（登录时由资源管理器拉起）
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
if not exist "%STARTUP%" mkdir "%STARTUP%" >nul 2>nul
powershell -NoProfile -NonInteractive -Command ^
  "$ws = New-Object -ComObject WScript.Shell; $lnk = $ws.CreateShortcut('%STARTUP%\%LNKNAME%'); $lnk.TargetPath = '%TARGET%'; $lnk.WorkingDirectory = '%~dp0'; $lnk.Save()"
if errorlevel 1 (
  echo [WARN] 创建启动文件夹快捷方式失败，将只写注册表。
) else (
  echo [OK] 已创建启动快捷方式: %STARTUP%\%LNKNAME%
)

rem 2) HKCU Run 注册表项（与设置页开关同一落点，重复执行会覆盖成同一值）
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "FFXIV_StaticParse" /t REG_SZ /d "\"%TARGET%\"" /f >nul
if errorlevel 1 (
  echo [WARN] 写入注册表 Run 项失败。
) else (
  echo [OK] 已写入 HKCU Run: FFXIV_StaticParse
)

echo.
echo 完成：下次登录 Windows 会自动启动 FFXIV_StaticParse。
echo 如需取消，请运行同目录的「取消开机自启.bat」。
pause
exit /b 0
