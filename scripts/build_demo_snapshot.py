#!/usr/bin/env python
"""Regenerate ``web-demo/snapshot.json`` from a local database.

Pipeline (everything runs locally, nothing is uploaded):

1. copy the source SQLite database with the online backup API;
2. anonymize it: character names / servers / report codes / project names /
   free-text notes are replaced, FFLogs credentials and session secrets are
   deleted, audit logs removed;
3. start the real FastAPI backend against that copy on a free local port;
4. capture the read-only API responses the web frontend needs (list endpoints
   are captured in full so the static demo can filter / paginate in JS);
5. scan the result for any leftover original value and refuse to write the
   snapshot if one is found;
6. stop the backend and write the snapshot.

The generated snapshot is published on GitHub Pages, so treat the source
database as private and keep this script's output under review.

Usage:
    python scripts/build_demo_snapshot.py --source-db "<本机数据目录>/ffxivstaticparse.db"
    python scripts/build_demo_snapshot.py --source-db ... --out web-demo/snapshot.json

Requirements: the backend dependencies must be importable by the Python running
this script (``pip install -r backend/requirements.txt``).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
DEFAULT_OUT = ROOT / "web-demo" / "snapshot.json"
METRICS = ["ndps", "rdps", "adps", "active"]
SERVERS = ["演示服甲", "演示服乙", "演示服丙", "演示服丁", "演示服戊"]


def log(message: str) -> None:
    print(f"[demo-snapshot] {message}", flush=True)


def die(message: str) -> None:
    print(f"[demo-snapshot] ERROR: {message}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def norm(value: str | None) -> str:
    if not value:
        return ""
    return unicodedata.normalize("NFKC", value).strip().lower()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# --------------------------------------------------------------- anonymization


def anonymize(db_path: Path, archive_last: bool = False) -> dict[str, str]:
    """Rewrite identifying text in ``db_path`` in place; return the value map.

    ``archive_last`` marks the last project as archived so the published demo
    also shows the read-only archived state.
    """
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    tables = {row[0] for row in cur.execute(
        "select name from sqlite_master where type='table'")}

    name_map: dict[str, str] = {}
    server_map: dict[str, str] = {}
    char_new: dict[int, tuple[str, str]] = {}
    rows = list(cur.execute("select id, name, server from character order by id")) \
        if "character" in tables else []
    for index, (cid, name, server) in enumerate(rows, start=1):
        new_name = f"演示角色{index:02d}"
        new_server = SERVERS[(index - 1) % len(SERVERS)]
        char_new[int(cid)] = (new_name, new_server)
        if name:
            name_map[name] = new_name
        if server:
            server_map[server] = new_server
        cur.execute(
            "update character set name=?, name_norm=?, server=?, server_norm=?, note=NULL "
            "where id=?",
            (new_name, norm(new_name), new_server, norm(new_server), cid),
        )

    guest_map: dict[str, str] = {}
    if "fight_participant" in tables:
        # 先把整张表读进列表：一边遍历游标一边 update 同一张表会漏行。
        participants = list(cur.execute(
            "select id, character_id, name_snapshot, server_snapshot from fight_participant"))
        for row_id, cid, name, server in participants:
            if cid is not None and int(cid) in char_new:
                new_name, new_server = char_new[int(cid)]
            else:
                key = f"{name}|{server}"
                if key not in guest_map:
                    guest_map[key] = f"路人{len(guest_map) + 1:02d}"
                new_name = guest_map[key]
                new_server = server_map.get(server or "", SERVERS[0])
            cur.execute(
                "update fight_participant set name_snapshot=?, server_snapshot=? where id=?",
                (new_name, new_server, row_id),
            )

    code_map: dict[str, str] = {}
    if "report" in tables:
        reports = list(cur.execute("select id, code from report order by id"))
        for index, (rid, code) in enumerate(reports, start=1):
            new_code = f"DEMO{index:04d}"
            if code:
                code_map[code] = new_code
            cur.execute(
                "update report set code=?, url=?, title=?, last_error=NULL where id=?",
                (new_code, f"https://cn.fflogs.com/reports/{new_code}",
                 f"演示报告 {index:03d}", rid),
            )

    project_map: dict[str, str] = {}
    projects: list = []
    if "project" in tables:
        projects = list(cur.execute("select id, name from project order by id"))
        for index, (pid, name) in enumerate(projects, start=1):
            new_name = f"演示固定队 {chr(64 + index) if index <= 26 else index}"
            if name:
                project_map[name] = new_name
            cur.execute(
                "update project set name=?, note=?, access_mode='public', "
                "access_password_hash=NULL where id=?",
                (new_name, "公开演示站点使用的虚构项目数据。", pid),
            )

    if "app_setting" in tables:
        cur.execute("delete from app_setting where key in "
                    "('fflogs_client_id','fflogs_client_secret','secret_key',"
                    "'admin_password_hash','admin_last_login')")
    if "audit_log" in tables:
        cur.execute("delete from audit_log")
    if "report_watch" in tables:
        cur.execute("delete from report_watch")
    if "calendar_day_note" in tables:
        cur.execute("delete from calendar_day_note")
    if "project_link" in tables:
        cur.execute("delete from project_link")
    for table in ("session", "schedule_occurrence", "attendance", "roster_assignment"):
        if table in tables:
            cur.execute(f"update {table} set note=NULL where note is not null")
    if "schedule_version" in tables:
        cur.execute("update schedule_version set label='基线'")

    if archive_last and projects and "project_lifecycle" in tables:
        pid = int(projects[-1][0])
        last = cur.execute("select max(end_at) from fight where project_id=?", (pid,)).fetchone()[0]
        if last:
            ended_on = datetime.fromtimestamp(
                int(last) / 1000, tz=timezone(timedelta(hours=8))).date().isoformat()
            now_ms = int(time.time() * 1000)
            cur.execute("delete from project_lifecycle where project_id=?", (pid,))
            cur.execute(
                "insert into project_lifecycle (project_id, ended_on, ended_at, updated_at) "
                "values (?,?,?,?)", (pid, ended_on, now_ms, now_ms))
            log(f"  archived project {pid} on {ended_on}")
    con.commit()

    replacements = {**name_map, **server_map, **code_map, **project_map}
    ordered = sorted(replacements.items(), key=lambda kv: len(kv[0]), reverse=True)

    def scrub(text: str | None) -> str | None:
        if not text:
            return text
        for old, new in ordered:
            if old in text:
                text = text.replace(old, new)
        return text

    for table, columns in (
        ("fight_phase_dps", ("players_json", "casts_json")),
        ("fight_player_metric", ("raw_json",)),
        ("fight", ("phase_json", "phase_meta")),
        ("report", ("phase_meta",)),
    ):
        if table not in tables:
            continue
        existing = {row[1] for row in cur.execute(f"pragma table_info({table})")}
        for column in columns:
            if column not in existing:
                continue
            rows = list(cur.execute(f"select rowid, {column} from {table}"))
            for rowid, value in rows:
                new = scrub(value)
                if new != value:
                    cur.execute(f"update {table} set {column}=? where rowid=?", (new, rowid))
    con.commit()
    con.execute("pragma journal_mode=delete")
    con.execute("vacuum")
    con.close()

    # verify that no original identifier survived inside the database
    leftovers = []
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    needles = [x for x in list(name_map) + list(server_map) + list(code_map) + list(project_map)
               if len(x) >= 2]
    for table in tables:
        columns = [row[1] for row in cur.execute(f"pragma table_info({table})")]
        for column in columns:
            for needle in needles:
                try:
                    hit = cur.execute(
                        f"select 1 from {table} where cast({column} as text) like ? limit 1",
                        (f"%{needle}%",)).fetchone()
                except sqlite3.Error:
                    continue
                if hit:
                    leftovers.append((table, column, needle))
                    break
    con.close()
    if leftovers:
        die("anonymization incomplete: " + ", ".join(f"{t}.{c}" for t, c, _ in leftovers[:5]))

    return {"names": name_map, "servers": server_map, "codes": code_map,
            "projects": project_map,
            "needles": [x for x in {**name_map, **server_map, **code_map, **project_map}
                        if len(x) >= 2]}


# -------------------------------------------------------------------- capture


def capture(port: int, password: str) -> dict:
    import httpx

    base = f"http://127.0.0.1:{port}/api/v1"
    client = httpx.Client(base_url=base, timeout=180)
    assert client.post("/admin/login", json={"password": password}).status_code == 200

    routes: dict[str, object] = {}
    datasets: dict[str, dict] = {
        "fights": {}, "sessions": {}, "reports": {}, "occurrences": {}, "calendar": {},
        "characters": {}, "candidates": {}, "dpsBase": {}, "dpsOverlay": {},
        "reportData": {},
    }
    fights_by_id: dict[str, object] = {}
    occurrences_by_id: dict[str, object] = {}

    def get(path: str):
        res = client.get(path)
        if res.status_code != 200:
            die(f"GET {path} -> {res.status_code}: {res.text[:200]}")
        return res.json()

    def add_route(key: str, value) -> None:
        routes[key] = value

    def full_pages(path: str, page_size: int = 1000) -> list:
        items: list = []
        page = 1
        while True:
            payload = get(f"{path}?page={page}&page_size={page_size}")
            items.extend(payload.get("items") or [])
            if page >= int(payload.get("pages") or 1):
                return items
            page += 1

    projects = get("/projects")
    project_ids = [int(p["id"]) for p in projects]
    log(f"projects: {project_ids}")

    for path in ("/health", "/admin/me", "/admin/settings", "/projects", "/projects/public",
                 "/jobs", "/system/fflogs-status", "/skills/manifest"):
        add_route(path, get(path))
    # 日志接口会带出服务器绝对路径（可能含用户名）；演示站只留一个空的占位。
    add_route("/system/logs?limit=300",
              {"entries": [], "path": "data/logs/ffxivstaticparse.log"})

    duty_levels: set[int] = set()

    for pid in project_ids:
        log(f"project {pid}")
        prefix = f"/projects/{pid}"
        add_route(prefix, get(prefix))
        for suffix in ("/summary", "/prefs", "/roster", "/roster/defaults", "/tenure",
                       "/assignments", "/timeline", "/phases", "/encounters", "/links",
                       "/watches", "/schedule-versions", "/attendance-summary",
                       "/schedule/rules"):
            add_route(prefix + suffix, get(prefix + suffix))

        project = routes[prefix]
        if project.get("duty_level"):
            duty_levels.add(int(project["duty_level"]))
        prefs = routes.get(prefix + "/prefs") or {}
        summary = routes.get(prefix + "/summary") or {}
        day_one = prefs.get("day_one") or summary.get("day_one")
        today = time.strftime("%Y-%m-%d")

        fights: list = []
        offset = 0
        while True:
            chunk = get(f"{prefix}/fights?limit=500&offset={offset}")
            fights.extend(chunk)
            if len(chunk) < 500:
                break
            offset += 500
        datasets["fights"][str(pid)] = fights
        for fight in fights:
            fights_by_id[str(fight["id"])] = get(f"/fights/{fight['id']}")

        datasets["characters"][str(pid)] = get(f"{prefix}/characters")
        datasets["sessions"][str(pid)] = full_pages(f"{prefix}/sessions")
        datasets["reports"][str(pid)] = full_pages(f"{prefix}/reports")
        try:
            datasets["candidates"][str(pid)] = get(f"{prefix}/candidates?page=1&page_size=200")
        except SystemExit:
            datasets["candidates"][str(pid)] = {"items": [], "total": 0, "page": 1,
                                                "pages": 1, "page_size": 200}

        occurrences = get(f"{prefix}/occurrences?start=0&end=4102444800000")
        datasets["occurrences"][str(pid)] = occurrences
        for occ in occurrences:
            occurrences_by_id[str(occ["id"])] = get(f"/occurrences/{occ['id']}")

        datasets["calendar"][str(pid)] = get(
            f"{prefix}/calendar?start=2000-01-01&end=2038-12-31")

        add_route(f"{prefix}/report-data?phases=all&scope=all",
                  get(f"{prefix}/report-data?phases=all&scope=all"))
        add_route(f"{prefix}/report-data?phases=current&scope=all",
                  get(f"{prefix}/report-data?phases=current&scope=all"))
        if day_one:
            add_route(
                f"{prefix}/report-data?phases=all&scope=range&from={day_one}&to={today}",
                get(f"{prefix}/report-data?phases=all&scope=range&from={day_one}&to={today}"))

        phases = [int(p["phase"]) for p in (routes.get(prefix + "/phases") or {}).get("phases") or []]
        if not phases:
            phases = [1]
        first = get(f"{prefix}/dps?phase={phases[0]}&metric=ndps")
        if first.get("duty_level"):
            duty_levels.add(int(first["duty_level"]))
        identities = [p["key"] for p in (first.get("players") or [])]
        dps_base: dict = {}
        dps_overlay: dict = {}
        for phase in phases:
            dps_base[str(phase)] = {}
            dps_overlay[str(phase)] = {}
            for metric in METRICS:
                dps_base[str(phase)][metric] = get(
                    f"{prefix}/dps?phase={phase}&metric={metric}")
            for identity in identities:
                full = get(f"{prefix}/dps?phase={phase}&metric=ndps&identity={identity}")
                dps_overlay[str(phase)][identity] = {
                    "abilities": full.get("abilities") or [],
                    "cast_series": full.get("cast_series") or [],
                    "casts_missing": full.get("casts_missing") or 0,
                }
        datasets["dpsBase"][str(pid)] = dps_base
        datasets["dpsOverlay"][str(pid)] = dps_overlay
        log(f"  fights={len(fights)} occurrences={len(occurrences)} phases={phases} "
            f"identities={len(identities)}")

    for level in sorted(x for x in duty_levels if x):
        add_route(f"/skills/{level}", get(f"/skills/{level}"))

    return {
        "meta": {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "app_version": (routes.get("/health") or {}).get("version"),
            "projects": projects,
            "note": "虚构演示数据：角色、区服、项目、报告均已脱敏，仅用于静态演示。",
        },
        "routes": routes,
        "datasets": datasets,
        "fightsById": fights_by_id,
        "occurrencesById": occurrences_by_id,
    }


# ----------------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", required=True,
                        help="local SQLite database (ffxivstaticparse.db)")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--password", default="000000", help="temporary admin password")
    parser.add_argument("--port", type=int, default=0, help="backend port (0 = random)")
    parser.add_argument("--work-dir", default="", help="keep intermediate files here")
    parser.add_argument("--archive-last-project", action="store_true",
                        help="mark the last project archived in the demo snapshot")
    args = parser.parse_args()

    source = Path(args.source_db).resolve()
    if not source.exists():
        die(f"source db not found: {source}")
    out = Path(args.out).resolve()

    work = Path(args.work_dir).resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix="ffxivsp-demo-"))
    work.mkdir(parents=True, exist_ok=True)
    data_dir = work / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    target_db = data_dir / "ffxivstaticparse.db"

    log(f"copying {source} -> {target_db}")
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target_db)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()

    log("anonymizing")
    mapping = anonymize(target_db, archive_last=args.archive_last_project)
    log(f"  characters={len(mapping['names'])} reports={len(mapping['codes'])} "
        f"projects={len(mapping['projects'])}")

    port = args.port or free_port()
    env = os.environ.copy()
    env.update({
        "FFXIVSP_PORT": str(port),
        "FFXIVSP_DATA_DIR": str(data_dir),
        "FFXIVSP_ADMIN_PASSWORD": args.password,
        "FFXIVSP_WATCH_INTERVAL_MINUTES": "0",
        "FFXIVSP_GUEST_ONLY": "0",
        "PYTHONIOENCODING": "utf-8",
    })
    log(f"starting backend on 127.0.0.1:{port}")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(BACKEND), env=env,
    )
    try:
        import httpx

        deadline = time.time() + 90
        while time.time() < deadline:
            try:
                res = httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=2)
                if res.status_code == 200:
                    break
            except Exception:
                time.sleep(0.6)
        else:
            die("backend did not become healthy")

        snapshot = capture(port, args.password)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()

    # leak scan: the snapshot is published, so no original value may survive
    blob = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    leaks = sorted({needle for needle in mapping["needles"] if needle in blob})
    if leaks:
        die("snapshot still contains original values: " + ", ".join(leaks[:10]))

    # 服务器绝对路径（Windows 盘符 / 用户目录 / 临时目录）不应进入公开快照。
    for pattern, label in (
        (r"[A-Za-z]:\\\\", "windows drive path"),
        (r"\\\\Users\\\\", "user home path"),
        (r"/home/", "unix home path"),
        (r"/tmp/", "tmp path"),
        (r"\.demo-work", "local work dir"),
    ):
        hit = re.search(pattern, blob)
        if hit:
            die(f"snapshot contains a local {label}: {hit.group(0)!r}")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(blob, encoding="utf-8")
    size = out.stat().st_size / 1e6
    fights = len(snapshot["fightsById"])
    occurrences = len(snapshot["occurrencesById"])
    log(f"wrote {out} ({size:.2f} MB, {len(snapshot['routes'])} routes, "
        f"{fights} fights, {occurrences} occurrences)")

    if not args.work_dir:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
