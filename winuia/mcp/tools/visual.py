from __future__ import annotations
import base64, json, os, tempfile
from winuia.mcp.compat import FastMCP
from winuia.mcp.services.common import (
    bounded_json,
    error_json,
    get_window_by_hwnd,
    guarded,
    serialized_input,
)


def _ocr_error(exc: ImportError) -> str:
    return error_json(exc, error="OCR dependencies are missing. Install winuia-auto[ocr].",
                      detail=str(exc))


def _image_content_or_text(path: str, payload: dict, return_image: bool):
    if not return_image:
        return json.dumps(payload, ensure_ascii=False)
    try:
        from mcp.types import ImageContent
        with open(path, "rb") as handle:
            data = base64.b64encode(handle.read()).decode("ascii")
    except Exception as exc:
        return error_json(exc, path=path)
    return ImageContent(type="image", data=data, mimeType="image/png")


def _save_bitmap(bitmap, save_path: str, return_image: bool, **metadata):
    if bitmap is None:
        return error_json(RuntimeError("Screen capture failed"), path=os.path.abspath(save_path))
    path = os.path.abspath(save_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with bitmap:
        saved = bitmap.ToFile(path)
    if not saved:
        return error_json(RuntimeError("Could not save the captured image"), path=path)
    payload = {"ok": True, "path": path}
    payload.update(metadata)
    return _image_content_or_text(path, payload, return_image)


def _image_match(match) -> dict:
    if not match:
        return {}
    left, top, width, height, score = match
    return {
        "screen_rect": [int(left), int(top), int(width), int(height)],
        "screen_center": [int(left + width // 2), int(top + height // 2)],
        "confidence": float(score),
    }


def register(mcp: FastMCP):
    @mcp.tool()
    @guarded
    def take_screenshot(hwnd: int, save_path: str = "", return_image: bool = False):
        """Capture a non-UIA window.

        Writes a PNG and returns its path. With return_image=True the PNG is also
        returned as MCP image content, which clients that cannot read local files
        can display directly. (No return annotation: the result is either text or
        image content.)
        """
        window = get_window_by_hwnd(hwnd)
        if not save_path:
            save_path = os.path.join(tempfile.gettempdir(), f"winuia_mcp_{hwnd}.png")
        folder = os.path.dirname(os.path.abspath(save_path))
        os.makedirs(folder, exist_ok=True)
        if not window.screenshot(save_path):
            return error_json(RuntimeError("Screenshot failed; the window may be hidden or protected"),
                              path=os.path.abspath(save_path))
        payload = {
            "ok": True,
            "path": os.path.abspath(save_path),
            "note": "Pass return_image=true to receive the PNG as MCP image content.",
        }
        if not return_image:
            return json.dumps(payload, ensure_ascii=False)
        return _image_content_or_text(payload["path"], payload, True)

    @mcp.tool()
    @guarded
    def capture_screen(save_path: str = "", return_image: bool = False):
        """Capture the virtual desktop and return a PNG path or MCP image content."""
        from winuia import GetVirtualScreenRect
        from winuia.winuia import _CaptureScreenRegionToBitmap
        rect = GetVirtualScreenRect()
        if save_path:
            target = save_path
        else:
            target = os.path.join(tempfile.gettempdir(), "winuia_mcp_screen.png")
        bitmap = _CaptureScreenRegionToBitmap(
            int(rect.left), int(rect.top), int(rect.right - rect.left),
            int(rect.bottom - rect.top),
        )
        return _save_bitmap(
            bitmap, target, return_image,
            screen_rect=[int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
            coordinate_space="virtual_screen",
        )

    @mcp.tool()
    @guarded
    def capture_region(hwnd: int, x: int, y: int, width: int, height: int,
                       save_path: str = "", return_image: bool = False):
        """Capture a rectangle in window-relative coordinates as a PNG."""
        from winuia.winuia import _CaptureScreenRegionToBitmap
        window = get_window_by_hwnd(hwnd)
        rect = window.get_rect()
        if rect is None:
            return error_json(LookupError("Could not read the window rectangle"))
        if int(width) <= 0 or int(height) <= 0:
            return error_json(ValueError("width and height must be positive"),
                              width=width, height=height)
        win_width = int(rect.right - rect.left)
        win_height = int(rect.bottom - rect.top)
        if int(x) < 0 or int(y) < 0 or int(x) + int(width) > win_width \
                or int(y) + int(height) > win_height:
            return error_json(ValueError("Capture region is outside the window rectangle"),
                              window_size=[win_width, win_height])
        target = save_path or os.path.join(tempfile.gettempdir(), f"winuia_mcp_{hwnd}_region.png")
        bitmap = _CaptureScreenRegionToBitmap(
            int(rect.left) + int(x), int(rect.top) + int(y), int(width), int(height),
        )
        return _save_bitmap(
            bitmap, target, return_image,
            hwnd=int(hwnd),
            window_relative_rect=[int(x), int(y), int(width), int(height)],
            screen_rect=[int(rect.left) + int(x), int(rect.top) + int(y),
                         int(width), int(height)],
            coordinate_space="window_relative",
        )

    @mcp.tool()
    @guarded
    def ocr_find_text(hwnd: int, text: str = "", exact: bool = False,
                      regex: bool = False, ignore_case: bool = False,
                      min_score: float = 0.0, limit: int = 100) -> str:
        """Find OCR text and bounding boxes in a non-UIA window. Requires the optional OCR deps."""
        window = get_window_by_hwnd(hwnd)
        limit = max(1, min(int(limit), 200))
        try:
            if text:
                results = window.find_text(
                    text,
                    exact=exact,
                    regex=regex,
                    ignoreCase=ignore_case,
                    minScore=max(0.0, min(float(min_score), 1.0)),
                )
            else:
                results = window.ocr_text_positions()
        except ImportError as exc:
            return _ocr_error(exc)
        except Exception as exc:
            return error_json(exc)
        if results is None:
            results = []
        if isinstance(results, dict):
            results = [results]
        elif not isinstance(results, (list, tuple)):
            results = [results]
        return bounded_json({
            "count": len(results),
            "returned": min(len(results), limit),
            "truncated": len(results) > limit,
            "results": [_plain_item(item) for item in results[:limit]],
        })

    @mcp.tool()
    @guarded
    @serialized_input
    def click_ocr_text(hwnd: int, text: str, exact: bool = False,
                       regex: bool = False, ignore_case: bool = False,
                       min_score: float = 0.0, index: int = 1) -> str:
        """Click text located by OCR in a non-UIA window; verify with a fresh screenshot afterwards."""
        window = get_window_by_hwnd(hwnd)
        try:
            ok = window.click_text(
                text,
                exact=exact,
                regex=regex,
                ignoreCase=ignore_case,
                minScore=max(0.0, min(float(min_score), 1.0)),
                index=max(1, int(index)),
            )
        except ImportError as exc:
            return _ocr_error(exc)
        except Exception as exc:
            return error_json(exc)
        return json.dumps({
            "ok": bool(ok),
            "verified": False,
            "note": "Capture a new screenshot and verify the result.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    def find_image(hwnd: int, image_path: str, confidence: float = 0.9) -> str:
        """Find a trusted local template image inside the current window without clicking."""
        if not os.path.isfile(image_path):
            return error_json(FileNotFoundError(image_path), image_path=image_path)
        window = get_window_by_hwnd(hwnd)
        try:
            match = window.find_image(
                image_path,
                confidence=max(0.1, min(float(confidence), 0.999)),
            )
        except ImportError as exc:
            return error_json(exc, error="Image matching dependencies are missing. "
                                         "Install winuia-auto[visual].", detail=str(exc))
        except Exception as exc:
            return error_json(exc)
        payload = {"found": bool(match), "image_path": os.path.abspath(image_path)}
        payload.update(_image_match(match))
        return json.dumps(payload, ensure_ascii=False)

    @mcp.tool()
    @guarded
    def wait_image(hwnd: int, image_path: str, confidence: float = 0.9,
                   timeout: float = 10.0, interval: float = 0.2) -> str:
        """Wait for a trusted local template image to appear inside the window."""
        if not os.path.isfile(image_path):
            return error_json(FileNotFoundError(image_path), image_path=image_path)
        window = get_window_by_hwnd(hwnd)
        try:
            match = window.wait_image(
                image_path,
                confidence=max(0.1, min(float(confidence), 0.999)),
                timeout=max(0.1, min(float(timeout), 120.0)),
                interval=max(0.05, min(float(interval), 5.0)),
            )
        except ImportError as exc:
            return error_json(exc, error="Image matching dependencies are missing. "
                                         "Install winuia-auto[visual].", detail=str(exc))
        except Exception as exc:
            return error_json(exc)
        payload = {
            "found": bool(match),
            "image_path": os.path.abspath(image_path),
            "timeout": max(0.1, min(float(timeout), 120.0)),
        }
        payload.update(_image_match(match))
        return json.dumps(payload, ensure_ascii=False)

    @mcp.tool()
    @guarded
    @serialized_input
    def click_image(hwnd: int, image_path: str, confidence: float = 0.9, timeout: float = 3.0) -> str:
        """Find a template image in a non-UIA window and click it. Use a trusted local image path."""
        if not os.path.isfile(image_path):
            return error_json(FileNotFoundError(image_path), image_path=image_path)
        window = get_window_by_hwnd(hwnd)
        try:
            ok = window.click_image(
                image_path,
                confidence=max(0.1, min(float(confidence), 0.999)),
                timeout=max(0.1, min(float(timeout), 30.0)),
            )
        except ImportError as exc:
            return error_json(exc, error="Image matching dependencies are missing. "
                                         "Install winuia-auto[visual].", detail=str(exc))
        except Exception as exc:
            return error_json(exc)
        return json.dumps({
            "ok": bool(ok),
            "verified": False,
            "reason": "" if ok else "no_match",
            "note": ("Verify the resulting UI state." if ok else
                     "No match was found within the timeout; nothing was clicked."),
        }, ensure_ascii=False)


def _plain_item(item):
    if isinstance(item, dict):
        return {str(key): value for key, value in item.items()
                if isinstance(value, (str, int, float, bool, type(None), list, dict))}
    return {"result": str(item)}
