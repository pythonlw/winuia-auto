# -*- coding: utf-8 -*-
"""Client lifecycle helpers for UIAutomation COM and native resources."""
from __future__ import annotations

import threading
from pathlib import Path


class ThreadSafeSingletonMixin:
    """Thread-safe lazy singleton mixin used by heavyweight clients."""

    _instance = None
    _instance_lock = threading.RLock()

    @classmethod
    def instance(cls):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance


def package_bin_path(package_file: str) -> Path:
    """Return the package bin directory for a module file."""
    return Path(package_file).resolve().parent / 'bin'
