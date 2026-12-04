"""并发下单与并发发布。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token, u2_token, u3_token, u4_token, u5_token, u6_token = (
        ctx.me_token, ctx.u2_token, ctx.u3_token, ctx.u4_token, ctx.u5_token, ctx.u6_token
    )
    # ---------------------------------------------------------------- 并发下单
    section("14. 并发下单：同一商品仅一次成功")
    user_tokens = {
        "me": me_token, "u2": u2_token, "u3": u3_token,
        "u4": u4_token, "u5": u5_token, "u6": u6_token,
    }
    # 排除所有已有订单（含已取消）的商品，保证并发后订单数只由本轮产生。
    ordered_item_ids: set[str] = set()
    for token in user_tokens.values():
        history = call("GET", "/orders?role=buyer", token=token)
        ordered_item_ids |= {
            o.get("itemId") for o in as_list(g(history.body, "data", default=[]))
            if isinstance(o, dict) and o.get("itemId")
        }

    market_resp = call("GET", "/items?groupBy=offer&pageSize=50", token=me_token)
    market_offers = as_list(g(market_resp.body, "data", "list", default=[]))
    candidates = [
        o for o in market_offers
        if isinstance(o, dict) and o.get("id") and o.get("sellerId") != "me"
        and o.get("id") not in ordered_item_ids
    ]
    candidate = candidates[0] if candidates else None
    race_item = (candidate or {}).get("id") or "i7"
    race_seller = (candidate or {}).get("sellerId") or "u2"
    race_tokens = [tok for uid, tok in user_tokens.items() if uid != race_seller and tok]
    expect("并发下单选到在售商品", bool(candidate),
           f"{len(candidates)} 个候选 / {race_item}")
    if not race_tokens:
        race_tokens = [me_token]
    n_race = 10
    responses, errors = run_concurrently(
        n_race,
        lambda i: call("POST", "/orders",
                       {"itemId": race_item, "tradeMethod": "自提"},
                       token=race_tokens[i % len(race_tokens)]),
    )
    success = [r for r in responses if r.status == 200]
    conflicts = [r for r in responses if r.status == 409 and code_of(r) == 40901]
    bad = [r for r in responses if r.status == 0 or r.status >= 500]
    expect("并发下单无网络异常/5xx", not errors and not bad,
           f"errors={len(errors)} 5xx={len(bad)}")
    expect("并发下单仅一次成功", len(success) == 1, f"成功 {len(success)}/{n_race}")
    expect("其余并发请求均返回 40901",
           len(conflicts) == n_race - len(success)
           and all(r.status == 409 and code_of(r) == 40901 for r in responses if r not in success),
           f"冲突 {len(conflicts)}")
    if success:
        winner = success[0]
        expect("成功订单为 pending 且信息正确",
               g(winner.body, "data", "status") == "pending"
               and g(winner.body, "data", "itemId") == race_item,
               f"HTTP {winner.status}")

    resp = call("GET", f"/items/{race_item}", token=me_token)
    expect("并发下单后挂单为 reserved",
           g(resp.body, "data", "status") == "reserved",
           g(resp.body, "data", "status"))

    buyer_seen = 0
    for token in race_tokens:
        resp = call("GET", "/orders?role=buyer", token=token)
        buyer_seen += sum(1 for o in as_list(g(resp.body, "data", default=[]))
                          if isinstance(o, dict) and o.get("itemId") == race_item)
    resp = call("GET", "/orders?role=seller", token=user_tokens.get(race_seller, u2_token))
    seller_seen = sum(1 for o in as_list(g(resp.body, "data", default=[]))
                      if isinstance(o, dict) and o.get("itemId") == race_item)
    expect("该商品只产生一笔订单", buyer_seen == 1 and seller_seen == 1,
           f"买家侧={buyer_seen} 卖家侧={seller_seen}")

    # ---------------------------------------------------------------- 并发发布
    section("15. 并发发布：商品 ID 唯一")
    n_publish = 8
    publish_payload = {
        "title": "并发发布自测挂单", "price": 10, "mode": "sale",
        "category": "其他", "condition": "9成新",
    }
    responses, errors = run_concurrently(
        n_publish,
        lambda _i: call("POST", "/items", publish_payload, token=me_token),
    )
    success = [r for r in responses if r.status == 200]
    bad = [r for r in responses if r.status == 0 or r.status >= 500]
    ids = [g(r.body, "data", "id") for r in success]
    product_ids = [g(r.body, "data", "productId") for r in success]
    expect("并发发布无网络异常/5xx", not errors and not bad,
           f"errors={len(errors)} 5xx={len(bad)}")
    expect("并发发布全部成功", len(success) == n_publish,
           f"成功 {len(success)}/{n_publish}")
    expect("并发发布商品 ID 唯一",
           len(success) == n_publish and len(set(ids)) == n_publish
           and all(isinstance(x, str) and x for x in ids),
           f"唯一 {len(set(ids))}/{n_publish}")
    expect("并发发布同款 ID 唯一",
           len(success) == n_publish and len(set(product_ids)) == n_publish
           and all(isinstance(x, str) and x.startswith("p_") for x in product_ids),
           f"唯一 {len(set(product_ids))}/{n_publish}")
    expect("并发发布结果均为 on_sale",
           len(success) == n_publish
           and all(g(r.body, "data", "status") == "on_sale" for r in success),
           f"成功 {len(success)}/{n_publish}")

    resp = call("GET", "/items/mine", token=me_token)
    mine_ids = {i.get("id") for i in as_list(g(resp.body, "data", default=[]))
                if isinstance(i, dict)}
    expect("并发发布结果均可在我的挂单中查到",
           bool(ids) and all(x in mine_ids for x in ids),
           f"命中 {sum(1 for x in ids if x in mine_ids)}/{len(ids)}")

    if product_ids:
        resp = call("GET", f"/products/{product_ids[0]}", token=me_token)
        expect("并发发布生成的 productId 可查询",
               resp.status == 200 and g(resp.body, "data", "productId") == product_ids[0],
               f"HTTP {resp.status}")