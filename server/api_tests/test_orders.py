"""下单事务、状态机、评价、取消与放货。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token, u2_token, u3_token = ctx.me_token, ctx.u2_token, ctx.u3_token
    # ---------------------------------------------------------------- 下单
    section("6. 下单与状态机（核心事务）")
    resp = call("POST", "/orders",
                {"itemId": "i2", "tradeMethod": "自提", "message": "今晚方便"},
                token=me_token)
    order_id = g(resp.body, "data", "id", default="") or ""
    expect("POST /orders 下单",
           resp.status == 200 and g(resp.body, "data", "status") == "pending",
           f"HTTP {resp.status}")
    expect("订单存商品快照",
           g(resp.body, "data", "item", "title") == "iPhone 13 128G 星光色",
           g(resp.body, "data", "item", "title"))

    resp = call("GET", "/items/i2", token=u3_token)
    expect("挂单被锁定为 reserved",
           g(resp.body, "data", "status") == "reserved", g(resp.body, "data", "status"))

    resp = call("POST", "/orders", {"itemId": "i2", "tradeMethod": "自提"}, token=u3_token)
    expect("抢已被预订的挂单 → 40901",
           resp.status == 409 and code_of(resp) == 40901, msg_of(resp))

    resp = call("POST", "/orders", {"itemId": "i20", "tradeMethod": "自提"}, token=me_token)
    expect("买自己的东西 → 40300", resp.status == 403 and code_of(resp) == 40300, msg_of(resp))

    resp = call("POST", "/orders", {"itemId": "i31", "tradeMethod": "快递"}, token=me_token)
    expect("捐赠选快递 → 40903", resp.status == 409 and code_of(resp) == 40903, msg_of(resp))

    resp = call("GET", "/orders?role=buyer", token=me_token)
    buyer_orders = as_list(g(resp.body, "data", default=[]))
    expect("GET /orders?role=buyer",
           resp.status == 200 and any(o.get("id") == order_id for o in buyer_orders),
           f"{len(buyer_orders)} 笔")

    resp = call("GET", "/orders?role=seller", token=u2_token)
    seller_orders = as_list(g(resp.body, "data", default=[]))
    expect("GET /orders?role=seller",
           resp.status == 200 and any(o.get("id") == order_id for o in seller_orders),
           f"{len(seller_orders)} 笔")

    resp = call("GET", f"/orders/{order_id}", token=u3_token)
    expect("非交易双方查订单 → 40300", resp.status == 403 and code_of(resp) == 40300)

    resp = call("POST", f"/orders/{order_id}/confirm", token=me_token)
    expect("买家确认 → 40300", resp.status == 403 and code_of(resp) == 40300, msg_of(resp))

    resp = call("POST", f"/orders/{order_id}/confirm", token=u2_token)
    expect("卖家确认 pending→trading",
           resp.status == 200 and g(resp.body, "data", "status") == "trading")

    resp = call("POST", f"/orders/{order_id}/confirm", token=u2_token)
    expect("重复确认 → 40900", resp.status == 409 and code_of(resp) == 40900, msg_of(resp))

    resp = call("POST", f"/orders/{order_id}/complete", token=me_token)
    expect("完成 trading→completed",
           resp.status == 200 and g(resp.body, "data", "status") == "completed")

    resp = call("GET", "/items/i2", token=u3_token)
    expect("挂单变为 sold", g(resp.body, "data", "status") == "sold",
           g(resp.body, "data", "status"))

    # ---------------------------------------------------------------- 评价
    section("7. 评价")
    resp = call("POST", f"/orders/{order_id}/review",
                {"stars": 5, "tags": ["描述相符", "沟通顺畅"], "text": "手机成色很好，卖家很爽快。"},
                token=me_token)
    expect("POST 评价", resp.status == 200 and g(resp.body, "data", "reviewed") is True,
           f"{g(resp.body, 'data', 'review', 'stars')} 星 "
           f"{g(resp.body, 'data', 'review', 'tags')}")

    resp = call("POST", f"/orders/{order_id}/review", {"stars": 4, "tags": []}, token=me_token)
    expect("重复评价 → 40900", resp.status == 409 and code_of(resp) == 40900, msg_of(resp))

    resp = call("POST", f"/orders/{order_id}/review", {"stars": 4}, token=u2_token)
    expect("卖家评价 → 40300", resp.status == 403 and code_of(resp) == 40300)

    resp = call("GET", "/items/i2/reviews", token=me_token)
    expect("GET 商品评价",
           resp.status == 200 and (g(resp.body, "data", "total", default=0) >= 1),
           f"total={g(resp.body, 'data', 'total')}")

    # ---------------------------------------------------------------- 取消
    section("8. 取消与放货")
    resp = call("POST", "/orders", {"itemId": "i7", "tradeMethod": "自提"}, token=me_token)
    oid2 = g(resp.body, "data", "id", default="") or ""
    resp = call("POST", f"/orders/{oid2}/cancel", token=me_token)
    expect("买家取消 pending→cancelled",
           resp.status == 200 and g(resp.body, "data", "status") == "cancelled")
    resp = call("GET", "/items/i7", token=me_token)
    expect("挂单回到 on_sale", g(resp.body, "data", "status") == "on_sale",
           g(resp.body, "data", "status"))
    ctx.order_id = order_id
