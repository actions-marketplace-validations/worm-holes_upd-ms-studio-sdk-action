#!/usr/bin/env bash
set -euo pipefail

cd /action

echo "==> 步骤 1/2: 将创空间 SDK 更新至最新 (upd.py)"
python3 upd.py

echo "==> 步骤 2/2: 深度重启创空间 (restart.py)"
python3 restart.py

echo "==> 全部完成"
