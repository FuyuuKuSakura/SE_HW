"""卖家主页、统计、已售与元数据。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token = ctx.me_token
    # ---------------------------------------------------------------- 卖家
    section("9. 卖家主页与统计")
    resp = call("GET", "/sellers/me/profile", token=me_token)
    d = g(resp.body, "data", default={}) or {}
    expect("GET /sellers/me/profile", resp.status == 200 and d.get("name") == "奶蛙",
           f"在售{d.get('onSale')} 已售{d.get('soldCount')} 捐出{d.get('donatedCount')}")
    expect("好评率与平均星级",
           (d.get("reviewCount", 0) >= 4) and 0 < (d.get("avgStars") or 0) <= 5,
           f"avgStars={d.get('avgStars')} positiveRate={d.get('positiveRate')} "
           f"reviewCount={d.get('reviewCount')}")
    expect("评价标签计数", isinstance(d.get("tags"), list) and len(d.get("tags")) > 0,
           as_list(d.get("tags"))[:3])

    resp = call("GET", "/sellers/u2/items", token=me_token)
    listed = as_list(g(resp.body, "data", "list", default=[]))
    expect("GET /sellers/{id}/items",
           resp.status == 200
           and all(i.get("sellerId") == "u2" for i in listed if isinstance(i, dict)),
           f"{g(resp.body, 'data', 'total')} 件在售")

    resp = call("GET", "/sellers/me/sold", token=me_token)
    sold_list = as_list(g(resp.body, "data", "list", default=[]))
    expect("GET /sellers/{id}/sold（含捐赠）",
           resp.status == 200 and (g(resp.body, "data", "total", default=0) >= 4),
           f"total={g(resp.body, 'data', 'total')}，"
           f"含 donate={any(x.get('mode') == 'donate' for x in sold_list if isinstance(x, dict))}")

    resp = call("GET", "/sellers/me/reviews", token=me_token)
    expect("GET /sellers/{id}/reviews",
           resp.status == 200 and (g(resp.body, "data", "stats", "reviewCount", default=0) >= 4),
           f"stats={g(resp.body, 'data', 'stats')} tags={len(as_list(g(resp.body, 'data', 'tags')))}")

    resp = call("GET", "/seller/stats", token=me_token)
    expect("GET /seller/stats 工作台",
           resp.status == 200 and (g(resp.body, "data", "onSaleCount", default=0) >= 1),
           f"在售{g(resp.body, 'data', 'onSaleCount')} "
           f"待处理{g(resp.body, 'data', 'pendingOrderCount')} "
           f"成交额{g(resp.body, 'data', 'completedAmount')} "
           f"捐出{g(resp.body, 'data', 'donatedCount')}")

    # ---------------------------------------------------------------- 元数据
    section("10. 元数据与前端快照")
    resp = call("GET", "/categories", token=me_token)
    expect("GET /categories",
           resp.status == 200
           and len(as_list(g(resp.body, "data", "categories", default=[]))) == 7,
           g(resp.body, "data", "categories"))

    resp = call("GET", "/products/p_iphone13", token=me_token)
    expect("GET /products/{id} 同款全部卖家",
           resp.status == 200 and len(as_list(g(resp.body, "data", "offers", default=[]))) == 3,
           f"{[o.get('sellerName') for o in as_list(g(resp.body, 'data', 'offers')) if isinstance(o, dict)]}")

    resp = call("GET", "/bootstrap", token=me_token)
    d = g(resp.body, "data", default={}) or {}
    expect("GET /bootstrap 全量快照",
           resp.status == 200
           and all(k in d for k in ("user", "users", "items", "orders",
                                    "comments", "reviews", "categories")),
           f"items={len(as_list(d.get('items')))} orders={len(as_list(d.get('orders')))} "
           f"comments={len(as_list(d.get('comments')))}")