"""显式 null、关键错误边界与全局错误包。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token, u2_token, u3_token = ctx.me_token, ctx.u2_token, ctx.u3_token
    new_id = ctx.new_id
    order_id = ctx.order_id
    # ---------------------------------------------------------------- 显式 null
    section("11. 显式 null：客户端错误而不是 500")
    base_item = {
        "title": "显式 null 自测挂单", "price": 10, "originalPrice": 99, "mode": "sale",
        "category": "其他", "condition": "9成新", "img": "i8",
        "desc": "基础描述", "location": "测试点",
    }

    for label, payload in [
        ("POST /items title=null → 40002", {**base_item, "title": None}),
        ("POST /items category=null → 40002", {**base_item, "category": None}),
        ("POST /items condition=null → 40002", {**base_item, "condition": None}),
        ("POST /items mode=null → 40002", {**base_item, "mode": None}),
        ("POST /items price=null（出售）→ 40002", {**base_item, "price": None}),
    ]:
        expect_400(label, call("POST", "/items", payload, token=me_token))

    resp = call("POST", "/items", {
        **base_item,
        "productId": None, "originalPrice": None, "img": None,
        "desc": None, "location": None,
    }, token=me_token)
    created = g(resp.body, "data", default={}) or {}
    expect("POST /items 可空字段显式 null 可创建",
           resp.status == 200
           and str(created.get("productId", "")).startswith("p_")
           and created.get("originalPrice") is None
           and created.get("desc") is None
           and created.get("location") is None,
           f"HTTP {resp.status}")
    null_item_id = created.get("id") or new_id
    patch_target = null_item_id or new_id

    for label, payload in [
        ("PATCH title=null → 40002", {"title": None}),
        ("PATCH price=null → 40002", {"price": None}),
        ("PATCH mode=null → 40002", {"mode": None}),
        ("PATCH category=null → 40002", {"category": None}),
        ("PATCH condition=null → 40002", {"condition": None}),
    ]:
        expect_400(label, call("PATCH", f"/items/{patch_target}", payload, token=me_token))

    for label, payload, field in [
        ("PATCH desc=null 可清空", {"desc": None}, "desc"),
        ("PATCH originalPrice=null 可清空", {"originalPrice": None}, "originalPrice"),
        ("PATCH location=null 可清空", {"location": None}, "location"),
    ]:
        resp = call("PATCH", f"/items/{patch_target}", payload, token=me_token)
        data = g(resp.body, "data", default={}) or {}
        expect(label,
               resp.status == 200 and isinstance(data, dict)
               and field in data and data.get(field) is None,
               f"HTTP {resp.status}")

    resp = call("POST", "/items/i2/comments", {"content": None}, token=u3_token)
    expect_400("POST comments content=null → 40002", resp)
    resp = call("POST", "/items/i2/comments",
                {"content": "显式 parentId null 的评论", "parentId": None}, token=u3_token)
    null_comment = g(resp.body, "data", "id", default="") or ""
    expect("POST comments parentId=null 可创建",
           resp.status == 200 and g(resp.body, "data", "parentId", default="missing") is None,
           f"HTTP {resp.status}")
    if null_comment:
        call("DELETE", f"/comments/{null_comment}", token=u3_token)

    resp = call("POST", "/orders", {"itemId": None, "tradeMethod": "自提"}, token=me_token)
    expect_400("POST orders itemId=null → 40002", resp)
    resp = call("POST", "/orders", {"itemId": "i16", "tradeMethod": None}, token=me_token)
    expect_400("POST orders tradeMethod=null → 40002", resp)

    resp = call("POST", "/orders", {"itemId": "i16", "tradeMethod": "自提", "message": None},
                token=me_token)
    null_msg_order = g(resp.body, "data", "id", default="") or ""
    expect("POST orders message=null 可创建（无 500）",
           resp.status == 200 and g(resp.body, "data", "status") == "pending"
           and g(resp.body, "data", "message", default="missing") in (None, ""),
           f"HTTP {resp.status}")
    if null_msg_order:
        resp = call("POST", f"/orders/{null_msg_order}/cancel", token=me_token)
        expect("显式 null 订单可取消并放货",
               resp.status == 200 and g(resp.body, "data", "status") == "cancelled"
               and g(call("GET", "/items/i16", token=me_token).body,
                     "data", "status") == "on_sale",
               f"HTTP {resp.status}")

    resp = call("POST", f"/orders/{order_id}/review", {"stars": None}, token=me_token)
    expect_400("POST review stars=null → 40002", resp)
    resp = call("POST", f"/orders/{order_id}/review", {"stars": 4, "tags": None}, token=me_token)
    expect_400("POST review tags=null → 40002", resp)

    resp = call("PATCH", f"/items/{patch_target}/status", {"status": None}, token=me_token)
    expect_400("PATCH status=null → 40002", resp)

    resp = call("POST", "/auth/login", {"account": None, "password": "x"})
    expect_400("POST auth/login account=null → 40002", resp)

    # ---------------------------------------------------------------- 错误边界
    section("12. 关键错误边界")
    for label, payload in [
        ("POST /items 标题超长 → 40002", {**base_item, "title": "长" * 61}),
        ("POST /items price 负数 → 40002", {**base_item, "price": -1}),
        ("POST /items originalPrice 负数 → 40002", {**base_item, "originalPrice": -1}),
        ("POST /items 非法 category → 40002", {**base_item, "category": "不存在"}),
        ("POST /items 非法 condition → 40002", {**base_item, "condition": "全新"}),
        ("POST /items 不存在的 productId → 40002", {**base_item, "productId": "p_missing"}),
    ]:
        expect_400(label, call("POST", "/items", payload, token=me_token))

    resp = call("GET", "/products/p_missing", token=me_token)
    expect("GET 不存在的同款 → 40400", resp.status == 404 and code_of(resp) == 40400,
           f"HTTP {resp.status} code {code_of(resp)}")

    for label, path in [
        ("GET /items page=0 → 40002", "/items?page=0"),
        ("GET /items pageSize=51 → 40002", "/items?pageSize=51"),
        ("GET /items sort 非法 → 40002", "/items?sort=bad"),
        ("GET /items groupBy 非法 → 40002", "/items?groupBy=bad"),
    ]:
        expect_400(label, call("GET", path, token=me_token))

    resp = call("POST", "/items/i2/comments", {"content": "评" * 201}, token=u3_token)
    expect_400("POST comments 超过 200 字 → 40002", resp)

    resp = call("POST", "/orders", {"itemId": "i999", "tradeMethod": "自提"}, token=me_token)
    expect("POST 不存在挂单下单 → 40400",
           resp.status == 404 and code_of(resp) == 40400,
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("POST", "/orders/ZZ20990101001/confirm", token=u2_token)
    expect("确认不存在订单 → 40400", resp.status == 404 and code_of(resp) == 40400,
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("POST", f"/orders/{order_id}/cancel", token=me_token)
    expect("取消已完成订单 → 40900", resp.status == 409 and code_of(resp) == 40900,
           msg_of(resp))

    resp = call("PATCH", "/items/i2/status", {"status": "off_shelf"}, token=u2_token)
    expect("已售挂单不可下架 → 40900", resp.status == 409 and code_of(resp) == 40900,
           msg_of(resp))
    resp = call("PATCH", "/items/i2", {"price": 1}, token=u2_token)
    expect("已售挂单不可编辑 → 40900", resp.status == 409 and code_of(resp) == 40900,
           msg_of(resp))

    resp = call("DELETE", "/comments/c_missing", token=me_token)
    expect("删除不存在评论 → 40400", resp.status == 404 and code_of(resp) == 40400,
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("POST", "/auth/login", {"account": "nobody", "password": "x"})
    expect("登录不存在账号 → 40400", resp.status == 404 and code_of(resp) == 40400,
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("GET", "/sellers/u999/profile", token=me_token)
    expect("不存在卖家主页 → 40400", resp.status == 404 and code_of(resp) == 40400,
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("GET", "/sellers/u2/items?status=bad", token=me_token)
    expect_400("GET sellers items status 非法 → 40002", resp)
    resp = call("GET", "/orders?role=bad", token=me_token)
    expect_400("GET orders role 非法 → 40002", resp)

    # ---------------------------------------------------------------- 全局错误包
    section("13. 全局错误包与未知路由")
    resp = call("GET", "/does-not-exist")
    expect("未知 API 路由 → 40400 包装", error_envelope(resp, 404, 40400),
           f"HTTP {resp.status} code {code_of(resp)}")
    expect("404 响应 Content-Type 为 JSON", json_content_type(resp),
           resp.headers.get("content-type", ""))

    resp = call("POST", "/auth/me")
    expect("405 方法不允许 → 统一错误包装", error_envelope(resp, 405),
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("POST", "/items", raw_body=b"{", token=me_token)
    expect("畸形 JSON → 40002 包装", error_envelope(resp, 400, 40002),
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("POST", "/items", token=me_token)
    expect("缺少请求体 → 40002 包装", error_envelope(resp, 400, 40002),
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = root("GET", "/no-such-page")
    expect("未知根路由 → 40400 包装", error_envelope(resp, 404, 40400),
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = root("GET", "/__contract__/boom")
    expect("未捕获异常 → 50000 包装", error_envelope(resp, 500, 50000),
           f"HTTP {resp.status} code {code_of(resp)}")
    expect("500 响应 Content-Type 为 JSON", json_content_type(resp),
           resp.headers.get("content-type", ""))
    lowered = resp.text.lower()
    expect("500 响应不泄露堆栈", "traceback" not in lowered and "/users/" not in lowered,
           f"body 长度 {len(resp.text)}")
    ctx.null_item_id = null_item_id
