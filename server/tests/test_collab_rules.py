# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Collaboration C3: whose plan and storage a shared project uses, and two editors saving the same set-up.

- Storage: files in a project count against its owner (an editor's upload, the results of an editor's job); the
  number of files and the total follow the owner's plan, the size of one upload the uploader's; a hand-over moves it.
- Jobs: count against whoever started them (jobs today, CPU hours).
- The saved set-up: a save made on an older settings_version gets 409 naming who changed it; without a version it is
  saved as before. (Stored keys: test_dft_databases; cancel: test_access_routes.)"""
import json

import pytest

from conftest import upload


@pytest.fixture
def shared(client, login, admin):
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("alice", "bob")}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    pid = client.post("/api/projects", headers=hs["alice"], json={"product": "properties", "name": "MoS2"}).json()["id"]
    client.post(f"/api/projects/{pid}/members", headers=hs["alice"], json={"who": "bob@example.org", "role": "editor"})
    assert client.post(f"/api/me/invitations/{pid}/accept", headers=hs["bob"]).status_code == 200
    return hs, ids, pid


def _use(client, h):
    return client.get("/api/me", headers=h).json()["usage"]


def test_storage_counts_for_the_project_owner(client, shared, admin):
    from prayoga_tb import textbook
    hs, ids, pid = shared
    a0, b0 = _use(client, hs["alice"]), _use(client, hs["bob"])
    model = upload(client, hs["bob"], pid, name="mos2_model.json",
                   data=json.dumps(textbook.mos2_three_band().to_dict()).encode()).json()["id"]
    a1, b1 = _use(client, hs["alice"]), _use(client, hs["bob"])
    assert a1["files"] == a0["files"] + 1 and a1["storage_mb"] > a0["storage_mb"]
    assert b1["files"] == b0["files"] and b1["storage_mb"] == b0["storage_mb"]
    job = client.post("/api/jobs", headers=hs["bob"], json={"kind": "properties.electronic", "project_id": pid,
                      "params": {"model_file": model, "calculations": [{"calculator": "electronic.bands"}]}}).json()
    assert job["status"] == "succeeded"
    a2, b2 = _use(client, hs["alice"]), _use(client, hs["bob"])
    assert a2["files"] > a1["files"] and b2["files"] == b1["files"]                 # the job's results: Alice's
    assert b2["jobs_today"] == b1["jobs_today"] + 1 and a2["jobs_today"] == a1["jobs_today"]   # the job: Bob's
    # the owner's plan decides the total: Alice's storage is full, Bob's upload into her project is refused
    client.patch(f"/api/admin/users/{ids['alice']}", headers=admin, json={"set_overrides": {"storage.max_total_mb": 1}})
    r = client.post(f"/api/projects/{pid}/files", headers=hs["bob"], json={"name": "x.json", "size": 1_100_000})
    assert r.status_code == 403 and "project owner's (Alice) storage" in r.json()["detail"]
    bob_own = client.post("/api/projects", headers=hs["bob"], json={"product": "properties", "name": "mine"}).json()["id"]
    assert client.post(f"/api/projects/{bob_own}/files", headers=hs["bob"], json={"name": "x.json", "size": 1_100_000}).status_code == 201
    # a hand-over moves the project's storage
    client.post(f"/api/projects/{pid}/transfer", headers=hs["alice"], json={"user_id": ids["bob"]})
    a3, b3 = _use(client, hs["alice"]), _use(client, hs["bob"])
    assert a3["files"] == a0["files"] and b3["files"] >= a2["files"] - a0["files"]


def test_two_editors_saving_the_set_up(client, shared):
    hs, ids, pid = shared
    url = f"/api/projects/{pid}"
    v = client.get(url, headers=hs["bob"]).json()["settings_version"]
    assert v == 1
    r = client.patch(url, headers=hs["alice"], json={"settings": {"properties": {"x": 1}}, "settings_version": v})
    assert r.status_code == 200 and r.json()["settings_version"] == 2
    r = client.patch(url, headers=hs["bob"], json={"settings": {"properties": {"x": 2}}, "settings_version": v})
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["changed_by"] == "Alice" and d["settings_version"] == 2 and "changed by Alice" in d["message"]
    assert client.get(url, headers=hs["bob"]).json()["settings"]["properties"] == {"x": 1}    # not overwritten
    r = client.patch(url, headers=hs["bob"], json={"settings": {"properties": {"x": 2}}, "settings_version": 2})
    assert r.status_code == 200 and r.json()["settings_version"] == 3
    r = client.patch(url, headers=hs["bob"], json={"settings": {"properties": {"x": 3}}, "settings_version": 2})
    assert r.status_code == 409 and "you (in another window)" in r.json()["detail"]["message"]
    r = client.patch(url, headers=hs["alice"], json={"settings": {"properties": {"x": 4}}})       # no version: saved
    assert r.status_code == 200 and r.json()["settings_version"] == 4
    assert client.patch(url, headers=hs["alice"], json={"name": "renamed"}).json()["settings_version"] == 4


def test_retention_follows_the_project_owners_plan(client, shared, admin):
    import datetime
    hs, ids, pid = shared
    client.patch(f"/api/admin/users/{ids['alice']}", headers=admin, json={"set_overrides": {"storage.input_retention_days": 2}})
    client.patch(f"/api/admin/users/{ids['bob']}", headers=admin, json={"set_overrides": {"storage.input_retention_days": 300}})
    f = upload(client, hs["bob"], pid, name="b.json", data=b"{}").json()
    for h in (hs["alice"], hs["bob"]):
        info = client.get(f"/api/files/{f['id']}", headers=h).json()
        days = (datetime.datetime.fromisoformat(info["expires_at"].rstrip("Z"))
                - datetime.datetime.fromisoformat(info["created_at"].rstrip("Z"))).days
        assert days == 2, info
    # the clean-up deletes it by the owner's plan
    from prayoga_server import cleanup
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile
    report = cleanup.run_cleanup(now=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
                                 + datetime.timedelta(days=3))     # naive UTC, as the database keeps it
    assert report["deleted_files"] >= 1
    with session_factory()() as s:
        assert s.get(StoredFile, f["id"]) is None
