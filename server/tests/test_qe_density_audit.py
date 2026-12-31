# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""tools/wb_audit/qe_density_formats.py: the read-only list of a server's stored QE charge densities by format (.dat /
.hdf5), piped into the API container's Python. One row per stored qe_density.zip with its format; the summary counts
them; an unreadable object is a row, not a stop; other files are left out. Here: an SQLite files table and a
stand-in storage. (A server test: the tool reads the server's database with SQLAlchemy, which the core package does
not install.)"""
import importlib.util
import os
import shutil
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "tools", "wb_audit", "qe_density_formats.py")
CU = os.path.join(ROOT, "examples", "wannier", "wannier-copper-ds", "dft", "qe_density.zip")


def _tool():
    spec = importlib.util.spec_from_file_location("qe_density_formats", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_live_server_audit_lists_formats(capsys):
    pytest.importorskip("h5py")
    from sqlalchemy import create_engine, text

    import prayoga_dft.qe_density as D
    A = _tool()
    cu = open(CU, "rb").read()
    with tempfile.TemporaryDirectory() as d:
        h5 = shutil.copy(CU, os.path.join(d, "h.zip"))
        D.convert_zip(h5, "hdf5")
        hd = open(h5, "rb").read()
    blobs = {"k1": cu, "k2": hd, "k3": b"not a zip"}

    class Store:
        def get_bytes(self, key):
            return blobs[key]
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE files (id TEXT, created_at TEXT, owner_id INT, project_id TEXT, job_id TEXT, "
                       "kind TEXT, name TEXT, key TEXT, size INT, status TEXT)"))
        for i, (k, name) in enumerate((("k1", "a_qe_density.zip"), ("k2", "b_qe_density.zip"),
                                       ("k3", "c_qe_density.zip"), ("k4", "other.zip"))):
            c.execute(text("INSERT INTO files VALUES (:i, :t, 7, 'p', 'j', 'result', :n, :k, 1, 'ready')"),
                      {"i": f"f{i}", "t": f"2026-10-0{i + 1} 10:00:00", "n": name, "k": k})
    with eng.connect() as c:
        assert A.main([], conn=c, storage=Store()) == 0
    out, err = capsys.readouterr()
    assert "f0,2026-10-01 10:00:00,7,p,j,result,1,copper,dat" in out and ",copper,hdf5" in out
    assert "unreadable" in out and "other" not in out
    assert "3 stored charge densities" in err and "1 dat" in err and "1 hdf5" in err and "1 unreadable" in err
