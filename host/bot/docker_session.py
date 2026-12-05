"""Docker session name resolution shared by the brain and the console.

Lives in `bot/` (no PyQt) so media fetch from the container does not have to
import the GUI package; the console re-uses the same resolver.
"""

from __future__ import annotations

import os

_DEFAULT_NAME = "wejam-session"
_CALLUS_NAME = "callus-session"


def session_container_name() -> str:
    """Resolve which Docker session to probe / start / stop.

    WEJAM_NAME wins when set. Otherwise map WEJAM_TARGET port:
    :7701 → callus-session (GUI SoT), :7700 → wejam-session, else callus.
    """
    explicit = (os.environ.get("WEJAM_NAME") or "").strip()
    if explicit:
        return explicit
    target = (os.environ.get("WEJAM_TARGET") or "").strip()
    if not target:
        try:
            from bot.config import load_settings

            target = load_settings().wejam_target
        except Exception:
            target = "127.0.0.1:7701"
    hostport = target.rsplit("@", 1)[-1]
    port = hostport.rsplit(":", 1)[-1].strip()
    if port == "7700":
        return _DEFAULT_NAME
    return _CALLUS_NAME
