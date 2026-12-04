"""隔离与认证：临时库检查、登录、token 错误。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    # ---------------------------------------------------------------- 隔离
    section("0. 测试隔离")
    db_path = Path(app_db.DB_PATH).resolve()
    isolated = db_path == TEST_DB.resolve() and TMP_DIR.resolve() in db_path.parents
    expect("使用临时 SQLite 数据库", isolated, db_path.name)
    expect("未指向演示库 zzj.db", db_path.name != "zzj.db", db_path.name)
    if not isolated:
        log("!! 数据库隔离失败，拒绝继续执行，避免误写演示库")
        return False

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
    ctx.me_token = me_token
    ctx.u2_token = u2_token
    ctx.u3_token = u3_token
    ctx.u4_token = u4_token
    ctx.u5_token = u5_token
    ctx.u6_token = u6_token
    return True
