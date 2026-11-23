"""CI 种子一致性断言。

不依赖 seed.py --check 的打印文本，直接对隔离数据库做 SQL 断言：
行数必须与 seed_data 一致，订单/商品状态、金额、评论层级、外键都必须自洽。
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

from app.seed_data import COMMENTS, ITEMS, ORDERS, PRODUCTS, USERS  # noqa: E402


def fail(message: str) -> None:
    raise SystemExit(f"seed consistency FAILED: {message}")


def scalar(conn: sqlite3.Connection, sql: str) -> int:
    return int(conn.execute(sql).fetchone()[0])


def main(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            fail(f"PRAGMA integrity_check = {integrity!r}")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            fail("外键约束检查存在违规行")

        expected_reviews = sum(1 for order in ORDERS if order.get("review"))
        expected_tags = sum(
            len(order["review"]["tags"]) for order in ORDERS if order.get("review")
        )
        expected = {
            "users": len(USERS),
            "products": len(PRODUCTS),
            "items": len(ITEMS),
            "orders": len(ORDERS),
            "reviews": expected_reviews,
            "review_tags": expected_tags,
            "comments": len(COMMENTS),
        }
        actual = {
            table: scalar(conn, f"SELECT COUNT(*) FROM {table}")
            for table in expected
        }
        if actual != expected:
            fail(f"行数不一致：expected={expected} actual={actual}")

        bad_status = scalar(
            conn,
            """SELECT COUNT(*) FROM orders o JOIN items i ON i.id = o.item_id
               WHERE (o.status IN ('pending', 'trading') AND i.status <> 'reserved')
                  OR (o.status = 'completed' AND i.status <> 'sold')""",
        )
        if bad_status:
            fail(f"{bad_status} 条订单与商品状态不一致")

        orphan = scalar(
            conn,
            """SELECT COUNT(*) FROM items i
               WHERE i.status = 'on_sale'
                 AND EXISTS (SELECT 1 FROM orders o WHERE o.item_id = i.id
                             AND o.status IN ('pending', 'trading', 'completed'))""",
        )
        if orphan:
            fail(f"{orphan} 个在售商品存在有效订单")

        stuck = scalar(
            conn,
            """SELECT COUNT(*) FROM items i
               WHERE i.status IN ('reserved', 'sold')
                 AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.item_id = i.id
                                 AND o.status IN ('pending', 'trading', 'completed'))""",
        )
        if stuck:
            fail(f"{stuck} 个锁定商品缺少有效订单")

        duplicate_active = scalar(
            conn,
            """SELECT COUNT(*) FROM (
                   SELECT item_id FROM orders
                   WHERE status IN ('pending', 'trading', 'completed')
                   GROUP BY item_id HAVING COUNT(*) > 1
               )""",
        )
        if duplicate_active:
            fail(f"{duplicate_active} 个商品存在多个有效订单")

        bad_money = scalar(
            conn,
            """SELECT COUNT(*) FROM orders
               WHERE (mode = 'sale' AND price <= 0)
                  OR (mode = 'donate' AND (price <> 0 OR trade_method <> '自提'))""",
        )
        if bad_money:
            fail(f"{bad_money} 条订单金额/流转方式违规")

        third_level = scalar(
            conn,
            """SELECT COUNT(*) FROM comments c
               JOIN comments p ON p.id = c.parent_id
               WHERE p.parent_id IS NOT NULL""",
        )
        if third_level:
            fail(f"{third_level} 条三级评论")

        stats = scalar(conn, "SELECT COUNT(*) FROM v_seller_stats")
        if stats != len(USERS):
            fail(f"v_seller_stats 行数 {stats} != 用户数 {len(USERS)}")

        print(f"seed consistency: OK {actual}")
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: seed_check.py <sqlite-db-path>")
    main(sys.argv[1])
