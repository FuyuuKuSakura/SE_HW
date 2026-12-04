"""OpenAPI 契约与 /bootstrap 内容一致性。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token = ctx.me_token
    u3_token = ctx.u3_token
    null_item_id = ctx.null_item_id
    # ---------------------------------------------------------------- OpenAPI
    section("17. OpenAPI 与响应契约")
    resp = root("GET", "/openapi.json")
    spec = resp.body if isinstance(resp.body, dict) else {}
    expect("GET /openapi.json", resp.status == 200 and bool(spec),
           f"HTTP {resp.status}")
    paths = spec.get("paths") if isinstance(spec.get("paths"), dict) else {}
    required_paths = {
        "/api/v1/auth/login", "/api/v1/auth/me", "/api/v1/auth/accounts",
        "/api/v1/items", "/api/v1/items/mine", "/api/v1/items/{item_id}",
        "/api/v1/items/{item_id}/status", "/api/v1/items/{item_id}/reviews",
        "/api/v1/items/{item_id}/comments", "/api/v1/comments/{comment_id}",
        "/api/v1/orders", "/api/v1/orders/{order_id}",
        "/api/v1/orders/{order_id}/confirm", "/api/v1/orders/{order_id}/complete",
        "/api/v1/orders/{order_id}/cancel", "/api/v1/orders/{order_id}/review",
        "/api/v1/sellers/{seller_id}/profile", "/api/v1/sellers/{seller_id}/items",
        "/api/v1/sellers/{seller_id}/sold", "/api/v1/sellers/{seller_id}/reviews",
        "/api/v1/seller/stats", "/api/v1/categories",
        "/api/v1/products/{product_id}", "/api/v1/bootstrap",
    }
    missing_paths = sorted(required_paths - set(paths))
    expect("OpenAPI 覆盖全部业务路径", not missing_paths,
           f"缺少 {missing_paths[:3]}" if missing_paths else f"{len(required_paths)} 条路径")

    operations = sum(
        1
        for item in paths.values() if isinstance(item, dict)
        for method in item if method.lower() in HTTP_METHODS
    )
    expect("OpenAPI 操作数 ≥ 28", operations >= 28, f"{operations} 个操作")

    required_methods = {
        "/api/v1/items": {"get", "post"},
        "/api/v1/items/{item_id}": {"get", "patch"},
        "/api/v1/orders": {"get", "post"},
        "/api/v1/orders/{order_id}/confirm": {"post"},
        "/api/v1/bootstrap": {"get"},
    }
    methods_ok = all(
        required <= {m.lower() for m in paths.get(path, {}) if m.lower() in HTTP_METHODS}
        for path, required in required_methods.items()
    )
    expect("关键路由 HTTP 方法契约", methods_ok)

    title = g(spec, "info", "title", default="")
    expect("OpenAPI 标题品牌为传传", "传传" in title and OBSOLETE_BRAND not in title, title[:50])
    expect("OpenAPI 版本号存在", bool(g(spec, "info", "version")),
           g(spec, "info", "version"))

    schemas = g(spec, "components", "schemas", default={}) or {}
    expect("OpenAPI 请求模型齐全",
           {"ItemCreate", "ItemPatch", "OrderCreate", "ReviewCreate",
            "CommentCreate", "LoginIn", "StatusPatch"} <= set(schemas),
           f"{len(schemas)} 个 schema")
    item_props = g(schemas, "ItemCreate", "properties", default={}) or {}
    order_props = g(schemas, "OrderCreate", "properties", default={}) or {}
    expect("请求体使用 api.md 的 camelCase 契约",
           {"originalPrice", "productId"} <= set(item_props)
           and {"itemId", "tradeMethod"} <= set(order_props),
           f"ItemCreate={len(item_props)} OrderCreate={len(order_props)}")

    spec_text = json.dumps(spec, ensure_ascii=False)
    expect("OpenAPI 不暴露敏感字段",
           "password_hash" not in spec_text and "passwordHash" not in spec_text)
    expect("测试专用路由不进入 OpenAPI", "/__contract__/boom" not in paths)

    resp = call("GET", "/categories", token=me_token)
    expect("成功响应包结构", success_envelope(resp),
           f"HTTP {resp.status} keys={sorted(resp.body) if isinstance(resp.body, dict) else None}")

    resp = call("GET", "/auth/me")
    expect("401 响应包结构", error_envelope(resp, 401, 40100),
           f"HTTP {resp.status} code {code_of(resp)}")
    resp = call("GET", "/items/i999", token=me_token)
    expect("404 响应包结构", error_envelope(resp, 404, 40400),
           f"HTTP {resp.status} code {code_of(resp)}")
    resp = call("POST", "/orders", {"itemId": "i2", "tradeMethod": "自提"}, token=u3_token)
    expect("409 响应包结构", error_envelope(resp, 409, 40901),
           f"HTTP {resp.status} code {code_of(resp)}")
    expect("错误响应 Content-Type 为 JSON",
           json_content_type(resp), resp.headers.get("content-type", ""))

    # ---------------------------------------------------------------- bootstrap
    section("18. bootstrap 内容一致性")
    resp = call("GET", "/bootstrap", token=me_token)
    data = g(resp.body, "data", default={}) or {}
    expect("GET /bootstrap 成功", success_envelope(resp) and isinstance(data, dict),
           f"HTTP {resp.status}")

    required_keys = {"user", "users", "items", "orders", "comments",
                     "reviews", "categories", "conditions", "modes"}
    missing = sorted(required_keys - set(data))
    expect("bootstrap 顶层字段齐全", not missing,
           f"缺少 {missing[:3]}" if missing else "字段齐全")
    expect("bootstrap.user 为当前账号", g(data, "user", "id") == "me",
           g(data, "user", "id"))

    users = as_list(data.get("users"))
    user_ids = [u.get("id") for u in users if isinstance(u, dict)]
    expect("bootstrap.users 唯一且字段完整",
           len(users) >= 6 and len(set(user_ids)) == len(user_ids)
           and all(isinstance(u, dict) and u.get("id") and u.get("name") and u.get("joinedAt")
                   for u in users),
           f"{len(users)} 个用户")
    forbidden_user_keys = {"password", "password_hash", "passwordhash", "token", "secret"}
    expect("bootstrap.users 不泄露敏感字段",
           not any(str(k).lower() in forbidden_user_keys for u in users for k in walk_keys(u)),
           f"{len(users)} 个用户")

    items = as_list(data.get("items"))
    item_ids = [i.get("id") for i in items if isinstance(i, dict)]
    item_statuses = {"on_sale", "reserved", "sold", "off_shelf"}
    expect("bootstrap.items 唯一且字段完整",
           len(items) >= 41 and len(set(item_ids)) == len(item_ids)
           and all(isinstance(i, dict)
                   and all(i.get(k) is not None for k in
                           ("id", "productId", "sellerId", "title", "price", "mode",
                            "category", "condition", "status", "createdAt"))
                   and i.get("status") in item_statuses
                   for i in items),
           f"{len(items)} 件")
    expect("bootstrap.items 卖家引用有效",
           {i.get("sellerId") for i in items if isinstance(i, dict)} <= set(user_ids),
           f"{len(set(user_ids))} 个用户")

    orders = as_list(data.get("orders"))
    order_ids = [o.get("id") for o in orders if isinstance(o, dict)]
    expect("bootstrap.orders 仅包含当前账号且 ID 唯一",
           len(set(order_ids)) == len(order_ids)
           and all(isinstance(o, dict)
                   and "me" in (o.get("buyerId"), o.get("sellerId"))
                   and all(o.get(k) is not None for k in
                           ("id", "itemId", "buyerId", "sellerId", "price",
                            "status", "tradeMethod", "createdAt"))
                   for o in orders),
           f"{len(orders)} 笔")
    expect("bootstrap.orders 商品与评价结构有效",
           all(o.get("itemId") in set(item_ids)
               and (o.get("review") is None
                    or (isinstance(o.get("review"), dict)
                        and isinstance(o["review"].get("stars"), int)
                        and isinstance(o["review"].get("tags"), list)))
               for o in orders if isinstance(o, dict)),
           f"{len(orders)} 笔")

    comments = as_list(data.get("comments"))
    comment_ids = [c.get("id") for c in comments if isinstance(c, dict)]
    comment_map = {c.get("id"): c for c in comments if isinstance(c, dict)}
    comments_ok = (
        len(set(comment_ids)) == len(comment_ids)
        and all(c.get("itemId") in set(item_ids) and c.get("userId") in set(user_ids)
                for c in comments if isinstance(c, dict))
        and all(
            c.get("parentId") is None
            or (c.get("parentId") in comment_map
                and comment_map[c["parentId"]].get("parentId") is None)
            for c in comments if isinstance(c, dict)
        )
    )
    expect("bootstrap.comments 引用有效且最多两层", comments_ok, f"{len(comments)} 条")

    reviews = as_list(data.get("reviews"))
    review_ids = [r.get("id") for r in reviews if isinstance(r, dict)]
    expect("bootstrap.reviews 结构有效",
           len(set(review_ids)) == len(review_ids)
           and all(isinstance(r, dict)
                   and isinstance(r.get("stars"), int) and 1 <= r["stars"] <= 5
                   and isinstance(r.get("tags"), list)
                   and g(r, "buyer", "id") in set(user_ids)
                   and g(r, "item", "id") in set(item_ids)
                   for r in reviews),
           f"{len(reviews)} 条")

    expect("bootstrap 元数据完整",
           as_list(data.get("categories")) == ["数码", "家电", "家具", "图书", "服饰", "运动", "其他"]
           and len(as_list(data.get("conditions"))) == 5
           and [m.get("key") for m in as_list(data.get("modes"))] == ["sale", "donate"],
           f"categories={len(as_list(data.get('categories')))} "
           f"conditions={len(as_list(data.get('conditions')))}")

    buyer_resp = call("GET", "/orders?role=buyer", token=me_token)
    seller_resp = call("GET", "/orders?role=seller", token=me_token)
    role_ids = {
        o.get("id")
        for o in as_list(g(buyer_resp.body, "data", default=[]))
        + as_list(g(seller_resp.body, "data", default=[]))
        if isinstance(o, dict)
    }
    expect("bootstrap.orders 与角色列表一致", set(order_ids) == role_ids,
           f"bootstrap={len(order_ids)} 角色={len(role_ids)}")

    expect("bootstrap 包含新发布的挂单", null_item_id in set(item_ids),
           f"挂单存在={null_item_id in set(item_ids)}")

    all_keys = {str(k).lower() for k in walk_keys(data)}
    expect("bootstrap 不泄露任何密码/令牌字段",
           not (all_keys & forbidden_user_keys),
           f"敏感键 {sorted(all_keys & forbidden_user_keys)[:3]}")