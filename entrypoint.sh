#!/usr/bin/env bash
set -euo pipefail

cd /action

echo "==> 步骤 1/2: 检查并更新创空间 SDK（gradio 版本 / 基础镜像）至最新 (upd.py)"
set +e
python3 upd.py
code=$?
set -e

case "$code" in
0)
	echo "==> 检测到升级，执行步骤 2/2: 深度重启创空间 (restart.py)"
	python3 restart.py
	;;
3)
	echo "==> SDK 已是最新，跳过深度重启"
	;;
*)
	echo "==> SDK 升级检查失败 (exit $code)"
	exit "$code"
	;;
esac

echo "==> 全部完成"
