@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
set "LNKNAME=FFXIV_StaticParse.lnk"

echo === FFXIV_StaticParse 取消开机自启 ===

rem 幂等：两处都不存在时同样返回成功（重复执行不会报错、不会产生副作用）。

rem 1) 删除启动文件夹快捷方式
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LNK=%STARTUP%\%LNKNAME%"
if exist "%LNK%" (
  del /f /q "%LNK%" >nul 2>nul
  if exist "%LNK%" (
    echo [WARN] 删除启动快捷方式失败（文件被占用？）: %LNK%
  ) else (
    echo [OK] 已删除启动快捷方式: %LNK%
  )
) else (
  echo [SKIP] 启动快捷方式不存在，无需删除。
)

rem 2) 删除 HKCU Run 注册表项
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "FFXIV_StaticParse" >nul 2>nul
if errorlevel 1 (
  echo [SKIP] 注册表 Run 项不存在，无需删除。
) else (
  reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "FFXIV_StaticParse" /f >nul 2>nul
  reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "FFXIV_StaticParse" >nul 2>nul
  if errorlevel 1 (
    echo [OK] 已删除 HKCU Run: FFXIV_StaticParse
  ) else (
    echo [WARN] 删除注册表 Run 项失败（可能被策略锁定）。
  )
)

echo.
echo 完成：下次登录 Windows 不会再自动启动 FFXIV_StaticParse。
echo 如需恢复，请运行同目录的「设置开机自启.bat」。
pause
exit /b 0
