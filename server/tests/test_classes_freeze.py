# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A7b: Freeze & Attach - what can be frozen (the finished runs of the student's copy; a run's figures and
tables, and the numbers of its result), freezing a figure (an immutable copy: changing or deleting the run's file
does not change it; its SHA-256 and the run's provenance kept) and a value, who may download it (the student, the
teacher and TAs - not another student), taking it off the answer (the submission keeps it), and the deletes that
remove the stored objects."""
import datetime
import hashlib

from conftest import upload
from test_classes_api import _course, school  # noqa: F401  (fixture)

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 200


def _run_with_files(client, hs, ids, copy):
    """A finished run of Sam's copy with a figure, a table, a binary file and a result with numbers."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, StoredFile
    with session_factory()() as s:
        s.add(Job(id="runA", owner_id=ids["sam"], project_id=copy, product="properties", kind="properties.electronic",
                  params={"nk": 40, "emin": -2}, status="succeeded", started_at=datetime.datetime(2026, 12, 10, 9),
                  finished_at=datetime.datetime(2026, 12, 10, 9, 3),
                  result={"gap_eV": 1.83, "direct": True, "band_edges": {"vbm": -0.2, "cbm": 1.63},
                          "bands": list(range(50)), "k": [0.0, 0.5]}))
        s.commit()
    ids_ = {}
    for name, data in (("bands.png", PNG), ("bands.csv", b"k,E\n0,1.8\n"), ("state.npz", b"\x00" * 10)):
        f = upload(client, hs["sam"], copy, name=name, data=data).json()
        ids_[name] = f["id"]
    with session_factory()() as s:              # make them the run's result files
        for fid in ids_.values():
            row = s.get(StoredFile, fid)
            row.job_id, row.kind = "runA", "result"
        s.commit()
    return ids_


def test_freeze_and_attach(client, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog, FrozenAttachment, StoredFile
    from prayoga_server.storage import get_storage
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    aid = a["id"]
    q = client.post(f"/api/assignments/{aid}/questions", headers=hs["tina"],
                    json={"text": "The gap?", "kinds": ["number", "figure"]}).json()
    assert client.get(f"/api/assignments/{aid}/freezable", headers=hs["sam"]).status_code == 409     # no copy yet
    client.post(f"/api/assignments/{aid}/start", headers=hs["sam"])
    copy = client.get(f"/api/assignments/{aid}", headers=hs["sam"]).json()["my_copy"]["id"]
    files = _run_with_files(client, hs, ids, copy)
    runs = client.get(f"/api/assignments/{aid}/freezable", headers=hs["sam"]).json()["runs"]
    assert [r["id"] for r in runs] == ["runA"]
    got = client.get(f"/api/assignments/{aid}/freezable?job_id=runA", headers=hs["sam"]).json()
    assert sorted((f["name"], f["kind"]) for f in got["files"]) == [("bands.csv", "table"), ("bands.png", "figure")]
    assert {v["path"]: (v["value"], v["unit"]) for v in got["quantities"]} == {
        "gap_eV": (1.83, "eV"), "band_edges.vbm": (-0.2, ""), "band_edges.cbm": (1.63, ""), "k[0]": (0.0, ""),
        "k[1]": (0.5, "")}
    assert next(v for v in got["quantities"] if v["path"] == "gap_eV")["label"] == "Gap"
    assert client.get(f"/api/assignments/{aid}/freezable?job_id=runA", headers=hs["sue"]).status_code == 409
    assert client.get(f"/api/assignments/{aid}/freezable?job_id=nope", headers=hs["sam"]).status_code == 404
    # freeze a figure and a value
    url = f"/api/questions/{q['id']}/attachments"
    assert client.post(url, headers=hs["sam"], json={"job_id": "runA", "file_id": files["state.npz"]}).status_code == 404
    assert client.post(url, headers=hs["sam"], json={"job_id": "runA"}).status_code == 422
    fig = client.post(url, headers=hs["sam"], json={"job_id": "runA", "file_id": files["bands.png"], "label": "Bands"})
    assert fig.status_code == 201, fig.text
    fig = fig.json()
    assert fig["kind"] == "figure" and fig["sha256"] == hashlib.sha256(PNG).hexdigest()
    p = fig["provenance"]
    assert (p["job_id"], p["params"], p["file"], p["finished_at"][:16]) == ("runA", {"nk": 40, "emin": -2}, "bands.png",
                                                                             "2026-12-10T09:03")
    val = client.post(url, headers=hs["sam"], json={"job_id": "runA", "path": "gap_eV"}).json()
    assert (val["kind"], val["value"], val["provenance"]["path"], val["provenance"]["unit"]) == ("value", "1.83", "gap_eV", "eV")
    assert client.post(url, headers=hs["sam"], json={"job_id": "runA", "path": "bands[3]"}).status_code == 404
    # the run's file changes or goes: the frozen copy does not
    with session_factory()() as s:
        get_storage().put_bytes(s.get(StoredFile, files["bands.png"]).key, b"changed")
    assert client.get(f"/api/attachments/{fig['id']}/download", headers=hs["sam"]).content == PNG
    assert client.get(f"/api/attachments/{fig['id']}/download", headers=hs["tom"]).content == PNG       # the TA
    assert client.get(f"/api/attachments/{fig['id']}/download", headers=hs["sue"]).status_code == 403
    assert client.get(f"/api/attachments/{fig['id']}/download", headers=hs["dave"]).status_code == 404
    assert client.get(f"/api/attachments/{val['id']}/download", headers=hs["sam"]).status_code == 404   # a value
    mine = client.get(f"/api/assignments/{aid}/answers", headers=hs["sam"]).json()[0]["attachments"]
    assert [x["kind"] for x in mine] == ["figure", "value"]
    # submit: the submission holds both; taking the figure off the answer later keeps it in the submission
    sub = client.post(f"/api/assignments/{aid}/submit", headers=hs["sam"], json={"note": ""}).json()
    assert client.delete(f"/api/attachments/{fig['id']}", headers=hs["sue"]).status_code in (403, 404)
    assert client.delete(f"/api/attachments/{fig['id']}", headers=hs["sam"]).status_code == 200
    assert [x["kind"] for x in client.get(f"/api/assignments/{aid}/answers", headers=hs["sam"]).json()[0]["attachments"]] \
        == ["value"]
    held = client.get(f"/api/projects/{sub['project_id']}", headers=hs["tina"]).json()["submission"]["answers"][0]
    assert [x["id"] for x in held["attachments"]] == [fig["id"], val["id"]]
    assert client.get(f"/api/attachments/{fig['id']}/download", headers=hs["tina"]).content == PNG
    with session_factory()() as s:
        acts = [x.action for x in s.query(AuditLog).filter(AuditLog.action.like("answer.%")).order_by(AuditLog.id)]
        key = s.get(FrozenAttachment, fig["id"]).key
    assert acts == ["answer.frozen", "answer.frozen", "answer.unfrozen"]
    # "Delete this student's submissions" removes the detached figure and its object; the current value stays
    r = client.request("DELETE", f"/api/classes/{k['id']}/students/{ids['sam']}/submissions", headers=hs["tina"],
                       json={"submissions": 1})
    assert r.status_code == 200, r.text
    with session_factory()() as s:
        assert s.get(FrozenAttachment, fig["id"]) is None and s.get(FrozenAttachment, val["id"]) is not None
    try:
        get_storage().get_bytes(key)
        raise AssertionError("the detached figure's object is still stored")
    except Exception as exc:  # noqa: BLE001
        assert not isinstance(exc, AssertionError)
