"""解析 test_api.py 的输出，确保失败会真的让 CI 变红。"""
from __future__ import annotations

import re
import sys
from pathlib import Path


def main(path: str) -> None:
    log = Path(path).read_text(encoding="utf-8")
    if "自测中断" in log:
        raise SystemExit("API tests CRASHED: log contains 自测中断")
    if re.search(r"^\s*FAIL\s", log, re.MULTILINE):
        raise SystemExit("API tests FAILED: log contains FAIL lines")

    match = re.search(r"用例合计\s*(\d+)\s*条[^\n]*失败\s*(\d+)", log)
    if not match:
        raise SystemExit("API tests FAILED: summary line not found in test log")
    total, failed = int(match.group(1)), int(match.group(2))
    if failed != 0:
        raise SystemExit(f"API tests FAILED: {failed} of {total} cases failed")
    if total < 70:
        raise SystemExit(f"API tests FAILED: only {total} cases ran (expected at least 70)")
    print(f"API tests: OK {total} cases, 0 failed")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: check_test_report.py <test-log>")
    main(sys.argv[1])
