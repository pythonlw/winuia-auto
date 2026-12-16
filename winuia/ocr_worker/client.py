# -*- coding: utf-8 -*-
import json
import os
import subprocess
import threading
env = os.environ.copy()
env["PYTHONIOENCODING"] = "utf-8"
env["PYTHONUTF8"] = "1"


class OCRWorkerClient:
    def __init__(self):
        self.process = None
        self.lock = threading.Lock()

        # 必须指向已经验证可以导入 onnxruntime 的 Python
        self.python_exe = os.environ.get("WINUIA_OCR_PYTHON")

        if not self.python_exe:
            raise RuntimeError(
                "请设置环境变量 WINUIA_OCR_PYTHON，"
                "指定可以正常导入 onnxruntime 的 Python.exe"
            )

        if not os.path.isfile(self.python_exe):
            raise FileNotFoundError(
                f"OCR Worker Python 不存在：{self.python_exe}"
            )

        self.start_timeout = 60
        self.request_timeout = 120

    def _start(self):
        if self.process and self.process.poll() is None:
            return

        self._stop()

        self.process = subprocess.Popen(
            [
                self.python_exe,
                "-u",
                "-m",
                "winuia.ocr_worker.worker"
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            encoding="utf-8",
            errors="strict",
            bufsize=1,
            env=env
        )

        # 等待 Worker 就绪
        ready = self.process.stdout.readline()

        if not ready:
            self._stop()
            raise RuntimeError("OCR Worker 启动失败，没有收到就绪消息")

        try:
            message = json.loads(ready)
        except Exception as ex:
            self._stop()
            raise RuntimeError(
                f"OCR Worker 返回了无效的启动消息：{ready!r}"
            ) from ex

        if message.get("status") != "ready":
            self._stop()
            raise RuntimeError(
                f"OCR Worker 初始化失败：{message}"
            )

    def _stop(self):
        process = self.process
        self.process = None

        if process is None:
            return

        try:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass

    def recognize(self, image_path, params=None, call_args=None):
        with self.lock:
            self._start()

            request = {
                "action": "recognize",
                "image_path": os.fspath(image_path),
                "params": params or {},
                "call_args": call_args or {},
            }

            try:
                self.process.stdin.write(
                    json.dumps(request, ensure_ascii=False) + "\n"
                )
                self.process.stdin.flush()

                response = self.process.stdout.readline()

                if not response:
                    raise RuntimeError("OCR Worker 意外退出")

                result = json.loads(response)

                if result.get("status") != "ok":
                    raise RuntimeError(
                        result.get("error", "OCR Worker 识别失败")
                    )

                return result.get("result") or []

            except Exception:
                # 下次调用时重新启动 Worker
                self._stop()
                raise

    def close(self):
        with self.lock:
            process = self.process
            self.process = None

            if process is None:
                return

            try:
                if process.poll() is None:
                    process.stdin.write(
                        json.dumps({"action": "shutdown"}) + "\n"
                    )
                    process.stdin.flush()
                    process.wait(timeout=5)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass


_worker = None
_worker_lock = threading.Lock()


def get_ocr_worker():
    global _worker

    with _worker_lock:
        if _worker is None:
            _worker = OCRWorkerClient()

        return _worker


def close_ocr_worker():
    global _worker

    with _worker_lock:
        if _worker is not None:
            _worker.close()
            _worker = None
