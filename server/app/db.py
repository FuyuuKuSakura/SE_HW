"""数据库连接与初始化。

设计说明：
- 不用 ORM，直接用标准库 sqlite3。理由是这门课要讲清楚 SQL 本身，
  而且 sqlite3 的写锁 + rowcount 正好用来实现"条件更新防超卖"。
- 每个请求开一条连接，请求结束关闭。SQLite 打开连接极便宜，
  比维护连接池更简单，也不会踩到"多线程共用连接"的坑。
- schema.sql 使用 IF NOT EXISTS，可以在每次启动时安全重放；
  老数据库缺的列由 _migrate_columns 先补齐，再执行 schema。
"""
import os
import sqlite3
from contextlib import contextmanager

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("ZZ_DB", os.path.join(BASE_DIR, "zzj.db"))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    # SQLite 默认不启用外键，必须每条连接手动打开
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_db():
    """只负责开/关连接。事务要自己再套一层 `with conn:`。"""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone())


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    # init_schema 用的连接没有 Row 工厂，所以按位置取列名（PRAGMA 第 2 列）
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _migrate_columns(conn: sqlite3.Connection) -> None:
    """老库补列。必须在执行 schema.sql 之前跑，因为新触发器会引用这些列。"""
    if not _table_exists(conn, "items"):
        return
    cols = _columns(conn, "items")
    if "updated_at" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN updated_at TEXT")
    # 商品图片改为真实上传：老库补 image_url，老数据继续用内置图库的 img 键
    if "image_url" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN image_url TEXT")
    conn.execute("UPDATE items SET updated_at = created_at WHERE updated_at IS NULL")


def init_schema() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        _migrate_columns(conn)
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())
        conn.commit()
    finally:
        conn.close()


def is_empty() -> bool:
    if not os.path.exists(DB_PATH):
        return True
    conn = sqlite3.connect(DB_PATH)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='items'"
        ).fetchone()
        if not row or row[0] == 0:
            return True
        return conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0
    finally:
        conn.close()
