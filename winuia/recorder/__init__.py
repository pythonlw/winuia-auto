# -*- coding: utf-8 -*-
"""Recorder utilities for winuia-auto.

Usage::

    from winuia.recorder import run_record
    run_record()
"""

def run_record(write_file=True):
    """Start mouse/keyboard recording (imports optional runtime dependencies lazily)."""
    from .record import run_record as _run_record
    return _run_record(write_file=write_file)

__all__ = ["run_record"]
