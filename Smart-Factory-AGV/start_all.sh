#!/bin/bash
# 一键启动：后端 + Webots（P0）
set -e
cd "$(dirname "$0")"

echo "[1/3] 启动后端 (http://localhost:8080) ..."
python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8080 &
BACKEND_PID=$!

sleep 2

echo "[2/3] 打开 Webots 数字孪生产线 ..."
open -a /Applications/Webots.app --args "$PWD/worlds/smart_factory.wbt"

echo "[3/3] 打开监控页面 ..."
open "http://localhost:8080/"

echo "后端 PID=$BACKEND_PID，Ctrl+C 结束。"
wait $BACKEND_PID
