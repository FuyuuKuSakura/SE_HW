#!/usr/bin/env python3
"""从后端种子生成前端离线种子 `offline-seed.js`。

离线种子的结构必须与 `GET /api/v1/bootstrap` 返回的 `data` 完全一致，
这样前端只有一条数据通道：在线时走接口，file:// 或接口不可用时把同一份
快照灌进内存，读逻辑不需要分叉。

生成方式：

    cd server
    python export_offline_seed.py             # 写入仓库根目录 offline-seed.js
    python export_offline_seed.py --check     # 只校验文件是否最新，不写盘

脚本使用临时 SQLite 库跑一遍 `seed.build()`，不碰 server/zzj.db，
所以可以反复执行，输出只由 `app/seed_data.py` 决定（时间锚点是固定的 BASE_DATE）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(SERVER_DIR)
DEFAULT_OUT = os.path.join(REPO_DIR, "offline-seed.js")
DEFAULT_ACCOUNT = "me"

HEADER = (
    "/* 由 server/export_offline_seed.py 从 server/seed.py 生成，请勿手改。\n"
    "   结构与 GET /api/v1/bootstrap 的 data 快照一致。 */\n"
)


def build_snapshot(account: str = DEFAULT_ACCOUNT) -> dict:
    """在临时库里灌一遍种子，再按 /bootstrap 的口径取快照。"""
    sys.path.insert(0, SERVER_DIR)
    with tempfile.TemporaryDirectory(prefix="cc-offline-seed-") as tmp:
        # app/db.py 在 import 时读取 ZZ_DB，必须先设置环境变量再导入。
        os.environ["ZZ_DB"] = os.path.join(tmp, "seed.db")

        import seed  # noqa: E402  （依赖上面的 ZZ_DB）
        from app.routers import meta_routes  # noqa: E402

        seed.build()
        snapshot = meta_routes.bootstrap(uid=account)["data"]

    validate(snapshot, account)
    return snapshot


def validate(snapshot: dict, account: str) -> None:
    """守住离线种子与 README 演示路径的一致性。"""
    required = ("user", "users", "items", "orders", "comments", "reviews")
    missing = [key for key in required if key not in snapshot]
    if missing:
        raise SystemExit(f"快照缺少字段：{missing}")

    if snapshot["user"]["id"] != account:
        raise SystemExit(f"快照 user.id 应为 {account}，实际为 {snapshot['user']['id']}")

    users = {u["id"]: u for u in snapshot["users"]}
    if account not in users:
        raise SystemExit(f"用户表里没有账号 {account}")

    items = {it["id"]: it for it in snapshot["items"]}
    # README 的双窗口演示：naiwa 在 i2（陈默的 iPhone）下单。
    i2 = items.get("i2")
    if not i2:
        raise SystemExit("种子数据里缺少 i2，README 的 naiwa → i2 演示路径会失效")
    if i2["sellerId"] == account:
        raise SystemExit("i2 的卖家不能是演示主账号，否则无法演示一买一卖")
    if i2["status"] != "on_sale":
        raise SystemExit(f"i2 应处于 on_sale，实际为 {i2['status']}")

    for order in snapshot["orders"]:
        if account not in (order["buyerId"], order["sellerId"]):
            raise SystemExit(f"订单 {order['id']} 不属于当前账号")
        item = order.get("item") or {}
        required_item_keys = {"id", "title", "img"}
        if not required_item_keys.issubset(item):
            raise SystemExit(f"订单 {order['id']} 的 item 快照字段不完整：{item}")
        if "condition" in item and not isinstance(item["condition"], (str, type(None))):
            raise SystemExit(f"订单 {order['id']} 的 item.condition 类型异常")
        if "price" in item and not isinstance(item["price"], int):
            raise SystemExit(f"订单 {order['id']} 的 item.price 类型异常")

    comment_ids = {c["id"] for c in snapshot["comments"]}
    for comment in snapshot["comments"]:
        if comment.get("parentId") and comment["parentId"] not in comment_ids:
            raise SystemExit(f"评论 {comment['id']} 的父评论不存在")

    for review in snapshot["reviews"]:
        if not isinstance(review.get("tags"), list):
            raise SystemExit(f"评价 {review.get('id')} 的 tags 不是数组")

    for user in snapshot["users"]:
        if "password_hash" in user or "passwordHash" in user:
            raise SystemExit("快照里不能包含密码字段")


def render(snapshot: dict) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, indent=2)
    return f"{HEADER}window.CC_OFFLINE_SEED = {payload};\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="生成前端离线种子 offline-seed.js")
    parser.add_argument("--out", default=DEFAULT_OUT, help="输出路径（默认仓库根目录 offline-seed.js）")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help="快照所属账号（默认 me）")
    parser.add_argument("--check", action="store_true", help="只校验输出是否最新，不写盘")
    args = parser.parse_args()

    text = render(build_snapshot(args.account))
    out = os.path.abspath(args.out)

    if args.check:
        if not os.path.exists(out):
            raise SystemExit(f"缺少 {out}，请先执行 python export_offline_seed.py")
        with open(out, "r", encoding="utf-8") as handle:
            current = handle.read()
        if current != text:
            raise SystemExit(f"{out} 与种子数据不一致，请重新执行 python export_offline_seed.py")
        print(f"offline-seed.js 已是最新：{out}")
        return

    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print(f"已生成 {out}")


if __name__ == "__main__":
    main()
