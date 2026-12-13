"""传传 · 校园二手流转平台 —— 后端入口。

启动：
    cd server
    .venv\\Scripts\\activate          (Windows)
    uvicorn main:app --reload --port 8000

接口文档： http://127.0.0.1:8000/docs
前端页面： http://127.0.0.1:8000/app   （把仓库里的 index.html 放回来即可）
离线种子： http://127.0.0.1:8000/offline-seed.js
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.db import BASE_DIR, init_schema, is_empty
from app.errors import register_error_handlers
from app.routers import (
    auth_routes,
    comment_routes,
    item_routes,
    meta_routes,
    order_routes,
    seller_routes,
    upload_routes,
)

REPO_DIR = os.path.dirname(BASE_DIR)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # 每次启动都重放 schema：老库补 updated_at 列 / 新触发器与索引，幂等安全。
    init_schema()
    # 第一次启动时自动灌种子数据，组员 clone 下来不需要额外操作
    if is_empty():
        import seed
        seed.build()
        print("[传传] 数据库为空，已自动建表并灌入种子数据（41 商品 / 13 订单）")
    yield


DESCRIPTION = """
校园二手物品流转平台后端，按 `api.md` v2 契约实现。

* 认证方式：`Authorization: Bearer <token>`，token 从 `POST /api/v1/auth/login` 获取
* 统一响应：`{"code": 0, "message": "ok", "data": ...}`
* 错误响应：`{"code": 40901, "message": "...", "data": null}`
* 离线种子：`GET /offline-seed.js` 返回仓库根目录的 `offline-seed.js`

演示账号：`naiwa`（奶蛙）、`u2`（陈默）、`u3`（周雨）、`u4`、`u5`、`u6`，密码随意。
开两个浏览器窗口分别登录买家和卖家，就能演示真实的一买一卖。
"""

app = FastAPI(
    title="传传 · 校园二手流转平台 API",
    version="2.0.0",
    description=DESCRIPTION,
    lifespan=lifespan,
)

# 前端如果用 file:// 打开，或者跑在 5500 端口的静态服务上，都必须放开跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

register_error_handlers(app)

# 图片等静态资源。同时挂 /assets 和 /app/assets，兼容 /app 与 /app/ 两种相对路径。
ASSETS_DIR = os.path.join(REPO_DIR, "assets")
if os.path.isdir(ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")
    app.mount("/app/assets", StaticFiles(directory=ASSETS_DIR), name="app-assets")

# 用户上传的商品图。目录在启动时建好，挂载点和 /app 前缀各一份，兼容两种访问路径。
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")
app.mount("/app/uploads", StaticFiles(directory=UPLOADS_DIR), name="app-uploads")

API = "/api/v1"
app.include_router(auth_routes.router, prefix=f"{API}/auth")
app.include_router(item_routes.router, prefix=f"{API}/items")
app.include_router(comment_routes.items_router, prefix=f"{API}/items")
app.include_router(comment_routes.comments_router, prefix=f"{API}/comments")
app.include_router(order_routes.router, prefix=f"{API}/orders")
app.include_router(seller_routes.router, prefix=API)
app.include_router(meta_routes.router, prefix=API)
app.include_router(upload_routes.router, prefix=API)


@app.get("/", include_in_schema=False)
def index():
    return JSONResponse({
        "service": "传传 · 校园二手流转平台 API",
        "version": "2.0.0",
        "docs": "/docs",
        "frontend": "/app",
        "offline_seed": "/offline-seed.js",
        "api_base": API,
    })


@app.get("/app", include_in_schema=False)
def frontend():
    """把仓库根目录的 index.html 挂上来，前后端同源，省掉跨域麻烦。"""
    path = os.path.join(REPO_DIR, "index.html")
    if not os.path.exists(path):
        return JSONResponse(
            {"code": 40400, "message": "没有找到 index.html，把它复制到 server 的上一级目录再试"},
            status_code=404,
        )
    return FileResponse(path, media_type="text/html")


@app.get("/offline-seed.js", include_in_schema=False)
@app.get("/app/offline-seed.js", include_in_schema=False)
def offline_seed():
    """同源提供仓库根目录的离线种子，供 file:// 或 API 故障时兜底。

    前端 index.html 通过 <script src="offline-seed.js"> 引入；
    直接访问 http://127.0.0.1:8000/app 时 URL 解析到 /offline-seed.js，
    访问 /app/ 形式时命中 /app/offline-seed.js 别名。
    """
    path = os.path.join(REPO_DIR, "offline-seed.js")
    if not os.path.exists(path):
        return JSONResponse(
            {"code": 40400, "message": "没有找到 offline-seed.js，请确认它在仓库根目录"},
            status_code=404,
        )
    return FileResponse(
        path,
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
