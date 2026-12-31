# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""tools/wannier_examples/export_server_runs.py: a finished DFT and Wannier job copied out with their files."""
import datetime
import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "tools", "wannier_examples", "export_server_runs.py")


def _load():
    spec = importlib.util.spec_from_file_location("export_server_runs", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_export_copies_jobs_and_files(env, client, alice, tmp_path):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, StoredFile, User
    from prayoga_server.storage import get_storage
    client.get("/api/me", headers=alice)                       # the user row
    st = get_storage()
    now = datetime.datetime(2026, 10, 10, 12, 0, 0)
    with session_factory()() as db:
        uid = db.query(User).filter(User.email == "alice@example.org").one().id
        for jid, kind, names in (("d" * 32, "dft.qe", ["qe_bands.xml", "gaas_qe_density.zip"]),
                                 ("w" * 32, "wannier.qe", ["gaas_hr.dat", "wannier_summary.json"])):
            db.add(Job(id=jid, owner_id=uid, product="x", kind=kind, status="succeeded", params={"recipe": {"a": 1}},
                       result={"ok": kind}, started_at=now, finished_at=now))
            for i, n in enumerate(names):
                key = f"test/{jid}/{n}"
                st.put_bytes(key, n.encode())
                db.add(StoredFile(id=f"{jid[:30]}{i:02d}", owner_id=uid, job_id=jid, kind="result", name=n, key=key,
                                  size=len(n), status="ready"))
        db.commit()
    out = tmp_path / "export"
    assert _load().main([str(out), f"gaas={'d' * 32}:{'w' * 32}"]) == 0
    assert (out / "gaas" / "dft" / "gaas_qe_density.zip").read_text() == "gaas_qe_density.zip"
    assert (out / "gaas" / "wannier" / "gaas_hr.dat").read_text() == "gaas_hr.dat"
    meta = json.loads((out / "gaas" / "wannier_job.json").read_text())
    assert meta["kind"] == "wannier.qe" and meta["result"] == {"ok": "wannier.qe"} and len(meta["files"]) == 2
    with pytest.raises(SystemExit):
        _load().main([str(out), f"x={'q' * 32}:{'w' * 32}"])
