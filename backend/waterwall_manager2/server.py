"""Production HTTP entry point for the Manager 2 panel."""
from __future__ import annotations

import os

import uvicorn

from waterwall_manager2 import auth
from waterwall_manager2.api import app


def main() -> None:
    raw_port = os.environ.get("WATERWALL_MANAGER2_PORT", "")
    try:
        port = int(raw_port, 10)
    except ValueError as exc:
        raise SystemExit("WATERWALL_MANAGER2_PORT must be set by the installer.") from exc
    if not 1024 <= port <= 65535:
        raise SystemExit("WATERWALL_MANAGER2_PORT must be between 1024 and 65535.")
    if auth.get_base_path() is None:
        raise SystemExit("WATERWALL_MANAGER2_BASE_PATH is missing or invalid.")
    if not auth.auth_ready():
        raise SystemExit("Manager 2 administrator authentication is not provisioned.")

    # The required panel URL is direct HTTP at http://SERVER_IP:PORT/PATH/.
    # Disable access logs so the installer-generated private PATH is not
    # written to journald or ordinary web logs.
    uvicorn.run(
        app,
        host=os.environ.get("WATERWALL_MANAGER2_BIND_HOST", "0.0.0.0"),
        port=port,
        log_level="info",
        access_log=False,
        proxy_headers=False,
        ws_max_size=64 * 1024,
        ws_max_queue=8,
    )


if __name__ == "__main__":
    main()
