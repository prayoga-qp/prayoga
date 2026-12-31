# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes, the Should items of 13 Dec: the re-freeze warning (the set-up saved again, or a newer run of the same
calculation, after a freeze); class notices - a new assignment, reminders 24 h and 1 h before the due date to students
who have not submitted (once each; a moved due date gets its own), e-mails only to users who keep them on and only
when the server sends mail; the answers and frozen-values export with the question versions and the freeze
instrumentation."""
import csv
import datetime
import io

from test_classes_api import _course, school  # noqa: F401  (fixture)
from test_classes_freeze import _run_with_files


def _notes(client, h):
    return client.get("/api/me/notifications", headers=h).json()


def test_refreeze_warning_and_the_answers_export(client, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    aid = a["id"]
    q = client.post(f"/api/assignments/{aid}/questions", headers=hs["tina"], json={"text": "Gap?", "kinds": ["number"]}).json()
    client.post(f"/api/assignments/{aid}/start", headers=hs["sam"])
    copy = client.get(f"/api/assignments/{aid}", headers=hs["sam"]).json()["my_copy"]["id"]
    _run_with_files(client, hs, ids, copy)
    val = client.post(f"/api/questions/{q['id']}/attachments", headers=hs["sam"], json={"job_id": "runA", "path": "gap_eV"}).json()
    stale = lambda: client.get(f"/api/assignments/{aid}/answers", headers=hs["sam"]).json()[0]["attachments"][0]["stale"]  # noqa: E731
    assert stale() == []
    p = client.get(f"/api/projects/{copy}", headers=hs["sam"]).json()
    client.patch(f"/api/projects/{copy}", headers=hs["sam"],
                 json={"settings": p["settings"], "settings_version": p["settings_version"]})
    assert stale() == ["setup_changed"]
    with session_factory()() as s:
        s.add(Job(id="runB", owner_id=ids["sam"], project_id=copy, product="properties", kind="properties.electronic",
                  params={"nk": 60}, status="succeeded", result={"gap_eV": 1.80},
                  started_at=datetime.datetime.now(datetime.UTC).replace(tzinfo=None),
                  finished_at=datetime.datetime.now(datetime.UTC).replace(tzinfo=None) + datetime.timedelta(seconds=5)))
        s.commit()
    assert stale() == ["setup_changed", "newer_run"]
    client.put(f"/api/questions/{q['id']}/answer", headers=hs["sam"], json={"text": "about 1.8 eV"})
    client.delete(f"/api/attachments/{val['id']}", headers=hs["sam"])
    client.post(f"/api/questions/{q['id']}/attachments", headers=hs["sam"], json={"job_id": "runB", "path": "gap_eV"})
    client.patch(f"/api/questions/{q['id']}", headers=hs["tina"], json={"text": "Gap at Γ?"})          # version 2
    client.post(f"/api/assignments/{aid}/submit", headers=hs["sam"], json={"note": ""})
    assert client.get(f"/api/assignments/{aid}/answers.csv", headers=hs["sam"]).status_code == 403
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/assignments/{aid}/answers.csv", headers=hs["tom"]).text)))
    assert len(rows) == 1
    r = rows[0]
    assert (r["question"], r["question_version"], r["answered_version"], r["answer"]) == ("1", "2", "1", "about 1.8 eV")
    assert (r["frozen_kind"], r["frozen_value"], r["frozen_source"], r["run_id"]) == ("value", "1.8", "gap_eV", "runB")
    assert (r["freezes"], r["removals"]) == ("2", "1") and float(r["last_freeze_to_submit_min"]) >= 0


def test_class_notices_and_reminders(client, school, monkeypatch):  # noqa: F811
    from prayoga_server import class_notices as CN
    from prayoga_server.config import get_settings
    from prayoga_server.db import session_factory
    from prayoga_server.worker import send_emails
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)                       # its assignment is open already (no notice)
    # a new assignment, published: Sam and Sue are told
    due = (datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=20)).replace(microsecond=0)
    b = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Chern", "template_project_id": tpl, "due_at": due.isoformat()}).json()
    sent = []
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.example.org")
    monkeypatch.setattr("prayoga_server.cleanup.send_email", lambda to, s, body: sent.append((to, s, body)) or True)
    monkeypatch.setattr(send_emails, "apply_async", lambda args, **kw: send_emails(*args))      # the worker, inline
    assert client.patch("/api/me", headers=hs["sue"], json={"email_notices": False}).json() == {"email_notices": False}
    client.patch(f"/api/assignments/{b['id']}", headers=hs["tina"], json={"status": "open"})
    assert _notes(client, hs["sam"])[0]["title"] == "New assignment in “Nanoelectronics”: “Chern”"
    assert _notes(client, hs["sue"])[0]["link"] == f"/assignments/{b['id']}"
    assert [m[0] for m in sent] == ["sam@example.org"] and "/assignments/" in sent[0][2]      # Sue: e-mail off
    # reminders: due in 20 h -> the 24 h one, once; Sam submits, Sue does not; then the 1 h one for Sue only
    client.post(f"/api/assignments/{b['id']}/start", headers=hs["sam"])
    with session_factory()() as db:
        mails = CN.remind(db)
        assert sorted(m[0] for m in mails) == ["sam@example.org"]                            # Sue: in-app only
        assert CN.remind(db) == []                                                            # not twice
    assert _notes(client, hs["sue"])[0]["title"] == "“Chern” is due within 24 hours"
    client.post(f"/api/assignments/{b['id']}/submit", headers=hs["sam"], json={"note": ""})
    with session_factory()() as db:
        mails = CN.remind(db, now=datetime.datetime.now(datetime.UTC).replace(tzinfo=None) + datetime.timedelta(hours=19, minutes=30))
    assert mails == [] and _notes(client, hs["sue"])[0]["title"] == "“Chern” is due within an hour"
    assert not any("due within an hour" in n["title"] for n in _notes(client, hs["sam"]))
    # a moved due date: its own reminders
    client.patch(f"/api/assignments/{b['id']}", headers=hs["tina"],
                 json={"due_at": (due + datetime.timedelta(hours=2)).isoformat()})
    with session_factory()() as db:
        CN.remind(db)
    assert sum(1 for n in _notes(client, hs["sue"]) if n["title"] == "“Chern” is due within 24 hours") == 2
    assert send_emails([("x@example.org", "s", "b")]) == 1
    # no mail server: no e-mails queued
    monkeypatch.setattr(get_settings(), "smtp_host", None)
    queued = []
    monkeypatch.setattr(send_emails, "apply_async", lambda *a, **kw: queued.append(kw))
    CN.send([("x@example.org", "s", "b")])
    assert queued == []
