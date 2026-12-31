# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SKFitter starting-value parameter sets on the server: the sets shipped with SKFitter (read-only, the
``skfitter.params`` bundled sets in SKFitter's ``skfitter/data/param_sets``) and the administrator's copies, imports and new sets (files in
``settings.param_sets_dir``, which lies in the backed-up data folder).

    <param_sets_dir>/<id>.json.gz                   the current version of a set changed or added by the admin
    <param_sets_dir>/history/<id>/<stamp>.json.gz   earlier versions (restorable)

A set the admin has not touched is the shipped one; "revert" removes the admin's copy (it goes to the history).
"""
from __future__ import annotations

import datetime as dt
import os
import re
import threading
from typing import Dict, List, Optional

import skfitter.params as SP

from .config import get_settings

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_lock = threading.Lock()
_bundled: Optional[Dict[str, dict]] = None
_cache: Dict[str, tuple] = {}              # id -> (mtime, data)


def bundled() -> Dict[str, dict]:
    global _bundled
    if _bundled is None:
        _bundled = SP.bundled_sets()
    return _bundled


def folder() -> str:
    d = os.path.abspath(get_settings().param_sets_dir)
    os.makedirs(os.path.join(d, "history"), exist_ok=True)
    return d


def _path(set_id: str) -> str:
    return os.path.join(folder(), f"{set_id}.json.gz")


def _stamp() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")


def _admin_copy(set_id: str) -> Optional[dict]:
    p = _path(set_id)
    if not os.path.isfile(p):
        return None
    mt = os.path.getmtime(p)
    hit = _cache.get(set_id)
    if hit and hit[0] == mt:
        return hit[1]
    data = SP.load_file(p)
    _cache[set_id] = (mt, data)
    return data


def ids() -> List[str]:
    out = set(bundled())
    for name in os.listdir(folder()):
        if name.endswith(".json.gz"):
            out.add(name[:-len(".json.gz")])
    return sorted(out, key=lambda i: (i not in bundled(), i))


def get(set_id: str) -> Optional[dict]:
    """The current version of a set (the admin's copy if there is one), with ``origin`` and ``modified`` set."""
    if not ID_RE.match(set_id or ""):
        return None
    copy = _admin_copy(set_id)
    if copy is not None:
        return {**copy, "origin": "shipped" if set_id in bundled() else "admin",
                "modified": set_id in bundled()}
    b = bundled().get(set_id)
    if b is None:
        return None
    return {**b, "origin": "shipped", "modified": False, "enabled": b.get("enabled", True)}


def all_sets(enabled_only: bool = False) -> List[dict]:
    out = []
    for i in ids():
        d = get(i)
        if d is not None and (not enabled_only or d.get("enabled", True)):
            out.append(d)
    return out


def save(data: dict, actor: str) -> dict:
    """Write a new current version (the previous admin version goes to the history)."""
    set_id = data["id"]
    if not ID_RE.match(set_id):
        raise SP.ParamSetError("the id must be 2-41 lower-case letters, digits or '-'")
    clean = {k: v for k, v in data.items() if k not in ("origin", "modified")}
    clean["updated"] = dt.datetime.now(dt.UTC).replace(microsecond=0, tzinfo=None).isoformat() + "Z"
    clean["updated_by"] = actor
    with _lock:
        p = _path(set_id)
        if os.path.isfile(p):
            hdir = os.path.join(folder(), "history", set_id)
            os.makedirs(hdir, exist_ok=True)
            os.replace(p, os.path.join(hdir, f"{_stamp()}.json.gz"))
        SP.save_file(clean, p)
        _cache.pop(set_id, None)
    return get(set_id)


def revert(set_id: str) -> Optional[dict]:
    """Drop the admin's copy (kept in the history): a shipped set is back to the shipped version; an admin set is
    removed. Returns the set now in effect (None if there is none)."""
    with _lock:
        p = _path(set_id)
        if os.path.isfile(p):
            hdir = os.path.join(folder(), "history", set_id)
            os.makedirs(hdir, exist_ok=True)
            os.replace(p, os.path.join(hdir, f"{_stamp()}.json.gz"))
            _cache.pop(set_id, None)
    return get(set_id)


def history(set_id: str) -> List[dict]:
    hdir = os.path.join(folder(), "history", set_id)
    if not ID_RE.match(set_id) or not os.path.isdir(hdir):
        return []
    out = []
    for name in sorted(os.listdir(hdir), reverse=True):
        if not name.endswith(".json.gz"):
            continue
        try:
            d = SP.load_file(os.path.join(hdir, name))
        except Exception:  # noqa: BLE001
            continue
        out.append({"version": name[:-len(".json.gz")], "updated": d.get("updated"), "updated_by": d.get("updated_by"),
                    "elements": d.get("elements"), "import_notes": d.get("import_notes") or []})
    return out


def restore(set_id: str, version: str, actor: str) -> dict:
    if not re.match(r"^[0-9TZ]+$", version or ""):
        raise SP.ParamSetError("unknown version")
    p = os.path.join(folder(), "history", set_id, f"{version}.json.gz")
    if not os.path.isfile(p):
        raise SP.ParamSetError("unknown version")
    data = SP.load_file(p)
    data["import_notes"] = [f"restored from the version of {data.get('updated') or version}"]
    return save(data, actor)


def reset_cache() -> None:
    """(tests) forget the cached files and the shipped sets."""
    global _bundled
    _bundled = None
    _cache.clear()
