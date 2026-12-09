#!/usr/bin/env python
"""B2 identity migration dry-run (job + position key).

Read-only analysis. Does NOT modify the database.

Usage:
    python scripts/b2_identity_dry_run.py
    python scripts/b2_identity_dry_run.py --db "<本机数据目录>/ffxivstaticparse.db"
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.jobs import canonical_job, job_key, job_role  # noqa: E402
from app.services.positions import default_position_for_job  # noqa: E402

DEFAULT_DB = Path(os.getenv(
    "FFXIVSP_DRY_RUN_DB",
    str(ROOT.parent / "testcase" / "FFXIVStaticParse-windows-x64" / "data" / "ffxivstaticparse.db"),
))


def table_exists(db: sqlite3.Connection, name: str) -> bool:
    return bool(db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone())


def _position(value: str | None) -> str:
    return (value or "").strip().upper() or "unassigned"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    path = Path(args.db)
    if not path.exists():
        raise SystemExit(f"database not found: {path}")

    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row

    roster = [dict(r) for r in db.execute(
        "SELECT id, project_id, character_id, role, job, position, joined_on, left_on "
        "FROM project_roster ORDER BY project_id, character_id"
    )]
    chars = {r["id"]: dict(r) for r in db.execute(
        "SELECT id, name, server FROM character"
    )}
    tenure = [dict(r) for r in db.execute(
        "SELECT id, project_id, character_id, start_on, end_on FROM roster_tenure"
    )] if table_exists(db, "roster_tenure") else []
    attendance = [dict(r) for r in db.execute(
        "SELECT oa.id, oa.occurrence_id, oa.character_id, oa.status, so.project_id "
        "FROM occurrence_attendance oa "
        "JOIN schedule_occurrence so ON so.id = oa.occurrence_id"
    )] if table_exists(db, "occurrence_attendance") else []
    session_positions = [dict(r) for r in db.execute(
        "SELECT id, session_id, character_id, position FROM session_position"
    )] if table_exists(db, "session_position") else []
    participants = [dict(r) for r in db.execute(
        "SELECT fp.fight_id, fp.character_id, fp.job, f.project_id, f.start_at "
        "FROM fight_participant fp JOIN fight f ON f.id = fp.fight_id "
        "WHERE fp.character_id IS NOT NULL AND COALESCE(f.is_trash, 0) = 0"
    )]

    # Identity key: project + character + job + position. role is derived from job.
    identities: dict[tuple, dict] = {}
    roster_by_char: dict[tuple[int, int], list[dict]] = defaultdict(list)
    roster_jobs: dict[tuple[int, int], str | None] = {}
    for row in roster:
        job = canonical_job(row["job"]) or canonical_job(
            chars.get(row["character_id"], {}).get("job"))
        key = (row["project_id"], row["character_id"], job_key(job),
               _position(row["position"]))
        roster_by_char[(row["project_id"], row["character_id"])].append(row)
        roster_jobs[(row["project_id"], row["character_id"])] = job
        identities.setdefault(key, {
            "project_id": row["project_id"],
            "character_id": row["character_id"],
            "name": chars.get(row["character_id"], {}).get("name"),
            "server": chars.get(row["character_id"], {}).get("server"),
            "role": job_role(job) or row["role"] or "unknown",
            "position": _position(row["position"]),
            "position_inferred": False,
            "job": job,
            "tenure_rows": 0,
            "attendance_rows": 0,
        })

    # Tenure is currently per character; it will be replicated to every identity
    # of that character until identity-specific tenure is available.
    for row in tenure:
        for item in roster_by_char.get((row["project_id"], row["character_id"]), []):
            job = roster_jobs[(row["project_id"], row["character_id"])]
            key = (row["project_id"], row["character_id"], job_key(job),
                   _position(item["position"]))
            identities[key]["tenure_rows"] += 1

    # Attendance currently unique by (occurrence, character); two identities on the
    # same day would collide. Count how many occurrences would need two rows.
    duplicate_identity_days = 0
    for row in attendance:
        identities_of_char = roster_by_char.get((row["project_id"], row["character_id"]), [])
        if len(identities_of_char) > 1:
            duplicate_identity_days += 1

    # Historical fight jobs not represented by the current roster row.
    history: dict[tuple[int, int, str], dict] = {}
    for row in participants:
        job = canonical_job(row["job"])
        if not job:
            continue
        key = (row["project_id"], row["character_id"], job_key(job))
        item = history.get(key)
        start_at = row["start_at"]
        if item is None:
            history[key] = {"job": job, "first_at": start_at, "last_at": start_at}
        else:
            item["first_at"] = min(item["first_at"], start_at)
            item["last_at"] = max(item["last_at"], start_at)

    historical: list[dict] = []
    for (pid, character_id, _job_key), bounds in sorted(history.items()):
        if (pid, character_id) not in roster_jobs:
            continue
        current_job = roster_jobs.get((pid, character_id))
        if job_key(bounds["job"]) == job_key(current_job):
            continue
        historical.append({
            "project_id": pid,
            "character_id": character_id,
            "name": chars.get(character_id, {}).get("name"),
            "job": bounds["job"],
            "role": job_role(bounds["job"]) or "unknown",
            "position": default_position_for_job(bounds["job"]),
            "position_inferred": True,
        })

    role_counts = Counter((row["role"] or "unknown") for row in roster)
    position_counts = Counter(_position(row["position"]) for row in roster)
    characters_with_multiple = {
        f"{cid}": len(items) for (pid, cid), items in roster_by_char.items() if len(items) > 1
    }

    report = {
        "database": str(path),
        "characters": len(chars),
        "roster_rows": len(roster),
        "proposed_identities": len(identities),
        "characters_with_multiple_identities": characters_with_multiple,
        "role_counts": dict(role_counts),
        "position_counts": dict(position_counts),
        "tenure_rows": len(tenure),
        "attendance_rows": len(attendance),
        "session_position_rows": len(session_positions),
        "fight_participant_rows": len(participants),
        "historical_job_identities": historical,
        "same_day_identity_collisions": duplicate_identity_days,
        "identities": list(identities.values()),
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print(f"database: {path}")
    print(f"characters: {len(chars)}")
    print(f"roster rows: {len(roster)}")
    print(f"proposed identities: {len(identities)}")
    print(f"characters with multiple identities: {characters_with_multiple or 'none'}")
    print(f"roles: {dict(role_counts)}")
    print(f"positions: {dict(position_counts)}")
    print(f"tenure rows: {len(tenure)}")
    print(f"attendance rows: {len(attendance)}")
    print(f"session position rows: {len(session_positions)}")
    print(f"fight participants: {len(participants)}")
    print(f"historical job identities: {historical or 'none'}")
    print(f"same-day identity collisions: {duplicate_identity_days}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
