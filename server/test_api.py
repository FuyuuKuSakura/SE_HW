"""传传后端 · HTTP 集成自测。

运行：
    cd server && python test_api.py
    # 或在仓库根目录
    python server/test_api.py

测试策略：
- 在任何应用模块导入之前把 ``ZZ_DB`` 指向临时目录，绝不读写演示库 ``zzj.db``；
- 用后台 uvicorn 线程 + 标准库 urllib 发真实 HTTP 请求，不引入额外依赖；
- 并发用例用 ``threading.Barrier`` 让请求同时起跑；
- 任何断言失败、请求异常或服务启动失败都会以非 0 退出；
- 完整报告写入 ``server/artifacts/api_test_report.txt``（已被 .gitignore 忽略）。

报告刻意不写随机商品 ID、订单号、临时路径或时间戳，避免版本库出现噪声。
"""
from __future__ import annotations

import atexit
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# 必须在导入 seed / main / app.db 之前完成，它们会在导入时读取这些变量。
TMP_DIR = Path(tempfile.mkdtemp(prefix="chuanchuan-api-test-"))
TEST_DB = TMP_DIR / "test.db"
os.environ["ZZ_DB"] = str(TEST_DB)
os.environ["ZZ_SECRET"] = "chuanchuan-isolated-test-secret"
atexit.register(shutil.rmtree, TMP_DIR, True)

import seed  # noqa: E402
import uvicorn  # noqa: E402
from app import db as app_db  # noqa: E402
from app.seed_data import (  # noqa: E402
    COMMENTS as SEED_COMMENTS,
    ITEMS as SEED_ITEMS,
    ORDERS as SEED_ORDERS,
    USERS as SEED_USERS,
)
from main import app as fastapi_app  # noqa: E402


@fastapi_app.get("/__contract__/boom", include_in_schema=False)
def _contract_boom():
    """测试专用路由：验证未捕获异常也会回到统一错误包。"""
    raise RuntimeError("contract probe: intentional server error")


HOST = "127.0.0.1"
PORT = 0
ORIGIN = ""
BASE = ""

LINES: list[str] = []
PASS = 0
FAIL = 0
FAILURES: list[str] = []

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}
OBSOLETE_BRAND = "\u4e13\u4e13"  # 旧品牌，仅用于断言页面/接口中已不存在


# --------------------------------------------------------------------- 报告
def log(text: str = "") -> None:
    print(text)
    LINES.append(text)


def section(title: str) -> None:
    log("")
    log(f"■ {title}")


def _clean_detail(detail: Any) -> str:
    text = "" if detail is None else str(detail)
    text = " ".join(text.split())
    return text if len(text) <= 300 else text[:297] + "..."


def expect(label: str, cond: bool, detail: Any = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        suffix = f"  → {_clean_detail(detail)}" if detail != "" else ""
        log(f"  OK   {label}{suffix}")
    else:
        FAIL += 1
        FAILURES.append(label)
        log(f"  FAIL {label}  → {_clean_detail(detail) or '条件不满足'}")


# --------------------------------------------------------------------- HTTP
class Resp:
    """一次 HTTP 调用的结果；同时兼容 ``st, body = call(...)`` 的旧写法。"""

    def __init__(
        self,
        status: int = 0,
        body: Any = None,
        text: str = "",
        headers: dict[str, str] | None = None,
        url: str = "",
        raw: bytes = b"",
        error: str = "",
    ):
        self.status = status
        self.body = body
        self.text = text
        self.headers = headers or {}
        self.url = url
        self.raw = raw
        self.error = error

    def __iter__(self):
        yield self.status
        yield self.body if self.body is not None else {"_raw": self.text}

    def get(self, key: str, default: Any = None) -> Any:
        return self.body.get(key, default) if isinstance(self.body, dict) else default


def _request(
    method: str,
    url: str,
    body: Any = None,
    token: str | None = None,
    raw_body: bytes | str | None = None,
    timeout: float = 20.0,
) -> Resp:
    if raw_body is not None:
        data = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    else:
        data = None

    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.status
            headers = {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        status = exc.code
        headers = {k.lower(): v for k, v in (exc.headers or {}).items()}
    except Exception as exc:  # noqa: BLE001 - 网络异常也要变成一条可报告的失败
        return Resp(status=0, body=None, text="", headers={}, url=url,
                    raw=b"", error=f"{type(exc).__name__}: {exc}")

    text = raw.decode("utf-8", "replace")
    parsed: Any = None
    if text.strip():
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
    return Resp(status=status, body=parsed, text=text, headers=headers, url=url, raw=raw)


def call(
    method: str,
    path: str,
    body: Any = None,
    token: str | None = None,
    raw_body: bytes | str | None = None,
) -> Resp:
    url = BASE + urllib.parse.quote(path, safe="/?=&")
    return _request(method, url, body=body, token=token, raw_body=raw_body)


def root(method: str, path: str, token: str | None = None) -> Resp:
    return _request(method, ORIGIN + path, token=token)


def absolute(url: str) -> Resp:
    return _request("GET", urllib.parse.quote(url, safe=":/?=&%#"))


# --------------------------------------------------------------------- 小工具
def g(obj: Any, *path: Any, default: Any = None) -> Any:
    """安全读取嵌套字段，任何类型不符都返回 default。"""
    cur = obj
    for key in path:
        if isinstance(cur, dict):
            if key not in cur:
                return default
            cur = cur[key]
        elif isinstance(cur, list) and isinstance(key, int):
            if not -len(cur) <= key < len(cur):
                return default
            cur = cur[key]
        else:
            return default
    return cur


def as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def code_of(resp: Resp) -> Any:
    return resp.get("code")


def msg_of(resp: Resp) -> str:
    value = resp.get("message")
    return value if isinstance(value, str) else ""


def success_envelope(resp: Resp) -> bool:
    body = resp.body
    return (
        resp.status == 200
        and isinstance(body, dict)
        and set(body) == {"code", "message", "data"}
        and body.get("code") == 0
        and body.get("message") == "ok"
    )


def error_envelope(resp: Resp, status: int | None = None, code: int | None = None) -> bool:
    body = resp.body
    if not isinstance(body, dict) or set(body) != {"code", "message", "data"}:
        return False
    if body.get("data") is not None:
        return False
    if not isinstance(body.get("code"), int) or body.get("code") == 0:
        return False
    if not isinstance(body.get("message"), str) or not body.get("message"):
        return False
    if status is not None and resp.status != status:
        return False
    if code is not None and body.get("code") != code:
        return False
    return True


def expect_400(label: str, resp: Resp) -> None:
    expect(label, resp.status == 400 and code_of(resp) == 40002,
           f"HTTP {resp.status} code {code_of(resp)}")


def json_content_type(resp: Resp) -> bool:
    return "application/json" in resp.headers.get("content-type", "").lower()


def js_content_type(resp: Resp) -> bool:
    ctype = resp.headers.get("content-type", "").lower()
    return "javascript" in ctype or "ecmascript" in ctype


def walk_keys(obj: Any):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from walk_keys(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_keys(value)


def parse_offline_seed(text: str) -> dict:
    match = re.search(r"window\.CC_OFFLINE_SEED\s*=\s*", text)
    if not match:
        raise ValueError("未找到 window.CC_OFFLINE_SEED 赋值")
    rest = text[match.end():].lstrip()
    if rest.startswith("Object.freeze("):
        rest = rest[len("Object.freeze("):].lstrip()
    value, _ = json.JSONDecoder().raw_decode(rest)
    if not isinstance(value, dict):
        raise ValueError("window.CC_OFFLINE_SEED 不是对象")
    return value


def run_concurrently(n: int, worker: Callable[[int], Resp]) -> tuple[list[Resp], list[str]]:
    barrier = threading.Barrier(n)
    results: list[Resp] = [Resp(error="未执行") for _ in range(n)]
    errors: list[str] = []

    def wrapped(i: int) -> None:
        try:
            barrier.wait(timeout=20)
            results[i] = worker(i)
        except BaseException as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}: {exc}")
            results[i] = Resp(error=errors[-1])

    threads = [threading.Thread(target=wrapped, args=(i,), daemon=True) for i in range(n)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=40)
    return results, errors


# --------------------------------------------------------------------- 用例
def run_suite() -> None:
    # ---------------------------------------------------------------- 隔离
    section("0. 测试隔离")
    db_path = Path(app_db.DB_PATH).resolve()
    isolated = db_path == TEST_DB.resolve() and TMP_DIR.resolve() in db_path.parents
    expect("使用临时 SQLite 数据库", isolated, db_path.name)
    expect("未指向演示库 zzj.db", db_path.name != "zzj.db", db_path.name)
    if not isolated:
        log("!! 数据库隔离失败，拒绝继续执行，避免误写演示库")
        return

    # ---------------------------------------------------------------- 认证
    section("1. 认证")
    resp = call("POST", "/auth/login", {"account": "naiwa", "password": "123456"})
    r = resp.body or {}
    expect("POST /auth/login 奶蛙登录", resp.status == 200 and g(r, "code") == 0,
           f"HTTP {resp.status}")
    me_token = g(r, "data", "token", default="") or ""
    expect("登录返回 user.name", g(r, "data", "user", "name") == "奶蛙",
           g(r, "data", "user", "name"))

    resp = call("POST", "/auth/login", {"account": "u2", "password": "x"})
    r = resp.body or {}
    u2_token = g(r, "data", "token", default="") or ""
    expect("POST /auth/login 陈默登录",
           resp.status == 200 and g(r, "data", "user", "id") == "u2")

    resp = call("POST", "/auth/login", {"account": "u3", "password": "x"})
    u3_token = g(resp.body or {}, "data", "token", default="") or ""

    resp = call("POST", "/auth/login", {"account": "u4", "password": "x"})
    u4_token = g(resp.body or {}, "data", "token", default="") or ""

    resp = call("POST", "/auth/login", {"account": "u5", "password": "x"})
    u5_token = g(resp.body or {}, "data", "token", default="") or ""

    resp = call("POST", "/auth/login", {"account": "u6", "password": "x"})
    u6_token = g(resp.body or {}, "data", "token", default="") or ""

    resp = call("GET", "/auth/me", token=me_token)
    expect("GET /auth/me",
           resp.status == 200 and g(resp.body, "data", "credit") == "信用极好",
           g(resp.body, "data", "campus"))

    resp = call("GET", "/auth/me")
    expect("无 token → 40100", resp.status == 401 and code_of(resp) == 40100,
           f"HTTP {resp.status} code {code_of(resp)}")

    resp = call("GET", "/auth/me", token="bad.token")
    expect("伪造 token → 40101", resp.status == 401 and code_of(resp) == 40101,
           f"code {code_of(resp)}")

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

    # ---------------------------------------------------------------- 评论
    section("5. 评论与卖家回复")
    resp = call("GET", "/items/i2/comments?page=1&pageSize=12", token=me_token)
    comments = as_list(g(resp.body, "data", "list", default=[]))
    expect("GET 评论列表", resp.status == 200 and len(comments) == 1,
           f"total={g(resp.body, 'data', 'total')}")
    expect("一级评论内嵌卖家回复",
           g(comments, 0, "replies", 0, "user", "name") == "陈默")

    resp = call("POST", "/items/i2/comments", {"content": "还在吗？我今晚可以来取。"},
                token=u3_token)
    new_comment = g(resp.body, "data", "id", default="") or ""
    expect("发一级评论",
           resp.status == 200 and g(resp.body, "data", "parentId", default="missing") is None,
           f"HTTP {resp.status}")

    resp = call("POST", "/items/i2/comments", {"content": "", "parentId": new_comment},
                token=u2_token)
    expect("空内容 → 40002", resp.status == 400 and code_of(resp) == 40002, msg_of(resp))

    resp = call("POST", "/items/i2/comments", {"content": "在的，随时来。", "parentId": new_comment},
                token=u3_token)
    expect("非卖家回复 → 40301", resp.status == 403 and code_of(resp) == 40301, msg_of(resp))

    resp = call("POST", "/items/i2/comments", {"content": "在的，随时来。", "parentId": new_comment},
                token=u2_token)
    expect("卖家回复成功",
           resp.status == 200 and g(resp.body, "data", "parentId") == new_comment)
    reply_id = g(resp.body, "data", "id", default="") or ""

    resp = call("POST", "/items/i2/comments", {"content": "再回一条。", "parentId": new_comment},
                token=u2_token)
    expect("重复回复 → 40902", resp.status == 409 and code_of(resp) == 40902, msg_of(resp))

    resp = call("POST", "/items/i2/comments", {"content": "回复的回复", "parentId": reply_id},
                token=u2_token)
    expect("三级评论 → 40902", resp.status == 409 and code_of(resp) == 40902, msg_of(resp))

    resp = call("DELETE", f"/comments/{new_comment}", token=u2_token)
    expect("删别人的评论 → 40301", resp.status == 403 and code_of(resp) == 40301)

    resp = call("DELETE", f"/comments/{new_comment}", token=u3_token)
    expect("删自己的评论（级联删回复）",
           resp.status == 200 and g(resp.body, "data", "deleted") is True)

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

    # ---------------------------------------------------------------- 前端 + 离线种子
    section("16. /app 与 offline-seed.js")
    app_resp = root("GET", "/app")
    html = app_resp.text
    expect("GET /app → 200 HTML",
           app_resp.status == 200
           and "text/html" in app_resp.headers.get("content-type", "").lower()
           and len(html) > 100_000,
           f"HTTP {app_resp.status}")
    lowered_html = html.lower()
    expect("GET /app 返回完整 HTML 文档",
           "<!doctype html" in lowered_html or "<html" in lowered_html)
    expect("/app 在线 API 基址 + bootstrap 路径",
           "/api/v1" in html and "/bootstrap" in html)
    expect("/app 引用 window.CC_OFFLINE_SEED", "CC_OFFLINE_SEED" in html)
    expect("/app 明确标识离线能力", "离线" in html)
    expect("/app 品牌为传传", "传传" in html and OBSOLETE_BRAND not in html)

    script_match = re.search(
        r"<script\b[^>]*\bsrc=[\"']([^\"']*offline-seed\.js[^\"']*)[\"']",
        html, re.IGNORECASE,
    )
    expect("/app 通过 script 引入 offline-seed.js", bool(script_match),
           script_match.group(1) if script_match else "未找到 script src")
    seed_url = ""
    same_origin = False
    if script_match:
        seed_url = urllib.parse.urljoin(ORIGIN + "/app", script_match.group(1))
        parsed = urllib.parse.urlparse(seed_url)
        same_origin = f"{parsed.scheme}://{parsed.netloc}" == ORIGIN
        expect("offline-seed.js 与 /app 同源", same_origin, seed_url)
    else:
        expect("offline-seed.js 与 /app 同源", False, "缺少 script 引用")

    js_resp = absolute(seed_url) if seed_url else Resp(error="没有 script src")
    expect("GET offline-seed.js → 200 JS",
           js_resp.status == 200 and js_content_type(js_resp),
           f"HTTP {js_resp.status} {js_resp.headers.get('content-type', '')}")
    expect("offline-seed.js 定义 window.CC_OFFLINE_SEED",
           "window.CC_OFFLINE_SEED" in js_resp.text)

    offline_seed: Any = None
    parse_error = ""
    try:
        offline_seed = parse_offline_seed(js_resp.text)
    except Exception as exc:  # noqa: BLE001
        parse_error = f"{type(exc).__name__}: {exc}"
    expect("offline-seed.js 可解析为 JSON 快照", isinstance(offline_seed, dict), parse_error)

    root_seed = REPO / "offline-seed.js"
    expect("根目录 offline-seed.js 存在", root_seed.is_file(), str(root_seed.name))
    expect("服务端 JS 与根目录文件字节一致",
           root_seed.is_file() and js_resp.raw == root_seed.read_bytes(),
           f"字节数 {len(js_resp.raw)}")

    required_seed_keys = {"user", "users", "items", "orders", "comments", "categories"}
    seed_dict = offline_seed if isinstance(offline_seed, dict) else {}
    missing_seed_keys = sorted(required_seed_keys - set(seed_dict))
    expect("离线种子顶层字段完整", not missing_seed_keys,
           f"缺少 {missing_seed_keys[:3]}" if missing_seed_keys else "字段齐全")

    seed_users = as_list(seed_dict.get("users"))
    seed_items = as_list(seed_dict.get("items"))
    seed_orders = as_list(seed_dict.get("orders"))
    seed_comments = as_list(seed_dict.get("comments"))
    seed_user_ids = {u.get("id") for u in seed_users if isinstance(u, dict)}
    seed_item_ids = {i.get("id") for i in seed_items if isinstance(i, dict)}

    # 离线种子由 seed_data 推导；订单按主账号过滤，所以不要写死 13。
    seed_sellers = {i["id"]: i["seller"] for i in SEED_ITEMS}
    expected_me_orders = sum(
        1 for o in SEED_ORDERS
        if o["buyer"] == "me" or seed_sellers.get(o["item"]) == "me"
    )
    seed_consistent = (
        len(seed_users) == len(SEED_USERS)
        and len(seed_items) == len(SEED_ITEMS)
        and len(seed_orders) == expected_me_orders
        and len(seed_comments) == len(SEED_COMMENTS)
        and len(as_list(seed_dict.get("categories"))) == 7
        and all(o.get("itemId") in seed_item_ids for o in seed_orders if isinstance(o, dict))
        and all(c.get("itemId") in seed_item_ids and c.get("userId") in seed_user_ids
                for c in seed_comments if isinstance(c, dict))
    )
    expect("离线种子内部引用一致", seed_consistent,
           f"users={len(seed_users)}/{len(SEED_USERS)} "
           f"items={len(seed_items)}/{len(SEED_ITEMS)} "
           f"orders={len(seed_orders)}/{expected_me_orders} "
           f"comments={len(seed_comments)}/{len(SEED_COMMENTS)}")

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


# --------------------------------------------------------------------- 启动 / 收尾
def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


def _wait_started(server: uvicorn.Server, thread: threading.Thread, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started:
            return True
        if not thread.is_alive():
            return False
        time.sleep(0.05)
    return False


def _write_report() -> Path:
    out_dir = HERE / "artifacts"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "api_test_report.txt"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(LINES).rstrip() + "\n")
    return path


def main() -> int:
    global PORT, ORIGIN, BASE, PASS, FAIL
    LINES.clear()
    FAILURES.clear()
    PASS = 0
    FAIL = 0

    PORT = _free_port()
    ORIGIN = f"http://{HOST}:{PORT}"
    BASE = ORIGIN + "/api/v1"

    log("传传后端 · 接口自测报告")
    log("=" * 72)
    log("运行方式：python test_api.py")
    log("数据库：隔离临时 SQLite；测试结束后删除，未读写演示库 zzj.db")

    server: uvicorn.Server | None = None
    thread: threading.Thread | None = None
    code = 1

    try:
        # 双重保险：导入阶段已经设置 ZZ_DB，这里再确认一次，防止被其他导入顺序绕过。
        if Path(app_db.DB_PATH).resolve() != TEST_DB.resolve():
            log("")
            log("!! 数据库隔离失败：应用数据库不是本次临时库，拒绝启动测试")
            FAIL += 1
            FAILURES.append("数据库隔离失败")
            return 1

        with redirect_stdout(io.StringIO()):
            seed.build()

        config = uvicorn.Config(
            fastapi_app, host=HOST, port=PORT,
            log_level="critical", access_log=False, lifespan="on",
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        if not _wait_started(server, thread):
            log("")
            log("!! uvicorn 启动失败，测试中止")
            FAIL += 1
            FAILURES.append("uvicorn 启动失败")
            return 1
        time.sleep(0.1)

        run_suite()
    except BaseException:  # noqa: BLE001 - 异常也要落报告并非 0 退出
        log("")
        log("!! 自测异常中断，堆栈如下：")
        log(traceback.format_exc())
        FAIL += 1
        FAILURES.append("自测异常中断")
    finally:
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=10)
        shutil.rmtree(TMP_DIR, ignore_errors=True)

        log("")
        log("=" * 72)
        log(f"用例合计 {PASS + FAIL} 条：通过 {PASS}，失败 {FAIL}")
        log("测试使用隔离临时数据库，进程结束后删除；未读写演示库 zzj.db")
        log("完整报告：server/artifacts/api_test_report.txt")
        if FAILURES:
            log(f"失败用例：{len(FAILURES)} 条")
            for label in FAILURES:
                log(f"  - {label}")

        try:
            report = _write_report()
            print(f"\n报告已写入：{report}")
        except Exception as exc:  # noqa: BLE001
            print(f"\n!! 报告写入失败：{type(exc).__name__}: {exc}")
            code = 1
        else:
            code = 0 if FAIL == 0 and PASS > 0 else 1

    return code


def test_http_integration_suite() -> None:
    """pytest 入口：用子进程跑完整脚本，彻底隔离环境变量与导入顺序。"""
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve())],
        cwd=str(HERE), capture_output=True, text=True, timeout=300,
    )
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
    assert result.returncode == 0


if __name__ == "__main__":
    sys.exit(main())
