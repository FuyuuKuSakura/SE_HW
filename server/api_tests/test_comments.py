"""评论、卖家回复、两层限制与级联删除。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403


def run(ctx):
    me_token, u2_token, u3_token = ctx.me_token, ctx.u2_token, ctx.u3_token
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