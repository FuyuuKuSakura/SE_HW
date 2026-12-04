"""市场列表、同款聚合、近似搜索与挂单详情。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token = ctx.me_token
    # ---------------------------------------------------------------- 市场
    section("2. 市场列表与近似搜索")
    resp = call("GET", "/items?groupBy=product&pageSize=50", token=me_token)
    groups = as_list(g(resp.body, "data", "list", default=[]))
    expect("GET /items 同款聚合",
           resp.status == 200 and len(groups) > 0
           and all(isinstance(x, dict) and isinstance(x.get("offers"), list) for x in groups),
           f"{len(groups)} 个同款组 / 共 {g(resp.body, 'data', 'total', default=0)} 组")
    expect("列表不含自己的挂单",
           all(all(o.get("sellerId") != "me" for o in x.get("offers", []))
               for x in groups))

    iphone = next((x for x in groups if x.get("productId") == "p_iphone13"), {})
    expect("iPhone 13 同款聚合 2 个卖家、最低 2199",
           iphone.get("sellerCount") == 2 and iphone.get("minPrice") == 2199,
           f"minPrice={iphone.get('minPrice')} sellerCount={iphone.get('sellerCount')}")

    resp = call("GET", "/items?q=macbok&match=fuzzy&groupBy=offer", token=me_token)
    hit = [i.get("title") for i in as_list(g(resp.body, "data", "list", default=[]))
           if isinstance(i, dict)]
    expect("拼写错误 macbok → MacBook（近似）", len(hit) > 0, f"{hit[:2]}")

    resp = call("GET", "/items?q=macbok&match=exact&groupBy=offer", token=me_token)
    expect("match=exact 时 macbok 无结果",
           g(resp.body, "data", "total", default=-1) == 0,
           f"total={g(resp.body, 'data', 'total')}")

    resp = call("GET", "/items?q=单车&groupBy=offer", token=me_token)
    hit = [i.get("title") for i in as_list(g(resp.body, "data", "list", default=[]))
           if isinstance(i, dict)]
    expect("同义词 单车 → 公路自行车", any("自行车" in t for t in hit), f"{hit[:2]}")

    resp = call("GET", "/items?q=平果手机&groupBy=offer", token=me_token)
    hit = [i.get("title") for i in as_list(g(resp.body, "data", "list", default=[]))
           if isinstance(i, dict)]
    expect("同义词 平果手机 → iPhone", any("iPhone" in t for t in hit), f"{hit[:2]}")

    resp = call("GET", "/items?category=图书&mode=donate&groupBy=offer", token=me_token)
    books = as_list(g(resp.body, "data", "list", default=[]))
    expect("分类+捐赠筛选",
           all(i.get("category") == "图书" and i.get("mode") == "donate" for i in books),
           f"{len(books)} 条")

    resp = call("GET", "/items?sort=price_asc&groupBy=offer&pageSize=50", token=me_token)
    offers = as_list(g(resp.body, "data", "list", default=[]))
    prices = [i.get("price") for i in offers if isinstance(i, dict)]
    expect("价格升序",
           len(prices) == len(offers) and prices == sorted(prices), f"{prices[:5]}…")

    resp = call("GET", "/items?groupBy=offer&pageSize=5&page=2", token=me_token)
    expect("分页 hasMore",
           g(resp.body, "data", "page") == 2
           and len(as_list(g(resp.body, "data", "list", default=[]))) == 5,
           f"total={g(resp.body, 'data', 'total')} hasMore={g(resp.body, 'data', 'hasMore')}")

    # ---------------------------------------------------------------- 详情
    section("3. 挂单详情")
    resp = call("GET", "/items/i2", token=me_token)
    d = g(resp.body, "data", default={}) or {}
    expect("GET /items/i2", resp.status == 200 and d.get("id") == "i2", d.get("title"))
    expect("含卖家信息卡",
           g(d, "seller", "name") == "陈默" and (g(d, "seller", "onSaleCount", default=-1) >= 0),
           f"{g(d, 'seller', 'credit')} / 在售 {g(d, 'seller', 'onSaleCount')}")
    same_offers = as_list(d.get("sameProductOffers"))
    expect("含同款其他卖家", len(same_offers) == 2,
           f"{[o.get('sellerName') for o in same_offers if isinstance(o, dict)]}")
    expect("含评价数与评论数", "reviewCount" in d and "commentCount" in d,
           f"review={d.get('reviewCount')} comment={d.get('commentCount')}")

    resp = call("GET", "/items/i999", token=me_token)
    expect("不存在的挂单 → 40400", resp.status == 404 and code_of(resp) == 40400,
           f"code {code_of(resp)}")