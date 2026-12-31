# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Class notices that may also go by e-mail (classes, Should items of 13 Dec): a new assignment, the due-date reminders
24 h and 1 h before to students who have not submitted, a changed due date.

``notify`` adds the in-app notices and returns the e-mails for the users who keep e-mail notices on; ``send`` hands
them to the worker after the commit (only when the server sends mail: PRAYOGA_SMTP_HOST). ``remind`` is the beat task's
body: it finds the reminders that are due and not sent yet (a notice with the reminder's ref - kind, assignment and
due date - marks one as sent, so a moved due date gets its own reminders)."""
from __future__ import annotations

import datetime
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from .config import get_settings
from .db import utcnow
from .models import Assignment, ClassMember, Notification, SchoolClass, Submission, User

REMINDERS = (("due1", datetime.timedelta(hours=1), "within an hour"), ("due24", datetime.timedelta(hours=24), "within 24 hours"))


def notify(db: Session, user_ids: Iterable[int], title: str, body: str = "", link: Optional[str] = None,
           kind: str = "class", ref: Optional[str] = None) -> list:
    """In-app notices; the e-mails to send after the commit: [(address, subject, text)]."""
    base = get_settings().public_url.rstrip("/")
    mails = []
    for uid in set(user_ids):
        db.add(Notification(user_id=uid, kind=kind, title=title[:255], body=body, link=link, ref=ref))
        u = db.get(User, uid)
        if u is not None and u.email and u.email_notices and u.status != "disabled":
            text = body + (f"\n\nOpen it: {base}{link}" if link else "") + \
                "\n\n(You can turn these e-mails off in PRAYOGA: My plan & usage.)"
            mails.append((u.email, "PRAYOGA: " + title[:200], text.strip()))
    return mails


def send(mails: list) -> None:
    """Hand the e-mails to the worker (nothing when the server sends no mail)."""
    if not mails or not get_settings().smtp_host:
        return
    from .worker import send_emails
    send_emails.apply_async(args=[mails])


def active_students(db: Session, class_id: str) -> list:
    return [u for (u,) in db.query(ClassMember.user_id).filter(ClassMember.class_id == class_id,
                                                               ClassMember.role == "student",
                                                               ClassMember.status == "active").all()]


def remind(db: Session, now: Optional[datetime.datetime] = None) -> list:
    """The reminders due now (open assignments of open classes, students who have not submitted); the e-mails."""
    now = now or utcnow()
    mails: list = []
    rows = db.query(Assignment).join(SchoolClass, SchoolClass.id == Assignment.class_id).filter(
        Assignment.status == "open", SchoolClass.status == "open", Assignment.due_at.isnot(None),
        Assignment.due_at > now, Assignment.due_at <= now + REMINDERS[-1][1]).all()
    for a in rows:
        left = a.due_at - now
        key, _, when = next(r for r in REMINDERS if left <= r[1])
        ref = f"{key}:{a.id}:{a.due_at:%Y%m%d%H%M}"
        done = {s for (s,) in db.query(Submission.student_id).filter(Submission.assignment_id == a.id).all()}
        sent = {u for (u,) in db.query(Notification.user_id).filter(Notification.ref == ref).all()}
        who = [u for u in active_students(db, a.class_id) if u not in done and u not in sent]
        if who:
            k = db.get(SchoolClass, a.class_id)
            mails += notify(db, who, f"“{a.title}” is due {when}", f"Class “{k.title}”: you have not submitted it yet.",
                            f"/assignments/{a.id}", ref=ref)
    db.commit()
    return mails
