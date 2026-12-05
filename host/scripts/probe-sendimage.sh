#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec "$ROOT/.venv/bin/python" - "$ROOT" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import grpc
from wejam.v1 import wejam_pb2, wejam_pb2_grpc
channel = grpc.insecure_channel("127.0.0.1:7701")
stub = wejam_pb2_grpc.WeJamStub(channel)
try:
    resp = stub.SendImage(
        wejam_pb2.SendImageRequest(chat="文件传输助手", data=b"GIF89a", mime="image/gif"),
        timeout=15,
    )
    print("SendImage ok=", resp.ok, "detail=", repr(resp.detail))
except grpc.RpcError as e:
    print("SendImage code=", e.code(), "details=", e.details())
    sys.exit(1 if e.code() == grpc.StatusCode.UNIMPLEMENTED else 0)
st = stub.GetStatus(wejam_pb2.GetStatusRequest(), timeout=5)
print("GetStatus ready=", st.ready)
PY
