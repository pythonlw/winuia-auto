"""Bounded UIA tree traversal and property-based matching."""
from __future__ import annotations
from typing import Any, Dict, List
from .common import control_info


def tree_snapshot(root: Any, max_depth: int = 3, max_nodes: int = 150) -> Dict[str, Any]:
    max_depth = max(0, min(int(max_depth), 8))
    max_nodes = max(1, min(int(max_nodes), 500))
    count = 0
    truncated = False
    def visit(ctrl: Any, path: List[int], depth: int):
        nonlocal count, truncated
        count += 1
        item = control_info(ctrl, path)
        if depth < max_depth and count < max_nodes:
            try: children = ctrl.GetChildren()
            except Exception: children = []
            item["children"] = []
            for i, child in enumerate(children):
                if count >= max_nodes:
                    item["truncated"] = True
                    truncated = True
                    break
                item["children"].append(visit(child, path + [i], depth + 1))
        return item
    snapshot = {"root": visit(root, [], 0), "nodes_returned": count, "max_nodes": max_nodes}
    if truncated:
        snapshot["truncated"] = True
    return snapshot


def find_controls(root: Any, name: str = "", automation_id: str = "", control_type: str = "",
                  max_depth: int = 8, limit: int = 30) -> Dict[str, Any]:
    """Search a subtree and report the results plus whether a limit stopped the search."""
    results = []
    max_depth = max(0, min(int(max_depth), 12)); limit = max(1, min(int(limit), 100))
    visited = 0
    limit_reached = False
    depth_limit_reached = False
    def walk(ctrl: Any, path: List[int], depth: int):
        nonlocal visited, limit_reached, depth_limit_reached
        if len(results) >= limit:
            limit_reached = True
            return
        visited += 1
        info = control_info(ctrl, path)
        checks = []
        if name: checks.append(name.casefold() in str(info.get("name", "")).casefold())
        if automation_id: checks.append(automation_id.casefold() == str(info.get("automation_id", "")).casefold())
        if control_type: checks.append(control_type.casefold() in (str(info.get("control_type", "")) + " " + str(info.get("localized_control_type", ""))).casefold())
        if checks and all(checks): results.append(info)
        if depth >= max_depth:
            try:
                # Cheap check: a child below the depth limit means the search was cut short.
                if ctrl.GetFirstChildControl():
                    depth_limit_reached = True
            except Exception:
                pass
            return
        try: children = ctrl.GetChildren()
        except Exception: return
        for i, child in enumerate(children):
            walk(child, path + [i], depth + 1)
            if len(results) >= limit:
                limit_reached = True
                break
    walk(root, [], 0)
    return {
        "count": len(results),
        "controls": results,
        "nodes_visited": visited,
        "limit": limit,
        "max_depth": max_depth,
        "limit_reached": limit_reached,
        "depth_limit_reached": depth_limit_reached,
    }
