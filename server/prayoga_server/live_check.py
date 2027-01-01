# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The live server's settings for classes, checked read-only (the rehearsal and the live upgrade, docs/RELEASING.md):

    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec api python -m prayoga_server.live_check
    ... live_check --send-test <address>     # also one e-mail to that address (the only thing it does)

It prints one line per check - OK, WARN or FAIL - and exits 1 when a check fails:
- the site type (PRAYOGA_SITE: research, edu or both), and that a research site holds no classes or studies;
- the database at the newest migration;
- PRAYOGA_REQUIRE_APPROVAL on (new accounts wait for an administrator);
- mail: PRAYOGA_SMTP_* set (host, port 587, user, from; the password is never printed), and with --send-test one mail;
- beat: the class reminders ran in the last 20 minutes (the task leaves a mark in Redis every 600 s);
- Keycloak: the issuer answers; the registration form's tick boxes ("student", "teach") show in the accounts that
  signed up since (a new install, or before keycloak-profile.sh: none yet - make one test sign-up);
- classes: administrators, teachers, study coordinators; research studies switched on (normally none before the dry
  run) and whether their approval is valid today.
No user's e-mail address is printed."""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import urllib.request
from typing import List, Tuple

HEARTBEAT_KEY = "prayoga:beat:class_reminders"


def _redis():
    import redis
    from .config import get_settings
    return redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)


def beat_heartbeat() -> None:
    """Called by the class-reminders task: when beat last ran it (UTC, ISO). Never a reason to fail the task."""
    try:
        _redis().set(HEARTBEAT_KEY, datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"), ex=7 * 86400)
    except Exception:  # noqa: BLE001
        pass


def _head() -> str:
    versions = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "alembic", "versions")
    return max(f[:4] for f in os.listdir(versions) if f[:4].isdigit())


def checks(send_test: str = "", now: datetime.datetime | None = None) -> List[Tuple[str, str, str]]:
    """[(OK / WARN / FAIL, what, detail)]."""
    import sqlalchemy as sa
    from .cleanup import send_email
    from .config import get_settings
    from .db import session_factory
    from .models import SchoolClass, User
    from .api.study import class_study, current_approval
    s = get_settings()
    now = now or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    out: List[Tuple[str, str, str]] = []
    with session_factory()() as db:
        try:
            current = db.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
        except Exception as exc:  # noqa: BLE001
            current = f"unreadable ({type(exc).__name__})"
            db.rollback()                    # PostgreSQL aborts the transaction on an error: the other checks need a new one
        head = _head()
        out.append(("OK" if current == head else "FAIL", "database migration", f"{current} (newest {head})"))
        from .site import LABELS, class_data, switch_problem
        problem = switch_problem(db)
        n = class_data(db)
        out.append(("FAIL" if problem else "OK", "site type", problem or
                    f"PRAYOGA_SITE={s.site} ({LABELS[s.site]}); {n['classes']} class(es), {n['studies']} study(ies)"))
        out.append(("OK" if s.require_approval else "FAIL", "PRAYOGA_REQUIRE_APPROVAL",
                    "true: new accounts wait for an administrator" if s.require_approval
                    else "false: anyone who signs up can compute - set it to true on a public server"))
        if not s.smtp_host:
            out.append(("WARN", "mail", "PRAYOGA_SMTP_HOST not set: no e-mail notices (class notices stay in the app)"))
        else:
            missing = [n for n, v in (("USER", s.smtp_user), ("PASSWORD", s.smtp_password)) if not v]
            detail = f"{s.smtp_host}:{s.smtp_port}, from {s.smtp_from}" + (
                f"; PRAYOGA_SMTP_{'/'.join(missing)} not set" if missing else "")
            ok = not missing and s.smtp_port == 587 and "localhost" not in s.smtp_from
            out.append(("OK" if ok else "WARN", "mail settings", detail + ("" if s.smtp_port == 587 else
                        " (PRAYOGA sends with STARTTLS: use port 587)")))
        if send_test:
            sent = send_email(send_test, "PRAYOGA mail test", "PRAYOGA can send mail from this server.")
            out.append(("OK" if sent else "FAIL", "test mail", "sent (check it arrived and is not in spam)" if sent
                        else "not sent: see `docker compose ... logs api`"))
        try:
            raw = _redis().get(HEARTBEAT_KEY)
            last = datetime.datetime.fromisoformat(raw.decode()) if raw else None
        except Exception as exc:  # noqa: BLE001
            last, err = None, f"Redis not reachable ({type(exc).__name__})"
        else:
            err = "no run recorded yet (beat starts it every 10 min)"
        if last is None:
            out.append(("WARN", "beat (class reminders)", err))
        else:
            age = (now - last).total_seconds() / 60
            out.append(("OK" if age <= 20 else "FAIL", "beat (class reminders)", f"last run {age:.0f} min ago"))
        if s.auth_mode == "oidc" and s.oidc_issuer:
            try:
                url = s.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration"
                with urllib.request.urlopen(url, timeout=5) as r:            # noqa: S310 - the configured issuer
                    ok = json.load(r).get("issuer", "").rstrip("/") == s.oidc_issuer.rstrip("/")
                out.append(("OK" if ok else "WARN", "Keycloak", f"issuer {s.oidc_issuer} answers"))
            except Exception as exc:  # noqa: BLE001
                out.append(("FAIL", "Keycloak", f"issuer {s.oidc_issuer} does not answer ({type(exc).__name__})"))
        from .workdirs import usage, WARN_SHARE
        u = usage()
        cap = u.get("cap_gb") or 0
        level = "FAIL" if cap and u["gb"] >= cap else "WARN" if (cap and u["gb"] >= WARN_SHARE * cap) or not cap else "OK"
        out.append((level, "work folder", f"{u['gb']:.3g} GB (kept folders {u['kept_gb']:.3g} GB, measured "
                    f"{u.get('measured_at') or 'not yet'})" + (f" of {cap:g} GB allowed" if cap else
                    "; no cap: set PRAYOGA_WORK_MAX_GB below the host drive's free space (inside Docker Desktop the "
                    "containers see a virtual disk)") + (f"; the containers' disk: {u['free_gb']:.0f} GB free"
                                                        if u.get("free_gb") is not None else "")))
        students = db.query(User).filter(User.student_signup.is_(True)).count()
        if s.site == "research":                      # no tick boxes: the registration form leaves them out
            out.append(("OK", "sign-up tick boxes", "not used on a research site"))
        else:
            out.append(("OK" if students else "WARN", "sign-up tick boxes",
                        f"{students} account(s) signed up as students" if students else
                        "no account signed up with the student tick box yet: run deploy/keycloak-profile.sh, then "
                        "make one test sign-up with it"))
        admins = db.query(User).filter(User.role == "admin").count()
        from .models import GroupMember
        roles = db.query(GroupMember).filter(GroupMember.status == "active", GroupMember.student_only.is_(False))
        teachers = roles.filter(GroupMember.is_teacher.is_(True)).with_entities(GroupMember.user_id).distinct().count()
        coords = roles.filter(GroupMember.is_study_coordinator.is_(True)).with_entities(GroupMember.user_id).distinct().count()
        out.append(("OK" if admins else "FAIL", "people", f"{admins} admin(s), {teachers} teacher(s), "
                    f"{coords} study coordinator(s)"))
        on = db.query(SchoolClass).filter(SchoolClass.study_on.is_(True)).all()
        for k in on:
            st = class_study(db, k)
            valid = st is not None and current_approval(db, st, now.date()) is not None
            out.append(("OK" if valid else "WARN", "research study", f"on in class {k.id} (arm {k.study_arm or '-'}): "
                        + ("approval valid today" if valid else "paused - no approval valid today")))
        if not on:
            out.append(("OK", "research study", "off in every class"))
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m prayoga_server.live_check", description=__doc__.split("\n\n")[0])
    p.add_argument("--send-test", default="", metavar="ADDRESS", help="also send one test e-mail to this address")
    a = p.parse_args(argv)
    rows = checks(a.send_test)
    for level, what, detail in rows:
        print(f"{level:4}  {what}: {detail}")
    failed = [r for r in rows if r[0] == "FAIL"]
    print(f"{len(rows)} checks: {len(failed)} failed, {sum(1 for r in rows if r[0] == 'WARN')} warnings")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
