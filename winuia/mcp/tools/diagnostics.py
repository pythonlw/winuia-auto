"""Runtime diagnostics that do not mutate the desktop."""
from __future__ import annotations

import json
import platform
import sys

from winuia.mcp.compat import FastMCP
from winuia.mcp.services.common import (
    bounded_json,
    ensure_uia_thread,
    get_last_error,
    guarded,
)


def register(mcp: FastMCP):
    @mcp.tool()
    @guarded
    def get_runtime_status() -> str:
        """Report Python/MCP host state, desktop lock state, monitors and foreground HWND."""
        ensure_uia_thread()
        from winuia import (
            GetForegroundWindow,
            GetMonitorsRect,
            GetScreenSize,
            GetVirtualScreenRect,
            IsDesktopLocked,
            VERSION,
        )
        virtual = GetVirtualScreenRect()
        monitors = GetMonitorsRect()
        payload = {
            "ok": True,
            "version": VERSION,
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "executable": sys.executable,
            "desktop_locked": bool(IsDesktopLocked()),
            "foreground_hwnd": int(GetForegroundWindow()),
            "screen_size": list(GetScreenSize()),
            "virtual_screen_rect": [
                int(virtual.left), int(virtual.top),
                int(virtual.right), int(virtual.bottom),
            ],
            "monitors": [
                [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]
                for rect in monitors
            ],
        }
        return bounded_json(payload)

    @mcp.tool()
    @guarded
    def get_last_error() -> str:
        """Return the most recent exception captured by a guarded MCP tool."""
        error = get_last_error()
        return json.dumps({"found": error is not None, "error": error}, ensure_ascii=False)
