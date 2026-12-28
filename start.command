#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ -x "../gamejack-protocol/.venv/bin/python" ]; then
  PY="../gamejack-protocol/.venv/bin/python"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  if ! command -v python3 >/dev/null 2>&1; then
    echo "[错误] 未检测到 python3，请先安装 Python 3.10+ 或下载免安装 WordGame-AI-macOS.zip。"
    exit 1
  fi
  echo "[首次运行] 正在创建本地虚拟环境并安装 websockets 依赖..."
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
  PY=".venv/bin/python"
fi

exec "$PY" wordgame_spectator_web.py --sample --port 8782 --auto-install --open-browser
