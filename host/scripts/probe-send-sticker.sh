#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CHAT="${1:-文件传输助手}"
GIF="${2:-$ROOT/data/stickers/drinking_tea.gif}"
exec "$ROOT/.venv/bin/python" - "$ROOT" "$CHAT" "$GIF" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import grpc
from wejam.v1 import wejam_pb2, wejam_pb2_grpc
chat, path = sys.argv[2], Path(sys.argv[3])
data = path.read_bytes()
print("gif", path, "bytes", len(data), "chat", chat)
channel = grpc.insecure_channel("127.0.0.1:7701")
stub = wejam_pb2_grpc.WeJamStub(channel)
try:
    resp = stub.SendImage(
        wejam_pb2.SendImageRequest(chat=chat, data=data, mime="image/gif"),
        timeout=60,
    )
    print("ok=", resp.ok, "detail=", resp.detail)
except grpc.RpcError as e:
    print("RpcError", e.code(), e.details())
    raise SystemExit(1)
PY
