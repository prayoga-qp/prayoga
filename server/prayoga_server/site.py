# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The site type (groups G1, decided 15 Dec 2026): ``PRAYOGA_SITE = research | edu | both``. One codebase and one
image; each deployment picks a type. The schema is the same for every type.

| | research | edu | both (live) |
|---|---|---|---|
| sign-up | no student / teacher tick boxes, no teacher request | new accounts are students; teacher on request | as before |
| classes, Study, marking | pages hidden, routes 404 | on | on |

- **Switching:** research -> both or edu is allowed. both or edu -> research is refused while classes or studies exist:
  the server does not start (``check_switch``) and live_check fails.
- The type shows on the admin page (GET /api/site, also before signing in) and in live_check.
"""
from __future__ import annotations

from typing import Optional

from .config import get_settings

TYPES = ("research", "edu", "both")
LABELS = {"research": "Research", "edu": "Education", "both": "Research and education"}

# the API paths of classes, assignments, answers, marks and the research study (and the admin pages of them); on a
# research site they answer 404 as if they did not exist (main.py)
CLASS_PATHS = ("/api/classes", "/api/assignments", "/api/questions", "/api/submissions", "/api/study",
               "/api/attachments", "/api/admin/classes", "/api/admin/study-coordinators", "/api/me/due",
               "/api/packages")


def site_type() -> str:
    return get_settings().site


def classes_on() -> bool:
    """Classes, assignments, marking and the research study exist on this site."""
    return site_type() != "research"


def is_class_path(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in CLASS_PATHS)


def info() -> dict:
    """GET /api/site: what the web app needs, signed in or not."""
    t = site_type()
    return {"type": t, "label": LABELS[t], "classes": t != "research", "student_signup": t != "research",
            "teacher_request": t != "research", "students_by_default": t == "edu"}


def class_data(db) -> dict:
    """How many classes and studies the database holds (the switch to research needs none)."""
    from .models import SchoolClass, Study
    return {"classes": db.query(SchoolClass.id).count(), "studies": db.query(Study.id).count()}


def switch_problem(db, target: Optional[str] = None) -> Optional[str]:
    """Why the site cannot run as ``target`` (default: the configured type) with this database, or None."""
    target = target or site_type()
    if target != "research":
        return None
    n = class_data(db)
    if n["classes"] or n["studies"]:
        return (f"PRAYOGA_SITE=research, but the database holds {n['classes']} class(es) and {n['studies']} research "
                "study(ies). A site with classes or studies cannot become a research site: keep PRAYOGA_SITE=both "
                "(or edu), or delete the classes and studies first (Admin -> Classes, Study).")
    return None


def check_switch(db) -> None:
    """At start-up: refuse to run as a research site over class data (RuntimeError with the reason)."""
    problem = switch_problem(db)
    if problem:
        raise RuntimeError(problem)
