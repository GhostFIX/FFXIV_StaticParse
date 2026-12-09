"""开发 / 打包入口：python run.py 或双击 FFXIVStaticParse.exe。

可选的 config.ini（放在 exe / 工作目录旁）：

    [server]
    host = 0.0.0.0
    port = 8000
    data_dir = ./data

环境变量优先于 config.ini。
"""

from __future__ import annotations

import configparser
import os
import socket
import sys
from pathlib import Path


def load_local_config() -> None:
    path = Path.cwd() / "config.ini"
    if not path.exists():
        return
    parser = configparser.ConfigParser()
    try:
        parser.read(path, encoding="utf-8-sig")
    except Exception:
        return
    if not parser.has_section("server"):
        return
    if parser.has_option("server", "host"):
        os.environ.setdefault("FFXIVSP_HOST", parser.get("server", "host").strip())
    if parser.has_option("server", "port"):
        os.environ.setdefault("FFXIVSP_PORT", parser.get("server", "port").strip())
    if parser.has_option("server", "data_dir"):
        raw = parser.get("server", "data_dir").strip()
        target = Path(raw)
        if not target.is_absolute():
            target = (Path.cwd() / target).resolve()
        os.environ.setdefault("FFXIVSP_DATA_DIR", str(target))


def _bind_one(host: str, port: int) -> str | None:
    """尝试绑定一个地址；所有解析结果都可绑定时返回 None。"""
    try:
        infos = socket.getaddrinfo(host or None, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        return f"无法解析监听地址 {host}：{exc}"
    last_error = "未知错误"
    for family, socktype, proto, _, sockaddr in infos:
        sock = socket.socket(family, socktype, proto)
        bound = False
        try:
            sock.bind(sockaddr)
            bound = True
        except OSError as exc:
            last_error = str(exc)
        finally:
            sock.close()
        if not bound:
            return last_error
    return None


def _probe_loopback(port: int, timeout: float = 0.3) -> bool:
    """127.0.0.1 上是否已有服务监听（Windows 允许通配地址与具体地址同时绑定）。"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _bind_error(host: str, port: int) -> str | None:
    """尝试绑定 host:port；端口可用返回 None，被占用时返回错误文本。

    只做预检，不设置 SO_REUSEADDR，避免在 Windows 上把已占用的端口误判为空闲。
    通配地址（0.0.0.0 / ::）额外检查回环地址，防止别的程序只监听 127.0.0.1 时漏判。
    """
    if _probe_loopback(port):
        return f"127.0.0.1:{port} 已有服务在监听"
    targets = [host]
    if host in {"", "0.0.0.0"}:
        targets.append("127.0.0.1")
    elif host == "::":
        targets.extend(["::1", "127.0.0.1"])
    seen: set[str] = set()
    for target in targets:
        if target in seen:
            continue
        seen.add(target)
        error = _bind_one(target, port)
        if error is not None:
            return error
    return None


def ensure_port_available(host: str, port: int) -> None:
    """启动前预检端口；只报告占用情况，不结束任何其他进程。"""
    error = _bind_error(host, port)
    if error is None:
        return
    print(
        f"[错误] 无法启动 FFXIV固定队工具：端口 {port} 已被占用（监听地址 {host}）。\n"
        f"       详情：{error}\n"
        f"       请修改程序目录下 config.ini 中 [server] 的 port（或设置环境变量 FFXIVSP_PORT），\n"
        f"       或关闭占用该端口的程序后重试；本程序不会结束其他进程。",
        file=sys.stderr,
        flush=True,
    )
    sys.exit(1)


def _read_port() -> int:
    raw = os.getenv("FFXIVSP_PORT", "8000").strip()
    try:
        port = int(raw)
    except ValueError:
        print(f"[错误] FFXIVSP_PORT 不是合法端口：{raw!r}", file=sys.stderr, flush=True)
        sys.exit(1)
    if not 1 <= port <= 65535:
        print(f"[错误] 端口超出范围（应为 1-65535）：{port}", file=sys.stderr, flush=True)
        sys.exit(1)
    return port


load_local_config()

import uvicorn  # noqa: E402

from app.main import app  # noqa: E402

if __name__ == "__main__":
    host = os.getenv("FFXIVSP_HOST", "0.0.0.0").strip() or "0.0.0.0"
    port = _read_port()
    ensure_port_available(host, port)

    manage_host = "127.0.0.1" if host in {"0.0.0.0", "::", "[::]"} else host
    print(f"FFXIV固定队工具 {app.version} 启动中：http://{manage_host}:{port}/manage", flush=True)
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level=os.getenv("FFXIVSP_LOG_LEVEL", "info"),
    )
