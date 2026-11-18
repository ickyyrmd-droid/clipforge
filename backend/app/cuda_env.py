"""Make pip-installed NVIDIA runtime DLLs (cuBLAS, NVRTC) visible on Windows.

CTranslate2 loads cuBLAS lazily with LoadLibrary, so the folders must be on both
the DLL search path and PATH before the first CUDA call.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_done = False


def setup() -> list[str]:
    global _done
    added: list[str] = []
    if _done or os.name != "nt":
        return added
    _done = True
    for sp in map(Path, sys.path):
        base = sp / "nvidia"
        if not base.is_dir():
            continue
        for bin_dir in base.glob("*/bin"):
            if any(bin_dir.glob("*.dll")):
                try:
                    os.add_dll_directory(str(bin_dir))
                except OSError:
                    continue
                os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
                added.append(str(bin_dir))
    return added
