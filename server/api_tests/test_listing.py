"""发布、编辑、上下架与我的挂单。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token, u2_token, u3_token = ctx.me_token, ctx.u2_token, ctx.u3_token
    # ---------------------------------------------------------------- 发布
    section("4. 发布 / 编辑 / 上下架")
    resp = call("POST", "/items", {
        "title": "罗技 C270 摄像头", "price": 129, "originalPrice": 299, "mode": "sale",
        "category": "数码", "condition": "95新", "img": "i8",
        "desc": "线上答辩用的，画质清晰。", "location": "南苑 3 栋",
    }, token=me_token)
    new_id = g(resp.body, "data", "id", default="") or ""
    expect("POST /items 发布出售",
           resp.status == 200 and g(resp.body, "data", "status") == "on_sale",
           f"HTTP {resp.status}")
    expect("未传 productId 时自动建同款",
           str(g(resp.body, "data", "productId", default="")).startswith("p_"))

    resp = call("PATCH", f"/items/{new_id}", {"price": 99, "desc": "降价出，急。"},
                token=me_token)
    expect("PATCH /items/{id} 改价",
           resp.status == 200 and g(resp.body, "data", "price") == 99,
           f"price={g(resp.body, 'data', 'price')}")

    resp = call("PATCH", f"/items/{new_id}", {"price": 88}, token=u2_token)
    expect("改别人的挂单 → 40300", resp.status == 403 and code_of(resp) == 40300,
           f"code {code_of(resp)}")

    # 按 api.md 5.2：改为 donate 时价格必须为 0，所以只传 mode 会被拒绝
    resp = call("PATCH", f"/items/{new_id}", {"mode": "donate"}, token=me_token)
    expect("只改 mode 不传价格 → 40002",
           resp.status == 400 and code_of(resp) == 40002, msg_of(resp))

    resp = call("PATCH", f"/items/{new_id}", {"mode": "donate", "price": 0}, token=me_token)
    expect("mode=donate + price=0 通过",
           resp.status == 200 and g(resp.body, "data", "price") == 0,
           f"price={g(resp.body, 'data', 'price')}")

    resp = call("PATCH", f"/items/{new_id}", {"mode": "sale"}, token=me_token)
    expect("0 元改回出售 → 40002",
           resp.status == 400 and code_of(resp) == 40002, msg_of(resp))

    resp = call("PATCH", f"/items/{new_id}", {"mode": "sale", "price": 88}, token=me_token)
    expect("改回出售并重新定价",
           resp.status == 200 and g(resp.body, "data", "mode") == "sale"
           and g(resp.body, "data", "price") == 88,
           f"{g(resp.body, 'data', 'mode')}/{g(resp.body, 'data', 'price')}")

    resp = call("POST", "/items", {"title": "0 元出售", "price": 0, "mode": "sale",
                                   "category": "其他", "condition": "9成新"}, token=me_token)
    expect("出售价 0 → 40002", resp.status == 400 and code_of(resp) == 40002, msg_of(resp))

    resp = call("PATCH", f"/items/{new_id}/status", {"status": "off_shelf"}, token=me_token)
    expect("下架", resp.status == 200 and g(resp.body, "data", "status") == "off_shelf",
           g(resp.body, "data", "status"))
    resp = call("PATCH", f"/items/{new_id}/status", {"status": "on_sale"}, token=me_token)
    expect("重新上架", resp.status == 200 and g(resp.body, "data", "status") == "on_sale",
           g(resp.body, "data", "status"))

    resp = call("PATCH", "/items/i2/status", {"status": "off_shelf"}, token=u3_token)
    expect("下架别人的挂单 → 40300", resp.status == 403 and code_of(resp) == 40300)

    resp = call("GET", "/items/mine", token=me_token)
    mine = as_list(g(resp.body, "data", default=[]))
    expect("GET /items/mine",
           resp.status == 200 and len(mine) > 0
           and all(isinstance(i, dict) and i.get("sellerId") == "me" for i in mine),
           f"{len(mine)} 件")
    ctx.new_id = new_id
