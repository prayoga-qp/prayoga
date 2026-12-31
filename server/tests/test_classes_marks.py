# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A7c: roll numbers (given at join, corrected by the teacher or a TA, in the roster, the assignment table and
the CSV), the log of staff looks at a student's work (open, download, answers; at most one per 10 minutes and kind;
the student sees who and when, other students do not), and the blank marks sheet (one row per student, the latest
submission, late and "late by" in hours against the due date then, a column per question)."""
import csv
import datetime
import io

from test_classes_api import _class, school  # noqa: F401  (fixture)


def _join(client, hs, ids, k, who, roll):
    assert client.post("/api/classes/join", headers=hs[who], json={"code": k["join_code"], "roll_number": roll}).status_code == 201
    assert client.post(f"/api/classes/{k['id']}/requests/{ids[who]}/approve", headers=hs["tina"]).status_code == 200


def test_roll_numbers_views_log_and_marks_sheet(client, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog, Submission
    hs, ids, tpl = school
    k = _class(client, hs)
    client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "tom@example.org"})
    _join(client, hs, ids, k, "sam", " 23B0001 ")
    _join(client, hs, ids, k, "sue", "")
    roster = {m["user_id"]: m for m in client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).json()["members"]}
    assert roster[ids["sam"]]["roll_number"] == "23B0001" and roster[ids["sue"]]["roll_number"] == ""
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["my_roll_number"] == "23B0001"
    url = f"/api/classes/{k['id']}/members/{ids['sue']}"
    assert client.patch(url, headers=hs["sam"], json={"roll_number": "x"}).status_code == 403
    assert client.patch(url, headers=hs["tom"], json={"roll_number": "23B0002"}).json()["roll_number"] == "23B0002"
    # an assignment with two questions, due yesterday; Sam submits twice (late), Sue never
    due = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=1)).replace(microsecond=0)
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Bands", "template_project_id": tpl, "due_at": due.isoformat()}).json()
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"})
    for text, marks in (("Gap?", 4), ("Why?", None)):
        client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": text, "marks": marks})
    copy = client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).json()["id"]
    client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": ""})
    second = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": ""}).json()
    with session_factory()() as s:                      # the latest submission: 26.5 hours after the due date then
        sub = s.get(Submission, second["id"])
        sub.submitted_at = sub.due_at + datetime.timedelta(hours=26, minutes=30)
        s.commit()
    # the staff look: logged once per 10 minutes and kind; the student sees it, Sue does not see Sam's
    for _ in range(3):
        assert client.get(f"/api/projects/{copy}", headers=hs["tom"]).status_code == 200
    client.get(f"/api/projects/{second['project_id']}/archive", headers=hs["tina"])
    client.get(f"/api/assignments/{a['id']}/answers/{ids['sam']}", headers=hs["tina"])
    client.get(f"/api/projects/{copy}", headers=hs["sam"])                                  # his own: not logged
    with session_factory()() as s:
        looks = s.query(AuditLog).filter(AuditLog.action == "class.staff_view").count()
    assert looks == 3
    views = client.get(f"/api/assignments/{a['id']}/views", headers=hs["sam"]).json()
    assert sorted((v["who"], v["role"], v["what"]) for v in views) == [
        ("Tina", "teacher", "answers"), ("Tina", "teacher", "download"), ("Tom", "TA", "open")]
    assert next(v for v in views if v["what"] == "download")["submission"] == 2
    assert client.get(f"/api/assignments/{a['id']}/views", headers=hs["sue"]).json() == []
    assert client.get(f"/api/assignments/{a['id']}/views", headers=hs["tina"]).status_code == 403
    # the marks sheet
    assert client.get(f"/api/assignments/{a['id']}/marks.csv", headers=hs["sam"]).status_code == 403
    r = client.get(f"/api/assignments/{a['id']}/marks.csv", headers=hs["tom"])
    assert r.status_code == 200 and "Bands_marks.csv" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["Roll number", "Student", "E-mail", "Status", "Submitted", "Submission", "Late", "Late by (h)",
                       "Q1 (4)", "Q2 (comment only)", "Subtotal", "Penalty / bonus", "Reason", "Total", "Comments",
                       "Marked by", "Marked submission", "Snapshot"]
    sam = next(x for x in rows[1:] if x[0] == "23B0001")
    sue = next(x for x in rows[1:] if x[0] == "23B0002")
    assert (sam[3], sam[5], sam[6], sam[7], sam[-1]) == ("submitted", "2", "yes", "26.5", f"/projects/{second['project_id']}")
    assert (sue[3], sue[4], sue[6], sue[7]) == ("not submitted", "", "", "")
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/classes/{k['id']}/submissions.csv", headers=hs["tina"]).text)))
    assert {x["roll_number"] for x in rows} == {"23B0001"}
