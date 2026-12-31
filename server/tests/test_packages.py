# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Course packages, G9a (prayoga_server.packages): the manifest's checks; reading refuses paths outside the package,
links, a missing manifest and starting files above the site's limit; a class's assignments go out and come back as
drafts of another class - questions, marks, marking guides, the starting project's set-up and files, its ids moved to
the new files and nothing pointing at anyone else's things; the same class gives the same bytes; an illustrative
project as the start; the command line."""
import io
import json
import zipfile

import pytest

from conftest import one_group, upload
from test_dft_examples import dft_examples  # noqa: F401  (fixture)

from prayoga_server import packages as PK


def manifest(**over):
    m = {"format": "prayoga-package", "format_version": 1, "key": "nano", "version": 1, "title": "Nano labs",
         "author": "A. Teacher", "licence": "All rights reserved",
         "assignments": [{"key": "a1", "title": "Bands", "questions": [
             {"text": "What is the gap?", "kinds": ["number", "text"], "marks": 5, "marking_guide": "about 6 eV"}]}]}
    m.update(over)
    return m


def zipped(entries: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return out.getvalue()


def test_manifest_checks():
    assert PK.validate_manifest(manifest()) == []
    bad = manifest(format_version=2, key="Nano labs", version=0, licence="", extra=1)
    bad["assignments"] = [{"key": "a1", "title": "x", "questions": [{"text": "", "kinds": ["essay"], "marks": -1}]},
                          {"key": "a1", "title": "y", "start": {"example": "x", "project": "projects/y"}}]
    p = PK.validate_manifest(bad)
    for want in ("format_version: 1", "key: a-z", "version: a whole number", "licence: required", "extra: not part",
                 "questions[0].text: required", "questions[0].kinds", "questions[0].marks", "assignments[1].key: a1 twice",
                 "assignments[1].start: either"):
        assert any(want in x for x in p), (want, p)
    assert PK.validate_manifest([]) and PK.validate_manifest(manifest(assignments=[]))


def test_reading_refuses_what_it_should(env):
    good = PK.write(PK.Package(manifest()))
    assert PK.read(good).manifest["assignments"][0]["questions"][0]["marking_guide"] == "about 6 eV"
    import yaml
    y = yaml.safe_dump(manifest())
    for entries, want in (({"x.txt": "1"}, "is missing"), ({PK.MANIFEST: y, "../evil": "1"}, "not a plain path"),
                          ({PK.MANIFEST: y, "/abs": "1"}, "not a plain path"), ({PK.MANIFEST: "a: [1"}, "not YAML")):
        with pytest.raises(PK.PackageError) as e:
            PK.read(zipped(entries))
        assert any(want in x for x in e.value.problems), e.value.problems
    with pytest.raises(PK.PackageError, match="not a package"):
        PK.read(b"hello")
    # a starting project: project.json there, files as files/<id>/<name>, at most the limit
    m = manifest()
    m["assignments"][0]["start"] = {"project": "projects/a1"}
    pj = json.dumps({"product": "properties", "name": "x", "settings": {}})
    fid = "0" * 32
    with pytest.raises(PK.PackageError, match="project.json is not in the package"):
        PK.read(zipped({PK.MANIFEST: yaml.safe_dump(m)}))
    data = zipped({PK.MANIFEST: yaml.safe_dump(m), "projects/a1/project.json": pj,
                   f"projects/a1/files/{fid}/big.bin": b"x" * 300_000})
    assert PK.read(data, limit_mb=1).files
    with pytest.raises(PK.PackageError, match="above this site's limit of 0.1 MB"):
        PK.read(data, limit_mb=0.1)
    env(PRAYOGA_PACKAGE_MAX_MB="0.1")
    with pytest.raises(PK.PackageError, match="limit of 0.1 MB"):
        PK.read(data)
    bad = zipped({PK.MANIFEST: yaml.safe_dump(m), "projects/a1/project.json": json.dumps({"product": "nope"})})
    with pytest.raises(PK.PackageError, match="product"):
        PK.read(bad)


@pytest.fixture
def two_classes(client, login, admin):
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("tina", "dave", "eve")}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    one_group(client, admin)
    for t in ("tina", "dave"):
        client.patch(f"/api/admin/users/{ids[t]}", headers=admin, json={"teacher": True})
    k1 = client.post("/api/classes", headers=hs["tina"], json={"title": "Nano 2026"}).json()["id"]
    k2 = client.post("/api/classes", headers=hs["dave"], json={"title": "Nano 2027"}).json()["id"]
    hs["admin"] = admin
    return hs, ids, k1, k2


def _session():
    from prayoga_server.db import session_factory
    return session_factory()()


def test_class_out_and_back(client, two_classes):
    from prayoga_server.models import Assignment, AssignmentQuestion, Project, SchoolClass, StoredFile, User
    from prayoga_server.storage import get_storage
    hs, ids, k1, k2 = two_classes
    tina, dave, eve = hs["tina"], hs["dave"], hs["eve"]
    # Tina's template: a file, and a set-up naming it, the project itself, and Eve's file (not hers to hand on)
    p = client.post("/api/projects", headers=tina, json={"product": "properties", "name": "Graphene"}).json()["id"]
    f = upload(client, tina, p, name="model.json", data=b'{"hoppings": [1, 2]}').json()["id"]
    pe = client.post("/api/projects", headers=eve, json={"product": "properties", "name": "Eve's"}).json()["id"]
    fe = upload(client, eve, pe, name="secret.json", data=b"{}").json()["id"]
    with _session() as s:
        s.get(Project, p).settings = {"properties": {"model_file": f, "self": p, "other": fe, "list": [f, fe]}}
        s.commit()
    a = client.post(f"/api/classes/{k1}/assignments", headers=tina,
                    json={"title": "Bands", "description": "Find the **gap**.", "template_project_id": p}).json()
    for body in ({"text": "The gap?", "kinds": ["number"], "marks": 4, "require_frozen": True},
                 {"text": "Why?", "kinds": ["text"]}):
        client.post(f"/api/assignments/{a['id']}/questions", headers=tina, json=body)
    meta = dict(key="nano", version=2, title="Nano labs", author="Tina", licence="All rights reserved")
    with _session() as s:
        data, rep = PK.export_class(s, s.get(SchoolClass, k1), **meta)
        again, _ = PK.export_class(s, s.get(SchoolClass, k1), **meta)
    assert data == again                                                  # the same class, the same bytes
    assert (rep["assignments"], rep["questions"], rep["projects"], rep["files"]) == (1, 2, 1, 1)
    assert any("other" in d for d in rep["dropped"])
    pkg = PK.read(data)
    m = pkg.manifest
    assert (m["key"], m["version"], m["assignments"][0]["start"]) == ("nano", 2, {"project": "projects/a1"})
    assert m["assignments"][0]["questions"] == [{"text": "The gap?", "kinds": ["number"], "marks": 4,
                                                 "require_frozen": True}, {"text": "Why?", "kinds": ["text"]}]
    pj = json.loads(pkg.files["projects/a1/project.json"])
    assert pj["settings"]["properties"] == {"model_file": f, "self": "@project", "list": [f]}    # Eve's file: out
    assert pkg.files[f"projects/a1/files/{f}/model.json"] == b'{"hoppings": [1, 2]}'
    # into Dave's class: drafts, his own new template with a new file and the ids moved
    with _session() as s:
        made = PK.import_into_class(s, s.get(User, ids["dave"]), s.get(SchoolClass, k2), pkg)
        s.commit()
        aid = made[0].id
    with _session() as s:
        row = s.get(Assignment, aid)
        assert (row.class_id, row.status, row.title, row.description) == (k2, "draft", "Bands", "Find the **gap**.")
        tpl = s.get(Project, row.template_project_id)
        assert tpl.owner_id == ids["dave"] and tpl.id != p
        nf = s.query(StoredFile).filter(StoredFile.project_id == tpl.id).one()
        assert nf.id != f and get_storage().get_bytes(nf.key) == b'{"hoppings": [1, 2]}'
        assert tpl.settings == {"properties": {"model_file": nf.id, "self": tpl.id, "list": [nf.id]}}
        qs = s.query(AssignmentQuestion).filter(AssignmentQuestion.assignment_id == aid) \
            .order_by(AssignmentQuestion.position).all()
        assert [(q.text, q.kinds, q.marks, q.require_frozen) for q in qs] == [
            ("The gap?", ["number"], 4, True), ("Why?", ["text"], None, False)]
    assert client.get(f"/api/assignments/{aid}", headers=dave).status_code == 200
    log = [x for x in client.get("/api/admin/audit?limit=50", headers=hs["admin"]).json()
           if x["action"] == "assignment.imported"]
    assert log[0]["detail"]["package"] == "nano" and log[0]["detail"]["version"] == 2
    # the limit: export refuses a starting project above it
    with _session() as s:
        with pytest.raises(PK.PackageError, match="above the limit of 1e-05 MB"):
            PK.export_class(s, s.get(SchoolClass, k1), limit_mb=0.00001, **meta)


def test_a_package_cannot_reach_other_peoples_files(client, two_classes):
    """A hand-made package naming someone else's file in its set-up: the id is taken out on import."""
    import yaml
    from prayoga_server.models import Assignment, Project, SchoolClass, User
    hs, ids, k1, k2 = two_classes
    pe = client.post("/api/projects", headers=hs["eve"], json={"product": "properties", "name": "Eve's"}).json()["id"]
    fe = upload(client, hs["eve"], pe, name="secret.json", data=b"{}").json()["id"]
    m = manifest()
    m["assignments"][0]["start"] = {"project": "projects/x"}
    data = zipped({PK.MANIFEST: yaml.safe_dump(m), "projects/x/project.json": json.dumps(
        {"product": "properties", "name": "x", "settings": {"properties": {"model_file": fe, "keep": "text"}}})})
    with _session() as s:
        made = PK.import_into_class(s, s.get(User, ids["dave"]), s.get(SchoolClass, k2), PK.read(data))
        s.commit()
        tpl = s.get(Project, s.get(Assignment, made[0].id).template_project_id)
        assert tpl.settings == {"properties": {"keep": "text"}}


def test_illustrative_start_and_the_command_line(client, two_classes, dft_examples, tmp_path):  # noqa: F811
    import yaml
    from prayoga_server.models import Assignment, Project
    hs, ids, k1, k2 = two_classes
    m = manifest()
    m["assignments"][0]["start"] = {"example": "dft-hbn"}
    path = tmp_path / "nano-v1.prayoga-course"
    path.write_bytes(zipped({PK.MANIFEST: yaml.safe_dump(m)}))
    assert PK.main(["validate", str(path)]) == 0
    assert PK.main(["import", str(path), "--class", k2]) == 0
    with _session() as s:
        row = s.query(Assignment).filter(Assignment.class_id == k2).one()
        tpl = s.get(Project, row.template_project_id)
        assert tpl.owner_id == ids["dave"] and tpl.product == "dft" and tpl.example_id is None
    out = tmp_path / "out.prayoga-course"
    assert PK.main(["export", "--class", k2, "--key", "nano", "--title", "Nano", "--author", "Dave",
                    "--licence", "CC-BY-4.0", "-o", str(out)]) == 0
    assert PK.read(out.read_bytes()).manifest["assignments"][0]["questions"][0]["text"] == "What is the gap?"
    assert PK.main(["import", str(path), "--class", "nope"]) == 2
    bad = tmp_path / "bad.prayoga-course"
    bad.write_bytes(b"zzz")
    assert PK.main(["validate", str(bad)]) == 2
