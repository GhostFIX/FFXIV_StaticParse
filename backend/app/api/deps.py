"""路由依赖：数据库会话、管理员鉴权、审计写入。"""

from __future__ import annotations

import hmac

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.db import get_db
from ..core.security import verify_token
from ..models import AppSetting, AuditLog, Project
from ..models import now_ms
from ..services.lifecycle import READ_ONLY_MESSAGE, is_project_ended


def get_secret(db: Session) -> str:
    row = db.get(AppSetting, "secret_key")
    return row.value if row else ""


# 0.2.0-beta4：管理员会话版本。改密码时 +1，旧管理员 Cookie（payload 里带旧 ver）
# 立即失效；项目口令 Cookie 用另一类 sub，不受影响。
ADMIN_SESSION_VERSION_KEY = "admin_session_version"


def admin_session_version(db: Session) -> int:
    row = db.get(AppSetting, ADMIN_SESSION_VERSION_KEY)
    try:
        return int(row.value) if row else 0
    except (TypeError, ValueError):
        return 0


def is_admin(request: Request, db: Session) -> bool:
    # 桌面客户端：Electron 主进程只给发往本机后端的请求注入随机令牌。
    # 该令牌只存在于 Electron 主进程与后端环境变量中，网页访客拿不到。
    desktop_token = request.headers.get("x-ffxivsp-desktop-token", "")
    if desktop_token and settings.desktop_token:
        if hmac.compare_digest(desktop_token, settings.desktop_token):
            return True
    # 桌面版网页端强制游客：即使浏览器里残留旧管理员 Cookie，也不认。
    if settings.guest_only:
        return False
    token = request.cookies.get(settings.cookie_name, "")
    secret = get_secret(db)
    payload = verify_token(token, secret) if token and secret else None
    if not payload or payload.get("sub") != "admin":
        return False
    try:
        token_version = int(payload.get("ver", 0))
    except (TypeError, ValueError):
        return False
    return token_version == admin_session_version(db)


def current_admin(request: Request, db: Session = Depends(get_db)) -> bool:
    if not is_admin(request, db):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要管理员登录")
    return True


def audit(db: Session, action: str, target_type: str | None = None, target_id: int | None = None,
          detail: str | None = None, actor_type: str = "admin", actor_id: int | None = None) -> None:
    db.add(AuditLog(actor_type=actor_type, actor_id=actor_id, action=action,
                    target_type=target_type, target_id=target_id, detail_json=detail,
                    created_at=now_ms()))


def project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def ensure_project_writable(db: Session, project_id: int) -> None:
    """0.1.8：固定队结束（归档）后项目只读，所有写接口统一返回 409。"""
    if is_project_ended(db, project_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=READ_ONLY_MESSAGE)


def ensure_project_access(request: Request, db: Session, project: Project) -> None:
    """public 直接放行；password 校验项目口令 Cookie；admin 只认管理员会话。"""
    if project.access_mode == "public":
        return
    if project.access_mode == "admin":
        current_admin(request, db)
        return
    token = request.cookies.get(f"ffxivstaticparse_p_{project.id}", "")
    secret = get_secret(db)
    payload = verify_token(token, secret) if token and secret else None
    if not payload or payload.get("sub") != f"project:{project.id}":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="该项目需要访问口令")


def ensure_project_or_admin(request: Request, db: Session, project: Project) -> None:
    """管理员或项目访问者均可（管理员不必再输项目口令）。"""
    if is_admin(request, db):
        return
    ensure_project_access(request, db, project)
