# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Course packages, G9b (migration 0026; api/packages.py): the libraries (site, group, a teacher's own) - who reads
and who adds; one per key and version; "Use in my class" makes drafts recording the package; a later version shows
as "vN available" without changing the copies; "Import and use in class"; marking guides go in and out of packages
and reach the teacher and TAs only; deleting a package keeps the assignments."""
import io
import zipfile

import yaml

from conftest import one_group

from prayoga_server import packages as PK


def pkg_bytes(version=1, key="nano", guide="about 6 eV", n=2):
    m = {"format": "prayoga-package", "format_version": 1, "key": key, "version": version,
         "title": f"Nano labs v{version}", "author": "A. Teacher", "licence": "All rights reserved",
         "assignments": [{"key": f"a{i}", "title": f"Lab {i}", "description": "Do it.",
                          "start": {"project": "projects/p"}, "questions": [
             {"text": f"Question of lab {i}", "kinds": ["text"], "marks": 2, "marking_guide": guide}]}
             for i in range(1, n + 1)]}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(PK.MANIFEST, yaml.safe_dump(m))
        z.writestr("projects/p/project.json", '{"product": "properties", "name": "Start", "settings": {}}')
    return out.getvalue()


def add(client, h, data, library="user", group_id=None):
    q = f"?library={library}" + (f"&group_id={group_id}" if group_id else "")
    return client.post(f"/api/packages{q}", headers=h, files={"file": ("p.prayoga-course", data, "application/zip")})


def world(client, login, admin):
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("tina", "dave", "tara", "sam", "gail")}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    g = one_group(client, admin)
    for n in ("gail",):
        client.post(f"/api/groups/{g}/members", headers=admin, json={"who": f"{n}@example.org"})
        client.patch(f"/api/groups/{g}/members/{ids[n]}", headers=admin, json={"group_admin": True})
    for t in ("tina", "dave"):
        client.patch(f"/api/admin/users/{ids[t]}", headers=admin, json={"teacher": True})
    k = client.post("/api/classes", headers=hs["tina"], json={"title": "Nano"}).json()
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "open"})
    client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "tara@example.org"})
    client.post("/api/classes/join", headers=hs["sam"], json={"code": k["join_code"]})
    client.post(f"/api/classes/{k['id']}/requests/{ids['sam']}/approve", headers=hs["tina"])
    hs["admin"] = admin
    return hs, ids, g, k["id"]


def test_libraries_who_reads_and_adds(client, login, admin):
    hs, ids, g, k = world(client, login, admin)
    tina, dave, sam, gail = hs["tina"], hs["dave"], hs["sam"], hs["gail"]
    assert add(client, sam, pkg_bytes()).status_code == 403                       # students keep no library
    one = pkg_bytes()
    mine = add(client, tina, one)
    assert mine.status_code == 201, mine.text
    assert mine.json()["assignments"][0] == {"key": "a1", "title": "Lab 1", "start": {"project": "projects/p"}, "questions": 1,
                                             "marks": 2.0}
    assert "marking_guide" not in mine.text and "Question of lab" not in mine.text    # lists: no question text
    assert add(client, tina, pkg_bytes()).status_code == 409                       # the same key and version
    assert add(client, tina, pkg_bytes(), "site").status_code == 403
    assert add(client, tina, pkg_bytes(), "group", g).status_code == 403
    assert add(client, gail, pkg_bytes(version=2), "group", g).status_code == 201
    site = add(client, admin, pkg_bytes(version=3), "site")
    assert site.status_code == 201
    bad = add(client, tina, b"not a zip")
    assert bad.status_code == 422 and bad.json()["problems"] == ["not a package (a zip file)"]
    # who reads what: Tina her own + group + site; Dave (teacher) group + site, not Tina's; Sam nothing
    def keys(h):
        return sorted((p["library"], p["version"]) for p in client.get("/api/packages", headers=h).json()["packages"])
    assert keys(tina) == [("group", 2), ("site", 3), ("user", 1)]
    assert keys(dave) == [("group", 2), ("site", 3)]
    assert keys(sam) == []
    libs = {(x["library"], x["can_add"]) for x in client.get("/api/packages", headers=gail).json()["libraries"]}
    assert ("group", True) in libs and ("site", False) in libs
    mid = mine.json()["id"]
    assert client.get(f"/api/packages/{mid}", headers=dave).status_code == 404
    assert client.get(f"/api/packages/{mid}/file", headers=tina).content == one
    assert client.delete(f"/api/packages/{site.json()['id']}", headers=tina).status_code == 403
    assert client.delete(f"/api/packages/{mid}", headers=dave).status_code == 404
    log = [a["action"] for a in client.get("/api/admin/audit?limit=100", headers=admin).json()]
    assert log.count("package.added") == 3 and "package.downloaded" in log


def test_use_in_class_versions_and_guides(client, login, admin):
    hs, ids, g, k = world(client, login, admin)
    tina, tara, sam, dave = hs["tina"], hs["tara"], hs["sam"], hs["dave"]
    v1 = add(client, admin, pkg_bytes(version=1), "site").json()["id"]
    assert client.post(f"/api/classes/{k}/packages/{v1}/use", headers=dave, json={}).status_code in (403, 404)
    assert client.post(f"/api/classes/{k}/packages/{v1}/use", headers=tina, json={"items": ["zz"]}).status_code == 422
    made = client.post(f"/api/classes/{k}/packages/{v1}/use", headers=tina, json={"items": ["a2"]})
    assert made.status_code == 201, made.text
    a = made.json()[0]
    assert (a["title"], a["status"], a["package"]["version"], a["package"]["newer"]) == ("Lab 2", "draft", 1, None)
    # the guide: the teacher and the TA see it, the student never (after the assignment opens)
    full = client.get(f"/api/assignments/{a['id']}", headers=tina).json()
    assert full["questions"][0]["marking_guide"] == "about 6 eV"
    assert client.patch(f"/api/assignments/{a['id']}", headers=tina, json={"status": "open"}).status_code == 200
    assert client.get(f"/api/assignments/{a['id']}/questions", headers=tara).json()[0]["marking_guide"] == "about 6 eV"
    for url in (f"/api/assignments/{a['id']}", f"/api/assignments/{a['id']}/questions", f"/api/classes/{k}"):
        r = client.get(url, headers=sam)
        assert r.status_code == 200 and "about 6 eV" not in r.text and "marking_guide" not in r.text, url
    # a guide changed by the teacher: no new version, no notice to students
    q = full["questions"][0]
    r = client.patch(f"/api/questions/{q['id']}", headers=tina, json={"marking_guide": "6.0 eV +- 0.5"})
    assert r.json()["version"] == q["version"] and r.json()["marking_guide"] == "6.0 eV +- 0.5"
    # v2 in the group's library: "v2 available"; the assignment itself unchanged
    gail = hs["gail"]
    add(client, gail, pkg_bytes(version=2, guide="new"), "group", g)
    a2 = client.get(f"/api/assignments/{a['id']}", headers=tina).json()
    assert a2["package"]["newer"]["version"] == 2 and a2["questions"][0]["marking_guide"] == "6.0 eV +- 0.5"
    assert "package" not in client.get(f"/api/assignments/{a['id']}", headers=sam).json()
    # the export carries the guide; deleting the package keeps the assignments
    with __import__("prayoga_server.db", fromlist=["x"]).session_factory()() as s:
        from prayoga_server.models import SchoolClass
        data, _ = PK.export_class(s, s.get(SchoolClass, k), key="x", version=1, title="x", author="x", licence="x")
    assert PK.read(data).manifest["assignments"][0]["questions"][0]["marking_guide"] == "6.0 eV +- 0.5"
    assert client.delete(f"/api/packages/{v1}", headers=admin).json() == {"ok": True}
    assert client.get(f"/api/assignments/{a['id']}", headers=tina).json()["package"]["newer"]["version"] == 2


def test_import_and_use_in_class(client, login, admin):
    hs, ids, g, k = world(client, login, admin)
    tina = hs["tina"]
    up = lambda data: client.post(f"/api/classes/{k}/packages/import", headers=tina,  # noqa: E731
                                  files={"file": ("p.prayoga-course", data, "application/zip")})
    one = pkg_bytes()
    r = up(one)
    assert r.status_code == 201 and [x["title"] for x in r.json()] == ["Lab 1", "Lab 2"]
    assert up(pkg_bytes(guide="other")).status_code == 409                          # another file, same version
    r = up(one)                                                                     # the same file: used again,
    assert r.status_code == 403 and "Projects" in r.json()["detail"]                # within the plan (Base: 3)
    mine = [p for p in client.get("/api/packages", headers=tina).json()["packages"] if p["library"] == "user"]
    assert len(mine) == 1
    assert client.post(f"/api/classes/{k}/packages/import", headers=hs["tara"],
                       files={"file": ("p", pkg_bytes(), "application/zip")}).status_code == 403


def test_add_on_the_command_line(client, login, admin, tmp_path):
    hs, ids, g, k = world(client, login, admin)
    path = tmp_path / "nano-v1.prayoga-course"
    path.write_bytes(pkg_bytes())
    assert PK.main(["add", str(path), "--library", "group", "--group", g, "--as", "gail@example.org"]) == 0
    assert PK.main(["add", str(path), "--library", "group", "--group", g, "--as", "gail@example.org"]) == 2
    assert [p["library"] for p in client.get("/api/packages", headers=hs["dave"]).json()["packages"]] == ["group"]


def test_export_from_the_browser(client, login, admin):
    """19 Dec: "Export as course package…" on a class - the CLI's output, downloaded and / or added to libraries the
    teacher may add to; the guide setting goes with it."""
    hs, ids, g, k = world(client, login, admin)
    tina, tara, gail = hs["tina"], hs["tara"], hs["gail"]
    v1 = add(client, admin, pkg_bytes(version=1), "site").json()["id"]
    made = client.post(f"/api/classes/{k}/packages/{v1}/use", headers=tina, json={"items": ["a1"]}).json()
    a = made[0]["id"]
    assert client.patch(f"/api/assignments/{a}", headers=tina, json={"guides_to_students": "sometimes"}).status_code == 422
    r = client.patch(f"/api/assignments/{a}", headers=tina, json={"guides_to_students": "released"})
    assert r.status_code == 200 and r.json()["guides_to_students"] == "released"
    body = {"key": "nano-2027", "version": 1, "title": "Nano 2027", "assignment_ids": [a]}
    assert client.post(f"/api/classes/{k}/packages/export", headers=tara, json={**body, "download": True}).status_code == 403
    assert client.post(f"/api/classes/{k}/packages/export", headers=tina, json=body).status_code == 422   # nowhere
    assert client.post(f"/api/classes/{k}/packages/export", headers=tina,
                       json={**body, "libraries": ["site"]}).status_code == 403
    assert client.post(f"/api/classes/{k}/packages/export", headers=tina,
                       json={**body, "key": "Bad Key", "download": True}).status_code == 422
    r = client.post(f"/api/classes/{k}/packages/export", headers=tina, json={**body, "download": True, "libraries": ["user"]})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    pkg = PK.read(r.content)
    item = pkg.manifest["assignments"][0]
    assert (pkg.manifest["author"], item["title"], item["marking_guides_to_students"]) == ("Tina", "Lab 1", "released")
    assert item["questions"][0]["marking_guide"] == "about 6 eV" and "projects/a1/project.json" in pkg.files
    with __import__("prayoga_server.db", fromlist=["x"]).session_factory()() as s:
        from prayoga_server.models import SchoolClass
        cli, _ = PK.export_class(s, s.get(SchoolClass, k), key="nano-2027", version=1, title="Nano 2027", author="Tina",
                                 licence="All rights reserved", assignment_ids=[a])
    assert cli == r.content                                                          # the same as the command line
    mine = [p for p in client.get("/api/packages", headers=tina).json()["packages"] if p["library"] == "user"]
    assert [(p["key"], p["version"]) for p in mine] == [("nano-2027", 1)]
    again = client.post(f"/api/classes/{k}/packages/export", headers=tina, json={**body, "libraries": ["user"]})
    assert again.status_code == 409
    # used again: the setting comes back
    back = client.post(f"/api/classes/{k}/packages/{mine[0]['id']}/use", headers=tina, json={}).json()
    assert back[0]["guides_to_students"] == "released"
    assert any(x["action"] == "package.exported" for x in client.get("/api/admin/audit?limit=100", headers=admin).json())


def test_a_later_version_in_the_same_group_library(client, login, admin):
    """Dry run 7.4 (19 Dec): v1 used from the group's library, v2 added to that library by its group admin - the
    assignment shows "v2 available" (to its teacher, also on the class page), and says which library it came from;
    another key, or the same version again elsewhere, shows nothing."""
    hs, ids, g, k = world(client, login, admin)
    tina, gail = hs["tina"], hs["gail"]
    v1 = add(client, gail, pkg_bytes(version=1, key="dry-run"), "group", g).json()["id"]
    a = client.post(f"/api/classes/{k}/packages/{v1}/use", headers=tina, json={"items": ["a1"]}).json()[0]
    assert a["package"]["newer"] is None and a["package"]["library"] == "IIT Bombay library"
    add(client, gail, pkg_bytes(version=1, key="other"), "group", g)               # another key: nothing
    add(client, tina, pkg_bytes(version=1, key="dry-run", guide="mine"), "user")    # the same version: nothing
    assert client.get(f"/api/assignments/{a['id']}", headers=tina).json()["package"]["newer"] is None
    assert add(client, gail, pkg_bytes(version=2, key="dry-run"), "group", g).status_code == 201
    pk = client.get(f"/api/assignments/{a['id']}", headers=tina).json()["package"]
    assert (pk["key"], pk["version"], pk["newer"]["version"], pk["newer"]["library"]) == ("dry-run", 1, 2, "group")
    card = next(x for x in client.get(f"/api/classes/{k}", headers=tina).json()["assignments"] if x["id"] == a["id"])
    assert card["package"]["newer"]["version"] == 2
