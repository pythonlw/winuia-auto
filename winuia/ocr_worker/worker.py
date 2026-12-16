
# -*- coding: utf-8 -*-
import sys
import json
import os
import logging
import traceback

# stdout 专门用于 JSON 通信
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="strict")

# stderr 专门用于日志
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

logging.basicConfig(
    stream=sys.stderr,
    level=logging.WARNING,
    format="%(asctime)s %(levelname)s %(message)s"
)

# 只有 Worker 子进程导入 RapidOCR
from ..winuia import CreateRapidOCR


_engines = {}


def send_response(data):
    """向主进程发送一行 JSON。"""
    sys.stdout.write(
        json.dumps(data, ensure_ascii=False) + "\n"
    )
    sys.stdout.flush()


def to_json_safe(value):
    """转换 numpy 等类型为 JSON 可传输类型。"""

    if hasattr(value, "tolist"):
        return to_json_safe(value.tolist())

    if hasattr(value, "item"):
        return to_json_safe(value.item())

    if isinstance(value, dict):
        return {
            str(k): to_json_safe(v)
            for k, v in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [to_json_safe(v) for v in value]

    return value


def get_engine(params):
    """相同配置复用 OCR 引擎。"""

    params = params or {}

    key = json.dumps(
        params,
        sort_keys=True,
        ensure_ascii=False
    )

    if key not in _engines:
        logging.info("正在初始化 RapidOCR")
        _engines[key] = CreateRapidOCR(params)
        logging.info("RapidOCR 初始化完成")

    return _engines[key]


def recognize(request):
    image_path = request["image_path"]
    params = request.get("params") or {}
    call_args = request.get("call_args") or {}

    if not os.path.isfile(image_path):
        raise FileNotFoundError(
            f"OCR 图片不存在：{image_path}"
        )

    engine = get_engine(params)

    result = engine(image_path, **call_args)

    if not hasattr(result, "to_json"):
        raise TypeError(
            "RapidOCR result does not provide to_json()."
        )

    return to_json_safe(result.to_json() or [])


def main():
    # 注意：ready 必须写入 stdout
    send_response({"status": "ready"})

    for line in sys.stdin:
        try:
            request = json.loads(line)
            action = request.get("action")

            if action == "shutdown":
                break

            elif action == "ping":
                response = {
                    "status": "ok",
                    "message": "pong"
                }

            elif action == "recognize":
                result = recognize(request)

                response = {
                    "status": "ok",
                    "result": result
                }

            else:
                response = {
                    "status": "error",
                    "error": f"未知操作：{action}"
                }

        except Exception as ex:
            traceback.print_exc(file=sys.stderr)

            response = {
                "status": "error",
                "error": str(ex)
            }

        # 注意：识别结果也必须写入 stdout
        send_response(response)


if __name__ == "__main__":
    main()
