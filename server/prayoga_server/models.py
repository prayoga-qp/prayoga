# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Database tables.

Ids of things users see in URLs (projects, files, jobs) are random UUID strings, so they cannot be guessed.
Every timestamp is naive UTC (see db.utcnow).
"""
from __future__ import annotations

import datetime
import uuid
from typing import Optional

from sqlalchemy import event
from sqlalchemy import false as sa_false
from sqlalchemy import true as sa_true
from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, utcnow


def new_id() -> str:
    return uuid.uuid4().hex


ROLES = ("user", "admin")                            # the site role: a user or a site admin ("group_lead" retired: 0024)
USER_STATUSES = ("pending", "active", "disabled")
JOB_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
ACTIVE_JOB_STATUSES = ("queued", "running")
FILE_KINDS = ("input", "result", "copy")
PROJECT_ROLES = ("owner", "editor", "viewer")         # a member's role in a project (access.ACTIONS says what each may do)
CLASS_ROLES = ("teacher", "ta", "student")           # a member's role in a class (classes.ACTIONS)
CLASS_MEMBER_STATUSES = ("requested", "active", "removed")
CLASS_STATUSES = ("draft", "open", "closed")         # classes and their assignments


class Plan(Base):
    __tablename__ = "plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    limits: Mapped[dict] = mapped_column(JSON, default=dict)          # limit key -> value (see entitlements)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sub: Mapped[str] = mapped_column(String(255), unique=True, index=True)     # OIDC subject (stable user id)
    email: Mapped[str] = mapped_column(String(255), index=True, default="")
    name: Mapped[str] = mapped_column(String(255), default="")
    role: Mapped[str] = mapped_column(String(20), default="user")
    status: Mapped[str] = mapped_column(String(20), default="active")
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    overrides: Mapped[dict] = mapped_column(JSON, default=dict)                 # per-user limit overrides
    organization: Mapped[str] = mapped_column(String(255), default="")          # from registration (Keycloak)
    country: Mapped[str] = mapped_column(String(80), default="")                # from registration (Keycloak)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    last_login: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    # before groups (0022): the site-wide Teacher permission. No longer read (G3): the role lives in a group
    # (group_members.is_teacher); ``is_teacher`` below says whether the user has it in any group
    legacy_teacher: Mapped[bool] = mapped_column("is_teacher", Boolean, default=False, server_default=sa_false())
    # illustrative projects closed for this account (an admin opens them; set at the first login by the registration
    # tick box "I'm joining PRAYOGA as a student in a course"); the class block is separate (classes.blocked)
    examples_closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    student_signup: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())   # that tick box
    # before groups: the site-wide Study coordinator permission (classes A7d). No longer read (G3): the role lives in
    # a group; ``is_study_coordinator`` below says whether the user has it in any group
    legacy_study_coordinator: Mapped[bool] = mapped_column("is_study_coordinator", Boolean, default=False,
                                                           server_default=sa_false())
    # class notices (a new assignment, due-date reminders and changes) also by e-mail, when the server sends mail
    email_notices: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa_true())

    plan: Mapped[Plan] = relationship(lazy="joined")

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def _group_role(self, column: str) -> bool:
        from sqlalchemy.orm import object_session
        s = object_session(self)
        if s is None or self.id is None:
            return False
        return s.query(GroupMember.id).filter(
            GroupMember.user_id == self.id, GroupMember.status == "active", GroupMember.student_only.is_(False),
            getattr(GroupMember, column).is_(True)).first() is not None

    @property
    def is_teacher(self) -> bool:
        """The Teacher role in some group (groups.py; makes classes in that group)."""
        return self._group_role("is_teacher")

    @property
    def is_study_coordinator(self) -> bool:
        """The Study coordinator role in some group."""
        return self._group_role("is_study_coordinator")


class Group(Base):
    """A group (G2): an institute, lab or department, with its group admins. Members join by approval (or by their
    e-mail's domain, still approved; or as students through a class). On an edu site ``allowed_examples`` are the
    illustrative projects the group may use. Classes and studies belong to a group."""
    __tablename__ = "groups"
    __table_args__ = (UniqueConstraint("name", name="uq_group_name"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="institute", server_default="institute")   # GROUP_KINDS
    email_domains: Mapped[list] = mapped_column(JSON, default=list)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa_true())
    default_plan: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    allowed_examples: Mapped[list] = mapped_column(JSON, default=list)
    # plans per group (G8, 0025): the group admins' values of Base / Advanced for the members, and the site admin's
    # ceiling (per member, the group's pool, Advanced resources for its classes) - see group_plans.py
    plan_limits: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    plan_ceiling: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


GROUP_KINDS = ("institute", "lab", "department")


class GroupMember(Base):
    """A user in a group. ``status``: pending (waiting for a group admin) or active. ``student_only``: joined as a
    student through a class - no other rights in the group. The per-group roles: group admin, Teacher, Study
    coordinator. ``joined_by``: upgrade / request / domain / class / admin."""
    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    student_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    is_group_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    is_teacher: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    is_study_coordinator: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    joined_by: Mapped[str] = mapped_column(String(20), default="", server_default="")
    approved_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    approved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product: Mapped[str] = mapped_column(String(40))                  # "skfitter", "dft", ... (or a retired one: products.RETIRED_PRODUCTS)
    name: Mapped[str] = mapped_column(String(120))
    settings: Mapped[dict] = mapped_column(JSON, default=dict)        # the product's saved set-up
    # the saved set-up's version: a save made from an older version is refused (two editors; collaboration C3)
    settings_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    settings_updated_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # who saved it last
    # a student's copy of an assignment, or a submitted snapshot of one: the assignment's id (no foreign key, so a
    # downgrade can drop the column in place on SQLite). Sharing is off in these (access.project_rule).
    assignment_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    # a submitted snapshot: read-only for everybody from this time (access.FROZEN_ACTIONS)
    frozen_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    # the illustrative project this project is a copy of (Open as my project, Try this, Continue in Properties):
    # set from the settings' record when the project is written (example_of), never cleared; migration 0010
    # filled it for the projects before it. Students are blocked from these copies (classes A4).
    example_id: Mapped[Optional[str]] = mapped_column(String(80), index=True, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ProjectMember(Base):
    """A user's role in a project (owner / editor / viewer). Every project has one owner row, the same user as
    projects.owner_id (migration 0007 made them for the projects before it; access.new_project for new ones)."""
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    # "invited": asked by the owner, not yet accepted (no access yet); "active": a member (collaboration C2)
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    added_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    accepted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)


def example_of(settings) -> Optional[str]:
    """The illustrative project a project's settings record it was copied from, or None: ``example`` (Open as my
    project), ``continued_from`` (Continue in Properties, Properties tries), ``<product>.from_example.id`` (Try this).
    Only the server writes these keys."""
    if not isinstance(settings, dict):
        return None
    for key in ("example", "continued_from"):
        v = settings.get(key)
        if isinstance(v, str) and v:
            return v[:80]
    for v in settings.values():
        if isinstance(v, dict) and isinstance(v.get("from_example"), dict):
            ex = v["from_example"].get("id")
            if isinstance(ex, str) and ex:
                return ex[:80]
    return None


@event.listens_for(Project, "before_insert")
@event.listens_for(Project, "before_update")
def _record_example(mapper, connection, target) -> None:      # noqa: ARG001 - SQLAlchemy's event signature
    if target.example_id is None:
        target.example_id = example_of(target.settings)


class SchoolClass(Base):
    """A teacher's class (classes A1): students join with its code and the teacher's or a TA's approval, and work on
    its assignments. ``status``: draft (only teacher and TAs), open (joining, and the illustrative-project block for
    its students), closed (the course is over: no joining; the block ends)."""
    __tablename__ = "classes"
    __table_args__ = (UniqueConstraint("join_code", name="uq_class_join_code"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)   # the teacher
    title: Mapped[str] = mapped_column(String(200))
    term: Mapped[str] = mapped_column(String(80), default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    join_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    advanced: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())   # set by an admin (A6)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    closed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)   # when it was last closed
    # the study (A7d): the consent wording (empty: the placeholder until the IRB approves one), and when the
    # coordinator released who consented to the teacher and TAs (after final grades)
    consent_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    consent_released_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    # the research study (0019): off by default; the study the class belongs to, its arm ("PRAYOGA", "comparison"),
    # the switch (an admin or the class's coordinator, with the documents in place), and the teacher's request
    study_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    study_arm: Mapped[str] = mapped_column(String(64), default="", server_default="")
    # the group the class belongs to (G2; the upgrade put everything in the first group)
    group_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    study_on: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    study_requested_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    study_requested_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # similar answers (1.0.1, 0028), None: the default (prayoga_server.similarity): T, the Jaccard score from which a
    # pair is flagged for review; T_c, the containment ("of the shorter") from which it is
    similarity_threshold: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    similarity_containment: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class ClassMember(Base):
    """A user's role in a class: teacher (the owner, one row), ta (added by the teacher) or student (asked to join
    with the code: ``requested``, then ``active`` when the teacher or a TA approves). A removed student's row stays
    as ``removed`` (their submissions are course records)."""
    __tablename__ = "class_members"
    __table_args__ = (UniqueConstraint("class_id", "user_id", name="uq_class_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    message: Mapped[str] = mapped_column(Text, default="", server_default="")      # the student's note with a request
    roll_number: Mapped[str] = mapped_column(String(40), default="", server_default="")   # given at join; staff edit
    requested_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    decided_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    removed_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    removed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)


class Assignment(Base):
    """An assignment of a class: a project of the teacher's as the template. ``status``: draft (teacher and TAs
    only), open (students start their copies and submit), closed (nothing new; copies and submissions stay)."""
    __tablename__ = "assignments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), index=True)
    template_project_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    due_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)   # later = "late", not refused
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    # marks released to the students (0021): by the teacher or a TA; until then students see none
    marks_released_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    marks_released_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # made from a course package (G9b, 0026): the library's package, its key, the assignment's key in it, the version
    package_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    package_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    package_item: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    package_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # the marking guides on a student's own submission page (0027): never / released (after the marks) / always
    guides_to_students: Mapped[str] = mapped_column(String(10), default="never", server_default="never")


class AssignmentCopy(Base):
    """A student's working copy of an assignment (Start). The teacher and the TAs of the class are its viewers."""
    __tablename__ = "assignment_copies"
    __table_args__ = (UniqueConstraint("assignment_id", "student_id", name="uq_assignment_copy"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    started_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class Submission(Base):
    """A submission: a frozen snapshot (``project_id``, Project.frozen_at set) of a student's copy
    (``from_project_id``) at ``submitted_at``. Course records: kept when the student is removed from the class; only
    the teacher's explicit "Delete this student's submissions", or an admin, deletes them."""
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    from_project_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    submitted_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    late: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    # the assignment's due date when it was submitted ("late" is decided against it and kept if the date moves)
    due_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    # A7: the answers as submitted (questions with their text and version, the answer text, the frozen attachments)
    # and the runs of the copy until then (id, kind, status, parameters, times) - kept with the snapshot
    answers: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    runs: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)


class Mark(Base):
    """A submission's marks for one question (0021): marks out of the question's maximum (None: not marked, or a
    question without a maximum - comment only) and a comment; question_id "" holds the overall comment. Marks stay with
    the submission they were given on."""
    __tablename__ = "marks"
    __table_args__ = (UniqueConstraint("submission_id", "question_id", name="uq_mark"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(String(32), default="", server_default="")
    marks: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    comment: Mapped[str] = mapped_column(Text, default="", server_default="")
    marked_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    marked_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class ClassCoordinator(Base):
    """A study coordinator assigned to a class by an admin (A7d)."""
    __tablename__ = "class_coordinators"
    __table_args__ = (UniqueConstraint("class_id", "user_id", name="uq_class_coordinator"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    added_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    added_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class Study(Base):
    """A research study (0019): its title and the consent wording the ethics committee approved. Its classes (several,
    also of other institutions on this server) each carry an arm label; its documents are StudyDocument rows."""
    __tablename__ = "studies"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200))
    consent_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    # paused by hand (0020): like an expired approval - no new consent, no export - until resumed
    paused_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    paused_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # the group the study belongs to (G2; the upgrade put everything in the first group)
    group_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)


class StudyCoordinator(Base):
    """A coordinator of a whole study (0020): coordinates every class in it (added by an admin, from the study)."""
    __tablename__ = "study_coordinators"
    __table_args__ = (UniqueConstraint("study_id", "user_id", name="uq_study_coordinator"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    study_id: Mapped[str] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    added_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    added_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class StudyDocument(Base):
    """A document of a study, kept with the class records (never deleted): ``approval`` (the ethics approval: committee,
    approval number, valid from / until, PI, institution), ``renewal`` (a later approval, same fields) or
    ``info_sheet`` (the participant information sheet). PDF; stored under studies/<study>/."""
    __tablename__ = "study_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    study_id: Mapped[str] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(255))
    key: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    committee: Mapped[str] = mapped_column(String(255), default="", server_default="")
    approval_number: Mapped[str] = mapped_column(String(100), default="", server_default="")
    valid_from: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)
    valid_until: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)
    pi: Mapped[str] = mapped_column(String(200), default="", server_default="")
    institution: Mapped[str] = mapped_column(String(255), default="", server_default="")
    uploaded_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploaded_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    # withdrawn or replaced (0020): kept for the record (admins and coordinators see it), not shown to students
    withdrawn_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    withdrawn_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    withdrawn_reason: Mapped[str] = mapped_column(String(500), default="", server_default="")


class StudyConsent(Base):
    """A student's choice about the study in a class (A7d): unticked until they tick it; withdrawable. Teacher and TAs
    see nothing of it until the coordinator releases it. ``pseudonym``: the student's code in the exports (the key
    stays with the coordinator)."""
    __tablename__ = "study_consents"
    __table_args__ = (UniqueConstraint("class_id", "student_id", name="uq_study_consent"),
                      UniqueConstraint("class_id", "pseudonym", name="uq_study_pseudonym"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    consented: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    pseudonym: Mapped[str] = mapped_column(String(16))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class AssignmentQuestion(Base):
    """A question of an assignment (A7): Markdown + LaTeX text, the expected kinds of response (text, number, figure,
    table), optional marks. ``version`` goes up with each change of the text, kinds or marks; answers record the
    version they were written against, submissions keep the text."""
    __tablename__ = "assignment_questions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text, default="")
    kinds: Mapped[list] = mapped_column(JSON, default=list)
    marks: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # numbers, figures and tables must be frozen from a run (for integrity); else a typed number counts too
    require_frozen: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    # the expected answer and how to mark it (G9b, 0026): the teacher and TAs only, never students
    marking_guide: Mapped[str] = mapped_column(Text, default="", server_default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class Answer(Base):
    """A student's working answer to a question (autosaved); the submission keeps a copy."""
    __tablename__ = "answers"
    __table_args__ = (UniqueConstraint("question_id", "student_id", name="uq_answer_question_student"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("assignment_questions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")              # the explanation (Markdown + LaTeX)
    value: Mapped[str] = mapped_column(String(60), default="", server_default="")    # a typed number (a "number" question)
    unit: Mapped[str] = mapped_column(String(40), default="", server_default="")
    question_version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class AnswerRevision(Base):
    """Earlier states of an answer (the short draft history: the newest few autosaves)."""
    __tablename__ = "answer_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    saved_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class FrozenAttachment(Base):
    """Freeze & Attach (A7): an immutable copy of a figure or table (a run's result file) or a value (from a run's
    result), with its provenance: the run (job id, kind, parameters, times), the file's SHA-256, when it was frozen.
    Its stored object is outside the projects (not a file of any project, so nobody deletes or changes it); detaching
    it from the answer keeps it for the submissions that hold it."""
    __tablename__ = "frozen_attachments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))                      # figure | table | value
    label: Mapped[str] = mapped_column(String(255), default="")
    name: Mapped[str] = mapped_column(String(255), default="")        # the file's name (figure, table)
    key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    content_type: Mapped[str] = mapped_column(String(120), default="")
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    value: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)    # a value, as the run gave it
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    frozen_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    detached_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)


GUIDES_TO_STUDENTS = ("never", "released", "always")


class CoursePackage(Base):
    """A course package in a library (G9b; packages.py): ``scope`` "site", "group:<id>" or "user:<id>". The file is
    kept as uploaded (``file_key``); the manifest is kept for the lists. One per scope, key and version."""
    __tablename__ = "course_packages"
    __table_args__ = (UniqueConstraint("scope", "key", "version", name="uq_course_package"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scope: Mapped[str] = mapped_column(String(64))
    library: Mapped[str] = mapped_column(String(10))                 # site / group / user
    group_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    owner_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)
    key: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    author: Mapped[str] = mapped_column(String(200), default="", server_default="")
    licence: Mapped[str] = mapped_column(String(200), default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    file_key: Mapped[str] = mapped_column(String(512))
    size: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    sha256: Mapped[str] = mapped_column(String(64), default="", server_default="")
    uploaded_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploaded_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)


class ExampleGrant(Base):
    """An illustrative project opened to one user although a class blocks them (classes A4): granted during a class
    by its teacher or an admin, with a reason; in force until withdrawn (by that teacher or an admin), whatever
    classes the user is in. Withdrawn grants stay as history. ``class_id`` / ``class_title``: where it was made
    (kept if the class is deleted)."""
    __tablename__ = "example_grants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    example_id: Mapped[str] = mapped_column(String(80), index=True)
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    class_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    class_title: Mapped[str] = mapped_column(String(200), default="", server_default="")
    granted_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    granted_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    withdrawn_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    withdrawn_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)


class StoredFile(Base):
    __tablename__ = "files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[Optional[str]] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"),
                                                      index=True, nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    # "input" (uploaded), "result" (from a job), or "copy" (of another project's files, e.g. a DFT run's)
    kind: Mapped[str] = mapped_column(String(20), default="input")
    name: Mapped[str] = mapped_column(String(255))
    key: Mapped[str] = mapped_column(String(512), unique=True)        # object key in the storage backend
    size: Mapped[int] = mapped_column(BigInteger, default=0)          # bytes (declared size while pending)
    content_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    status: Mapped[str] = mapped_column(String(20), default="pending")    # "pending" upload or "ready"
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    warned_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[Optional[str]] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"),
                                                      index=True, nullable=True)
    product: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(80))                     # e.g. "skfitter.fit"
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(Text, default="")
    metric: Mapped[Optional[float]] = mapped_column(Float, nullable=True)     # e.g. fit RMSE so far (meV)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    log: Mapped[str] = mapped_column(Text, default="")
    queue: Mapped[str] = mapped_column(String(20), default="normal")
    time_limit_s: Mapped[int] = mapped_column(Integer, default=900)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    cpu_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    # a running job's sign of life (jobs.HEARTBEAT_S) and the worker host running it: a job whose worker stopped
    # (a restart, a crash) is closed by cleanup.reap_stale_jobs instead of staying "running" until its time limit
    heartbeat_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    worker: Mapped[str] = mapped_column(String(120), default="")


class AccessRequest(Base):
    __tablename__ = "access_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    limit_key: Mapped[str] = mapped_column(String(80))                # the feature or limit asked for
    requested_value: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")   # open / approved / rejected
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    decided_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    # the group the request is decided in (None: the site admins decide it) belongs to (G2; the upgrade put everything in the first group)
    group_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)

    user: Mapped[User] = relationship(lazy="joined")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))                     # "expiry_warning", "access_request", ...
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    read_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    link: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)   # where to act: an app path
    ref: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)     # e.g. the invitation's project id


class ExampleAccess(Base):
    """Who may open an illustrative project (examples/skfitter/<id>/), set by an admin. No row = everybody, no
    Advanced resources. ``advanced``: jobs of the users' own copies of this example run with the Advanced plan's
    per-job resources (see examples.project_limits)."""
    __tablename__ = "example_access"

    example_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    all_users: Mapped[bool] = mapped_column(Boolean, default=True)
    user_ids: Mapped[list] = mapped_column(JSON, default=list)        # who may open it when not all_users
    advanced: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    updated_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class Secret(Base):
    """A secret the server uses on someone's behalf, encrypted (see vault.py): e.g. a Materials Project API key - the
    site's (project_id None, set by an admin) or a user's own for one project. Never sent back to a browser; ``hint``
    (the last characters) tells which key is stored."""
    __tablename__ = "secrets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[Optional[str]] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"),
                                                      index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(80))
    value: Mapped[str] = mapped_column(Text)                          # Fernet token
    hint: Mapped[str] = mapped_column(String(16), default="")
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    updated_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # None = the system (e.g. clean-up)
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    # the group the entry belongs to (a group admin sees its entries) belongs to (G2; the upgrade put everything in the first group)
    group_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)


class Feedback(Base):
    """What a user tells the team from a page ("Send feedback"; the DFT module's pilot first): a kind, an optional
    rating, the message, where it came from (product, page, project, run); admins read it and mark it."""
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True,
                                                   nullable=True)
    product: Mapped[str] = mapped_column(String(40), default="")
    kind: Mapped[str] = mapped_column(String(20), default="other")          # FEEDBACK_KINDS
    rating: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # 1..5
    message: Mapped[str] = mapped_column(Text, default="")
    context: Mapped[dict] = mapped_column(JSON, default=dict)               # page, project_id, job_id, browser
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)  # new / read / done
    note: Mapped[str] = mapped_column(Text, default="")                     # the admins' note
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)

    user: Mapped[Optional[User]] = relationship(lazy="joined")


FEEDBACK_KINDS = ("bug", "results", "usability", "idea", "other")
FEEDBACK_STATUSES = ("new", "read", "done")


def audit(session, actor_id, action: str, target: str = "", group_id: Optional[str] = None, **detail) -> None:
    """One audit entry. ``group_id`` (G4): the group it belongs to, so the group's admins see it; when not given, a
    class, assignment or study named by ``target`` (its id, or "class:<id>") gives its group."""
    if group_id is None and target:
        group_id = _group_of_target(session, target)
    session.add(AuditLog(actor_id=actor_id, action=action, target=target, detail=detail, group_id=group_id))


def _group_of_target(session, target: str) -> Optional[str]:
    key = target.split(":", 1)[1] if target.startswith("class:") else target
    if len(key) != 32:                     # the ids of classes, assignments and studies (new_id)
        return None
    with session.no_autoflush:
        k = session.get(SchoolClass, key)
        if k is not None:
            return k.group_id
        a = session.get(Assignment, key)
        if a is not None:
            k = session.get(SchoolClass, a.class_id)
            return k.group_id if k is not None else None
        st = session.get(Study, key)
        return st.group_id if st is not None else None
