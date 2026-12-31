# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""api/wannier.py reads a DFT run's cache file in a temporary folder: the file must be closed before the folder is
removed (on Windows an open file cannot be deleted: WinError 32 in a native-Windows server)."""
import json
import types

import numpy as np


def test_dft_arrays_closes_the_cache_file(monkeypatch):
    from prayoga_server.api import wannier as W
    meta = {"sites": [], "orbital_names": ["s"]}
    E_up, P_up = np.arange(6.0).reshape(2, 3), np.full((2, 3, 1), 0.5)

    class Storage:
        def download_to(self, key, path):
            np.savez(path, meta=json.dumps(meta), E_up=E_up, P_up=P_up)

    opened, real_load = [], np.load

    def load(*a, **k):
        z = real_load(*a, **k)
        opened.append(z)
        return z

    monkeypatch.setattr(W, "get_storage", lambda: Storage())
    monkeypatch.setattr(W.np, "load", load)
    monkeypatch.setattr(W.A, "can", lambda db, u, obj, action="view": obj.owner_id == u.id)   # the fakes' owner
    user = types.SimpleNamespace(id=1)
    f = types.SimpleNamespace(owner_id=1, status="ready", key="k")
    db = types.SimpleNamespace(get=lambda model, fid: f)
    job = types.SimpleNamespace(result={"dft": {"cache_file": "fid"}})
    out = W._dft_arrays(db, user, job)
    assert len(opened) == 1 and opened[0].fid is None                 # closed by the with block
    assert out["meta"] == meta and np.array_equal(out["E"]["up"], E_up) and "down" not in out["E"]
    assert np.array_equal(out["P"]["up"], P_up)
