# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Assignments A2: a copy of a project, for every product (prayoga_server.copying).

Alice's projects of the route walk (an SKFitter project with its DFT data read, a model and a fit; a Properties
project with a model, a calculation and a recipe run; the DFT illustrative project with its hBN run; an imported
Wannier run) and an NEGF illustrative project are copied for Bob:

- a starting copy (an assignment's hand-out): the inputs only, set-up ids moved to the copies, nothing pointing
  at Alice's things, the bytes the same, Alice's project untouched, Bob's storage counting it;
- a snapshot (a submission): every ready file and finished job, results and result files pointing at the copies,
  read-only, not counting against Bob's plan and kept by the clean-up;
- neither is a copy of an illustrative project, even when the source is one (no example records, no example_id);
- a copy whose storage fails half-way leaves no stored objects behind."""
import datetime
import os

import pytest

from test_access_routes import alice_world, SK_DATA  # noqa: F401  (fixture)
from test_dft_examples import dft_examples  # noqa: F401  (fixture)

NEGF_EX = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "examples",
                       "negf", "negf-zigzag-ribbon")


@pytest.fixture
def sources(client, alice_world, tmp_path):
    """{name: Alice's project id}; the SKFitter project's set-up holds its files and runs as the web keeps them."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project
    h, worlds = alice_world
    sk, pr, dft, wan = worlds[0], worlds[1], worlds[3], worlds[5]
    with session_factory()() as s:
        p = s.get(Project, sk["project"])
        p.settings = {"skfitter": {"code": "vasp", "files": {"vasprun": sk["file"], "kpoints": worlds[4]["file"]},
                                   "dft_job": sk["job"], "model_job": sk["model_job"], "fit_job": sk["fit"],
                                   "seed": "graphene", "history": [sk["fit"]]}}
        s.get(Project, pr["project"]).settings = {"properties": {"model_file": pr["file"], "last_job": pr["job"]}}
        s.commit()
    out = {"skfitter": sk["project"], "properties": pr["project"], "dft": dft["project"], "wannier": wan["project"]}
    if os.path.isdir(NEGF_EX):                     # next to the route walk's DFT example (dft_examples)
        import shutil
        from prayoga_server import examples as EX
        shutil.copytree(NEGF_EX, tmp_path / "examples" / "negf" / "negf-zigzag-ribbon")
        EX._load.cache_clear()
        r = client.post("/api/examples/negf-zigzag-ribbon/open", headers=h)
        assert r.status_code == 200, r.text
        out["negf"] = r.json()["id"]
    return h, out


def _bob(client, login):
    h = login("bob@example.org", "Bob")
    client.get("/api/me", headers=h)
    return h


def _copy(pid, with_results, frozen=False):
    from prayoga_server import copying as C
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project, User
    with session_factory()() as s:
        bob = s.query(User).filter_by(email="bob@example.org").one()
        p, report = C.copy_project(s, s.get(Project, pid), bob, with_results=with_results, frozen=frozen,
                                   assignment_id="a" * 32 if frozen else None)
        s.commit()
        return p.id, report


def _example_id(pid):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project
    with session_factory()() as s:
        return s.get(Project, pid).example_id


def _contents(pid):
    """(settings, {ready file id: (name, kind, size, job id)}, {job id: job}) of a project."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project, StoredFile
    with session_factory()() as s:
        p = s.get(Project, pid)
        files = {f.id: (f.name, f.kind, f.size, f.job_id) for f in s.query(StoredFile).filter_by(project_id=pid, status="ready")}
        jobs = {j.id: (j.kind, j.status, j.params, j.result) for j in s.query(Job).filter_by(project_id=pid)}
        return dict(p.settings or {}), files, jobs


def _outside(value, inside: set) -> set:
    """The ids in ``value`` of files, jobs or projects that exist but are not in ``inside``."""
    from prayoga_server import copying as C
    from prayoga_server.db import session_factory
    found: set = set()
    C._ids_in(value, found)
    with session_factory()() as s:
        return set(C._known_ids(s, found - inside))


def test_starting_copies_of_every_product(client, login, sources):
    from prayoga_server.models import example_of
    h, src = sources
    assert _example_id(src["dft"]) == "dft-hbn" and _example_id(src["skfitter"]) is None
    if "negf" in src:
        assert _example_id(src["negf"]) == "negf-zigzag-ribbon"
    bob = _bob(client, login)
    for product, pid in src.items():
        before = _contents(pid)
        cid, report = _copy(pid, with_results=False)
        settings, files, jobs = _contents(cid)
        _, src_files, _ = before
        inputs = {k: v for k, v in src_files.items() if v[1] in ("input", "copy")}
        assert sorted((n, k, z) for n, k, z, _ in files.values()) == sorted((n, k, z) for n, k, z, _ in inputs.values()), product
        assert not jobs and report.jobs == 0 and report.files == len(inputs), product
        assert all(j is None for *_, j in files.values()), product
        assert not _outside(settings, set(files) | {cid}), (product, settings)
        assert "example" not in settings and example_of(settings) is None and _example_id(cid) is None, product
        assert _contents(pid) == before, product                    # the source is untouched
        # the inputs the set-up named are the copies, with the same names
        if product == "skfitter":
            mem = settings["skfitter"]
            assert {r: files[i][0] for r, i in mem["files"].items()} == {"vasprun": "vasprun.xml", "kpoints": "KPOINTS"}
            assert not {"dft_job", "model_job", "fit_job"} & set(mem) and mem["history"] == []
            assert {d["kind"] for d in report.as_dict()["dropped"]} == {"job"}
        if product == "properties":
            assert files[settings["properties"]["model_file"]][0] == "mos2_model.json"
        if product == "negf":
            assert files[settings["negf"]["model_file"]][0] == "graphene_pz_model.json"
        # Bob opens and downloads the copy; the bytes are Alice's
        r = client.get(f"/api/projects/{cid}", headers=bob)
        assert r.status_code == 200 and r.json()["my_role"] == "owner", product
        by_name = {f["name"]: f["id"] for f in client.get(f"/api/projects/{pid}", headers=h).json()["files"]
                   if f["kind"] in ("input", "copy")}
        for fid, (name, *_rest) in files.items():
            mine = client.get(f"/api/files/{fid}/download", headers=bob)
            theirs = client.get(f"/api/files/{by_name[name]}/download", headers=h)
            assert mine.status_code == 200 and mine.content == theirs.content, (product, name)
        assert client.get(f"/api/projects/{pid}", headers=bob).status_code == 404     # still Alice's alone


def test_snapshots_carry_results_and_are_read_only(client, login, sources):
    from prayoga_server.models import ACTIVE_JOB_STATUSES, example_of
    h, src = sources
    bob = _bob(client, login)
    for product, pid in src.items():
        _, src_files, src_jobs = _contents(pid)
        sid, report = _copy(pid, with_results=True, frozen=True)
        settings, files, jobs = _contents(sid)
        finished = {k: v for k, v in src_jobs.items() if v[1] not in ACTIVE_JOB_STATUSES}
        assert len(jobs) == len(finished) == report.jobs and len(files) == len(src_files) == report.files, product
        assert sorted(v[:2] for v in jobs.values()) == sorted(v[:2] for v in finished.values()), product
        inside = set(files) | set(jobs) | {sid}
        assert all(j is None or j in jobs for *_, j in files.values()), product
        for kind, status, params, result in jobs.values():           # a job's results point at the snapshot's files
            assert not (_outside(params, inside) & (set(src_files) | set(src_jobs))), (product, kind)
            assert not (_outside(result, inside) & (set(src_files) | set(src_jobs))), (product, kind)
        if product == "skfitter":
            mem = settings["skfitter"]
            assert mem["fit_job"] in jobs and jobs[mem["fit_job"]][0] == "skfitter.fit" and mem["history"] == [mem["fit_job"]]
        assert example_of(settings) is None and _example_id(sid) is None, product
        got = client.get(f"/api/projects/{sid}", headers=bob).json()
        assert got["frozen_at"] and got["assignment_id"] == "a" * 32 and not got["can"]["run"], product
        assert all("expires_at" not in f for f in got["files"]), product
        r = client.post("/api/jobs", headers=bob, json={"kind": "demo.compute", "project_id": sid, "params": {}})
        assert r.status_code == 403 and "snapshot" in r.json()["detail"], (product, r.text)
        assert client.patch(f"/api/projects/{sid}", headers=bob, json={"name": "x"}).status_code == 403
        assert client.delete(f"/api/projects/{sid}", headers=bob).status_code == 403


def test_quotas_and_clean_up(client, login, sources):
    """A starting copy counts against Bob's storage and projects; a snapshot does not, and the nightly clean-up
    keeps its files after the retention while the starting copy's go."""
    from prayoga_server.cleanup import run_cleanup
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile
    _, src = sources
    bob = _bob(client, login)
    use0 = client.get("/api/me", headers=bob).json()["usage"]
    cid, rc = _copy(src["skfitter"], with_results=False)
    use1 = client.get("/api/me", headers=bob).json()["usage"]
    assert use1["projects"] == use0["projects"] + 1 and use1["files"] == use0["files"] + rc.files
    sid, rs = _copy(src["skfitter"], with_results=True, frozen=True)
    use2 = client.get("/api/me", headers=bob).json()["usage"]
    assert rs.files > rc.files and rs.jobs                       # the snapshot counts only as a project Bob owns
    assert use2 == {**use1, "projects_owned": use1["projects_owned"] + 1}
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)        # naive UTC, as in the database
    run_cleanup(now=now + datetime.timedelta(days=4000), notify=lambda *a, **k: True)
    with session_factory()() as s:
        assert s.query(StoredFile).filter_by(project_id=cid).count() == 0
        assert s.query(StoredFile).filter_by(project_id=sid).count() == rs.files


def test_example_records_are_taken_out():
    from prayoga_server.copying import without_example_records
    from prayoga_server.models import example_of
    st = {"example": "dft-si", "continued_from": "materials-mos2", "x": 1,
          "negf": {"from_example": {"id": "negf-a", "try": "w6"}, "device": {"length": 4}}}
    out = without_example_records(st)
    assert out == {"x": 1, "negf": {"device": {"length": 4}}} and example_of(out) is None
    assert st["negf"]["from_example"]["id"] == "negf-a"                     # the source is not changed


def test_a_failed_copy_leaves_no_objects(client, login, sources):
    from prayoga_server import copying as C
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project, User
    from prayoga_server.storage import get_storage
    _, src = sources
    _bob(client, login)
    real = get_storage()
    written = []

    class Failing:
        def __getattr__(self, name):
            return getattr(real, name)

        def put_file(self, key, path, content_type="application/octet-stream"):
            if written:
                raise OSError("disk full")
            written.append(key)
            real.put_file(key, path, content_type)

    with session_factory()() as s:
        bob = s.query(User).filter_by(email="bob@example.org").one()
        with pytest.raises(OSError):
            C.copy_project(s, s.get(Project, src["skfitter"]), bob, with_results=True, storage=Failing())
        s.rollback()
    assert written and real.size(written[0]) is None
