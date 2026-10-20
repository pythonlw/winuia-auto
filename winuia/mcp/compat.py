"""Compatibility shim for the MCP Python SDK server API.

The SDK renamed ``FastMCP`` to ``MCPServer`` in mcp 2.x and moved it to
``mcp.server.mcpserver``. Importing ``mcp.server.fastmcp`` on 2.x raises
``ModuleNotFoundError``, so both layouts are probed here and the tool modules
depend only on this module.
"""
from __future__ import annotations

try:  # mcp >= 2.3 (FastMCP renamed to MCPServer)
    from mcp.server.mcpserver import MCPServer as FastMCP

    MCP_SDK_MAJOR = 2
except ImportError:  # mcp 1.x
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(
            "MCP SDK is not installed. Run: pip install 'winuia-auto[mcp]'"
        ) from exc

    MCP_SDK_MAJOR = 1

__all__ = ["FastMCP", "MCP_SDK_MAJOR"]
