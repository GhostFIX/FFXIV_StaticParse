from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import (
    auth, backup, characters, day_notes, dps, fights, jobs, phase,
    planning, projects, report, reports, schedule, skills, stats, system, watches,
)
from .core.config import settings
from .core.db import SessionLocal, init_db
from .core.security import hash_password, new_token
from .models import AppSetting, now_ms
from .services.applog import setup_logging
from .services.watch import run_all_watches

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def bootstrap() -> None:
    """首次启动写入会话密钥与管理员口令哈希。"""
    with SessionLocal() as db:
        if not db.get(AppSetting, "secret_key"):
            db.add(AppSetting(key="secret_key", value=new_token(32), updated_at=now_ms()))
        if not db.get(AppSetting, "admin_password_hash"):
            db.add(AppSetting(key="admin_password_hash",
                              value=hash_password(settings.admin_password), updated_at=now_ms()))
        if not db.get(AppSetting, "fflogs_host"):
            db.add(AppSetting(key="fflogs_host", value=settings.fflogs_host, updated_at=now_ms()))
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    init_db()
    bootstrap()
    scheduler = None
    if settings.watch_interval_minutes > 0:
        scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
        scheduler.add_job(run_all_watches, IntervalTrigger(minutes=settings.watch_interval_minutes),
                          id="report-watches", max_instances=1, coalesce=True)
        scheduler.start()
    try:
        yield
    finally:
        if scheduler:
            scheduler.shutdown(wait=False)


_docs_enabled = not settings.guest_only
app = FastAPI(
    title=settings.app_name, version=settings.version, lifespan=lifespan,
    # 桌面版（guest_only）不暴露 Swagger / ReDoc / OpenAPI schema，减少攻击面。
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)


@app.middleware("http")
async def security_headers(request, call_next):
    """基础安全响应头；不引入 CSP，避免破坏报表导出 / 内联主题脚本。"""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response

app.include_router(auth.router, prefix="/api/v1")
app.include_router(characters.router, prefix="/api/v1")
app.include_router(projects.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(schedule.router, prefix="/api/v1")
app.include_router(planning.router, prefix="/api/v1")
app.include_router(day_notes.router, prefix="/api/v1")
app.include_router(fights.router, prefix="/api/v1")
app.include_router(dps.router, prefix="/api/v1")
app.include_router(skills.router, prefix="/api/v1")
app.include_router(stats.router, prefix="/api/v1")
app.include_router(report.router, prefix="/api/v1")
app.include_router(backup.router, prefix="/api/v1")
app.include_router(watches.router, prefix="/api/v1")
app.include_router(phase.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(system.router, prefix="/api/v1")

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

SKILL_ICON_DIR = Path(__file__).resolve().parent.parent / "data" / "skills" / "icons"
if SKILL_ICON_DIR.exists():
    app.mount("/skill-icons", StaticFiles(directory=SKILL_ICON_DIR), name="skill-icons")


@app.get("/api/v1/health")
def health() -> dict:
    # app = 对外显示名；package = 技术包名（供日志 / 诊断识别）。
    # desktop / guest_only 供前端区分 Electron 管理员模式与网页游客模式。
    return {"ok": True, "app": settings.app_name,
            "package": settings.package_name, "version": settings.version,
            "desktop": settings.desktop_mode, "guest_only": settings.guest_only}


# 0.1.5：SPA 只在这两个入口提供；GET / 返回 404（不做重定向）。
@app.get("/manage", include_in_schema=False)
def manage_spa() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/p/{project_id}", include_in_schema=False)
def project_spa(project_id: str) -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
