SHELL := /bin/bash
.DEFAULT_GOAL := help

PYTHON ?= python3
NODE ?= node
PORT ?= 8000
ZZ_DB ?= $(CURDIR)/server/zzj.db

# 只有用户在命令行显式指定 PYTHON 时才把它强加给启动脚本；
# 默认交给 run.sh 自动寻找 Python 3.10+，避免系统 python3 过旧时误判。
ifeq ($(origin PYTHON),command line)
LAUNCH_PYTHON := CC_PYTHON="$(PYTHON)"
else
LAUNCH_PYTHON :=
endif

export PYTHONIOENCODING := utf-8
export PYTHONUTF8 := 1

.PHONY: help bootstrap run run-reset seed reset seed-check offline-seed-check test \
        launcher-check frontend-smoke brand-check ci python-check deps-check node-check

help:
	@printf '%s\n' \
		'传传 · 校园二手流转平台' \
		'' \
		'  make bootstrap      创建 server/.venv 并安装固定版本依赖' \
		'  make run            正常启动（绝不重置已有数据库）' \
		'  make run-reset      显式重建种子数据库后启动（会清空数据）' \
		'  make seed           数据库为空时才写入种子（安全）' \
		'  make reset          显式清空并重建种子数据库' \
		'  make seed-check     隔离数据库 + 种子一致性断言' \
		'  make offline-seed-check  校验 offline-seed.js 与后端种子一致' \
		'  make test           隔离数据库 + 全链路接口测试（失败即非零退出）' \
		'  make launcher-check 验证正常启动保留数据、--reset 才重建' \
		'  make frontend-smoke 前端语法 + offline-seed.js + /app 同源检查' \
		'  make brand-check    检查仓库中是否还有旧项目名' \
		'  make ci             依次执行以上全部 CI 检查' \
		'' \
		'变量：PYTHON=$(PYTHON) NODE=$(NODE) PORT=$(PORT)' \
		'      ZZ_DB=$(ZZ_DB)'

python-check:
	@$(PYTHON) -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' \
		|| { echo "需要 Python 3.10+，当前：$$($(PYTHON) --version 2>&1)"; exit 1; }

deps-check:
	@$(PYTHON) -c 'import fastapi, uvicorn, pydantic' 2>/dev/null \
		|| { echo "缺少依赖：请先执行 make bootstrap，或 pip install -r server/requirements.txt"; exit 1; }

node-check:
	@command -v "$(NODE)" >/dev/null 2>&1 \
		|| { echo "需要 Node.js 18+（用于前端 smoke）"; exit 1; }
	@$(NODE) -e 'const major = Number(process.versions.node.split(".")[0]); if (major < 18) { console.error("需要 Node.js 18+，当前 " + process.versions.node); process.exit(1); }'

bootstrap:
	@$(LAUNCH_PYTHON) bash server/run.sh --setup-only

run:
	@PORT="$(PORT)" ZZ_DB="$(abspath $(ZZ_DB))" $(LAUNCH_PYTHON) bash server/run.sh

run-reset:
	@PORT="$(PORT)" ZZ_DB="$(abspath $(ZZ_DB))" $(LAUNCH_PYTHON) bash server/run.sh --reset

seed: python-check
	@set -Eeuo pipefail; \
	db="$(abspath $(ZZ_DB))"; \
	mkdir -p "$$(dirname "$$db")"; \
	state=$$( cd server && ZZ_DB="$$db" "$(PYTHON)" -X utf8 -c 'from app.db import is_empty; print("empty" if is_empty() else "ready")' ); \
	if [ "$$state" = "empty" ]; then \
		( cd server && ZZ_DB="$$db" "$(PYTHON)" -X utf8 seed.py ); \
	else \
		echo "数据库已有数据，保留：$${db}（重建请执行 make reset）"; \
	fi

reset: python-check
	@set -Eeuo pipefail; \
	db="$(abspath $(ZZ_DB))"; \
	mkdir -p "$$(dirname "$$db")"; \
	echo "显式重建数据库：$$db"; \
	( cd server && ZZ_DB="$$db" "$(PYTHON)" -X utf8 seed.py )

seed-check: python-check
	@set -Eeuo pipefail; \
	tmp=$$(mktemp -d); \
	trap 'rm -rf "$$tmp"' EXIT; \
	db="$$tmp/seed.db"; \
	if ! ( cd server && ZZ_DB="$$db" "$(PYTHON)" -X utf8 seed.py > "$$tmp/seed.log" 2>&1 ); then \
		cat "$$tmp/seed.log"; exit 1; \
	fi; \
	cat "$$tmp/seed.log"; \
	if ! ( cd server && ZZ_DB="$$db" "$(PYTHON)" -X utf8 seed.py --check > "$$tmp/check.log" 2>&1 ); then \
		cat "$$tmp/check.log"; exit 1; \
	fi; \
	cat "$$tmp/check.log"; \
	"$(PYTHON)" .github/scripts/seed_check.py "$$db"

offline-seed-check: python-check
	@( cd server && "$(PYTHON)" -X utf8 export_offline_seed.py --check )

test: python-check deps-check
	@set -Eeuo pipefail; \
	tmp=$$(mktemp -d); \
	trap 'rm -rf "$$tmp"' EXIT; \
	if ! ( cd "$$tmp" && PYTHONPATH="$(CURDIR)/server" ZZ_DB="$$tmp/test.db" \
		"$(PYTHON)" -X utf8 "$(CURDIR)/server/test_api.py" > "$$tmp/test.log" 2>&1 ); then \
		cat "$$tmp/test.log"; echo "接口测试进程异常退出"; exit 1; \
	fi; \
	cat "$$tmp/test.log"; \
	"$(PYTHON)" .github/scripts/check_test_report.py "$$tmp/test.log"

launcher-check: python-check deps-check
	@set -Eeuo pipefail; \
	tmp=$$(mktemp -d); \
	trap 'rm -rf "$$tmp"' EXIT; \
	db="$$tmp/launcher.db"; \
	PYTHON="$(PYTHON)" ZZ_DB="$$db" CC_NO_BROWSER=1 bash server/run.sh --no-venv --prepare-only > "$$tmp/first.log" 2>&1; \
	cat "$$tmp/first.log"; \
	grep -q "数据库为空" "$$tmp/first.log"; \
	"$(PYTHON)" .github/scripts/launcher_check.py insert "$$db"; \
	PYTHON="$(PYTHON)" ZZ_DB="$$db" CC_NO_BROWSER=1 bash server/run.sh --no-venv --prepare-only > "$$tmp/second.log" 2>&1; \
	cat "$$tmp/second.log"; \
	grep -q "保留现状" "$$tmp/second.log"; \
	"$(PYTHON)" .github/scripts/launcher_check.py assert-preserved "$$db"; \
	PYTHON="$(PYTHON)" ZZ_DB="$$db" CC_NO_BROWSER=1 bash server/run.sh --no-venv --reset --prepare-only > "$$tmp/reset.log" 2>&1; \
	cat "$$tmp/reset.log"; \
	grep -q "显式重建" "$$tmp/reset.log"; \
	"$(PYTHON)" .github/scripts/launcher_check.py assert-reset "$$db"

frontend-smoke: python-check deps-check node-check
	@set -Eeuo pipefail; \
	tmp=$$(mktemp -d); \
	pid=""; \
	cleanup() { \
		rc=$$?; trap - EXIT; \
		if [ -n "$$pid" ]; then kill "$$pid" 2>/dev/null || true; wait "$$pid" 2>/dev/null || true; fi; \
		if [ $$rc -ne 0 ]; then \
			echo "--- seed.log ---"; cat "$$tmp/seed.log" 2>/dev/null || true; \
			echo "--- server.log ---"; cat "$$tmp/server.log" 2>/dev/null || true; \
		fi; \
		rm -rf "$$tmp"; exit $$rc; \
	}; \
	trap cleanup EXIT; \
	db="$$tmp/smoke.db"; \
	( cd server && ZZ_DB="$$db" "$(PYTHON)" -X utf8 seed.py > "$$tmp/seed.log" 2>&1 ); \
	port=$$("$(PYTHON)" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()'); \
	( cd server && ZZ_DB="$$db" exec "$(PYTHON)" -m uvicorn main:app \
		--host 127.0.0.1 --port "$$port" --log-level warning ) > "$$tmp/server.log" 2>&1 & \
	pid=$$!; \
	CC_SMOKE_API="http://127.0.0.1:$$port" "$(NODE)" "$(CURDIR)/.github/scripts/frontend-smoke.mjs"

brand-check: node-check
	@$(NODE) "$(CURDIR)/.github/scripts/frontend-smoke.mjs" --brand-check

ci:
	@$(MAKE) seed-check
	@$(MAKE) offline-seed-check
	@$(MAKE) test
	@$(MAKE) launcher-check
	@$(MAKE) frontend-smoke
	@$(MAKE) brand-check
	@echo "CI checks passed"
