#!/usr/bin/env bash
# Live SendImage + concurrent GetLoginState (must not DEADLINE).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CHAT="${1:-文件传输助手}"
GIF="${2:-$ROOT/data/stickers/drinking_tea.gif}"
exec "$ROOT/.venv/bin/python" - "$ROOT" "$CHAT" "$GIF" <<'PY'
import sys
import threading
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import grpc
from wejam.v1 import wejam_pb2, wejam_pb2_grpc

root, chat, gif_path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
data = gif_path.read_bytes()
print("gif", gif_path, "bytes", len(data), "chat", chat)
channel = grpc.insecure_channel("127.0.0.1:7701")
stub = wejam_pb2_grpc.WeJamStub(channel)

login_results: list[str] = []


def _poll_login() -> None:
    """Hit GetLoginState while SendImage runs; record timing/errors."""
    import time

    for i in range(6):
        t0 = time.time()
        try:
            st = stub.GetLoginState(wejam_pb2.GetLoginStateRequest(), timeout=5)
            login_results.append(
                f"ok#{i} phase={st.phase} t={time.time() - t0:.2f}s"
            )
        except grpc.RpcError as exc:
            login_results.append(
                f"err#{i} {exc.code()} {exc.details()} t={time.time() - t0:.2f}s"
            )
        time.sleep(1.0)


th = threading.Thread(target=_poll_login, daemon=True)
th.start()
try:
    resp = stub.SendImage(
        wejam_pb2.SendImageRequest(chat=chat, data=data, mime="image/gif"),
        timeout=90,
    )
    print("SendImage ok=", resp.ok, "detail=", resp.detail)
except grpc.RpcError as exc:
    print("SendImage RpcError", exc.code(), exc.details())
    raise SystemExit(1)
finally:
    th.join(timeout=8)
    print("GetLoginState samples:")
    for line in login_results:
        print(" ", line)

# Text regression on same chat
text = stub.SendText(
    wejam_pb2.SendTextRequest(chat=chat, text="sendimage-probe-ok"),
    timeout=30,
)
print("SendText ok=", text.ok, "detail=", text.detail)
if not resp.ok:
    raise SystemExit(2)
PY
