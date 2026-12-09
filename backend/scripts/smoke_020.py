"""0.2.0 活服务器冒烟：对一个正在运行的后端跑一遍新接口。

用法：
    python scripts/smoke_020.py http://127.0.0.1:18099

覆盖：/health 版本、名册写入（位置自动补 / is_core 被忽略）、
roster/defaults、tenure 区间、timeline（8 行）、项目卡片（8 坑位）、
班次调整（全员 / 缺员 / 缺哪个位置）、日历、开机自启状态、静态图标可达。
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
import uuid
from http.cookiejar import CookieJar

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18099").rstrip("/")
API = f"{BASE}/api/v1"
PASSWORD = "smoke020"
TAG = uuid.uuid4().hex[:6]

opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
checks: list[str] = []


def call(method: str, path: str, body: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        API + path, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with opener.open(request) as response:
            raw = response.read().decode("utf-8")
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


def check(label: str, condition: bool, detail: object = None) -> None:
    if not condition:
        raise AssertionError(f"{label} 失败：{detail}")
    checks.append(label)


def fetch_static(path: str) -> int:
    from urllib.parse import quote

    with opener.open(BASE + quote(path)) as response:
        return response.status


def main() -> int:
    status, health = call("GET", "/health")
    check("health 200", status == 200, health)
    check("版本 0.2.0-beta4", health["version"] == "0.2.0-beta4", health)

    status, _ = call("POST", "/admin/login", {"password": PASSWORD})
    check("管理员登录", status == 200)

    status, project = call("POST", "/projects", {"name": f"0.2.0 冒烟 {TAG}", "day_one": "2026-01-05"})
    check("新建项目", status == 201, project)
    pid = project["id"]

    # 现役 0 人 → 默认入队 = Day1
    status, defaults = call("GET", f"/projects/{pid}/roster/defaults")
    check("默认入队日期=Day1", status == 200 and defaults["joined_on"] == "2026-01-05", defaults)

    slots = [("MT", "Paladin", "tank"), ("ST", "Warrior", "tank"),
             ("H1", "WhiteMage", "healer"), ("H2", "Scholar", "healer"),
             ("D1", "Monk", "dps"), ("D2", "Dragoon", "dps"),
             ("D3", "Bard", "dps"), ("D4", "BlackMage", "dps")]
    items = []
    for index, (position, job, role) in enumerate(slots):
        status, character = call("POST", "/characters", {
            "name": f"smoke-{TAG}-{index}", "server": "幻影群岛", "job": job})
        check(f"建角色 {index}", status == 201, character)
        items.append({"character_id": character["id"], "job": job, "role": role,
                      "position": position})
    status, roster = call("PUT", f"/projects/{pid}/roster", {"items": items})
    check("写名册", status == 200, roster)
    check("8 人 8 位置", [row["position"] for row in roster]
          == ["MT", "ST", "H1", "H2", "D1", "D2", "D3", "D4"], roster)
    check("没有 is_core", all("is_core" not in row for row in roster))
    check("图标文件名", all(row["icon"].endswith(".png") for row in roster), roster[:1])

    # 满 8 人 → 默认入队 = 今天
    status, defaults = call("GET", f"/projects/{pid}/roster/defaults")
    check("满 8 人默认今天", status == 200 and defaults["current_members"] == 8
          and defaults["joined_on"] != "2026-01-05", defaults)

    status, timeline = call("GET", f"/projects/{pid}/timeline")
    check("时间线 8 行", status == 200 and len(timeline["rows"]) == 8, timeline)
    check("时间线 Day1", timeline["day_one"] == "2026-01-05", timeline["day_one"])

    status, card = call("GET", f"/projects/{pid}")
    check("卡片 8 坑位", status == 200 and len(card["card_jobs"]) == 8, card["card_jobs"])
    check("卡片坑位有序", [slot["position"] for slot in card["card_jobs"]]
          == ["MT", "ST", "H1", "H2", "D1", "D2", "D3", "D4"])

    # 班次：全员
    status, occ = call("POST", f"/projects/{pid}/occurrences", {
        "action": "extra", "start_at": 1_767_585_600_000, "end_at": 1_767_596_400_000})
    check("建加练班次", status in (201, 422), occ)
    if status != 201:
        status, listed = call("GET", f"/projects/{pid}/occurrences")
        occ = listed[0]
    occ_id = occ["id"]
    ids = [row["character_id"] for row in roster]
    status, adjusted = call("POST", f"/occurrences/{occ_id}/adjust", {
        "mode": "normal", "expected": ids, "actual": ids})
    check("调整保存", status == 200, adjusted)
    occurrence = adjusted["occurrence"]
    # 这是个加练班次，状态可能是「计划加练完成」；覆盖判定看 full / missing_positions
    check("覆盖全员", occurrence["full"] is True, occurrence)
    check("状态是全员口径", occurrence["state"] in ("full", "practice_done"), occurrence["state"])
    check("无缺失位置", occurrence["missing_positions"] == [], occurrence)
    check("覆盖 8 位置", occurrence["covered_positions"]
          == ["MT", "ST", "H1", "H2", "D1", "D2", "D3", "D4"], occurrence["covered_positions"])

    status, short = call("POST", f"/occurrences/{occ_id}/adjust", {
        "mode": "normal", "expected": ids, "actual": ids[:7]})
    check("缺员判定", short["occurrence"]["full"] is False, short["occurrence"])
    check("缺失 D4", short["occurrence"]["missing_positions"] == ["D4"],
          short["occurrence"]["missing_positions"])

    status, detail = call("GET", f"/occurrences/{occ_id}")
    check("班次详情 8 位置", status == 200 and len(detail["positions"]) == 8, detail.get("positions"))

    status, calendar = call("GET",
                            f"/projects/{pid}/calendar?start=2026-01-01&end=2026-01-31")
    check("日历 200", status == 200 and isinstance(calendar.get("days"), list), calendar)

    status, autostart = call("GET", "/admin/autostart")
    check("开机自启状态", status == 200 and "supported" in autostart, autostart)

    for icon in ("骑士.png", "蓝职.png", "双色_蓝绿.png", "三色.png"):
        code = fetch_static(f"/static/icons/jobs/{icon}")
        check(f"静态图标 {icon}", code == 200, code)

    code = fetch_static("/manage")
    check("SPA /manage 可访问", code == 200, code)

    status, login_page = call("GET", "/health")
    check("二次 health", status == 200, login_page)

    print(f"0.2.0 live smoke OK: {len(checks)} checks")
    for label in checks:
        print(f"  - {label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
