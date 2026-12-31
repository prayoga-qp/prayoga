# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Model files the API reads itself - the Properties checks (calculation forms, the recipe check) and NEGF's device
view - with one rule for all of them:

* the upload limit (``model_upload_max_mb``, PRAYOGA_MODEL_UPLOAD_MAX_MB) applies to files the user uploaded only. A
  model the server made or imported (a Wannier run, a fit, Modify model, a Wannier import, or a copy of one) is the
  server's own and is never refused for its size;
* what really limits a read is memory: reading a JSON model takes about READ_FACTOR times the file. A read that would
  not fit (``model_load_max_mb``, PRAYOGA_MODEL_LOAD_MAX_MB; 0: half of the memory free now) is refused with the
  numbers, not attempted;
* a model is read once and kept (``model_cache`` models, least recently used out), so a large one is not parsed again
  on every check of a form. Stored files never change (a new version is a new file), so the cache needs no
  invalidation.

The workers read models with read_model(), which turns a MemoryError into a message with the same numbers.
"""
from __future__ import annotations

import collections
import os
import tempfile
import threading

from fastapi import HTTPException

from .config import get_settings
from .storage import get_storage

MB = 1024 * 1024
READ_FACTOR = 8          # peak memory of reading a JSON model / the file (measured 7.0 on a 20.7 MB Wannier model)
GZ_FACTOR = 5            # a .json.gz model file is about a fifth of its JSON

_models: "collections.OrderedDict" = collections.OrderedDict()
_sha: "collections.OrderedDict" = collections.OrderedDict()
_lock = threading.Lock()
_reading: dict = {}


def uploaded(f) -> bool:
    """A file the user uploaded (the upload limit applies), not one a job made or a copy of one."""
    return (f.kind or "input") == "input" and not f.job_id


def read_need_mb(size: int, name: str = "") -> float:
    """About how much memory (MB) reading a model file of ``size`` bytes takes."""
    return size / MB * READ_FACTOR * (GZ_FACTOR if str(name).endswith(".gz") else 1)


UNKNOWN_FREE_MB = 4096   # the read budget when the free memory cannot be found (the message says so)


def free_mb():
    """Memory free for this process now (MB), or None when it cannot be found. Linux: the container's limit (cgroup
    v2 / v1) less its use, else MemAvailable; Windows: GlobalMemoryStatusEx's available physical memory; macOS: free +
    inactive + speculative pages (vm_stat); elsewhere psutil when installed."""
    import sys
    try:
        if sys.platform.startswith("linux"):
            return _linux_free_mb()
        if sys.platform == "win32":
            return _windows_free_mb()
        if sys.platform == "darwin":
            return _macos_free_mb()
    except Exception:  # noqa: BLE001 - any failure: try psutil, else unknown
        pass
    try:
        import psutil
        return psutil.virtual_memory().available / MB
    except Exception:  # noqa: BLE001
        return None


def _linux_free_mb():
    for lim, cur in (("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current"),
                     ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes")):
        try:
            limit = open(lim).read().strip()
            if limit != "max" and int(limit) < 1 << 60:
                return (int(limit) - int(open(cur).read().strip())) / MB
        except (OSError, ValueError):
            pass
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1024
    raise ValueError("no MemAvailable in /proc/meminfo")


def _windows_free_mb():
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        raise OSError("GlobalMemoryStatusEx failed")
    return st.ullAvailPhys / MB


def _macos_free_mb():
    import subprocess
    out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5, check=True).stdout
    return parse_vm_stat(out) / MB


def parse_vm_stat(text: str) -> int:
    """Bytes free from macOS vm_stat output: (free + inactive + speculative pages) x the page size it states."""
    import re
    m = re.search(r"page size of (\d+) bytes", text)
    page = int(m.group(1)) if m else 4096
    pages = {k.strip().lower(): int(v) for k, v in re.findall(r"^Pages ([^:]+):\s+(\d+)\.?\s*$", text, re.M)}
    if not pages:
        raise ValueError("no page counts in vm_stat's output")
    n = sum(pages.get(k, 0) for k in ("free", "inactive", "speculative"))
    return n * page


def _gb(mb: float) -> str:
    return f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb:.0f} MB"


def check_size(f) -> None:
    """HTTP 422 with the reason when the API should not read this model file: an upload above the upload limit, or a
    read that would not fit in memory."""
    s = get_settings()
    size = int(f.size or 0)
    if uploaded(f) and size > s.model_upload_max_mb * MB:
        raise HTTPException(422, f"'{f.name}' is {size / MB:.0f} MB: an uploaded model file can be at most "
                                 f"{s.model_upload_max_mb} MB on this server (setting PRAYOGA_MODEL_UPLOAD_MAX_MB). "
                                 "Models made or imported on the server (Wannier runs, fits, imports) have no such "
                                 "limit.")
    need = read_need_mb(size, f.name)
    if s.model_load_max_mb:
        budget = s.model_load_max_mb
        how = f"the limit is {_gb(budget)} (setting PRAYOGA_MODEL_LOAD_MAX_MB)"
    else:
        free = free_mb()
        if free is None:
            budget = UNKNOWN_FREE_MB
            how = (f"the free memory could not be found on this system, so a read may take at most "
                   f"{_gb(UNKNOWN_FREE_MB)} (set PRAYOGA_MODEL_LOAD_MAX_MB to the memory the server can give it)")
        else:
            budget = 0.5 * free
            how = (f"the server has about {_gb(free)} free now and gives a read at most half of it (setting "
                   "PRAYOGA_MODEL_LOAD_MAX_MB)")
    if need > budget:
        raise HTTPException(422, f"Reading the model '{f.name}' ({size / MB:.0f} MB) needs about {_gb(need)} of "
                                 f"memory on the server; {how}. Try again when other work has finished, or ask the "
                                 "administrator.")


def load(f, what: str = "a model file"):
    """The model of a stored file (``f`` a ready StoredFile the caller may read), from the cache or read once."""
    key = (f.key, int(f.size or 0))
    with _lock:
        if key in _models:
            _models.move_to_end(key)
            return _models[key]
        busy = _reading.setdefault(key, threading.Lock())
    with busy:                                       # one read of a file at a time; the others then find it cached
        try:
            with _lock:
                if key in _models:
                    return _models[key]
            check_size(f)
            model = _read_stored(f, what)
            with _lock:
                _models[key] = model
                keep = max(0, int(get_settings().model_cache))
                while len(_models) > keep:
                    _models.popitem(last=False)
            return model
        finally:
            with _lock:
                _reading.pop(key, None)


def _read_stored(f, what):
    from prayoga_tb import load_model
    suffix = ".json.gz" if str(f.name).endswith(".gz") else ".json"
    with tempfile.TemporaryDirectory(prefix="prayoga-model-") as tmp:
        path = os.path.join(tmp, "model" + suffix)
        get_storage().download_to(f.key, path)
        try:
            return load_model(path)
        except MemoryError:
            raise HTTPException(422, memory_message(f.name, int(f.size or 0))) from None
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(422, f"'{f.name}' is not {what}: {exc}") from None


def memory_message(name: str, size: int) -> str:
    return (f"Not enough memory to read the model '{name}' ({size / MB:.0f} MB; reading it needs about "
            f"{_gb(read_need_mb(size, name))}). Try again when other work has finished, or ask the administrator.")


def sha256(f) -> str:
    """model_sha256 of a stored model file (the canonical JSON hash), computed once per file."""
    from prayoga_tb.io import model_sha256
    with _lock:
        if f.key in _sha:
            return _sha[f.key]
    check_size(f)
    with get_storage().open(f.key) as fh:
        try:
            h = model_sha256(fh.read())
        except MemoryError:
            raise HTTPException(422, memory_message(f.name, int(f.size or 0))) from None
    with _lock:
        _sha[f.key] = h
        while len(_sha) > 256:
            _sha.popitem(last=False)
    return h


def read_model(path: str):
    """A worker's read of a model file: a MemoryError becomes a ValueError with the size and the memory needed."""
    from prayoga_tb import load_model
    try:
        return load_model(path)
    except MemoryError:
        raise ValueError(memory_message(os.path.basename(path), os.path.getsize(path))) from None


def clear() -> None:
    """Forget the loaded models (tests)."""
    with _lock:
        _models.clear()
        _sha.clear()
