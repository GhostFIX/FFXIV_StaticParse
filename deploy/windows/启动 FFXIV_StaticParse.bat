@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist "%~dp0FFXIV_StaticParse\FFXIV_StaticParse.exe" (
  echo [ERROR] FFXIV_StaticParse\FFXIV_StaticParse.exe not found. Keep this folder structure.
  pause
  endlocal
  exit /b 1
)

if not defined FFXIVSP_DATA_DIR set "FFXIVSP_DATA_DIR=%~dp0data"

rem If the port is not set explicitly, read [server] port from config.ini so that
rem the preflight check and the browser target the same port the server will use.
if not defined FFXIVSP_PORT if exist "%~dp0config.ini" (
  set "FFXIVSP_CFG=%~dp0config.ini"
  for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$p=$env:FFXIVSP_CFG; $s=$false; Get-Content -LiteralPath $p | ForEach-Object { if ($_ -match '^\s*\[.+\]\s*$') { $s = ($_.Trim() -eq '[server]') } elseif ($s -and $_ -match '^\s*port\s*=\s*[0-9]+\s*$') { ($_ -replace '^\s*port\s*=\s*','').Trim() } }"`) do set "FFXIVSP_PORT=%%P"
)
if not defined FFXIVSP_PORT set "FFXIVSP_PORT=8000"

rem Preflight: if the same app is already serving this port, just open /manage.
rem If the port is occupied by something else, stop before starting a second instance.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$port='%FFXIVSP_PORT%'; $url='http://127.0.0.1:'+$port+'/api/v1/health'; $same=$false; $listening=$false; for ($i=0; $i -lt 3; $i++) { try { $r=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2; if ($r.Content -match 'FFXIV_StaticParse') { $same=$true; break } else { $listening=$true; break } } catch { $open=$false; try { $c=New-Object Net.Sockets.TcpClient; $iar=$c.BeginConnect('127.0.0.1',$port,$null,$null); if ($iar.AsyncWaitHandle.WaitOne(700)) { try { $c.EndConnect($iar); $open=$true } catch { } }; $c.Close() } catch { }; if (-not $open) { $listening=$false; break }; $listening=$true; Start-Sleep -Milliseconds 600 } }; if ($same) { exit 10 }; if ($listening) { exit 11 }; exit 12" >nul 2>&1
set "PREFLIGHT=%ERRORLEVEL%"

if "%PREFLIGHT%"=="10" (
  echo FFXIV_StaticParse 已经在运行，正在打开管理页面：http://127.0.0.1:%FFXIVSP_PORT%/manage
  start "" "http://127.0.0.1:%FFXIVSP_PORT%/manage"
  endlocal
  exit /b 0
)

if "%PREFLIGHT%"=="11" (
  echo.
  echo [错误] 端口 %FFXIVSP_PORT% 已被占用，且不是 FFXIV_StaticParse 服务。
  echo        为避免启动第二个实例或与其他程序冲突，本次不启动。
  echo        请关闭占用该端口的程序，或修改 config.ini 中的 [server] port 后重试。
  echo.
  pause
  endlocal
  exit /b 1
)

rem Open /manage only after /api/v1/health is ready (max 60s), instead of a fixed delay.
start "" powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command "$port='%FFXIVSP_PORT%'; $url='http://127.0.0.1:'+$port+'/api/v1/health'; $deadline=(Get-Date).AddSeconds(60); while ((Get-Date) -lt $deadline) { try { $r=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2; if ($r.Content -match 'FFXIV_StaticParse') { Start-Process ('http://127.0.0.1:'+$port+'/manage'); break } } catch { }; Start-Sleep -Milliseconds 800 }"

echo FFXIV_StaticParse starting at http://127.0.0.1:%FFXIVSP_PORT%/manage ...
"%~dp0FFXIV_StaticParse\FFXIV_StaticParse.exe"

echo.
echo FFXIV_StaticParse exited.
pause
endlocal
