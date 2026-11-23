#!/usr/bin/env bash
# 传传 · 校园二手流转平台 —— macOS / Linux 一键启动
#
# 设计约束：
# - 正常启动只会在数据库为空时灌种子；已有数据绝不重置
# - 只有显式 --reset / reset 才会清空并重建数据库
# - 固定版本依赖通过 requirements.txt 哈希判断是否需要重装
set -Eeuo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

PORT="${PORT:-8000}"
DB="${ZZ_DB:-$HERE/zzj.db}"
RESET=0
RELOAD=0
NO_BROWSER=0
SETUP_ONLY=0
PREPARE_ONLY=0
NO_VENV=0

case "${CC_RELOAD:-0}" in
  1|true|TRUE|yes|YES) RELOAD=1 ;;
esac
case "${CC_NO_BROWSER:-0}" in
  1|true|TRUE|yes|YES) NO_BROWSER=1 ;;
esac

usage() {
  cat <<'EOF'
传传 · 校园二手流转平台 一键启动（macOS / Linux）

用法：
  ./run.sh [选项]

选项：
  --reset, reset       显式清空并重建演示数据库（危险）
  --port <端口>        监听端口，默认 8000
  --db <路径>          数据库文件，等价于环境变量 ZZ_DB
  --reload             开发模式自动重载（默认关闭）
  --no-browser         不自动打开浏览器
  --setup-only         只创建虚拟环境并安装依赖，然后退出
  --prepare-only       准备数据库后退出，不启动服务（CI 用）
  --no-venv            使用当前 Python（需已安装 requirements.txt）
  -h, --help           显示本帮助

环境变量：
  ZZ_DB                数据库路径，默认 server/zzj.db
  PORT                 监听端口，默认 8000
  CC_PYTHON            指定 Python 解释器
  CC_VENV              虚拟环境目录，默认 server/.venv
  CC_NO_BROWSER=1      不自动打开浏览器
  CC_RELOAD=1          开启自动重载

正常启动不会重置已有数据库；如需恢复演示数据，请显式使用 --reset。
EOF
}

die() {
  printf '\n[错误] %s\n' "$*" >&2
  exit 1
}

while (($#)); do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --reset|reset)
      RESET=1
      ;;
    --reload)
      RELOAD=1
      ;;
    --no-browser)
      NO_BROWSER=1
      ;;
    --setup-only)
      SETUP_ONLY=1
      ;;
    --prepare-only)
      PREPARE_ONLY=1
      ;;
    --no-venv)
      NO_VENV=1
      ;;
    --port)
      [[ $# -ge 2 ]] || die "--port 缺少端口号"
      PORT="$2"
      shift
      ;;
    --port=*)
      PORT="${1#*=}"
      ;;
    --db)
      [[ $# -ge 2 ]] || die "--db 缺少数据库路径"
      DB="$2"
      shift
      ;;
    --db=*)
      DB="${1#*=}"
      ;;
    *)
      die "未知参数：$1（使用 --help 查看用法）"
      ;;
  esac
  shift
done

[[ "$PORT" =~ ^[0-9]+$ ]] || die "端口必须是数字：$PORT"
PORT_NUM=$((10#$PORT))
((PORT_NUM >= 1 && PORT_NUM <= 65535)) || die "端口必须在 1-65535 之间：$PORT"
PORT="$PORT_NUM"

# 相对路径统一按 server/ 目录解析，避免从仓库根目录或任意目录启动时落到不同数据库。
if [[ "$DB" != /* ]]; then
  DB="$HERE/$DB"
fi
mkdir -p "$(dirname -- "$DB")"
export ZZ_DB="$DB"

find_python() {
  local candidates=() candidate
  if [[ -n "${CC_PYTHON:-}" ]]; then
    candidates+=("$CC_PYTHON")
  elif [[ -n "${PYTHON:-}" ]]; then
    candidates+=("$PYTHON")
  fi
  candidates+=(python3.13 python3.12 python3.11 python3.10 python3 python)
  for candidate in "${candidates[@]}"; do
    [[ -n "$candidate" ]] || continue
    command -v "$candidate" >/dev/null 2>&1 || continue
    if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
      printf '%s' "$candidate"
      return 0
    fi
  done
  return 1
}

SYSTEM_PY="$(find_python)" || die "未找到 Python 3.10+。请先安装 Python 3.10 或更高版本。"
PY_VERSION="$("$SYSTEM_PY" -c 'import platform; print(platform.python_version())')"
echo "[1/4] Python $PY_VERSION ($SYSTEM_PY)"

# python.org 的 macOS 框架版 Python 在新建 venv 后可能拿不到系统 CA 证书，
# 导致 pip 报 CERTIFICATE_VERIFY_FAILED。仅在用户未显式配置时补一个系统证书路径。
if [[ -z "${SSL_CERT_FILE:-}" ]]; then
  for CA_BUNDLE in /etc/ssl/cert.pem /etc/ssl/certs/ca-certificates.crt \
                   /opt/homebrew/etc/ca-certificates/cert.pem \
                   /usr/local/etc/ca-certificates/cert.pem; do
    if [[ -f "$CA_BUNDLE" ]]; then
      export SSL_CERT_FILE="$CA_BUNDLE"
      echo "      使用系统 CA 证书：$CA_BUNDLE"
      break
    fi
  done
fi

if [[ "$NO_VENV" == "1" ]]; then
  VPY="$SYSTEM_PY"
  "$VPY" -c 'import fastapi, uvicorn, pydantic' >/dev/null 2>&1 \
    || die "当前 Python 缺少依赖，请执行：$VPY -m pip install -r requirements.txt"
  echo "[2/4] 使用当前 Python（--no-venv）"
else
  VENV="${CC_VENV:-$HERE/.venv}"
  VPY="$VENV/bin/python"
  if [[ ! -x "$VPY" ]]; then
    echo "      创建虚拟环境：$VENV"
    "$SYSTEM_PY" -m venv "$VENV" \
      || die "创建虚拟环境失败。Debian/Ubuntu 请先安装 python3-venv。"
  fi
  "$VPY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1 \
    || die "虚拟环境 $VENV 的 Python 低于 3.10，请删除该目录后重试。"

  REQ_HASH="$("$VPY" -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$HERE/requirements.txt")"
  STAMP="$VENV/.requirements.sha256"
  INSTALLED_HASH=""
  [[ -f "$STAMP" ]] && INSTALLED_HASH="$(cat "$STAMP")"

  if [[ "$INSTALLED_HASH" != "$REQ_HASH" ]]; then
    echo "[2/4] 安装固定版本依赖（requirements.txt 有变化）"
    "$VPY" -m pip install --disable-pip-version-check --no-input -r "$HERE/requirements.txt" \
      || die "依赖安装失败，请检查网络或 pip 配置。"
    printf '%s\n' "$REQ_HASH" > "$STAMP"
  else
    echo "[2/4] 依赖已是最新（按 requirements.txt 哈希校验）"
  fi
fi

if [[ "$SETUP_ONLY" == "1" ]]; then
  echo "[完成] 环境已准备好：$VPY"
  exit 0
fi

echo "[3/4] 数据库：$DB"
if [[ "$RESET" == "1" ]]; then
  echo "      显式重建：--reset 会清空现有数据并重新灌入种子"
  "$VPY" -X utf8 seed.py
else
  DB_STATE="$(ZZ_DB="$DB" "$VPY" -X utf8 -c 'from app.db import is_empty; print("empty" if is_empty() else "ready")')"
  if [[ "$DB_STATE" == "empty" ]]; then
    echo "      数据库为空，写入种子数据（仅初始化，不覆盖已有数据）"
    "$VPY" -X utf8 seed.py
  else
    echo "      数据库已有数据，保留现状（如需重建请显式执行 --reset）"
  fi
fi

if [[ "$PREPARE_ONLY" == "1" ]]; then
  echo "[完成] 数据库已准备好，未启动服务"
  exit 0
fi

echo "[4/4] 启动服务"
echo "      前端：http://127.0.0.1:$PORT/app"
echo "      文档：http://127.0.0.1:$PORT/docs"
echo "      按 Ctrl+C 停止"

if [[ "$NO_BROWSER" != "1" ]]; then
  (
    sleep 1
    URL="http://127.0.0.1:$PORT/app"
    if command -v open >/dev/null 2>&1; then
      open "$URL" >/dev/null 2>&1 || true
    elif command -v xdg-open >/dev/null 2>&1; then
      xdg-open "$URL" >/dev/null 2>&1 || true
    fi
  ) &
fi

UVICORN_ARGS=(main:app --host 127.0.0.1 --port "$PORT")
if [[ "$RELOAD" == "1" ]]; then
  UVICORN_ARGS+=(--reload)
fi
exec "$VPY" -m uvicorn "${UVICORN_ARGS[@]}"
