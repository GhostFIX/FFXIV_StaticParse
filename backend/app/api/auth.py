from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.db import get_db
from ..core.security import hash_password, sign_token, verify_password
from ..models import AppSetting
from ..models import now_ms
from ..schemas import LoginIn, MeOut, SettingsIn, SettingsOut
from ..services import applog
from ..services.prefs import (
    get_preview_concurrency, set_preview_concurrency,
)
from .deps import (
    ADMIN_SESSION_VERSION_KEY, admin_session_version, audit, current_admin, get_secret,
)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)) -> MeOut:
    if settings.guest_only:
        raise HTTPException(status_code=403,
                            detail="网页端仅游客模式；管理功能请在桌面客户端中使用")
    row = db.get(AppSetting, "admin_password_hash")
    if not row or not verify_password(body.password, row.value):
        raise HTTPException(status_code=401, detail="口令错误")
    secret = get_secret(db)
    token = sign_token(
        {"sub": "admin", "ver": admin_session_version(db)}, secret, settings.session_days * 86400,
    )
    response.set_cookie(
        settings.cookie_name, token,
        max_age=settings.session_days * 86400,
        httponly=True, samesite="lax", secure=False, path="/",
    )
    row2 = db.get(AppSetting, "admin_last_login")
    if row2:
        row2.value = str(now_ms())
    else:
        db.add(AppSetting(key="admin_last_login", value=str(now_ms()), updated_at=now_ms()))
    db.commit()
    return MeOut(authenticated=True, role="admin")


@router.post("/logout", response_model=MeOut)
def logout(response: Response) -> MeOut:
    if settings.guest_only:
        raise HTTPException(status_code=403,
                            detail="网页端仅游客模式；退出登录已禁用")
    response.delete_cookie(settings.cookie_name, path="/")
    return MeOut(authenticated=False, role=None)


@router.get("/me", response_model=MeOut)
def me(request: Request, db: Session = Depends(get_db)) -> MeOut:
    try:
        current_admin(request, db)
        return MeOut(authenticated=True, role="admin")
    except HTTPException:
        return MeOut(authenticated=False, role=None)


@router.post("/password")
def change_password(body: LoginIn, response: Response, _: bool = Depends(current_admin),
                    db: Session = Depends(get_db)) -> dict:
    """修改管理员口令。

    0.2.0-beta4：同时提升管理员会话版本并删除当前 Cookie，所有已签发的管理员
    会话立即失效（返回值 ``sessions_invalidated`` / ``reauth_required`` 供前端提示重新登录）。
    桌面版没有网页口令入口，直接禁用。
    """
    if settings.guest_only:
        raise HTTPException(status_code=403,
                            detail="桌面版不提供网页管理员口令")
    row = db.get(AppSetting, "admin_password_hash")
    hashed = hash_password(body.password)
    if row:
        row.value = hashed
        row.updated_at = now_ms()
    else:
        db.add(AppSetting(key="admin_password_hash", value=hashed, updated_at=now_ms()))

    version_row = db.get(AppSetting, ADMIN_SESSION_VERSION_KEY)
    new_version = admin_session_version(db) + 1
    if version_row:
        version_row.value = str(new_version)
        version_row.updated_at = now_ms()
    else:
        db.add(AppSetting(key=ADMIN_SESSION_VERSION_KEY, value=str(new_version),
                          updated_at=now_ms()))
    audit(db, "admin.password", "admin", detail="session_invalidated")
    db.commit()

    response.delete_cookie(settings.cookie_name, path="/")
    return {
        "ok": True,
        "sessions_invalidated": True,
        "cookie_cleared": True,
        "reauth_required": True,
        "session_version": new_version,
    }


@router.get("/settings", response_model=SettingsOut)
def get_settings(_: bool = Depends(current_admin), db: Session = Depends(get_db)) -> SettingsOut:
    def value(key: str, default: str = "") -> str:
        row = db.get(AppSetting, key)
        return row.value if row else default

    def int_value(key: str, default: int) -> int:
        try:
            return max(0, min(int(value(key, str(default))), 10000))
        except (TypeError, ValueError):
            return default

    db_id = value("fflogs_client_id")
    db_secret = value("fflogs_client_secret")
    db_host = value("fflogs_host")
    client_id = db_id or settings.fflogs_client_id
    secret = db_secret or settings.fflogs_client_secret
    host = db_host or settings.fflogs_host
    log_config = applog.read_log_config(db)
    return SettingsOut(
        fflogs_client_id=client_id, fflogs_host=host,
        secret_set=bool(secret), fflogs_client_secret_set=bool(secret),
        source="db" if db_id else "env",
        points_warn=int_value("points_warn", 200),
        points_danger=int_value("points_danger", 50),
        preview_concurrency=get_preview_concurrency(db),
        **log_config,
    )


@router.put("/settings", response_model=SettingsOut)
def put_settings(body: SettingsIn, _: bool = Depends(current_admin),
                 db: Session = Depends(get_db)) -> SettingsOut:
    def upsert(key: str, val: str) -> None:
        row = db.get(AppSetting, key)
        if row:
            row.value = val
            row.updated_at = now_ms()
        else:
            db.add(AppSetting(key=key, value=val, updated_at=now_ms()))

    if body.fflogs_client_id is not None:
        upsert("fflogs_client_id", body.fflogs_client_id.strip())
    if body.fflogs_client_secret:
        upsert("fflogs_client_secret", body.fflogs_client_secret.strip())
    if body.fflogs_host:
        upsert("fflogs_host", body.fflogs_host.strip())
    if body.points_warn is not None:
        upsert("points_warn", str(body.points_warn))
    if body.points_danger is not None:
        upsert("points_danger", str(body.points_danger))
    if body.log_level is not None:
        upsert("log_level", body.log_level)
    if body.log_max_mb is not None:
        upsert("log_max_mb", str(body.log_max_mb))
    if body.log_backup_count is not None:
        upsert("log_backup_count", str(body.log_backup_count))
    if body.log_access is not None:
        upsert("log_access", "1" if body.log_access else "0")
    if body.preview_concurrency is not None:
        set_preview_concurrency(db, body.preview_concurrency)

    log_changed = any(getattr(body, field) is not None for field in (
        "log_level", "log_max_mb", "log_backup_count", "log_access",
    ))
    db.commit()
    if body.log_level is not None:
        logging.getLogger().setLevel(body.log_level)
    if log_changed:
        applog.reconfigure()
    return get_settings(True, db)
