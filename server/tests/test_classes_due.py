# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A5b: due dates - the next due date on a class (student / staff), "Due soon" (GET /me/due), the number of
students to submit, the due date each submission was judged against (kept when the date moves) and the assignment's
due-date history; and new accounts waiting for approval by default (PRAYOGA_REQUIRE_APPROVAL)."""
import datetime

from test_classes_api import _course, _class, school  # noqa: F401  (fixture)


def _iso(hours: float) -> str:
    return (datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=hours)).isoformat()


def test_next_due_and_due_soon(client, school):  # noqa: F811
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    b = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Later", "template_project_id": tpl, "due_at": _iso(24 * 30)}).json()
    client.patch(f"/api/assignments/{b['id']}", headers=hs["tina"], json={"status": "open"})
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"due_at": _iso(48)})
    nd = lambda who: next(c for c in client.get("/api/classes", headers=hs[who]).json()["classes"])["next_due"]  # noqa: E731
    assert nd("sam")["title"] == "Bands of MoS2" and nd("sam")["overdue"] is False
    assert nd("tom")["title"] == "Bands of MoS2"
    soon = client.get("/api/me/due", headers=hs["sam"]).json()
    assert [d["title"] for d in soon] == ["Bands of MoS2"] and soon[0]["class_title"] == "Nanoelectronics"
    assert [d["title"] for d in client.get("/api/me/due?days=60", headers=hs["sam"]).json()] == ["Bands of MoS2", "Later"]
    assert client.get("/api/me/due", headers=hs["tina"]).json() == []                # not a student
    # Sam submits: his next one is "Later"; the staff still see the first (still due for Sue)
    client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"])
    client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={})
    assert nd("sam")["title"] == "Later" and nd("tina")["title"] == "Bands of MoS2"
    assert client.get("/api/me/due", headers=hs["sam"]).json() == []
    # overdue
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"due_at": _iso(-1)})
    assert nd("sue")["overdue"] is True and client.get("/api/me/due", headers=hs["sue"]).json()[0]["overdue"] is True
    staff = client.get(f"/api/assignments/{a['id']}", headers=hs["tom"]).json()
    assert staff["submitted"] == 1 and staff["students_total"] == 2


def test_the_due_date_a_submission_was_judged_against_and_the_history(client, school):  # noqa: F811
    hs, ids, tpl = school
    k = _class(client, hs)
    from test_classes_api import _member
    _member(client, hs, ids, k, "sam")
    first_due = _iso(-1)
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Bands", "template_project_id": tpl, "due_at": first_due}).json()
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"})
    client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"])
    s = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={}).json()
    assert s["late"] is True and s["due_at"] is not None
    # the teacher moves the due date later: the submission keeps "late" and the date it was judged against
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"due_at": _iso(24)})
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"clear_due": True})
    view = client.get(f"/api/assignments/{a['id']}", headers=hs["tina"]).json()
    sub = view["students"][0]["submissions"][0]
    assert sub["late"] is True and sub["due_at"] == s["due_at"] and view["due_at"] is None
    hist = view["due_history"]
    assert len(hist) == 2 and hist[0]["by"] == "Tina" and hist[0]["from"][:16] == first_due[:16]
    assert hist[1]["to"] is None and hist[1]["from"] == hist[0]["to"]
    assert client.get(f"/api/assignments/{a['id']}", headers=hs["sam"]).json()["due_history"] == hist   # students too


def test_new_accounts_wait_for_approval_by_default(monkeypatch):
    """A server open to registration: PRAYOGA_REQUIRE_APPROVAL is true unless set (the local stack and the tests set
    false)."""
    from prayoga_server.config import Settings
    monkeypatch.delenv("PRAYOGA_REQUIRE_APPROVAL", raising=False)
    assert Settings(_env_file=None).require_approval is True
