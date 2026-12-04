"""传传后端 · 接口自测共享工具。

集中放报告、HTTP、断言、上下文和隔离环境；具体用例按域放在 api_tests/ 下。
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
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent.parent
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


@dataclass
class SuiteContext:
    """跨测试模块共享的状态；按 run_suite 的执行顺序填充。"""

    me_token: str = ""
    u2_token: str = ""
    u3_token: str = ""
    u4_token: str = ""
    u5_token: str = ""
    u6_token: str = ""
    new_id: str = ""
    order_id: str = ""
    null_item_id: str = ""


def configure(port: int) -> None:
    global PORT, ORIGIN, BASE
    PORT = port
    ORIGIN = f"http://{HOST}:{port}"
    BASE = ORIGIN + "/api/v1"


def reset() -> None:
    global PASS, FAIL
    LINES.clear()
    FAILURES.clear()
    PASS = 0
    FAIL = 0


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

