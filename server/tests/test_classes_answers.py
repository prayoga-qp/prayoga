# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A7a: questions (the teacher writes, changes - version up, students told -, reorders, deletes only
unanswered ones), answers (autosaved while open; the short history; teacher and TAs read them; another student not),
and the submission keeps the answers with the question text and version and the runs of the copy (the CSV and zip
too)."""
import csv
import datetime
import io
import json
import zipfile

from test_classes_api import _course, school  # noqa: F401  (fixture)


def _q(client, h, aid, text, **kw):
    r = client.post(f"/api/assignments/{aid}/questions", headers=h, json={"text": text, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_questions_answers_and_the_submission(client, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import AnswerRevision, Job
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    aid = a["id"]
    # the teacher's questions; a TA or a student cannot write them
    assert client.post(f"/api/assignments/{aid}/questions", headers=hs["tom"], json={"text": "x"}).status_code == 403
    assert client.post(f"/api/assignments/{aid}/questions", headers=hs["sam"], json={"text": "x"}).status_code == 403
    assert client.post(f"/api/assignments/{aid}/questions", headers=hs["tina"],
                       json={"text": "x", "kinds": ["essay"]}).status_code == 422
    q1 = _q(client, hs["tina"], aid, "Find the band gap $E_g$.", kinds=["number", "figure"], marks=4)
    q2 = _q(client, hs["tina"], aid, "Explain the **trend**.")
    assert (q1["number"], q1["kinds"], q1["marks"], q2["number"], q2["kinds"]) == (1, ["number", "figure"], 4, 2, ["text"])
    got = client.get(f"/api/assignments/{aid}", headers=hs["sam"]).json()["questions"]
    assert [x["text"] for x in got] == ["Find the band gap $E_g$.", "Explain the **trend**."]
    # reorder; a student's answers (autosave) and the short history
    assert client.patch(f"/api/questions/{q2['id']}", headers=hs["tina"], json={"position": 1}).json()["number"] == 1
    client.post(f"/api/assignments/{aid}/start", headers=hs["sam"])
    copy = client.get(f"/api/assignments/{aid}", headers=hs["sam"]).json()["my_copy"]["id"]
    url = f"/api/questions/{q1['id']}/answer"
    assert client.put(url, headers=hs["sue"], json={"text": "mine"}).status_code == 200      # Sue's own answer
    assert client.put(url, headers=hs["tina"], json={"text": "x"}).status_code == 403
    for text in ("1.2 eV", "1.8 eV"):
        r = client.put(url, headers=hs["sam"], json={"text": text})
        assert r.status_code == 200 and r.json()["question_version"] == 1
    with session_factory()() as s:       # the next autosave is more than a minute later: the state before is kept
        for rev in s.query(AnswerRevision).all():
            rev.saved_at -= datetime.timedelta(minutes=5)
        s.commit()
    client.put(url, headers=hs["sam"], json={"text": "1.85 eV (direct)"})
    mine = client.get(f"/api/assignments/{aid}/answers", headers=hs["sam"]).json()
    assert [m["question"]["number"] for m in mine] == [1, 2]
    a1 = next(m for m in mine if m["question"]["id"] == q1["id"])
    assert a1["text"] == "1.85 eV (direct)" and [h["text"] for h in a1["history"]] == ["1.8 eV", "1.2 eV"][:len(a1["history"])]
    assert a1["history"][0]["text"] == "1.8 eV"
    # teacher and TA read Sam's answers; Sue does not
    assert client.get(f"/api/assignments/{aid}/answers/{ids['sam']}", headers=hs["tom"]).status_code == 200
    assert client.get(f"/api/assignments/{aid}/answers/{ids['sam']}", headers=hs["sue"]).status_code == 403
    # a change to a question: version 2, Sam told (he started), Sue not (she has not)
    client.patch(f"/api/questions/{q1['id']}", headers=hs["tina"], json={"text": "Find the band gap $E_g$ at Γ."})
    notes = [n["title"] for n in client.get("/api/me/notifications", headers=hs["sam"]).json()]
    assert "Question 2 of “Bands of MoS2” changed" in notes
    assert not any("changed" in n["title"] for n in client.get("/api/me/notifications", headers=hs["sue"]).json())
    # a question with answers cannot be deleted; an unanswered one can
    assert client.delete(f"/api/questions/{q1['id']}", headers=hs["tina"]).status_code == 409
    q3 = _q(client, hs["tina"], aid, "Spare")
    assert client.delete(f"/api/questions/{q3['id']}", headers=hs["tina"]).status_code == 200
    # a run of the copy, then Submit: the answers (with the question's text and version) and the runs are kept
    with session_factory()() as s:
        s.add(Job(id="run1", owner_id=ids["sam"], project_id=copy, product="properties", kind="properties.electronic",
                  params={"nk": 40}, status="succeeded", created_at=datetime.datetime(2026, 12, 10, 9),
                  started_at=datetime.datetime(2026, 12, 10, 9), finished_at=datetime.datetime(2026, 12, 10, 9, 2)))
        s.commit()
    sub = client.post(f"/api/assignments/{aid}/submit", headers=hs["sam"], json={"note": ""}).json()
    snap = client.get(f"/api/projects/{sub['project_id']}", headers=hs["tina"]).json()["submission"]
    by = {x["question_id"]: x for x in snap["answers"]}
    assert by[q1["id"]]["question"] == "Find the band gap $E_g$ at Γ." and by[q1["id"]]["version"] == 2
    assert by[q1["id"]]["answered_version"] == 1 and by[q1["id"]]["answer"] == "1.85 eV (direct)"
    assert by[q2["id"]]["answer"] == "" and by[q1["id"]]["number"] == 2
    assert [(r["id"], r["kind"], r["params"], r["duration_s"]) for r in snap["runs"]] == \
        [("run1", "properties.electronic", {"nk": 40}, 120.0)]
    # later answers do not change the submission
    client.put(url, headers=hs["sam"], json={"text": "changed after"})
    snap = client.get(f"/api/projects/{sub['project_id']}", headers=hs["tina"]).json()["submission"]
    assert next(x for x in snap["answers"] if x["question_id"] == q1["id"])["answer"] == "1.85 eV (direct)"
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/classes/{k['id']}/submissions.csv",
                                                     headers=hs["tina"]).text)))
    assert (rows[0]["questions"], rows[0]["answered"], rows[0]["runs"]) == ("2", "1", "1")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/classes/{k['id']}/submissions.zip", headers=hs["tina"]).content))
    names = [n for n in z.namelist() if n.endswith(("answers.json", "runs.json"))]
    assert len(names) == 2 and json.loads(z.read([n for n in names if n.endswith("runs.json")][0]))[0]["id"] == "run1"
    # closed: no more changes to answers
    client.patch(f"/api/assignments/{aid}", headers=hs["tina"], json={"status": "closed"})
    assert client.put(url, headers=hs["sam"], json={"text": "late edit"}).status_code == 409
