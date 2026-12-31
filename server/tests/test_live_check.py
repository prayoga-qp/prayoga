# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga_server.live_check (the live plan, 14 Dec 2026): the settings for classes, read-only - the migration,
approval on, mail (one test mail only when asked; the password never printed), beat's mark from the class reminders,
the sign-up tick boxes, the people, research studies on (paused when no approval is valid today)."""
import datetime

import sqlalchemy as sa


def _today():
    """Today as the server counts it (UTC: prayoga_server.api.study.today), not the machine's local date - they
    differ for part of every day away from UTC (00:00-05:30 in India)."""
    from prayoga_server.api.study import today
    return today()


class FakeRedis:
    def __init__(self):
        self.d = {}

    def set(self, k, v, ex=None):  # noqa: ARG002
        self.d[k] = v.encode()

    def get(self, k):
        return self.d.get(k)


def _rows(rows):
    return {what: (level, detail) for level, what, detail in rows}


def test_live_check(client, env, admin, monkeypatch, capsys):
    from prayoga_server import cleanup, live_check as L
    from prayoga_server.db import session_factory
    from prayoga_server.models import SchoolClass, Study, StudyDocument, User
    redis = FakeRedis()
    monkeypatch.setattr(L, "_redis", lambda: redis)
    sent = []
    monkeypatch.setattr(cleanup, "send_email", lambda to, subject, body: sent.append(to) or True)
    assert client.get("/api/me", headers=admin).json()["role"] == "admin"      # the account is made
    with session_factory()() as s:
        s.execute(sa.text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32))"))
        s.execute(sa.text("DELETE FROM alembic_version"))
        s.execute(sa.text("INSERT INTO alembic_version VALUES ('0018')"))
        s.commit()
    # the test settings: approval off, no mail, beat never ran, an old migration
    r = _rows(L.checks())
    assert r["database migration"] == ("FAIL", f"0018 (newest {L._head()})")
    assert r["PRAYOGA_REQUIRE_APPROVAL"][0] == "FAIL" and r["mail"][0] == "WARN"
    assert r["beat (class reminders)"][0] == "WARN" and r["sign-up tick boxes"][0] == "WARN"
    assert r["people"] == ("OK", "1 admin(s), 0 teacher(s), 0 study coordinator(s)")
    assert r["research study"] == ("OK", "off in every class") and not sent
    assert r["site type"] == ("OK", "PRAYOGA_SITE=both (Research and education); 0 class(es), 0 study(ies)")
    # as on the live server
    env(PRAYOGA_REQUIRE_APPROVAL="true", PRAYOGA_SMTP_HOST="smtp.titan.email", PRAYOGA_SMTP_PORT="587",
        PRAYOGA_SMTP_USER="support@prayoga-qp.in", PRAYOGA_SMTP_PASSWORD="secret-pw",
        PRAYOGA_SMTP_FROM="PRAYOGA <support@prayoga-qp.in>")
    with session_factory()() as s:
        s.execute(sa.text(f"UPDATE alembic_version SET version_num = '{L._head()}'"))
        u = s.query(User).filter(User.email == "admin@example.org").one()
        u.student_signup = True
        day = _today()
        s.add(Study(id="st1", title="Learning with PRAYOGA", consent_text="x"))
        s.add(SchoolClass(id="k1", owner_id=u.id, title="Nano", study_id="st1", study_arm="PRAYOGA", study_on=True))
        s.add(StudyDocument(study_id="st1", kind="approval", name="a.pdf", key="k", sha256="0" * 64, size=1,
                            valid_from=day - datetime.timedelta(days=30), valid_until=day - datetime.timedelta(days=1)))
        s.commit()
    L.beat_heartbeat()
    r = _rows(L.checks(send_test="me@example.org"))
    assert r["database migration"][0] == "OK" and r["PRAYOGA_REQUIRE_APPROVAL"][0] == "OK"
    assert r["mail settings"] == ("OK", "smtp.titan.email:587, from PRAYOGA <support@prayoga-qp.in>")
    assert r["test mail"][0] == "OK" and sent == ["me@example.org"]
    assert r["beat (class reminders)"] == ("OK", "last run 0 min ago")
    assert r["sign-up tick boxes"][0] == "OK"
    assert r["research study"] == ("WARN", "on in class k1 (arm PRAYOGA): paused - no approval valid today")
    later = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(minutes=45)
    assert _rows(L.checks(now=later))["beat (class reminders)"] == ("FAIL", "last run 45 min ago")
    assert L.main([]) == 0
    out = capsys.readouterr().out
    assert "secret-pw" not in out and "admin@example.org" not in out and "failed" in out
    # groups G1: a research site over a database with classes and studies fails (and the server would not start)
    env(PRAYOGA_SITE="research")
    r = _rows(L.checks())
    assert r["site type"][0] == "FAIL" and "1 class(es) and 1 research study(ies)" in r["site type"][1]
    assert r["sign-up tick boxes"] == ("OK", "not used on a research site")
    assert L.main([]) == 1
