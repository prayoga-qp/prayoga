# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Who may do what with a project, its files and its jobs: the one place that decides (collaboration C1).

A user's role in a project is ``owner`` (projects.owner_id), or ``editor`` / ``viewer`` (project_members; added by the
owner - collaboration C2). ACTIONS says which roles may do each action; the routes, the workers and the tests read
this table, and nothing else compares owner ids to grant access.

- A user who is not a member gets 404 (the same answer as for an id that does not exist); a member whose role does
  not allow the action gets 403 naming the role.
- Admins: with ``PRAYOGA_ADMIN_CAN_VIEW_PROJECTS`` (default true) they may view and download every project read-only
  (ADMIN_ACTIONS), and each such view of another user's project is written to the audit log; with it false they get
  404 like any other non-member (the admin pages still show users, plans and quotas, and job status).
- A file or a job without a project (its project was deleted, or it never had one) belongs to its owner alone.
- OWN_ACTIONS: an editor may also cancel the jobs they started and delete the files they uploaded or their jobs made.
- Assignments (assignments.py): a submitted snapshot (projects.frozen_at) is read-only for everybody, its owner
  included (FROZEN_ACTIONS); a student's copy or snapshot (projects.assignment_id) cannot be shared or handed over -
  its teacher and TAs are made viewers by the assignment itself.
"""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import Job, Project, ProjectMember, StoredFile, User

MEMBERS = ("owner", "editor", "viewer")
ACTIONS: dict = {
    "view": {"owner", "editor", "viewer"},            # the project, its set-up, files, runs and results
    "download": {"owner", "editor", "viewer"},        # files and results; zips
    "export": {"owner", "editor", "viewer"},          # the project's zip, recipes made from its runs
    "upload": {"owner", "editor"},
    "edit_settings": {"owner", "editor"},             # the saved set-up of the project's product
    "run": {"owner", "editor"},                       # start jobs in it
    "cancel": {"owner"},                              # + the member who started the job (OWN_ACTIONS)
    "delete_input": {"owner"},                        # + the member who uploaded it
    "delete_result": {"owner"},                       # + the member whose job made it
    "rename": {"owner"},
    "delete_project": {"owner"},
    "manage_members": {"owner"},
    "read_secrets": {"owner"},                        # its stored keys (never sent to a browser in any case)
}
ADMIN_ACTIONS = {"view", "download", "export"}
OWN_ACTIONS = {"cancel", "delete_input", "delete_result"}
FROZEN_ACTIONS = {"view", "download", "export"}        # what a submitted snapshot still allows
NO_SHARING_ACTIONS = {"manage_members"}                # refused in a project of an assignment


class Denied(Exception):
    """Not allowed: ``status`` 404 (not a member: as if it did not exist) or 403 (a member whose role does not allow
    it). The routes turn it into an HTTPException (deny()); the workers into a job error."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def admin_can_view() -> bool:
    from .config import get_settings
    return bool(get_settings().admin_can_view_projects)


def role_of(db: Session, user: Optional[User], project: Optional[Project]) -> Optional[str]:
    """owner / editor / viewer, or None (not a member)."""
    if user is None or project is None:
        return None
    if project.owner_id == user.id:
        return "owner"
    m = db.execute(select(ProjectMember.role).where(ProjectMember.project_id == project.id,
                                                    ProjectMember.user_id == user.id,
                                                    ProjectMember.status == "active")).scalar()
    return m if m in MEMBERS else None


def allows(role: Optional[str], action: str, *, mine: bool = False) -> bool:
    """Whether ``role`` may do ``action`` (``mine``: on a job / file of the user's own, for OWN_ACTIONS)."""
    if action not in ACTIONS:
        raise KeyError(f"unknown action {action!r}")
    if role is None:
        return False
    return role in ACTIONS[action] or (mine and action in OWN_ACTIONS and role == "editor")


def project_rule(project: Project, action: str) -> Optional[str]:
    """Why ``action`` is refused in this project whatever the role (a snapshot, an assignment's project), or None."""
    if getattr(project, "frozen_at", None) is not None and action not in FROZEN_ACTIONS:
        return "This project is a submitted snapshot: it is read-only."
    if getattr(project, "assignment_id", None) and action in NO_SHARING_ACTIONS:
        return "Projects of an assignment cannot be shared or handed over."
    return None


def _admin_view(db: Session, user: Optional[User], action: str, target: str) -> bool:
    """An admin's read-only access to a project that is not theirs (logged); False when it does not apply."""
    if user is None or not user.is_admin or action not in ADMIN_ACTIONS or not admin_can_view():
        return False
    from .db import session_factory
    from .models import audit
    try:                                                  # its own session: the request's is left as it is
        with session_factory()() as s:
            audit(s, user.id, "admin.view", target, need=action)
            s.commit()
    except Exception:  # noqa: BLE001 - the log must not stop the view; the failure is visible in the server log
        import logging
        logging.getLogger(__name__).exception("audit log entry for an admin view failed")
    return True


def check_project(db: Session, user: Optional[User], project: Optional[Project], action: str, *,
                  mine: bool = False, what: str = "Project") -> None:
    """Raise Denied unless ``user`` may do ``action`` in ``project``."""
    if project is None:
        raise Denied(404, f"{what} not found.")
    role = role_of(db, user, project)
    if role is None:
        if _admin_view(db, user, action, f"project:{project.id}"):
            return
        raise Denied(404, f"{what} not found.")
    if getattr(project, "example_id", None):
        from .classes import hides_example
        if hides_example(db, user, project.example_id):   # a copy of an illustrative project, hidden from a student
            raise Denied(404, f"{what} not found.")
    if not allows(role, action, mine=mine):
        raise Denied(403, f"Your role in this project ({role}) does not allow this ({action.replace('_', ' ')}).")
    rule = project_rule(project, action)
    if rule:
        raise Denied(403, rule)


def _check_owned(db: Session, user: Optional[User], owner_id: int, action: str, target: str, what: str) -> None:
    """A file or job without a project: its owner alone (and an admin's read-only view)."""
    if user is not None and owner_id == user.id:
        return
    if _admin_view(db, user, action, target):
        return
    raise Denied(404, f"{what} not found.")


def my_access(db: Session, user: User, project: Project) -> dict:
    """{"my_role": owner / editor / viewer / None (an admin's view), "can": {action: bool}} for the web: what to show."""
    role = role_of(db, user, project)
    can_do = {a: allows(role, a) for a in ACTIONS} if role else \
        {a: a in ADMIN_ACTIONS and bool(user.is_admin) and admin_can_view() for a in ACTIONS}
    return {"my_role": role, "can": {a: ok and project_rule(project, a) is None for a, ok in can_do.items()}}


def roles_in(db: Session, user: User, projects: list) -> dict:
    """{project id: the user's role} for a list of projects, in one query."""
    ids = [p.id for p in projects if p.owner_id != user.id]
    shared = dict(db.execute(select(ProjectMember.project_id, ProjectMember.role).where(
        ProjectMember.user_id == user.id, ProjectMember.status == "active",
        ProjectMember.project_id.in_(ids))).all()) if ids else {}
    return {p.id: "owner" if p.owner_id == user.id else shared.get(p.id) for p in projects}


def deny(exc: Denied) -> HTTPException:
    return HTTPException(exc.status, str(exc))


# == for the routes: the object, or an HTTPException ===================================================================
def project_for(db: Session, user: User, project_id: Optional[str], action: str,
                message: str = "Project not found.") -> Project:
    p = db.get(Project, project_id) if project_id else None
    try:
        check_project(db, user, p, action)
    except Denied as exc:
        raise HTTPException(exc.status, message if exc.status == 404 else str(exc)) from None
    return p


def file_for(db: Session, user: User, file_id: Optional[str], action: str,
             message: str = "File not found.") -> StoredFile:
    f = db.get(StoredFile, file_id) if file_id else None
    try:
        check_file(db, user, f, action)
    except Denied as exc:
        raise HTTPException(exc.status, message if exc.status == 404 else str(exc)) from None
    return f


def job_for(db: Session, user: User, job_id: Optional[str], action: str,
            message: str = "Job not found.") -> Job:
    j = db.get(Job, job_id) if job_id else None
    try:
        check_job(db, user, j, action)
    except Denied as exc:
        raise HTTPException(exc.status, message if exc.status == 404 else str(exc)) from None
    return j


def check_file(db: Session, user: Optional[User], f: Optional[StoredFile], action: str) -> None:
    if f is None:
        raise Denied(404, "File not found.")
    mine = user is not None and f.owner_id == user.id
    p = db.get(Project, f.project_id) if f.project_id else None
    if p is None:
        return _check_owned(db, user, f.owner_id, action, f"file:{f.id}", "File")
    check_project(db, user, p, action, mine=mine, what="File")


def check_job(db: Session, user: Optional[User], j: Optional[Job], action: str) -> None:
    if j is None:
        raise Denied(404, "Job not found.")
    mine = user is not None and j.owner_id == user.id
    p = db.get(Project, j.project_id) if j.project_id else None
    if p is None:
        return _check_owned(db, user, j.owner_id, action, f"job:{j.id}", "Job")
    check_project(db, user, p, action, mine=mine, what="Job")


# == lists and creation ================================================================================================
def visible_projects(db: Session, user: User):
    """A query of the projects ``user`` is a member of (their own and those shared with them). Admins' lists stay
    their own: they open another user's project from the admin pages."""
    from .classes import hidden_copy_filter
    shared = select(ProjectMember.project_id).where(ProjectMember.user_id == user.id, ProjectMember.status == "active")
    q = db.query(Project).filter(or_(Project.owner_id == user.id, Project.id.in_(shared)))
    hide = hidden_copy_filter(db, user)                  # copies of illustrative projects hidden from a student
    return q if hide is None else q.filter(hide)


def visible_project_ids(db: Session, user: User):
    """The ids of the projects ``user`` is a member of, as a subquery (for lists of jobs across projects)."""
    from .classes import hidden_copy_filter
    shared = select(ProjectMember.project_id).where(ProjectMember.user_id == user.id, ProjectMember.status == "active")
    q = select(Project.id).where(or_(Project.owner_id == user.id, Project.id.in_(shared)))
    hide = hidden_copy_filter(db, user)
    return q if hide is None else q.where(hide)


def new_project(db: Session, user: User, **fields) -> Project:
    """A new project of ``user`` with its owner row (flushed, not committed)."""
    p = Project(owner_id=user.id, **fields)
    db.add(p)
    db.flush()
    db.add(ProjectMember(project_id=p.id, user_id=user.id, role="owner", added_by=user.id))
    return p


# == for the workers ===================================================================================================
def job_may_read(db: Session, job_owner_id: int, f: Optional[StoredFile]) -> bool:
    """Whether a job started by ``job_owner_id`` may read the file ``f`` (a ready file of a project where the starter
    may view; a file without a project: the starter's own). Admin rights do not pass to jobs."""
    if f is None or f.status != "ready":
        return False
    user = db.get(User, job_owner_id)
    if user is None:
        return False
    p = db.get(Project, f.project_id) if f.project_id else None
    if p is None:
        return f.owner_id == job_owner_id
    return allows(role_of(db, user, p), "view")


def can(db: Session, user: Optional[User], obj, action: str = "view") -> bool:
    """Whether ``user`` may do ``action`` with a Project, StoredFile or Job, for the places that look up an object
    given in a request and answer their own 404: False for someone who is not a member (the caller's 404); a member
    whose role does not allow the action gets Denied(403) naming the role (main.py answers it as 403, as the core
    routes do). An admin's view is logged as with project_for."""
    try:
        if isinstance(obj, Project):
            check_project(db, user, obj, action)
        elif isinstance(obj, StoredFile):
            check_file(db, user, obj, action)
        elif isinstance(obj, Job):
            check_job(db, user, obj, action)
        else:
            return False
        return True
    except Denied as exc:
        if exc.status == 403:
            raise
        return False
