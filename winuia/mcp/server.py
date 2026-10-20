"""Run the winuia-auto MCP server over stdio (one process per MCP client).

Works with both mcp 1.x (``FastMCP``) and mcp 2.x (``MCPServer``); see
``winuia.mcp.compat``.
"""
from __future__ import annotations
import platform


def create_server():
    if platform.system() != "Windows":
        raise RuntimeError("winuia-auto MCP requires Windows")
    from .compat import FastMCP

    mcp = FastMCP("winuia-auto")
    from .tools import windows, elements, actions, browser, visual, diagnostics
    for module in (windows, elements, actions, browser, visual, diagnostics):
        module.register(mcp)
    return mcp


def main():
    create_server().run(transport="stdio")

if __name__ == "__main__":
    main()
