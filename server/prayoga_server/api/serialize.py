# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""JSON shapes returned by the API."""
from __future__ import annotations

from typing import Optional

from ..entitlements import user_limits
from ..models import AccessRequest, Job, Notification, Plan, Project, StoredFile, User
from ..quotas import expires_at


def ts(d) -> Optional[str]:
    return None if d is None else d.isoformat(timespec="seconds") + "Z"


def plan(p: Plan) -> dict:
    return {"key": p.key, "name": p.name, "description": p.description, "limits": dict(p.limits or {})}


def user(u: User, with_limits: bool = False) -> dict:
    out = {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "status": u.status,
           "plan": u.plan.key if u.plan else None, "plan_name": u.plan.name if u.plan else None,
           "overrides": dict(u.overrides or {}),
           "organization": u.organization or "", "country": u.country or "", "is_teacher": bool(u.is_teacher),
           "is_study_coordinator": bool(u.is_study_coordinator), "email_notices": bool(u.email_notices),
           "examples_closed": bool(u.examples_closed), "student_signup": bool(u.student_signup),
           "created_at": ts(u.created_at), "last_login": ts(u.last_login)}
    from sqlalchemy.orm import object_session
    db = object_session(u)
    if db is not None:
        from .. import groups as G
        out["groups"] = G.view(db, u)
    if with_limits:
        out["limits"] = user_limits(u)
    return out


def project(p: Project) -> dict:
    return {"id": p.id, "product": p.product, "name": p.name, "settings": dict(p.settings or {}),
            "settings_version": p.settings_version or 1, "created_at": ts(p.created_at), "updated_at": ts(p.updated_at),
            "assignment_id": p.assignment_id, "frozen_at": ts(p.frozen_at)}


def file(f: StoredFile, limits: Optional[dict] = None) -> dict:
    out = {"id": f.id, "project_id": f.project_id, "job_id": f.job_id, "owner_id": f.owner_id, "kind": f.kind, "name": f.name,
           "size": f.size, "content_type": f.content_type, "status": f.status, "created_at": ts(f.created_at)}
    if limits is not None and f.status == "ready":
        out["expires_at"] = ts(expires_at(f, limits))
    return out


def job(j: Job, full: bool = False) -> dict:
    out = {"id": j.id, "kind": j.kind, "product": j.product, "project_id": j.project_id, "status": j.status,
           "progress": j.progress, "message": j.message, "metric": j.metric, "error": j.error,
           "queue": j.queue, "time_limit_s": j.time_limit_s, "cpu_seconds": round(j.cpu_seconds or 0.0, 3),
           "created_at": ts(j.created_at), "started_at": ts(j.started_at), "finished_at": ts(j.finished_at),
           "owner_id": j.owner_id}
    if j.queue in ("qe", "qe-small") and j.status == "queued":   # Quantum ESPRESSO jobs run one at a time per worker
        from sqlalchemy.orm import object_session
        from ..products.dft import queue_position
        db = object_session(j)
        out["queue_position"] = queue_position(db, j) if db is not None else None
    if full:
        from ..figures import can_make
        out.update(params=j.params, result=j.result, log=j.log, figures_possible=can_make(j))
    return out


def access_request(r: AccessRequest) -> dict:
    return {"id": r.id, "user_id": r.user_id, "user_email": r.user.email if r.user else None,
            "limit_key": r.limit_key, "requested_value": r.requested_value, "message": r.message,
            "status": r.status, "created_at": ts(r.created_at), "decided_at": ts(r.decided_at),
            "decision_note": r.decision_note, "group_id": r.group_id}


def notification(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "created_at": ts(n.created_at),
            "read": n.read_at is not None, "link": n.link, "ref": n.ref}
