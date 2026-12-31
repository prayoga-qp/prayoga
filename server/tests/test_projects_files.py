# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
import io
import zipfile

from conftest import upload


def new_project(client, h, name="P1", product="demo"):
    r = client.post("/api/projects", headers=h, json={"product": product, "name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_project_crud(client, alice):
    pid = new_project(client, alice, "Graphene")
    assert [p["name"] for p in client.get("/api/projects", headers=alice).json()] == ["Graphene"]
    r = client.patch(f"/api/projects/{pid}", headers=alice, json={"name": "Graphene 2", "settings": {"a": 1}})
    assert r.json()["name"] == "Graphene 2" and r.json()["settings"] == {"a": 1}
    assert client.post("/api/projects", headers=alice, json={"product": "nope", "name": "x"}).status_code == 422
    assert client.delete(f"/api/projects/{pid}", headers=alice).json()["ok"] is True
    assert client.get("/api/projects", headers=alice).json() == []


def test_project_limit(client, alice):
    for i in range(3):                                            # Base plan: 3 projects
        new_project(client, alice, f"P{i}")
    r = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "P4"})
    assert r.status_code == 403
    assert r.json()["limit"] == "storage.max_projects" and r.json()["allowed"] == 3


def test_projects_are_private(client, alice, login):
    pid = new_project(client, alice)
    bob = login("bob@example.org")
    assert client.get(f"/api/projects/{pid}", headers=bob).status_code == 404
    assert client.delete(f"/api/projects/{pid}", headers=bob).status_code == 404
    assert client.post(f"/api/projects/{pid}/files", headers=bob, json={"name": "a", "size": 1}).status_code == 404


def test_upload_download_and_delete(client, alice):
    pid = new_project(client, alice)
    data = b"<modeling>" + b"0" * 5000 + b"</modeling>"
    f = upload(client, alice, pid, "vasprun.xml", data)
    assert f.status_code == 200, f.text
    f = f.json()
    assert f["status"] == "ready" and f["size"] == len(data) and f["expires_at"]
    got = client.get(f"/api/files/{f['id']}/download", headers=alice)
    assert got.status_code == 200 and got.content == data
    assert "vasprun.xml" in got.headers["content-disposition"]
    me = client.get("/api/me", headers=alice).json()
    assert me["usage"]["files"] == 1 and me["usage"]["storage_mb"] > 0
    proj = client.get(f"/api/projects/{pid}", headers=alice).json()
    assert [x["name"] for x in proj["files"]] == ["vasprun.xml"]
    assert client.delete(f"/api/files/{f['id']}", headers=alice).json()["ok"]
    assert client.get("/api/me", headers=alice).json()["usage"]["files"] == 0


def test_upload_larger_than_declared_is_refused(client, alice):
    pid = new_project(client, alice)
    r = upload(client, alice, pid, "a.bin", b"y" * 2000, declared=1000)
    assert r.status_code == 413
    # the reserved file stays pending; completing it without data fails
    files = client.get(f"/api/projects/{pid}", headers=alice).json()["files"]
    assert files[0]["status"] == "pending"
    assert client.post(f"/api/files/{files[0]['id']}/complete", headers=alice).status_code == 409


def test_upload_links_are_signed(client, alice):
    pid = new_project(client, alice)
    r = client.post(f"/api/projects/{pid}/files", headers=alice, json={"name": "a", "size": 10})
    url = r.json()["upload"]["url"].replace("http://testserver", "")
    assert client.put(url[:-3] + "abc", content=b"0123456789").status_code == 403


def test_upload_size_limits(client, alice, admin):
    pid = new_project(client, alice)
    r = client.post(f"/api/projects/{pid}/files", headers=alice, json={"name": "big", "size": 201 * 1024 * 1024})
    assert r.status_code == 403 and r.json()["limit"] == "storage.max_upload_mb"
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin,
                 json={"set_overrides": {"storage.max_files": 2, "storage.max_total_mb": 1}})
    assert upload(client, alice, pid, "a", b"1" * 400_000).status_code == 200
    r = upload(client, alice, pid, "b", b"1" * 700_000)
    assert r.status_code == 403 and r.json()["limit"] == "storage.max_total_mb"
    assert upload(client, alice, pid, "b", b"1" * 1000).status_code == 200
    r = upload(client, alice, pid, "c", b"1")
    assert r.status_code == 403 and r.json()["limit"] == "storage.max_files"


def test_archive_contains_files(client, alice):
    pid = new_project(client, alice, "My project")
    upload(client, alice, pid, "KPOINTS", b"k-path")
    upload(client, alice, pid, "vasprun.xml", b"<xml/>")
    r = client.get(f"/api/projects/{pid}/archive", headers=alice)
    assert r.status_code == 200 and "My_project.zip" in r.headers["content-disposition"]
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(zf.namelist()) == ["inputs/KPOINTS", "inputs/vasprun.xml"]
    assert zf.read("inputs/KPOINTS") == b"k-path"


def test_delete_project_removes_stored_files(client, alice, env):
    import os
    from prayoga_server.config import get_settings
    pid = new_project(client, alice)
    upload(client, alice, pid, "a.txt", b"hello")
    root = get_settings().storage_dir
    count = lambda: sum(len(fs) for _, _, fs in os.walk(root))   # noqa: E731
    assert count() == 1
    listed = {p["id"]: p for p in client.get("/api/projects", headers=alice).json()}
    assert listed[pid]["file_count"] == 1                      # shown in the Projects page's delete confirmation
    assert client.delete(f"/api/projects/{pid}", headers=alice).json()["deleted_files"] == 1
    assert pid not in {p["id"] for p in client.get("/api/projects", headers=alice).json()}
    assert count() == 0
