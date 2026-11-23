"""验证启动脚本的数据库语义：正常启动保留数据，显式 reset 才重建。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

from app.seed_data import ITEMS, USERS  # noqa: E402

MARKER = "ci_launcher_marker"


def connect(db_path: str) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def insert(db_path: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO users(id, name, joined_at, credit) VALUES (?, ?, ?, ?)",
            (MARKER, "CI marker", "2026-01-01T00:00:00+08:00", "信用良好"),
        )
    print("launcher check: marker inserted")


def assert_preserved(db_path: str) -> None:
    with connect(db_path) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM users WHERE id = ?", (MARKER,)
        ).fetchone()[0]
    if count != 1:
        raise SystemExit("launcher FAILED: normal start reset the existing database")
    print("launcher check: existing data preserved")


def assert_reset(db_path: str) -> None:
    with connect(db_path) as conn:
        marker = conn.execute(
            "SELECT COUNT(*) FROM users WHERE id = ?", (MARKER,)
        ).fetchone()[0]
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        ids = {row[0] for row in conn.execute("SELECT id FROM users")}
    if marker:
        raise SystemExit("launcher FAILED: --reset did not clear existing data")
    if users != len(USERS) or items != len(ITEMS):
        raise SystemExit(
            f"launcher FAILED: reset counts users={users}/{len(USERS)} items={items}/{len(ITEMS)}"
        )
    if ids != {user["id"] for user in USERS}:
        raise SystemExit("launcher FAILED: reset user ids do not match seed data")
    print("launcher check: --reset rebuilt the seed database")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: launcher_check.py <insert|assert-preserved|assert-reset> <db>")
    action, db_path = sys.argv[1], sys.argv[2]
    actions = {
        "insert": insert,
        "assert-preserved": assert_preserved,
        "assert-reset": assert_reset,
    }
    try:
        actions[action](db_path)
    except KeyError:
        raise SystemExit(f"unknown action: {action}") from None
