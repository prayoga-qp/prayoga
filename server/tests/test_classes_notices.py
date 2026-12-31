# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A5c: sharing a copy of an illustrative project with a blocked person (refused until a grant; an older
invitation shown as hidden, not acceptable); a grant opens the person's own copies and copies shared with them, and
withdrawing it hides them again; notices lead to where one acts (link, invitation state); the grants a person made;
the submitted snapshot's header."""
import os

from test_classes_block import NEGF_EX, _join, world  # noqa: F401  (fixture)
from test_dft_examples import dft_examples  # noqa: F401  (fixture used by world)


def _notices(client, h):
    return client.get("/api/me/notifications", headers=h).json()


def test_sharing_a_copy_with_a_blocked_student_and_grants(client, world):  # noqa: F811
    hs, ids, copies, own, worlds, classes = world
    sam, tina, k = hs["sam"], hs["tina"], classes["tina"]
    haldane = client.post("/api/examples/dft-hbn/open", headers=tina).json()["id"]        # Tina's copy of hBN
    plain = client.post("/api/projects", headers=tina, json={"product": "dft", "name": "Plain"}).json()["id"]
    # an invitation made before the block: hidden once Sam is a student, Accept refused
    assert client.post(f"/api/projects/{plain}/members", headers=tina, json={"who": "sam@example.org"}).status_code == 201
    early = client.post(f"/api/projects/{haldane}/members", headers=tina, json={"who": "sam@example.org"})
    assert early.status_code == 201
    _join(client, hs, ids, k, "sam", "tina")
    inv = {i["project_id"]: i for i in client.get("/api/me/invitations", headers=sam).json()}
    assert inv[haldane]["hidden"] is True and inv[haldane]["hidden_reason"] == "hidden while you're a student in “Tina's class”"
    assert inv[plain]["hidden"] is False
    states = {n["ref"]: n.get("invitation") for n in _notices(client, sam) if n["kind"] == "invitation"}
    assert states == {haldane: "hidden", plain: "pending"}
    assert client.post(f"/api/me/invitations/{haldane}/accept", headers=sam).status_code == 403
    client.delete(f"/api/projects/{haldane}/members/{ids['sam']}", headers=tina)            # withdrawn
    # a new invitation is refused while he is blocked from that example; the message says what to do
    r = client.post(f"/api/projects/{haldane}/members", headers=tina, json={"who": "sam@example.org"})
    assert r.status_code == 409 and "student in an open class" in r.json()["detail"] and "grant" in r.json()["detail"]
    # a grant of the example: the invitation goes through, he accepts, the shared copy opens
    g = client.post(f"/api/classes/{k['id']}/grants", headers=tina,
                    json={"user_id": ids["sam"], "example_id": "dft-hbn", "reason": "his project"}).json()
    assert client.post(f"/api/projects/{haldane}/members", headers=tina, json={"who": "sam@example.org"}).status_code == 201
    assert client.post(f"/api/me/invitations/{haldane}/accept", headers=sam).status_code == 200
    assert client.get(f"/api/projects/{haldane}", headers=sam).status_code == 200
    states = {n["ref"]: n.get("invitation") for n in _notices(client, sam) if n["kind"] == "invitation"}
    assert states[haldane] == "done"
    # the grant's notice: what to do, and where
    note = next(n for n in _notices(client, sam) if n["kind"] == "grant")
    assert note["link"] == "/m/dft/examples/dft-hbn"
    assert note["body"].startswith("“hBN") and "is open to you again. Open it from Illustrative projects, or find " \
        "your copy under Projects." in note["body"]
    # withdrawn: the shared copy is hidden again
    client.delete(f"/api/grants/{g['id']}", headers=tina)
    assert client.get(f"/api/projects/{haldane}", headers=sam).status_code == 404


def test_a_grant_brings_back_his_own_copy_and_withdrawing_hides_it(client, world):  # noqa: F811
    """Sam opened Zigzag-Ribbon (NEGF) as his own project before joining (or hBN, if the NEGF example is absent)."""
    hs, ids, copies, own, worlds, classes = world
    sam, k = hs["sam"], classes["tina"]
    ex, name = ("negf-zigzag-ribbon", "negf") if os.path.isdir(NEGF_EX) else ("dft-hbn", "hbn")
    listed = lambda: {p["id"] for p in client.get("/api/projects", headers=sam).json()}  # noqa: E731
    assert copies[name] in listed()
    _join(client, hs, ids, k, "sam", "tina")
    assert copies[name] not in listed() and own in listed()
    g = client.post(f"/api/classes/{k['id']}/grants", headers=hs["tina"],
                    json={"user_id": ids["sam"], "example_id": ex, "reason": "thesis"}).json()
    assert copies[name] in listed()
    assert client.get(f"/api/projects/{copies[name]}", headers=sam).status_code == 200
    client.delete(f"/api/grants/{g['id']}", headers=hs["tina"])
    assert copies[name] not in listed()
    # the grants Tina made (her admin user page), in force first
    g2 = client.post(f"/api/classes/{k['id']}/grants", headers=hs["tina"],
                     json={"user_id": ids["sam"], "example_id": ex, "reason": "again"}).json()
    made = client.get(f"/api/admin/users/{ids['tina']}/grants-made", headers=hs["admin"]).json()
    assert [(m["id"], m["in_force"]) for m in made] == [(g2["id"], True), (g["id"], False)]
    assert made[1]["withdrawn_by"] == "Tina" and made[0]["user"] == "Sam" and made[0]["class_title"] == "Tina's class"
    assert client.get(f"/api/admin/users/{ids['tina']}/grants-made", headers=hs["tina"]).status_code == 403
    assert [x["in_force"] for x in client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).json()["grants"]] \
        == [True, False]


def test_notices_lead_to_where_one_acts(client, world):  # noqa: F811
    hs, ids, copies, own, worlds, classes = world
    k = classes["tina"]
    assert client.post("/api/classes/join", headers=hs["sue"], json={"code": k["join_code"]}).status_code == 201
    links = {n["link"] for n in _notices(client, hs["tina"])}
    assert f"/classes/{k['id']}?tab=people" in links
    client.post(f"/api/classes/{k['id']}/requests/{ids['sue']}/approve", headers=hs["tina"])
    assert _notices(client, hs["sue"])[0]["link"] == f"/classes/{k['id']}"
    tpl = client.post("/api/projects", headers=hs["tina"], json={"product": "dft", "name": "T"}).json()["id"]
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Bands", "template_project_id": tpl}).json()
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"due_at": "2027-01-20T10:00:00Z"})
    assert not any(n["link"] == f"/assignments/{a['id']}" for n in _notices(client, hs["sue"]))   # a draft: no notice
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"})
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"due_at": "2027-01-27T10:00:00Z"})
    n = _notices(client, hs["sue"])[0]
    assert n["title"] == "“Bands” has a new due date" and n["link"] == f"/assignments/{a['id']}"
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "closed"})
    n = _notices(client, hs["sue"])[0]
    assert n["title"] == "Illustrative projects are back" and n["link"] == "/"


def test_the_snapshot_header(client, world):  # noqa: F811
    hs, ids, copies, own, worlds, classes = world
    k = classes["tina"]
    _join(client, hs, ids, k, "sam", "tina")
    client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "tom@example.org"})
    tpl = client.post("/api/projects", headers=hs["tina"], json={"product": "dft", "name": "T"}).json()["id"]
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Bands", "template_project_id": tpl, "due_at": "2026-01-01T10:00:00Z"}).json()
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"})
    copy = client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).json()["id"]
    first = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": "v1"}).json()
    second = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": ""}).json()
    got = client.get(f"/api/projects/{first['project_id']}", headers=hs["tom"]).json()
    assert got["name"] == "Bands — Sam — submission 1"
    h = got["submission"]
    assert (h["student"], h["email"], h["n"], h["m"], h["late"], h["note"]) == ("Sam", "sam@example.org", 1, 2, True, "v1")
    assert h["due_at"].startswith("2026-01-01") and h["copy_id"] == copy and h["assignment_id"] == a["id"]
    assert [o["n"] for o in h["others"]] == [2] and h["others"][0]["project_id"] == second["project_id"]
    mine = client.get(f"/api/projects/{second['project_id']}", headers=hs["sam"]).json()["submission"]
    assert mine["mine"] and "email" not in mine and mine["title"] == "Bands — you — submission 2" and mine["n"] == 2
    z = client.get(f"/api/projects/{first['project_id']}/archive", headers=hs["tina"])
    assert z.status_code == 200 and 'filename="Bands_Sam_submission_1.zip"' in z.headers["content-disposition"]
