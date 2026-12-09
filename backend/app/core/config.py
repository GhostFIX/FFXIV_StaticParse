"""运行配置：全部来自环境变量，便于 Docker / Windows 便携包共用一套代码。

变量统一用 FFXIVSP_ 前缀；旧的 RAIDHUB_ 前缀仍作为回退读取，避免旧配置失效。
"""

from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is not None:
        return value
    legacy = name.replace("FFXIVSP_", "RAIDHUB_", 1)
    if legacy != name:
        value = os.getenv(legacy)
        if value is not None:
            return value
    return default


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


class Settings:
    def __init__(self) -> None:
        # 对外显示名：FastAPI 标题 / OpenAPI / 顶栏版本接口都使用这个字符串。
        self.app_name = "FFXIV固定队工具"
        # 技术包名：只在必须标识程序本身的技术场景使用（例如 FFLogs 的 User-Agent）；
        # 数据库表名、数据目录与旧配置前缀不随显示名变化。
        self.package_name = "FFXIV_StaticParse"
        # 发布版本标记：前端顶栏 / 页脚显示的就是这个字符串（/api/v1/health）。
        self.version = "0.2.0"

        # 桌面客户端 / 网页服务器模式
        # - desktop_mode：Electron 外壳启动；网页端只允许游客访问。
        # - desktop_token：Electron 主进程注入的随机令牌；带此请求头的本地请求视为管理员。
        # - guest_only：屏蔽口令登录，网页端只能看公开项目。
        self.desktop_mode = _env("FFXIVSP_DESKTOP_MODE", "0") == "1"
        self.desktop_token = _env("FFXIVSP_DESKTOP_TOKEN", "")
        self.guest_only = (_env("FFXIVSP_GUEST_ONLY", "0") == "1"
                           or bool(self.desktop_token))

        # 数据目录：SQLite 文件、备份都放这里；Docker 里挂 /data
        self.data_dir = Path(_env("FFXIVSP_DATA_DIR", "./data")).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.database_url = _env(
            "FFXIVSP_DATABASE_URL",
            f"sqlite:///{(self.data_dir / 'ffxivstaticparse.db').as_posix()}",
        )

        # 管理员初始口令（首次启动写入哈希后即忽略）
        self.admin_password = _env("FFXIVSP_ADMIN_PASSWORD", "admin123")

        # FFLogs
        self.fflogs_host = _env("FFXIVSP_FFLOGS_HOST", "cn")  # cn | global
        self.fflogs_client_id = _env("FFLOGS_CLIENT_ID", "")
        self.fflogs_client_secret = _env("FFLOGS_CLIENT_SECRET", "")
        self.http_timeout = _int("FFXIVSP_HTTP_TIMEOUT", 60)

        self.session_days = _int("FFXIVSP_SESSION_DAYS", 7)
        self.cookie_name = "ffxivstaticparse_admin"

        # 场次聚类阈值、排班宽限（分钟）
        self.session_gap_minutes = _int("FFXIVSP_SESSION_GAP_MINUTES", 30)
        self.schedule_grace_minutes = _int("FFXIVSP_SCHEDULE_GRACE_MINUTES", 30)

        # 日志监控轮询间隔（分钟）
        self.watch_interval_minutes = _int("FFXIVSP_WATCH_INTERVAL_MINUTES", 10)

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


settings = Settings()

