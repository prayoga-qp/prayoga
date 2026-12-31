# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF illustrative projects (examples/negf/<id>/): listed with the others, opened as an NEGF project of the user's
own (a copy of the model file, its summary, the settings filled in; the same project when opened again, the model
copied again if its file is gone), "try this" (a new project with one setting changed), access and Advanced
resources as for every illustrative project - and every example's calculation runs and shows what its guide says."""
import os

import numpy as np
import pytest

from conftest import ROOT

EX = os.path.join(ROOT, "examples", "negf")
pytestmark = pytest.mark.skipif(not os.path.isdir(EX), reason="no NEGF illustrative projects")
IDS = sorted(d for d in os.listdir(EX) if os.path.isfile(os.path.join(EX, d, "example.json"))) if os.path.isdir(EX) else []


def has_kwant():
    try:
        import kwant  # noqa: F401
        return True
    except ImportError:
        return False


needs_kwant = pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")


def test_the_fourteen_are_complete():
    from prayoga_server import examples as E
    from prayoga_tb import load_model
    negf = [e for e in E.all_examples() if e["product"] == "negf"]
    assert [e["id"] for e in negf] == [e["id"] for e in sorted(negf, key=lambda e: e["order"])] and len(negf) == 14
    for e in negf:
        assert e["id"].startswith("negf-") and os.path.isfile(os.path.join(e["_dir"], "GUIDE.md")), e["id"]
        with E.unpacked(E.negf_model_path(e)) as (p, name):
            m = load_model(p)
            assert name == f"{e['seed']}_model.json"
        mem = E.negf_memory(e)
        assert set(mem) >= {"device", "calc", "form", "electrostatics"}
        assert mem["device"]["lead_cells"] >= m.reach[mem["device"]["transport_axis"]], e["id"]
        for t in e.get("tries", []):
            assert t["id"] and t["title"] and t["about"] and "memory" in t["change"], (e["id"], t)
        pub = E.public(e, with_guide=True)
        assert pub["product"] == "negf" and pub["guide"].startswith("# ") and pub["expect"] and pub["calc"] == mem["calc"]


def test_settings_make_the_web_spec():
    """negf_spec is the web workspace's calcSpec (the same cases are checked in web/src/lib/negf.test.ts)."""
    from prayoga_server import examples as E
    mem = E.complete_negf_memory({"device": {"cells": {"1": 6}}, "calc": "scf",
                                  "electrostatics": {"mu": 0.3, "gates": [{"name": "g", "voltage": 1, "eps_r": 3.9, "x": [8, 16]}],
                                                     "hubbard": {"U": {"C": 2.7}}}})
    spec = E.negf_spec(mem)
    assert spec == {"transport_axis": 0, "length": 6, "cells": {"1": 6, "2": 1}, "lead_cells": 1, "calculation": "scf",
                    "name": "", "energies": {"min": -2, "max": 2, "n": 201},
                    "electrostatics": {"temperature_K": 300, "mu": 0.3, "eps_r": 1, "grid": 1, "vacuum": 8, "doping": 0,
                                       "tol_meV": 1, "max_iter": 60, "mixing": 0.3, "dE": 0.002,
                                       "hubbard": {"U": {"C": 2.7}, "seed": "auto", "lead_magnetism": True},
                                       "gates": [{"name": "g", "side": "below", "distance": 10, "thickness": 2, "voltage": 1,
                                                  "eps_r": 3.9, "x": [8, 16]}]}}
    ac = E.complete_negf_memory({"device": {"supercell": [[1, 2, 0], [1, 0, 0], [0, 0, 1]]}, "calc": "iv"})
    s = E.negf_spec(ac)
    assert s["supercell"] == [[1, 2, 0], [1, 0, 0], [0, 0, 1]] and s["iv"]["mode"] == "rigid" and "energies" not in s


def test_list_open_reopen_and_try(client, alice):
    listed = [e for e in client.get("/api/examples", headers=alice).json() if e["product"] == "negf"]
    assert [e["id"] for e in listed][:2] == ["negf-zigzag-ribbon", "negf-armchair-ribbon"] and len(listed) == 14
    one = client.get("/api/examples/negf-zigzag-ribbon", headers=alice).json()
    assert one["guide"].startswith("# Zigzag") and one["calc"] == "transmission" and one["files"] == ["graphene_pz_model.json"]
    p = client.post("/api/examples/negf-zigzag-ribbon/open", headers=alice)
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["product"] == "negf" and p["settings"]["example"] == "negf-zigzag-ribbon"
    mem = p["settings"]["negf"]
    assert mem["source"] == {"kind": "example", "name": "Zigzag-Ribbon", "example": "negf-zigzag-ribbon"}
    assert mem["summary"]["formula"] == "C2" and mem["device"]["cells"] == {"1": 8, "2": 1} and mem["calc"] == "transmission"
    files = {f["id"]: f for f in client.get(f"/api/projects/{p['id']}", headers=alice).json()["files"]}
    assert files[mem["model_file"]]["name"] == "graphene_pz_model.json"
    again = client.post("/api/examples/negf-zigzag-ribbon/open", headers=alice).json()
    assert again["id"] == p["id"] and again["settings"]["negf"]["model_file"] == mem["model_file"]
    # the model file gone (expired): opening again copies it back with the example's settings
    client.delete(f"/api/files/{mem['model_file']}", headers=alice)
    third = client.post("/api/examples/negf-zigzag-ribbon/open", headers=alice).json()
    assert third["id"] == p["id"] and third["settings"]["negf"]["model_file"] != mem["model_file"]
    # try this: a new project with the setting changed and where it came from
    t = client.post("/api/examples/negf-armchair-ribbon/try/w6", headers=alice)
    assert t.status_code == 201, t.text
    t = t.json()
    tm = t["settings"]["negf"]
    assert t["product"] == "negf" and "example" not in t["settings"] and tm["device"]["cells"]["1"] == 3
    assert tm["device"]["supercell"] == [[1, 2, 0], [1, 0, 0], [0, 0, 1]] and tm["from_example"]["try"] == "w6"
    assert client.post("/api/examples/negf-armchair-ribbon/try/nope", headers=alice).status_code == 404
    # the opened example is marked in the list
    marked = {e["id"]: e["project_id"] for e in client.get("/api/examples", headers=alice).json()}
    assert marked["negf-zigzag-ribbon"] == p["id"] and marked["negf-armchair-ribbon"] is None


def test_admin_access_and_advanced(client, alice, admin):
    rows = {r["id"]: r for r in client.get("/api/admin/examples", headers=admin).json()}
    assert rows["negf-gated-ribbon"]["product"] == "negf" and rows["negf-gated-ribbon"]["all_users"]
    me = client.get("/api/me", headers=alice).json()["id"]
    r = client.put("/api/admin/examples/negf-gated-ribbon", headers=admin,
                   json={"all_users": False, "user_ids": [], "advanced": True})
    assert r.status_code == 200, r.text
    assert "negf-gated-ribbon" not in [e["id"] for e in client.get("/api/examples", headers=alice).json()]
    assert client.post("/api/examples/negf-gated-ribbon/open", headers=alice).status_code == 404
    client.put("/api/admin/examples/negf-gated-ribbon", headers=admin, json={"all_users": False, "user_ids": [me], "advanced": True})
    p = client.post("/api/examples/negf-gated-ribbon/open", headers=alice).json()
    rows = {r["id"]: r for r in client.get("/api/admin/examples", headers=admin).json()}
    assert rows["negf-gated-ribbon"]["projects"] == 1
    # Advanced resources: the NEGF limits of this project are the Advanced plan's
    from prayoga_server import examples as E
    from prayoga_server.db import session_factory
    from prayoga_server.models import Project, User
    with session_factory()() as db:
        u, pr = db.get(User, me), db.get(Project, p["id"])
        lim = E.project_limits(db, u, pr)
        own = E.project_limits(db, u, None)
        assert lim["negf.max_device_orbitals"] > own["negf.max_device_orbitals"] and lim["negf.enabled"] == own["negf.enabled"]


@pytest.mark.slow       # long (whole examples): slow.yml, not the fast checks
@needs_kwant
@pytest.mark.parametrize("example_id", IDS)
def test_every_example_runs_and_shows_it(example_id, tmp_path):
    """Each example's calculation, as the workspace submits it, runs and shows what the guide says."""
    import warnings
    from prayoga_negf.jobs import run_job
    from prayoga_server import examples as E
    ex = E.get_example(example_id)
    spec = E.negf_spec(E.negf_memory(ex))
    with E.unpacked(E.negf_model_path(ex)) as (path, _), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        r = run_job({**spec, "model": {"file": path}}, str(tmp_path), log=lambda *a: None, run_id=example_id)
    CHECKS[example_id](r, spec)


def _E(spec):
    e = spec["energies"]
    return np.linspace(e["min"], e["max"], e["n"])


def _zigzag(r, spec):
    E, T = _E(spec), np.array(r["T"])
    assert np.allclose(T[np.abs(E) < 0.55], 1, atol=1e-6)
    assert np.allclose(T, T[::-1], atol=1e-6)
    assert {1, 3, 5, 7} <= set(np.round(T[np.abs(T - np.round(T)) < 1e-6]).astype(int))


def _armchair(r, spec):
    E, T = _E(spec), np.array(r["T"])
    assert np.allclose(T[np.abs(E) < 0.3], 1, atol=1e-6)


def _iv(r, spec):
    I = np.array(r["I"])
    assert I[5] == 0 and abs(I[-1] + I[0]) < 1e-3 * abs(I[-1]) and 15e-6 < I[-1] < 25e-6     # blocked: ≈ 19 μA


def _gated(r, spec):
    s = r["scf"]
    assert s["converged"] and s["iterations"] <= 12 and 0.4 < s["induced_electrons"] < 0.8 and -0.3 < s["U_min"] < -0.1
    assert not np.allclose(r["T"], r["T_flat"], atol=1e-3)


def _magnetism(r, spec):
    E, T = _E(spec), np.array(r["T"])
    h = r["hubbard"]
    assert abs(h["max_moment"] - 0.266) < 0.01 and abs(h["total_moment"]) < 1e-3
    assert np.allclose(T[np.abs(E) < 0.15], 0, atol=1e-6)
    assert np.allclose(r["T_up"], r["T_down"], atol=1e-6)


def _nonorth(r, spec):
    E, T = _E(spec), np.array(r["T"])
    assert abs(T[np.argmin(np.abs(E))] - 1) < 1e-6
    assert not np.allclose(T, T[::-1], atol=1e-3)
    assert set(np.round(T).astype(int)) & {2, 4, 6}


def _diamond(r, spec):
    E, T = _E(spec), np.array(r["T"])
    assert np.allclose(T[(E > -3.6) & (E < -0.1)], 0, atol=1e-6) and T.max() >= 4


def _iron(r, spec):
    up, dn = np.array(r["T_up"]), np.array(r["T_down"])
    assert np.allclose(up + dn, r["T"], atol=1e-8) and not np.allclose(up, dn)


def _silicon(r, spec):
    E, T = _E(spec), np.array(r["T"])
    assert T[(E > 0.05) & (E < 0.6)].max() >= 1 and T.max() >= 2           # surface channels in the bulk gap


def _bismuth(r, spec):
    T = np.array(r["T"])
    assert np.allclose(T, 2 * np.round(T / 2), atol=1e-5) and T.max() >= 2 and "T_up" not in r


def _btk(r, spec):
    V, G = np.array(r["V"]), np.array(r["G"])
    assert abs(G[np.argmin(np.abs(V))] - 2 * 0.8 ** 2 / 1.2 ** 2) < 2e-3          # tau = 0.8: 2 tau^2 / (2 - tau)^2
    assert abs(V[V > 0][np.argmax(G[V > 0])] - 0.2) <= 0.0101                    # coherence peak at Delta


def _majorana(r, spec):
    V, X, G = np.array(r["V"]), np.array(r["X"]), np.array(r["G"])
    zbp = G[:, np.argmin(np.abs(V))]
    assert zbp[0] < 0.2 and abs(zbp[-1] - 1.0) < 0.02                            # trivial at 0 T, quantized at 1.5 T
    assert abs(X[int(np.argmin(r["wire_gap_meV"]))] - 0.43) <= 0.1               # the gap closes at V_Z = Delta


def _te(r, spec):
    V, G = np.array(r["V"]), np.array(r["G"])
    assert abs(V[V > 0][np.argmax(G[0][V > 0])] - 0.6) <= 0.025 and G[0][np.argmin(np.abs(V))] < 0.02
    assert np.allclose(G[-1], 0.25, atol=0.01)                                   # above Bc_z: the normal state, G_N


def _te_diamonds(r, spec):
    Vg, V, G = np.array(r["Vg"]), np.array(r["V"]), np.array(r["G"])
    zb = G[:, np.argmin(np.abs(V))]
    k = np.where((zb[1:-1] > zb[:-2]) & (zb[1:-1] >= zb[2:]) & (zb[1:-1] > 0.2 * zb.max()))[0]
    assert G.shape == (161, 81) and len(k) >= 3                                  # Coulomb peaks at zero bias
    assert len(set(r["N0"])) >= 4 and min(r["addition_meV"]) >= 0.3 - 1e-9     # charge states; E_C + spacing
    mid = (Vg[k[0] + 1] + Vg[k[1] + 1]) / 2                                     # inside a diamond: blockade
    assert G[np.argmin(np.abs(Vg - mid)), np.argmin(np.abs(V))] < 0.05 * zb.max()


CHECKS = {"negf-zigzag-ribbon": _zigzag, "negf-armchair-ribbon": _armchair, "negf-zigzag-iv": _iv,
          "negf-gated-ribbon": _gated, "negf-zigzag-magnetism": _magnetism, "negf-graphene-nonorthogonal": _nonorth,
          "negf-diamond-wire": _diamond, "negf-iron-wire": _iron, "negf-silicon-wannier": _silicon,
          "negf-bismuth-soc-wannier": _bismuth, "negf-sc-btk": _btk, "negf-sc-majorana": _majorana,
          "negf-sc-te-pdte": _te, "negf-sc-te-diamonds": _te_diamonds}


def test_every_setting_is_valid_on_the_base_plan(client, alice):
    """Every example and every "try this" makes a valid spec whose device fits the Base plan; the one variation that is
    meant to fail (silicon with a 1-cell lead unit) is refused with the fix."""
    from prayoga_negf.jobs import device_geometry, device_orbitals, validate_spec
    from prayoga_negf.sc_jobs import map_points
    from prayoga_tb import load_model
    from prayoga_server import examples as E
    limits = client.get("/api/me", headers=alice).json()["limits"]
    for ex in (e for e in E.all_examples() if e["product"] == "negf"):
        with E.unpacked(E.negf_model_path(ex)) as (p, _):
            m = load_model(p)
        for t in [None] + ex.get("tries", []):
            spec = E.negf_spec(E.negf_memory(ex, (t or {}).get("change")))
            s, errs = validate_spec({**spec, "model": {"file": "-"}})
            assert not errs, (ex["id"], t and t["id"], errs)
            geo = device_geometry(m, spec)
            if ex["id"] == "negf-silicon-wannier" and t and t["id"] == "lead1":
                assert geo["errors"] and geo["min_lead_cells"] == 3
                continue
            assert not geo["errors"], (ex["id"], t and t["id"], geo["errors"])
            n = device_orbitals(m, s)
            key = "negf.scf_max_device_orbitals" if spec["calculation"] in ("scf", "scf_iv") else "negf.max_device_orbitals"
            assert n <= limits[key], (ex["id"], t and t["id"], n)
            if "energies" in spec:
                assert spec["energies"]["n"] <= limits["negf.max_energy_points"], (ex["id"], t and t["id"])
            if spec["calculation"] in E.SC_CALCS:
                sc = s["superconductivity"]
                assert sc["bias"]["n"] <= limits["negf.max_energy_points"], (ex["id"], t and t["id"])
                assert map_points(s) <= limits["negf.sc_max_map_points"], (ex["id"], t and t["id"])
                if spec["calculation"] == "sc_map":
                    assert sc["sweep"]["n"] <= limits["negf.max_field_points"], (ex["id"], t and t["id"])
