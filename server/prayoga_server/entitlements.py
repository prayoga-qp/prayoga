# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Limits and on/off features, and the plans that set them.

Every limit is declared once in a registry (``LimitSpec``), with its default value in each built-in plan.
The platform declares storage and compute limits here; each product (products/*.py) declares its own
(for example ``skfitter.differential_evolution``). The admin panel and the plans table are built from the
registry, so a new product's limits appear without further changes.

A user's effective limits = the fallback of each spec  <-  their plan's values (or their group's for the platform's
limits: group_plans.py)  <-  their own overrides.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Optional, Tuple

BUILTIN_PLANS = {
    "base": ("Base", "Default plan for new users: low limits, costly features off."),
    "advanced": ("Advanced", "For approved researchers: higher limits, all features on."),
}


class LimitError(ValueError):
    """A request exceeds the user's limits. ``key`` names the limit, so the UI can offer 'Request access'."""

    def __init__(self, message: str, key: str = "", allowed: Any = None, requested: Any = None):
        super().__init__(message)
        self.key, self.allowed, self.requested = key, allowed, requested

    def as_dict(self) -> dict:
        return {"detail": str(self), "limit": self.key, "allowed": self.allowed, "requested": self.requested}


@dataclass(frozen=True)
class LimitSpec:
    key: str                                    # "<product>.<name>", e.g. "storage.max_projects"
    label: str
    kind: str                                   # "bool", "int", "float" or "choice"
    fallback: Any                               # used when no plan sets it: the most restrictive value
    plans: Dict[str, Any] = field(default_factory=dict)     # built-in plan -> value
    unit: str = ""
    help: str = ""
    choices: Tuple[str, ...] = ()
    minimum: Optional[float] = 0

    @property
    def product(self) -> str:
        return self.key.split(".", 1)[0]

    def coerce(self, value: Any) -> Any:
        """Validate and convert a value given by an admin (JSON or form text)."""
        if self.kind == "bool":
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)) and value in (0, 1):
                return bool(value)
            if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0", "yes", "no", "on", "off"):
                return value.strip().lower() in ("true", "1", "yes", "on")
            raise ValueError(f"{self.key}: expected true or false, got {value!r}")
        if self.kind in ("int", "float"):
            if isinstance(value, bool):
                raise ValueError(f"{self.key}: expected a number, got {value!r}")
            try:
                num = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{self.key}: expected a number, got {value!r}") from None
            if self.kind == "int":
                if num != int(num):
                    raise ValueError(f"{self.key}: expected a whole number, got {value!r}")
                num = int(num)
            if self.minimum is not None and num < self.minimum:
                raise ValueError(f"{self.key}: must be at least {self.minimum}")
            return num
        if self.kind == "choice":
            if value not in self.choices:
                raise ValueError(f"{self.key}: must be one of {', '.join(self.choices)}")
            return value
        raise ValueError(f"{self.key}: unknown kind {self.kind}")

    def as_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "kind": self.kind, "unit": self.unit, "help": self.help,
                "choices": list(self.choices), "product": self.product, "fallback": self.fallback,
                "plans": dict(self.plans)}


REGISTRY: Dict[str, LimitSpec] = {}
RENAMED: Dict[str, str] = {}             # old limit key -> new key (a limit moved, e.g. to another product)
RAISED: Dict[tuple, tuple] = {}          # (built-in plan, limit key) -> (old default, new default)


def register(*specs: LimitSpec) -> None:
    for s in specs:
        s.coerce(s.fallback)
        for v in s.plans.values():
            s.coerce(v)
        existing = REGISTRY.get(s.key)
        if existing is not None and existing != s:
            raise ValueError(f"limit {s.key} registered twice with different definitions")
        REGISTRY[s.key] = s


def rename(old: str, new: str) -> None:
    """Declare that limit ``old`` is now called ``new``: seed_plans moves the values that plans, users' overrides and
    open access requests hold under the old key (an admin's settings carry over)."""
    RENAMED[old] = new


def raise_default(key: str, plan: str, old, new) -> None:
    """Declare that the built-in plan ``plan``'s default of ``key`` went from ``old`` to ``new``: seed_plans moves a
    plan that still holds the old default to the new one (any other value - an admin's - stays)."""
    RAISED[(plan, key)] = (old, new)


def renamed_values(values: Optional[dict]) -> Optional[dict]:
    """``values`` with renamed keys moved to their new names (a value already under the new key wins); None if
    nothing changed."""
    if not values or not any(k in RENAMED for k in values):
        return None
    out = {k: v for k, v in values.items() if k not in RENAMED}
    for old, new in RENAMED.items():
        if old in values and new not in out:
            out[new] = values[old]
    return out


def specs(product: Optional[str] = None) -> Iterable[LimitSpec]:
    return [s for s in REGISTRY.values() if product is None or s.product == product]


def spec(key: str) -> LimitSpec:
    try:
        return REGISTRY[key]
    except KeyError:
        raise KeyError(f"unknown limit '{key}'") from None


def clean_values(values: Optional[dict], *, drop_unknown: bool = False) -> dict:
    """Coerce a {key: value} dict (plan limits or user overrides). Unknown keys raise, or are dropped."""
    out = {}
    for k, v in (values or {}).items():
        if k not in REGISTRY:
            if drop_unknown:
                continue
            raise ValueError(f"unknown limit '{k}'")
        out[k] = REGISTRY[k].coerce(v)
    return out


def effective_limits(plan_limits: Optional[dict], overrides: Optional[dict] = None) -> dict:
    out = {k: s.fallback for k, s in REGISTRY.items()}
    out.update(clean_values(plan_limits, drop_unknown=True))
    out.update(clean_values(overrides, drop_unknown=True))
    return out


def builtin_plan_values(plan_key: str) -> dict:
    return {k: s.plans[plan_key] for k, s in REGISTRY.items() if plan_key in s.plans}


def user_limits(user) -> dict:
    """The user's limits: their plan's values (or their group's, group_plans.py), then their own overrides."""
    from .group_plans import limits_for
    return limits_for(user)


def require(limits: dict, key: str, what: str = "") -> None:
    """Raise LimitError if the on/off feature ``key`` is off."""
    if not limits.get(key):
        raise LimitError(f"{what or REGISTRY[key].label} is not included in your plan.", key, False, True)


def at_most(limits: dict, key: str, requested, what: str = "") -> None:
    """Raise LimitError if ``requested`` exceeds the numeric limit ``key``."""
    allowed = limits.get(key)
    if requested is not None and allowed is not None and requested > allowed:
        s = REGISTRY[key]
        unit = f" {s.unit}" if s.unit else ""
        raise LimitError(f"{what or s.label}: {requested}{unit} requested, your plan allows {allowed}{unit}.",
                         key, allowed, requested)


# ---------------------------------------------------------------------------------------------------------
#  Platform limits (compute and storage). Product limits are in products/*.py.
# ---------------------------------------------------------------------------------------------------------
register(
    LimitSpec("platform.max_concurrent_jobs", "Jobs running or queued at once", "int", 1,
              {"base": 1, "advanced": 3}, minimum=0),
    LimitSpec("platform.max_jobs_per_day", "Jobs per day", "int", 5, {"base": 20, "advanced": 200}),
    LimitSpec("platform.job_time_limit_s", "Time per job", "int", 300, {"base": 900, "advanced": 14400},
              unit="s", help="A job is stopped when it runs longer than this.", minimum=10),
    LimitSpec("platform.cpu_hours_per_month", "Compute budget per month", "float", 1.0,
              {"base": 10.0, "advanced": 200.0}, unit="CPU-h"),
    LimitSpec("platform.queue", "Queue priority", "choice", "normal", {"base": "normal", "advanced": "high"},
              choices=("normal", "high")),
    LimitSpec("storage.max_projects", "Projects", "int", 1, {"base": 3, "advanced": 20}),
    LimitSpec("storage.max_files", "Files (total)", "int", 10, {"base": 50, "advanced": 500}),
    LimitSpec("storage.max_total_mb", "Total storage", "int", 100, {"base": 2048, "advanced": 51200}, unit="MB"),
    LimitSpec("storage.max_upload_mb", "Largest single upload", "int", 20, {"base": 200, "advanced": 2048},
              unit="MB"),
    LimitSpec("storage.input_retention_days", "Uploaded files kept for", "int", 7, {"base": 30, "advanced": 180},
              unit="days", minimum=1),
    LimitSpec("storage.result_retention_days", "Results kept for", "int", 14, {"base": 90, "advanced": 365},
              unit="days", minimum=1),
)


UPGRADE_LOG = logging.getLogger("prayoga.upgrade")


def retired_key(key: str) -> bool:
    """A limit of a product that left PRAYOGA ("transport.max_grid_points", "tetris.level2", ...)."""
    from .products import RETIRED_PRODUCTS
    return key.split(".", 1)[0] in RETIRED_PRODUCTS


def retire_limits(session) -> None:
    """Drop the limits of retired products (Quantum Transport and QTetris, 23 Nov 2026) from plans and users'
    overrides, and close the open access requests for them ("rejected", with a note): the admin pages edit plans with
    the registry's keys only. Reading never needed this (effective_limits drops unknown keys).

    Each removed entry is logged once, at WARNING (shown without any logging set-up), on logger "prayoga.upgrade", so
    the upgrade of a live server leaves a record: the plan or the user, the key and its old value. Users by id only, no
    e-mail address: server logs get copied into bug reports (the admin page looks the id up). A second start finds
    nothing left and logs nothing."""
    from .models import AccessRequest, Plan, User
    for row in session.query(Plan).order_by(Plan.id).all():
        gone = {k: v for k, v in (row.limits or {}).items() if retired_key(k)}
        if gone:
            for k, v in sorted(gone.items()):
                UPGRADE_LOG.warning("retired module: removed %s from plan %r (value %r)", k, row.key, v)
            row.limits = {k: v for k, v in row.limits.items() if not retired_key(k)}
    for u in session.query(User).order_by(User.id).all():
        gone = {k: v for k, v in (u.overrides or {}).items() if retired_key(k)}
        if gone:
            for k, v in sorted(gone.items()):
                UPGRADE_LOG.warning("retired module: removed %s from the overrides of user %d (value %r)", k, u.id, v)
            u.overrides = {k: v for k, v in u.overrides.items() if not retired_key(k)}
    for r in (session.query(AccessRequest).filter(AccessRequest.status == "open").order_by(AccessRequest.id).all()):
        if retired_key(r.limit_key):
            r.status = "rejected"
            r.decision_note = "This module is not in this version of PRAYOGA."
            UPGRADE_LOG.warning("retired module: rejected access request %d of user %d for %s", r.id, r.user_id,
                                r.limit_key)


def seed_plans(session) -> None:
    """Create the built-in plans if missing, and add limits that are new in the registry to every plan.

    Values an admin has set are never changed (a renamed limit keeps them under its new key, in plans, users'
    overrides and open access requests); a limit a plan does not mention gets that plan's built-in default
    (custom plans get the Base value).
    """
    from .models import AccessRequest, Plan, User
    existing = {p.key: p for p in session.query(Plan).all()}
    retire_limits(session)
    if RENAMED:
        for p in existing.values():
            moved = renamed_values(p.limits)
            if moved is not None:
                p.limits = moved
        for u in session.query(User).all():
            moved = renamed_values(u.overrides)
            if moved is not None:
                u.overrides = moved
        for r in session.query(AccessRequest).filter(AccessRequest.limit_key.in_(list(RENAMED))).all():
            r.limit_key = RENAMED[r.limit_key]
    for key, (name, desc) in BUILTIN_PLANS.items():
        if key not in existing:
            p = Plan(key=key, name=name, description=desc, limits=builtin_plan_values(key))
            session.add(p)
            existing[key] = p
    for p in existing.values():
        source = p.key if p.key in BUILTIN_PLANS else "base"
        missing = {k: v for k, v in builtin_plan_values(source).items() if k not in (p.limits or {})}
        if missing:
            p.limits = {**(p.limits or {}), **missing}
        raised = {k: new for (plan, k), (old, new) in RAISED.items()
                  if plan == p.key and k in (p.limits or {}) and p.limits[k] == old}
        if raised:
            p.limits = {**p.limits, **raised}
    session.commit()
