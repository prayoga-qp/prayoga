# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""In-app marking (15 Dec 2026, 0021): the teacher and TAs mark the latest submission per question (out of its
maximum; a question without one takes a comment only) with comments and who / when; an older submission only when
asked, labelled; totals over the questions with a maximum; students see nothing until the teacher or a TA releases the
assignment's marks (who / when, logged; a notice and an e-mail to the marked students who keep class e-mails); a change
after the release tells the student; the marks sheet is filled from it; the study's export has marks for consenting
students only."""
import csv
import io

from test_classes_api import _course, school  # noqa: F401  (fixture)


def _submit(client, hs, a, who, n=1):
    client.post(f"/api/assignments/{a['id']}/start", headers=hs[who])
    for _ in range(n):
        assert client.post(f"/api/assignments/{a['id']}/submit", headers=hs[who], json={"note": ""}).status_code == 201
    subs = client.get(f"/api/assignments/{a['id']}", headers=hs[who]).json()["my_submissions"]
    return [x["id"] for x in reversed(subs)]                              # oldest first


def test_marking_release_and_the_marks_sheet(client, school, monkeypatch):  # noqa: F811
    from prayoga_server import class_notices
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    sent = []
    monkeypatch.setattr(class_notices, "send", lambda mails: sent.extend(mails))
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    q1 = client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": "Gap?", "marks": 4}).json()
    q2 = client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": "Discuss."}).json()
    q3 = client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": "Plot.", "marks": 6}).json()
    sam = _submit(client, hs, a, "sam", 2)
    sue = _submit(client, hs, a, "sue")
    url = f"/api/submissions/{sam[1]}/marks"
    # who marks: the teacher and TAs; not the student, not another student
    for who, code in (("sam", 403), ("sue", 404)):
        assert client.put(url, headers=hs[who], json={"question_id": q1["id"], "marks": 4}).status_code == code
    # marks within the maximum; a question without one takes a comment only
    assert client.put(url, headers=hs["tom"], json={"question_id": q1["id"], "marks": 5}).status_code == 422
    r = client.put(url, headers=hs["tom"], json={"question_id": q2["id"], "marks": 1})
    assert r.status_code == 422 and "Set a maximum" in r.json()["detail"]
    assert client.put(url, headers=hs["tom"], json={"question_id": q2["id"], "comment": "Good argument."}).status_code == 200
    client.put(url, headers=hs["tom"], json={"question_id": q1["id"], "marks": 3.5, "comment": "Units?"})
    v = client.put(url, headers=hs["tina"], json={"question_id": q3["id"], "marks": 6}).json()
    client.put(url, headers=hs["tina"], json={"question_id": "", "comment": "Well done overall."})
    v = client.get(url, headers=hs["tina"]).json()
    by = {x["number"]: x for x in v["questions"]}
    assert (v["total"], v["max_total"], v["latest"], v["released"]) == (9.5, 10.0, True, False)
    assert (by[1]["marks"], by[1]["comment"], by[1]["marked_by"]) == (3.5, "Units?", "Tom")
    assert (by[2]["max"], by[2]["marks"], by[2]["comment"]) == (None, None, "Good argument.")
    assert by[3]["marked_by"] == "Tina" and v["comment"] == "Well done overall." and v["comment_marked_by"] == "Tina"
    # an older submission: only on purpose, labelled
    old = f"/api/submissions/{sam[0]}/marks"
    r = client.put(old, headers=hs["tom"], json={"question_id": q1["id"], "marks": 1})
    assert r.status_code == 409 and "not the student's latest" in r.json()["detail"]
    o = client.put(old, headers=hs["tom"], json={"question_id": q1["id"], "marks": 1, "not_latest": True}).json()
    assert (o["latest"], o["n"], o["m"], o["total"]) == (False, 1, 2, 1.0)
    # before the release: the student sees nothing of them, the staff see the totals in the table
    mine = client.get(url, headers=hs["sam"]).json()
    assert mine["released"] is False and "questions" not in mine and "total" not in mine
    assert all("marks" not in x for x in client.get(f"/api/assignments/{a['id']}", headers=hs["sam"]).json()["my_submissions"])
    table = {r_["user_id"]: r_ for r_ in client.get(f"/api/assignments/{a['id']}", headers=hs["tina"]).json()["students"]}
    assert table[ids["sam"]]["submissions"][0]["marks"] == {"total": 9.5, "max_total": 10.0}
    # the release: a TA may; once; who / when; notices to the marked students (Sue has no marks: none)
    assert client.post(f"/api/assignments/{a['id']}/marks/release", headers=hs["sam"]).status_code == 403
    sent.clear()
    rel = client.post(f"/api/assignments/{a['id']}/marks/release", headers=hs["tom"]).json()
    assert rel["released_by"] == "Tom" and rel["students"] == 1
    assert client.post(f"/api/assignments/{a['id']}/marks/release", headers=hs["tina"]).status_code == 409
    assert client.get(f"/api/assignments/{a['id']}", headers=hs["sam"]).json()["marks_released_by"] == "Tom"
    notes = client.get("/api/me/notifications", headers=hs["sam"]).json()
    assert notes[0]["title"] == f"Marks for “{a['title']}” are released" and notes[0]["link"] == f"/assignments/{a['id']}"
    assert not any("Marks" in n_["title"] for n_ in client.get("/api/me/notifications", headers=hs["sue"]).json())
    assert [m_[0] for m_ in sent] == ["sam@example.org"]                   # the e-mail (class e-mails on)
    mine = client.get(url, headers=hs["sam"]).json()
    assert mine["total"] == 9.5 and mine["questions"][0]["comment"] == "Units?"
    assert client.get(f"/api/assignments/{a['id']}", headers=hs["sam"]).json()["my_submissions"][0]["marks"]["total"] == 9.5
    # a change after the release tells the student - once while unread
    client.put(url, headers=hs["tina"], json={"question_id": q1["id"], "marks": 4, "comment": "Units?"})
    client.put(url, headers=hs["tina"], json={"question_id": q3["id"], "marks": 5})
    changed = [n_ for n_ in client.get("/api/me/notifications", headers=hs["sam"]).json() if "were changed" in n_["title"]]
    assert len(changed) == 1
    # the marks sheet: the marked submission, per question, subtotal, total, comment, who, which
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/assignments/{a['id']}/marks.csv", headers=hs["tom"]).text)))
    s_ = next(x for x in rows if x["Student"] == "Sam")
    assert (s_["Q1 (4)"], s_["Q2 (comment only)"], s_["Q3 (6)"], s_["Subtotal"], s_["Total"]) == ("4", "", "5", "9", "9")
    assert (s_["Comments"], s_["Marked by"], s_["Marked submission"], s_["Submission"]) == (
        "Well done overall.", "Tina; Tom", "latest", "2")
    u_ = next(x for x in rows if x["Student"] == "Sue")
    assert (u_["Total"], u_["Marked submission"], u_["Status"]) == ("", "", "submitted")
    with session_factory()() as s:
        acts = [x.action for x in s.query(AuditLog).filter(AuditLog.action.like("marks.%"))]
    assert acts.count("marks.released") == 1 and acts.count("marks.set") == 7
    assert sue                                                            # submitted, unmarked


def test_marks_in_the_study_export_for_consenting_students_only(client, login, school):  # noqa: F811
    import json
    import zipfile
    from test_classes_study import _study
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    q1 = client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": "Gap?", "marks": 4}).json()
    cora = login("cora@example.org", "Cora")
    client.get("/api/me", headers=cora)
    st = _study(client, hs["admin"])
    client.post(f"/api/study/studies/{st['id']}/coordinators", headers=hs["admin"], json={"who": "cora@example.org"})
    r = client.patch(f"/api/study/classes/{k['id']}", headers=hs["admin"],
                     json={"study_id": st["id"], "arm": "PRAYOGA", "on": True})
    assert r.status_code == 200, r.text
    client.put(f"/api/classes/{k['id']}/consent", headers=hs["sam"], json={"consented": True})
    for who in ("sam", "sue"):
        sid = _submit(client, hs, a, who)[-1]
        client.put(f"/api/submissions/{sid}/marks", headers=hs["tina"],
                   json={"question_id": q1["id"], "marks": 3, "comment": f"for {who}"})
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/study/studies/{st['id']}/export.zip", headers=cora).content))
    data = [d for d in json.loads(z.read("data.json")) if "submission" in d]
    assert len(data) == 1 and data[0]["marks"] == {"released": False, "total": 3.0, "max_total": 4.0,
                                                    "questions": [{"number": 1, "max": 4.0, "marks": 3.0}]}
    assert "for sam" not in z.read("data.json").decode() and "for sue" not in z.read("data.json").decode()


def test_save_all(client, school, monkeypatch):  # noqa: F811
    """polish-0021: Save all - every changed question and the overall comment of a submission in one request; all
    are checked before any is saved (the error names the question); one audit entry per change; unchanged items add
    none; staff only; an older submission only on purpose; after the release one notice to the student."""
    from prayoga_server import class_notices
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    sent = []
    monkeypatch.setattr(class_notices, "send", lambda mails: sent.extend(mails))
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    q1 = client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": "Gap?", "marks": 4}).json()
    q2 = client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": "Discuss."}).json()
    sam = _submit(client, hs, a, "sam", 2)
    url = f"/api/submissions/{sam[1]}/marks/all"

    def n_set():
        with session_factory()() as s:
            return s.query(AuditLog).filter(AuditLog.action == "marks.set").count()
    good = [{"question_id": q1["id"], "marks": 3, "comment": "Units?"}, {"question_id": q2["id"], "comment": "Fine."},
            {"question_id": "", "comment": "Well done."}]
    for who, code in (("sam", 403), ("sue", 404)):
        assert client.put(url, headers=hs[who], json={"items": good}).status_code == code
    # one bad item: nothing saved, the question named
    bad = [good[0], {"question_id": q2["id"], "marks": 1}]
    r = client.put(url, headers=hs["tom"], json={"items": bad})
    assert r.status_code == 422 and r.json()["detail"].startswith("Question 2:") and "Nothing was saved" in r.json()["detail"]
    r = client.put(url, headers=hs["tom"], json={"items": [{**good[0], "marks": 9}]})
    assert r.status_code == 422 and r.json()["detail"].startswith("Question 1: Marks between 0 and 4.")
    assert client.put(url, headers=hs["tom"], json={"items": [good[0], good[0]]}).status_code == 422
    assert n_set() == 0 and client.get(f"/api/submissions/{sam[1]}/marks", headers=hs["tom"]).json()["marked"] is False
    # all at once: three changes, three audit entries
    v = client.put(url, headers=hs["tom"], json={"items": good}).json()
    assert v["changed"] == 3 and n_set() == 3
    assert (v["total"], v["questions"][1]["comment"], v["comment"], v["comment_marked_by"]) == (3.0, "Fine.", "Well done.", "Tom")
    # again with one change: one entry
    v = client.put(url, headers=hs["tina"], json={"items": [{**good[0], "marks": 4}, good[1], good[2]]}).json()
    assert v["changed"] == 1 and n_set() == 4 and v["questions"][0]["marked_by"] == "Tina"
    # an older submission only on purpose
    old = f"/api/submissions/{sam[0]}/marks/all"
    assert client.put(old, headers=hs["tom"], json={"items": good}).status_code == 409
    assert client.put(old, headers=hs["tom"], json={"items": good, "not_latest": True}).json()["latest"] is False
    # after the release: one notice for a Save all with several changes
    client.post(f"/api/assignments/{a['id']}/marks/release", headers=hs["tom"])
    client.put(url, headers=hs["tina"], json={"items": [{**good[0], "marks": 2}, {**good[1], "comment": "Better."}]})
    changed = [n_ for n_ in client.get("/api/me/notifications", headers=hs["sam"]).json() if "were changed" in n_["title"]]
    assert len(changed) == 1
