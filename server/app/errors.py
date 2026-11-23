"""统一响应包与业务异常。

响应约定（与 api.md 一致）：
  成功  {"code": 0, "message": "ok", "data": ...}
  失败  {"code": 40901, "message": "...", "data": null}

错误码表（见 api.md 第 7 节）：
  40002 参数校验失败
  40300 无权访问 / 不能对自己的挂单下单
  40301 无权操作该资源（回复、删除）
  40900 当前状态不允许该操作
  40901 挂单不可下单（非在售）
  40902 重复提交（重复回复 / 三级评论）
  40903 捐赠订单不支持快递
  40100 未登录
  40101 token 无效
  40400 资源不存在
  50000 服务端内部异常

数据库约束冲突由 sqlite3.IntegrityError 单独兜底：唯一键 / 状态冲突映射到
40900，NOT NULL / CHECK 映射到 40002，避免把 SQL 细节直接变成 500。
"""
import logging
import sqlite3
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("chuanchuan.errors")


class ApiError(Exception):
    def __init__(self, http_status: int, code: int, message: str, data: Any = None):
        self.http_status = http_status
        self.code = code
        self.message = message
        self.data = data


def ok(data: Any = None) -> dict:
    return {"code": 0, "message": "ok", "data": data}


def _integrity_error(exc: sqlite3.IntegrityError) -> tuple[int, int, str]:
    """把 SQLite 约束错误翻译成稳定的业务错误，避免 500。"""
    raw = str(exc)
    if raw.startswith("40900: "):
        return 409, 40900, raw[len("40900: "):]
    if raw.startswith("40902: "):
        return 409, 40902, raw[len("40902: "):]
    if "UNIQUE constraint failed" in raw or "PRIMARY KEY" in raw:
        return 409, 40900, "数据已存在或当前状态冲突，请刷新后重试"
    if "FOREIGN KEY constraint failed" in raw:
        return 400, 40002, "关联的数据不存在或仍被引用"
    return 400, 40002, "数据不满足约束，请检查后重试"


def register_error_handlers(app) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return JSONResponse(
            status_code=exc.http_status,
            content={"code": exc.code, "message": exc.message, "data": exc.data},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        msg = f"{loc}: {first.get('msg', '参数不合法')}" if loc else str(first.get("msg", "参数不合法"))
        return JSONResponse(
            status_code=400,
            content={"code": 40002, "message": msg, "data": None},
        )

    @app.exception_handler(sqlite3.IntegrityError)
    async def _db_integrity_error(request: Request, exc: sqlite3.IntegrityError):
        status, code, message = _integrity_error(exc)
        logger.warning("数据库约束冲突：%s %s → %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=status,
            content={"code": code, "message": message, "data": None},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.status_code * 100, "message": str(exc.detail), "data": None},
        )

    @app.exception_handler(Exception)
    async def _unhandled_error(request: Request, exc: Exception):
        logger.error(
            "未处理异常：%s %s",
            request.method,
            request.url.path,
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        return JSONResponse(
            status_code=500,
            content={"code": 50000, "message": "服务器内部错误", "data": None},
        )
