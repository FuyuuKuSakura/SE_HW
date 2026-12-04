"""传传后端 · HTTP 集成自测入口。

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

具体用例按域放在 ``api_tests/``：认证、市场、发布、评论、订单、卖家、错误边界、
并发、前端托管和 OpenAPI/bootstrap。本文件只负责隔离环境、启动服务和报告汇总。
"""
from __future__ import annotations

import io
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from api_tests import testkit as tk  # noqa: E402
from api_tests import (  # noqa: E402
    test_auth,
    test_comments,
    test_contract,
    test_edges,
    test_frontend,
    test_listing,
    test_market,
    test_orders,
    test_scale,
    test_sellers,
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((tk.HOST, 0))
        return int(sock.getsockname()[1])


def _wait_started(server, thread: threading.Thread, timeout: float = 20.0) -> bool:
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
        f.write("\n".join(tk.LINES).rstrip() + "\n")
    return path


def run_suite() -> None:
    """按顺序执行各域用例；跨域状态只通过 SuiteContext 传递。"""
    ctx = tk.SuiteContext()
    if not test_auth.run(ctx):
        return
    test_market.run(ctx)
    test_listing.run(ctx)
    test_comments.run(ctx)
    test_orders.run(ctx)
    test_sellers.run(ctx)
    test_edges.run(ctx)
    test_scale.run(ctx)
    test_frontend.run(ctx)
    test_contract.run(ctx)


def main() -> int:
    tk.reset()
    tk.configure(_free_port())

    tk.log("传传后端 · 接口自测报告")
    tk.log("=" * 72)
    tk.log("运行方式：python test_api.py")
    tk.log("数据库：隔离临时 SQLite；测试结束后删除，未读写演示库 zzj.db")

    server = None
    thread: threading.Thread | None = None
    code = 1

    try:
        # 双重保险：导入阶段已经设置 ZZ_DB，这里再确认一次，防止被其他导入顺序绕过。
        if Path(tk.app_db.DB_PATH).resolve() != tk.TEST_DB.resolve():
            tk.log("")
            tk.log("!! 数据库隔离失败：应用数据库不是本次临时库，拒绝启动测试")
            tk.FAIL += 1
            tk.FAILURES.append("数据库隔离失败")
            return 1

        with redirect_stdout(io.StringIO()):
            tk.seed.build()

        config = tk.uvicorn.Config(
            tk.fastapi_app, host=tk.HOST, port=tk.PORT,
            log_level="critical", access_log=False, lifespan="on",
        )
        server = tk.uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        if not _wait_started(server, thread):
            tk.log("")
            tk.log("!! uvicorn 启动失败，测试中止")
            tk.FAIL += 1
            tk.FAILURES.append("uvicorn 启动失败")
            return 1
        time.sleep(0.1)

        run_suite()
    except BaseException:  # noqa: BLE001 - 异常也要落报告并非 0 退出
        tk.log("")
        tk.log("!! 自测异常中断，堆栈如下：")
        tk.log(traceback.format_exc())
        tk.FAIL += 1
        tk.FAILURES.append("自测异常中断")
    finally:
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=10)
        shutil.rmtree(tk.TMP_DIR, ignore_errors=True)

        tk.log("")
        tk.log("=" * 72)
        tk.log(f"用例合计 {tk.PASS + tk.FAIL} 条：通过 {tk.PASS}，失败 {tk.FAIL}")
        tk.log("测试使用隔离临时数据库，进程结束后删除；未读写演示库 zzj.db")
        tk.log("完整报告：server/artifacts/api_test_report.txt")
        if tk.FAILURES:
            tk.log(f"失败用例：{len(tk.FAILURES)} 条")
            for label in tk.FAILURES:
                tk.log(f"  - {label}")

        try:
            report = _write_report()
            print(f"\n报告已写入：{report}")
        except Exception as exc:  # noqa: BLE001
            print(f"\n!! 报告写入失败：{type(exc).__name__}: {exc}")
            code = 1
        else:
            code = 0 if tk.FAIL == 0 and tk.PASS > 0 else 1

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
