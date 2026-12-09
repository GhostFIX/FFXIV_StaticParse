#!/usr/bin/env python
"""Refresh the local downloaded-case test fixture from a live SQLite database.

Default source (override with ``--source`` or ``FFXIVSP_TESTCASE_SOURCE``):
    data/ffxivstaticparse.db

The source is never modified. SQLite's online backup API is used so WAL content
is included consistently. The snapshot is ignored by git (`*.db`) and is only
for local packaging smoke tests.

Usage:
    python scripts/refresh_testcase.py
    python scripts/refresh_testcase.py --source "<本机数据目录>/ffxivstaticparse.db"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = Path(os.getenv("FFXIVSP_TESTCASE_SOURCE", "data/ffxivstaticparse.db"))
FIXTURE_DIR = WORKSPACE / "backend" / "tests" / "fixtures" / "downloaded_case"
FIXTURE_DB = FIXTURE_DIR / "ffxivstaticparse.db"
MANIFEST = FIXTURE_DIR / "manifest.json"

REQUIRED_TABLES = {
    "project", "project_roster", "roster_tenure", "report", "fight",
    "fight_participant", "session", "schedule_occurrence", "occurrence_attendance",
    "app_setting",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot(source: Path) -> dict:
    if not source.exists():
        raise SystemExit(f"source database not found: {source}")
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = FIXTURE_DB.with_suffix(".db.tmp")
    if tmp.exists():
        tmp.unlink()

    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
            integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise SystemExit(f"backup integrity check failed: {integrity}")
            tables = {row[0] for row in dst.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            missing = sorted(REQUIRED_TABLES - tables)
            if missing:
                raise SystemExit(f"required tables missing: {', '.join(missing)}")
            counts = {
                "projects": dst.execute("SELECT COUNT(*) FROM project").fetchone()[0],
                "reports": dst.execute("SELECT COUNT(*) FROM report").fetchone()[0],
                "fights": dst.execute("SELECT COUNT(*) FROM fight").fetchone()[0],
                "roster": dst.execute("SELECT COUNT(*) FROM project_roster").fetchone()[0],
                "sessions": dst.execute("SELECT COUNT(*) FROM session").fetchone()[0],
            }
        finally:
            dst.close()
    finally:
        src.close()

    os.replace(tmp, FIXTURE_DB)
    manifest = {
        "source": str(source),
        "copied_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "size": FIXTURE_DB.stat().st_size,
        "sha256": sha256(FIXTURE_DB),
        "counts": counts,
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    args = parser.parse_args()
    manifest = snapshot(Path(args.source))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
