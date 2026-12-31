# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Feedback from the pages: a user sends it (kind, rating, message, where from), sees their own; at most 20 a day;
admins list it with counts, filter by status or product, mark it and add a note; others cannot."""


def test_send_list_mark(client, alice, admin, login):
    r = client.post("/api/feedback", headers=alice, json={"product": "dft", "kind": "results", "rating": 4,
                                                          "message": "  NiO gap looks low  ",
                                                          "context": {"page": "/projects/x", "job_id": "j1", "secret": 1}})
    assert r.status_code == 201, r.text
    f = r.json()
    assert f["message"] == "NiO gap looks low" and f["context"] == {"page": "/projects/x", "job_id": "j1"}
    assert f["status"] == "new"
    assert [x["id"] for x in client.get("/api/feedback/mine", headers=alice).json()] == [f["id"]]
    bob = login("bob@example.org")
    assert client.get("/api/feedback/mine", headers=bob).json() == []
    for body, code in (({"kind": "nope", "message": "x"}, 422), ({"kind": "bug", "rating": 9, "message": "x"}, 422),
                       ({"kind": "bug", "message": "   "}, 422), ({"kind": "bug", "message": ""}, 422)):
        assert client.post("/api/feedback", headers=alice, json=body).status_code == code
    assert client.get("/api/admin/feedback", headers=alice).status_code == 403
    lst = client.get("/api/admin/feedback", headers=admin).json()
    assert lst["counts"] == {"new": 1, "read": 0, "done": 0}
    assert lst["items"][0]["user"]["email"] == "alice@example.org"
    assert client.get("/api/admin/feedback?product=skfitter", headers=admin).json()["items"] == []
    m = client.patch(f"/api/admin/feedback/{f['id']}", headers=admin, json={"status": "done", "note": "fixed in G-6"})
    assert m.status_code == 200 and m.json()["status"] == "done" and m.json()["note"] == "fixed in G-6"
    assert client.patch(f"/api/admin/feedback/{f['id']}", headers=admin, json={"status": "x"}).status_code == 422
    assert client.patch(f"/api/admin/feedback/{f['id']}", headers=alice, json={"status": "read"}).status_code == 403
    assert client.patch("/api/admin/feedback/999", headers=admin, json={"status": "read"}).status_code == 404
    assert client.get("/api/admin/feedback?status=done", headers=admin).json()["counts"]["done"] == 1


def test_twenty_a_day(client, alice):
    for i in range(20):
        assert client.post("/api/feedback", headers=alice, json={"kind": "idea", "message": f"idea {i}"}).status_code == 201
    r = client.post("/api/feedback", headers=alice, json={"kind": "idea", "message": "one more"})
    assert r.status_code == 429 and "20 messages today" in r.json()["detail"]
