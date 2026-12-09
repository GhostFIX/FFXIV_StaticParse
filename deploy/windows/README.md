# FFXIVStaticParse · Windows 便携包

> **新用户请优先使用 Electron 免安装版**（`FFXIVStaticParse-<版本>-portable.exe`，见仓库根 [README](../../README.md)）。本目录是 Python + bat 的旧版便携包，仅保留给无法运行 Electron 的旧环境或调试使用。

给「不想装 Docker、也不装 Python」的机器用。exe 内嵌 Python 与前端静态资源。

## 组成

```
deploy/windows/
├─ FFXIV_StaticParse/
│  ├─ FFXIV_StaticParse.exe         主程序
│  └─ _internal/          运行时依赖（不要删）
├─ FFXIVStaticParse-windows-x64-*.zip  打包好的便携包（Release 同款）
├─ config.ini.example     端口/数据目录模板（复制为 config.ini 生效）
├─ 启动 FFXIVStaticParse.bat       双击启动，2 秒后自动打开浏览器
├─ 设置开机自启.bat       在“启动”文件夹放快捷方式
├─ data/                  首次运行后自动生成（SQLite）
└─ README.md
```

> 采用 **onedir**（文件夹）而不是单文件 exe：启动快、不往临时目录解压，避免杀软拦截与权限问题。

## 使用

1. 在开发机的工作区根目录执行：

   ```powershell
   cd <工作区>\FFXIVStaticParse
   powershell -ExecutionPolicy Bypass -File Github\scripts\build_release.ps1
   ```

   产物会复制到工作区的 `deploy\windows\FFXIV_StaticParse\`。

2. 把整个 `windows/` 目录拷到目标机器（保持 `FFXIV_StaticParse/` 结构）。
3. 配置 FFLogs 凭证（任选其一）：
   - 在系统环境变量里设置 `FFLOGS_CLIENT_ID` / `FFLOGS_CLIENT_SECRET`；
   - 或者用记事本打开 `启动 FFXIVStaticParse.bat`，在 `set FFXIVSP_PORT=8000` 下面加两行 `set FFLOGS_CLIENT_ID=...`。
4. 双击 `启动 FFXIVStaticParse.bat`，浏览器打开 <http://127.0.0.1:8000/manage>。
5. 需要开机自启，双击 `设置开机自启.bat`。
6. 想换端口/仅本机访问：把 `config.ini.example` 复制成 `config.ini`，改 `port` / `host` / `data_dir` 后重启。

## 说明

- 数据全在 `data/ffxivstaticparse.db`，备份就是复制这个文件。
- 局域网访问：手机/队友用 `http://<这台机器的 IP>:8000`；需要先放行防火墙 8000 端口。
- 首次运行可能被 Windows Defender/SmartScreen 拦一下（PyInstaller 的常见现象），选择“仍要运行”即可。
- 升级：替换 `FFXIV_StaticParse/` 目录，`data/` 不动。

## 安全提示

- 旧版便携包没有 Electron 版的游客模式隔离；默认 `config.ini` 可能监听 `0.0.0.0`，管理员口令默认 `admin123`。请只在本机或可信内网使用，部署前修改口令；不需要局域网访问时把 `host` 改成 `127.0.0.1`。
- 完整审计与建议见 [网络安全审计](../../docs/security-audit-2026-12-08.md)：**建议以自用为主，不要直接暴露到公网。**

