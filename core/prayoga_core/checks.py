# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The checks of PRAYOGA's recipes - one implementation for the Properties recipe (prayoga_properties.recipe) and the
SKFitter recipe (prayoga_sk.recipe): a recorded number a result must reproduce.

    {quantity: sigma, at: {efermi: 0}, value: -629.3, rel: 0.05, kind: regression, source: PRAYOGA 1.0.0}
    {quantity: errors_meV.rmse, max: 150, kind: validation, source: "SKFitter paper, Table 1"}   # one-sided (SKFitter)

``quantity`` is a path into the result's data (``sigma``, ``edges.gap``, ``errors_meV.rmse``, ``masses.0``); ``at``
picks one point of an array (axis -> value, the nearest grid point); the number passes when it is within ``value`` +-
``abs`` (or ``rel`` x |value|). ``kind``: regression (this code's own number), validation (an outside one), symmetry
(Properties: a bound from the symmetry, value 0 and abs). ``max`` (where the recipe allows it: the SKFitter recipe's
validation checks) is one-sided: the number passes at or below it - a better fit must not fail a validation.
"""
from __future__ import annotations

import math
from collections import OrderedDict
from typing import Callable, Mapping

import numpy as np

CHECK_KEYS = ("quantity", "at", "value", "rel", "abs", "kind", "source")
MAX_KEY = "max"
CHECK_KINDS = ("regression", "validation", "symmetry")   # symmetry: |symmetry_check.*| <= abs (value 0)


def number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def check_list(checks, where: str, err: Callable, warn: Callable, *, allow_max: bool = False,
               kinds=CHECK_KINDS) -> list:
    """The checks (one or a list) normalized; problems reported through ``err(code, where, message)`` /
    ``warn(...)``. ``allow_max``: a check may give ``max`` (one-sided, validation only) instead of value and
    abs / rel. ``kinds``: the kinds this recipe knows."""
    keys = CHECK_KEYS + ((MAX_KEY,) if allow_max else ())
    items = checks if isinstance(checks, list) else [checks]
    out = []
    for n, ch in enumerate(items):
        w = f"{where}[{n}]"
        if not isinstance(ch, Mapping):
            err("check.type", w, "a check is a mapping {quantity, at, value, rel|abs, kind, source}")
            continue
        for k in sorted(set(ch) - set(keys)):
            err("check.unknown_key", f"{w}.{k}", f"unknown key {k!r} (keys: {', '.join(keys)})")
        item: dict = OrderedDict()
        q = ch.get("quantity")
        if not isinstance(q, str) or not q.strip():
            err("check.quantity", f"{w}.quantity", "quantity: a path into the result's data, e.g. sigma or edges.gap")
        else:
            item["quantity"] = q.strip()
        at = ch.get("at")
        if at is not None:
            if not isinstance(at, Mapping) or not at or not all(isinstance(k, str) and number(v) for k, v in at.items()):
                err("check.at", f"{w}.at", "at: a mapping axis -> number, e.g. {efermi: 0}")
            else:
                item["at"] = {k: float(v) for k, v in at.items()}
        kind = ch.get("kind", "regression")
        if kind not in kinds:
            err("check.kind", f"{w}.kind", f"kind: one of {', '.join(kinds)}")
        if allow_max and ch.get(MAX_KEY) is not None:
            if any(ch.get(k) is not None for k in ("value", "rel", "abs")):
                err("check.max", w, "max is a one-sided bound: give max alone, or value with abs / rel")
            elif not number(ch[MAX_KEY]):
                err("check.max", f"{w}.max", "max: a number")
            else:
                item[MAX_KEY] = float(ch[MAX_KEY])
            if kind != "validation":
                err("check.max", f"{w}.kind", "max (one-sided) is for validation checks; a regression check gives "
                                              "value +- abs / rel")
        else:
            if not number(ch.get("value")):
                err("check.value", f"{w}.value", "value: a number" + (" (or max: a one-sided bound)" if allow_max
                                                                      else ""))
            else:
                item["value"] = float(ch["value"])
            tol = [k for k in ("rel", "abs") if ch.get(k) is not None]
            if len(tol) != 1:
                err("check.tolerance", w, "exactly one of rel and abs")
            elif not number(ch[tol[0]]) or float(ch[tol[0]]) <= 0:
                err("check.tolerance", f"{w}.{tol[0]}", f"{tol[0]}: a positive number")
            else:
                item[tol[0]] = float(ch[tol[0]])
        item["kind"] = kind
        if kind == "symmetry":                   # a bound on the symmetry check of an unsymmetrised AHC / SHC
            if not str(item.get("quantity", "")).startswith("symmetry_check."):
                err("check.symmetry", f"{w}.quantity", "a symmetry check reads symmetry_check.forbidden_max_window, "
                    ".residual_window, .forbidden_max_all, .residual_all, or symmetry_check.forbidden_max / .residual with at: {efermi: E}")
            if item.get("value", 0.0) != 0.0 or "abs" not in item:
                err("check.symmetry", w, "a symmetry check is a bound: value 0 and abs <bound> (no rel)")
        src = ch.get("source")
        if kind == "symmetry" and not src:
            pass                                 # the bound comes from the group, not from a recorded number
        elif src is not None and not isinstance(src, str):
            err("check.source", f"{w}.source", "source: a text (a version, an engine version or a paper)")
        elif not src:
            (err if kind == "validation" else warn)(
                "check.source", f"{w}.source",
                "source: where the value comes from (a PRAYOGA version, an engine version or a paper)"
                + (" - needed for a validation check" if kind == "validation" else ""))
        else:
            item["source"] = src
        out.append(item)
    return out


def checks_of(checks, *, allow_max: bool = False, kinds=CHECK_KINDS) -> list:
    """Checks normalized; ValueError for a bad one (the servers check a job's checks with it)."""
    found: list = []
    out = check_list(checks, "check", lambda code, w, m: found.append(f"{w}: {m}"), lambda *a: None,
                     allow_max=allow_max, kinds=kinds)
    if found:
        raise ValueError("; ".join(found))
    return out


def lookup(data, path: str):
    cur = data
    for part in path.split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        elif isinstance(cur, (list, tuple)) and part.lstrip("-").isdigit():
            cur = cur[int(part)]
        else:
            raise KeyError(f"no {part!r} in the result's data (path {path})")
    return cur


def evaluate_check(check: Mapping, result: Mapping) -> dict:
    """One check on one result ({"data": {...}}): the check with got, at_used, passed and message."""
    out = dict(check)
    data = result.get("data") or {}
    try:
        value = lookup(data, check["quantity"])
        if value is None:
            raise ValueError(f"{check['quantity']} was not computed for this result")
        arr = np.asarray(value, float)
        used = {}
        free = list(range(arr.ndim))
        for axis, x in (check.get("at") or {}).items():
            ax = np.asarray(lookup(data, axis), float).ravel()
            dims = [d for d in free if arr.shape[d] == ax.size]
            if not dims:
                raise ValueError(f"{axis} (length {ax.size}) matches no dimension of {check['quantity']} {arr.shape}")
            i = int(np.argmin(np.abs(ax - x)))
            step = float(np.min(np.abs(np.diff(ax)))) if ax.size > 1 else 0.0
            if abs(ax[i] - x) > max(0.5 * step, 1e-9) + 1e-12:
                raise ValueError(f"{axis} = {x:g} is outside the result's grid ({ax.min():g} … {ax.max():g})")
            arr = np.take(arr, i, axis=dims[0])
            free = [d if d < dims[0] else d - 1 for d in free if d != dims[0]]
            used[axis] = float(ax[i])
        if arr.size != 1:
            raise ValueError(f"{check['quantity']} is not one number here (shape {arr.shape}): give 'at'")
        got = float(arr.ravel()[0])
        if MAX_KEY in check:
            out.update(got=got, passed=bool(got <= check[MAX_KEY]),
                       message=f"{check['quantity']} = {got:.6g} (at most {check[MAX_KEY]:.6g})")
        else:
            tol = check["rel"] * abs(check["value"]) if "rel" in check else check["abs"]
            out.update(got=got, passed=bool(abs(got - check["value"]) <= tol),
                       message=f"{check['quantity']} = {got:.6g} (expected {check['value']:.6g} ± {tol:.3g})")
        if used:
            out["at_used"] = used
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        out.update(got=None, passed=False, message=str(exc.args[0]) if exc.args else str(exc))
    return out
