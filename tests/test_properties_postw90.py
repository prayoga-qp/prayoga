# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties: the postw90 engine (postw90.x on the Wannier run's own files; AHC and Qiao SHC).

Fast, with a stand-in postw90.x (a script that reads the .win it is given and writes postw90's output files): the
.win it gets (the run's keywords replaced, blocks kept), the Fermi-energy grid and the kT convolution, one run per
SHC component, cancellation, refusals, what the result records. The server side (queue, availability) is in
server/tests/test_properties_web.py. The real program against WannierBerri is in test_wannier_postw90_files.py
(spinor Fe) and, on a converged Pt run, PRAYOGA_PT_W90_DIR below.
"""
import os
import stat
import sys
import textwrap
import zipfile

import numpy as np
import pytest

import _paths  # noqa: F401

FAKE = textwrap.dedent(r'''
    #!{python}
    import math, re, sys, time
    seed = sys.argv[-1]
    win = open(seed + ".win").read()
    kv = dict((m.group(1).lower(), m.group(2).strip()) for m in re.finditer(r"^\s*(\w+)\s*=\s*(.+)$", win, re.M))
    nw = int(kv.get("num_wann", "2"))
    task = kv.get("berry_task", "") if kv.get("berry", "") == "true" else ""
    task = task or ("kpath:" + kv["kpath_task"] if kv.get("kpath") == "true" else "") or \
        ("kslice:" + kv["kslice_task"] if kv.get("kslice") == "true" else "") or \
        ("dos" if kv.get("dos") == "true" else "") or ("boltzwann" if kv.get("boltzwann") == "true" else "")
    open("calls.log", "a").write(task + " " + kv.get("shc_alpha", "-") + kv.get("shc_beta", "-")
                                 + kv.get("shc_gamma", "-") + " " + kv.get("berry_kmesh", "") + "\n")
    if "sleep" in win:
        time.sleep(30)

    def grid(lo, hi, st):
        n = int(math.floor((float(hi) - float(lo)) / float(st) + 1e-9)) + 1
        return [float(lo) + i * float(st) for i in range(n)]

    def block(name):
        m = re.search(r"begin\s+" + name + r"\s*\n(.*?)\n\s*end\s+" + name, win, re.S | re.I)
        return [ln.split() for ln in m.group(1).splitlines() if ln.strip()] if m else []

    def path():                                    # Wannier90's k_path_get_points
        cell = [list(map(float, r)) for r in block("unit_cell_cart") if len(r) == 3]
        a1, a2, a3 = cell
        cross = lambda u, v: [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        vol = sum(x * y for x, y in zip(a1, cross(a2, a3)))
        B = [[2 * math.pi * c / vol for c in cross(a2, a3)], [2 * math.pi * c / vol for c in cross(a3, a1)],
             [2 * math.pi * c / vol for c in cross(a1, a2)]]
        segs = [(list(map(float, r[1:4])), list(map(float, r[5:8]))) for r in block("kpoint_path")]
        L = [math.sqrt(sum(sum((kb[i] - ka[i]) * B[i][c] for i in range(3)) ** 2 for c in range(3))) for ka, kb in segs]
        n1 = int(kv["kpath_num_points"])
        npts = [n1] + [round(n1 * l / L[0]) for l in L[1:]]
        xs, x = [], 0.0
        for l, n in zip(L, npts):
            for j in range(n):
                xs.append(x + l * j / n)
            x += l
        return xs + [x]

    if task == "ahc":
        E = grid(kv["fermi_energy_min"], kv["fermi_energy_max"], kv["fermi_energy_step"])
        with open(seed + "-ahc-fermiscan.dat", "w") as f:
            for e in E:                            # "overflow" in the .win: asterisks above E_F + 0.05 (a field overflow)
                z = "*" * 16 if "overflow" in win and e > float(kv["fermi_energy_min"]) + 0.15 else f"{{3 * e:.8f}}"
                f.write(f"{{e:.8f}} {{e:.8f}} {{2 * e:.8f}} {{z}}\n")
    elif task == "eval_shc":
        E = grid(kv["fermi_energy_min"], kv["fermi_energy_max"], kv["fermi_energy_step"])
        c = 100 * int(kv["shc_alpha"]) + 10 * int(kv["shc_beta"]) + int(kv["shc_gamma"])
        with open(seed + "-shc-fermiscan.dat", "w") as f:
            f.write("#No. E SHC\n")
            for i, e in enumerate(E):
                f.write(f"{{i + 1}} {{e:.8f}} {{c + e:.8f}}\n")
    elif task == "kpath:bands":
        xs = path()
        with open(seed + "-bands.dat", "w") as f:
            for b in range(nw):
                for x in xs:
                    f.write(f"{{x:16.8E}}{{5.0 + b + x:16.8E}}\n")
                f.write(" \n")
    elif task == "kpath:curv":
        with open(seed + "-curv.dat", "w") as f:
            for x in path():
                f.write(f"{{x:16.8E}}{{-x:16.8E}}{{-2 * x:16.8E}}{{-3 * x:16.8E}}\n")
    elif task == "kpath:shc":
        c = 100 * int(kv["shc_alpha"]) + 10 * int(kv["shc_beta"]) + int(kv["shc_gamma"])
        with open(seed + "-shc.dat", "w") as f:
            for x in path():
                f.write(f"{{x:16.8E}}{{c + x:16.8E}}\n")
    elif task.startswith("kslice:"):
        n1, n2 = map(int, kv["kslice_2dkmesh"].split())
        pts = [(i1 / n1, i2 / n2) for i2 in range(n2 + 1) for i1 in range(n1 + 1)]      # i1 fast
        if task == "kslice:fermi_lines":
            with open(seed + "-kslice-bands.dat", "w") as f:
                for u, v in pts:
                    for b in range(nw):
                        f.write(f"{{5.0 + b + (u - 0.5) ** 2 + (v - 0.5) ** 2:16.8E}}\n")
        elif task == "kslice:curv":
            with open(seed + "-kslice-curv.dat", "w") as f:
                for u, v in pts:
                    f.write(f"{{-u:16.8E}}{{-v:16.8E}}{{-(u + v):16.8E}}\n")
        else:
            c = 100 * int(kv["shc_alpha"]) + 10 * int(kv["shc_beta"]) + int(kv["shc_gamma"])
            with open(seed + "-kslice-shc.dat", "w") as f:
                for u, v in pts:
                    f.write(f"{{c + u:16.8E}}\n")
    # a collinear run's spin-down channel (seed _dn): 3 times the carriers; one electron per state: half of postw90's 2
    scale = (3.0 if seed.endswith("_dn") else 1.0) * (0.5 if kv.get("num_elec_per_state") == "1" else 1.0)
    if task == "dos":
        assert kv["dos_task"] == "dos_plot"
        with open(seed + "-dos.dat", "w") as f:
            for e in grid(kv["dos_energy_min"], kv["dos_energy_max"], kv["dos_energy_step"]):
                f.write(f"{{e:16.8E}}{{2.0 * scale + 0 * e:16.8E}}{{0:16.8E}}{{0:16.8E}}\n")
    elif task == "kubo":
        W = grid(kv["kubo_freq_min"], kv["kubo_freq_max"], kv["kubo_freq_step"])
        for c in ("xx", "yy", "zz", "xy", "xz", "yz"):
            with open(f"{{seed}}-kubo_S_{{c}}.dat", "w") as f:
                for w in W:
                    f.write(f"{{w:16.8E}}{{w:16.8E}}{{-w:16.8E}}\n")
        for c in ("yz", "zx", "xy"):
            with open(f"{{seed}}-kubo_A_{{c}}.dat", "w") as f:
                for w in W:
                    f.write(f"{{w:16.8E}}{{0.5 * w:16.8E}}{{0.25 * w:16.8E}}\n")
        with open(seed + "-jdos.dat", "w") as f:
            for w in W:
                f.write(f"{{w:16.8E}}{{3 * w:16.8E}}\n")
    elif task == "boltzwann":
        M = grid(kv["boltz_mu_min"], kv["boltz_mu_max"], kv["boltz_mu_step"])
        T = grid(kv["boltz_temp_min"], kv["boltz_temp_max"], kv["boltz_temp_step"])
        s_ch = 2.0 if seed.endswith("_dn") else 1.0                # the channel's S: s_ch 1e-6 T (V/K), diagonal
        diag6, diag9 = (0, 2, 5), (0, 4, 8)                         # xx xy yy xz yz zz; xx ... zz
        for name, ncol, val in (("elcond", 6, lambda m, t: scale * 1e6 * (1 + m)),
                                ("sigmas", 6, lambda m, t: -scale * 1e6 * (1 + m) * s_ch * 1e-6 * t),
                                ("seebeck", 9, lambda m, t: s_ch * 1e-6 * t), ("kappa", 6, lambda m, t: scale * 0.1 * t)):
            diag = diag9 if ncol == 9 else diag6
            with open(f"{{seed}}_{{name}}.dat", "w") as f:
                f.write("# Written by the BoltzWann module of the Wannier90 code.\n# header\n")
                for m in M:
                    for t in T:
                        f.write(f"{{m:12.6f}} {{t:12.6f}} " + " ".join(f"{{val(m, t) if c in diag else 0.0:16.8E}}"
                                                                   for c in range(ncol)) + "\n")
    open(seed + ".wpout", "w").write("All done: postw90 exiting\n")
''')


@pytest.fixture
def fake(tmp_path, monkeypatch):
    from prayoga_properties.engines import postw90 as P9
    prog = tmp_path / "postw90.x"
    prog.write_text(FAKE.format(python=sys.executable).lstrip())
    prog.chmod(prog.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(P9, "PROGRAM", str(prog))
    monkeypatch.setattr(P9, "LAUNCHER", [sys.executable])        # the stand-in is a Python script (Windows too)
    files = tmp_path / "run"
    files.mkdir()
    for ext, data in (("chk", b"\0" * 10), ("eig", b"1 1 0.0\n"), ("mmn", b"x"), ("spn", b"\0\1\2"),
                      ("win", b"num_wann = 2\nberry = false\nfermi_energy = 1.0\nkpath = true\nbegin kpoint_path\n"
                              b"G 0 0 0 X 0.5 0 0\nend kpoint_path\nbegin projections\nX: s\nend projections\n")):
        (files / f"x.{ext}").write_bytes(data)
    z = tmp_path / "x_postw90_files.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for f in files.iterdir():
            zf.write(f, f.name)
    from prayoga_properties import engines
    engines.status(refresh=True)
    yield {"zip": str(z), "dir": str(files), "seed": "x", "efermi": 5.0, "spin": True, "ryoo": False}
    engines._STATUS.clear()


def test_win_and_task_lines():
    from prayoga_properties.engines import postw90 as P9
    win = ("num_wann = 2\nBerry_Task = morb\nfermi_energy = 3\nkubo_adpt_smr = true\nspinors = true\n"
           "begin kpoint_path\nG 0 0 0 X 0.5 0 0\nend kpoint_path\n")
    out = P9.edit_win(win, P9.task_lines("eval_shc", (4, 4, 4), [1.0, 1.5, 2.0], shc=(0, 1, 2)))
    assert "morb" not in out and "fermi_energy = 3" not in out and "kubo_adpt_smr = true" not in out
    assert "spinors = true" in out and "begin kpoint_path" in out            # the run's own keywords and blocks
    for line in ("berry_task = eval_shc", "berry_kmesh = 4 4 4", "fermi_energy_min = 1.0",
                 "fermi_energy_step = 0.5", "shc_alpha = 1", "shc_beta = 2", "shc_gamma = 3",
                 "kubo_adpt_smr = false", f"kubo_smr_fixed_en_width = {P9.ETA!r}"):
        assert line in out


def test_session_grid_kT_and_components(fake):
    from prayoga_properties.engines import postw90 as P9
    E = np.array([-0.2, 0.0, 0.2])
    for src in ({k: v for k, v in fake.items() if k != "dir"}, {k: v for k, v in fake.items() if k != "zip"}):
        with P9.Postw90Session(src) as s:
            a = s.ahc((6, 6, 6), E)                       # energies relative to E_F: the absolute ones go to postw90
            assert np.allclose(a, np.stack([E + 5, 2 * (E + 5), 3 * (E + 5)], 1))
            a_kT = s.ahc((6, 6, 6), E, kT=0.05)           # a linear σ(E) stays linear under -df/dE
            assert np.allclose(a_kT, a, atol=2e-3)
            t = s.shc((6, 6, 6), np.array([0.0]), [(0, 1, 2), (1, 0, 2)])
            assert abs(t[(0, 1, 2)][0] - (123 + 5)) < 1e-6 and abs(t[(1, 0, 2)][0] - (213 + 5)) < 1e-6
            assert s.runs == 4
            calls = open(os.path.join(s.dir, "calls.log")).read().split("\n")
            assert calls[0] == "ahc --- 6 6 6" and calls[3].startswith("eval_shc 213")


def test_calculators_on_the_postw90_engine(fake):
    import prayoga_properties as P
    from prayoga_tb import textbook as T
    from prayoga_tb.model import TBModel
    km = T.kane_mele(lam_so=0.1, lam_v=0.05)
    m = TBModel(lattice=km.lattice, species=km.species, frac_coords=km.frac_coords,
                site_orbitals=[km.orbital_labels(i) for i in range(2)], onsite=[km.onsite(i) for i in range(2)],
                hoppings=dict(km._hop), spinful=True, soc=True, kind="wannier", efermi=5.0)
    inp = {"mesh": [8, 8, 1], "energies": {"min": -0.1, "max": 0.1, "n": 2}, "smearing": 0}
    r = P.run(m, "geometric.ahc", {**inp, "component": "z"}, engine="postw90", w90=fake)
    assert np.allclose(r["data"]["sigma"], 3 * (np.array([-0.1, 0, 0.1]) + 5))
    i = r["engine_info"]
    assert i["engine"] == "postw90" and i["route"] == "w90" and i["runs"] == 1 and i["efermi_shift"] == 5.0
    assert any("no adaptive refinement" in n for n in r["notes"])            # refine is on by default
    r = P.run(m, "geometric.shc", {**inp, "spin": "n", "spin_n": [1, 0, 1]}, engine="postw90", w90=fake)
    n = np.array([1, 0, 1]) / np.sqrt(2)
    assert np.allclose(r["data"]["sigma"], n[0] * (121 + 5 + np.array([-0.1, 0, 0.1]))
                       + n[2] * (123 + 5 + np.array([-0.1, 0, 0.1])))
    assert r["engine_info"]["runs"] == 2 and r["engine_info"]["spin_current"] == "qiao"
    with pytest.raises(ValueError, match="only Qiao"):
        P.run(m, "geometric.shc", {**inp, "spin_current": "ryoo"}, engine="postw90", w90=fake)
    with pytest.raises(ValueError, match="route w90"):
        P.run(m, "geometric.ahc", inp, engine="postw90")                     # no files: no postw90
    with pytest.raises(ValueError, match="Fermi-energy scan only"):
        P.run(m, "geometric.shc", {**inp, "mode": "temperature"}, engine="postw90", w90=fake)


def test_cancel_kills_the_run(fake):
    from prayoga_properties.engines import postw90 as P9
    calls = []

    def check():
        calls.append(1)
        if len(calls) > 2:
            raise RuntimeError("stopped")
    with P9.Postw90Session(fake, check=check) as s:
        s.win += "\nsleep = 1\n"
        with pytest.raises(RuntimeError, match="stopped"):
            s.ahc((2, 2, 2), np.array([0.0]))


def test_session_without_files_says_so(fake):
    """A w90 dict with neither the run's folder nor its zip (only a WannierBerri cache): a clear error, no KeyError."""
    from prayoga_properties.engines import postw90 as P9
    w90 = {k: v for k, v in fake.items() if k not in ("dir", "zip")}
    with pytest.raises(ValueError, match="files were not given"):
        P9.Postw90Session(w90)


def test_status_without_the_program(monkeypatch):
    from prayoga_properties.engines import postw90 as P9
    monkeypatch.setattr(P9, "PROGRAM", None)
    monkeypatch.setenv("PRAYOGA_POSTW90", "/nonexistent/postw90.x")
    monkeypatch.setenv("PATH", "/nonexistent")
    st = P9.status()
    assert not st["ok"] and "Quantum ESPRESSO worker" in st["message"]


PT_DIR = os.environ.get("PRAYOGA_PT_W90_DIR")


@pytest.mark.skipif(not (PT_DIR and os.path.isdir(PT_DIR) and _paths.has("wannierberri")),
                    reason="set PRAYOGA_PT_W90_DIR to a converged Pt run (Pt.chk, .eig, .mmn, .spn, .win; tutorial 29 "
                           "on 10^3) and have postw90.x and WannierBerri")
def test_pt_postw90_equals_wannierberri_qiao():
    """On a converged Wannierisation the two Qiao implementations agree: σ^z_xy(E_F) within 1% on 10^3 (postw90 with
    its fixed Kubo smearing, WannierBerri at T = 0)."""
    from prayoga_properties.engines import postw90 as P9
    from prayoga_properties.engines import wbremote
    ef = float(os.environ.get("PRAYOGA_PT_EFERMI", "23.7898"))
    w90 = {"dir": PT_DIR, "seed": "Pt", "efermi": ef, "spin": True}
    with P9.Postw90Session(w90) as s:
        p = s.shc((10, 10, 10), np.array([0.0]), [(0, 1, 2)])[(0, 1, 2)][0]

    class K:
        D = 18
    with wbremote.session(K, route="w90", w90=w90, spin=True) as s:
        t, _, _ = s.shc((10, 10, 10), np.array([0.0]), spin_current="qiao")
    assert abs(t[0, 0, 1, 2] - p) < 0.01 * abs(p), (t[0, 0, 1, 2], p)


# -- kpath, kslice, dos, kubo, boltzwann (the rest of postw90) -------------------------------------------------------
@pytest.fixture
def toy():
    from prayoga_tb import textbook as T
    from prayoga_tb.model import TBModel
    km = T.kane_mele(lam_so=0.1, lam_v=0.05)
    return TBModel(lattice=km.lattice, species=km.species, frac_coords=km.frac_coords,
                   site_orbitals=[km.orbital_labels(i) for i in range(2)], onsite=[km.onsite(i) for i in range(2)],
                   hoppings=dict(km._hop), spinful=True, soc=True, kind="wannier", efermi=5.0)


@pytest.fixture
def fake_toy(fake, toy):
    """The stand-in's run with the toy's cell and 4 functions (Wannier90 makes its path points from the cell)."""
    cell = "\n".join(" ".join(f"{x:.10f}" for x in row) for row in np.asarray(toy.lattice, float))
    with open(os.path.join(fake["dir"], "x.win"), "w") as fh:
        fh.write(f"num_wann = 4\nbegin unit_cell_cart\nang\n{cell}\nend unit_cell_cart\n")
    return {k: v for k, v in fake.items() if k != "zip"}


PATH = {"points": [["G", [0, 0, 0]], ["M", [0.5, 0, 0]], ["K", [1 / 3, 1 / 3, 0]], None, ["K'", [-1 / 3, -1 / 3, 0]],
                   ["G", [0, 0, 0]]]}


def test_w90_path_matches_wannier90_rule(toy):
    from prayoga_properties.engines import postw90 as P9
    from prayoga_properties.services import kspace
    rec = kspace.reciprocal(toy)
    pts = [("G", [0, 0, 0]), ("M", [0.5, 0, 0]), ("K", [1 / 3, 1 / 3, 0]), None, ("K'", [-1 / 3, -1 / 3, 0]),
           ("G", [0, 0, 0])]
    wp = P9.w90_path(pts, 0.05, rec)
    L = [np.linalg.norm((np.array(b) - np.array(a)) @ rec) for a, b in
         (([0, 0, 0], [0.5, 0, 0]), ([0.5, 0, 0], [1 / 3, 1 / 3, 0]), ([-1 / 3, -1 / 3, 0], [0, 0, 0]))]
    n = [round(L[0] / 0.05)] + [round(round(L[0] / 0.05) * x / L[0]) for x in L[1:]]
    assert len(wp["frac"]) == sum(n) + 1 and wp["n_first"] == n[0]
    assert abs(wp["x"][-1] - sum(L)) < 1e-12                       # the jump K -> K' adds no length
    assert [t[1] for t in wp["ticks"]] == ["G", "M", "K|K'", "G"]
    assert wp["pieces"] == [(0, n[0] + n[1]), (n[0] + n[1], sum(n) + 1)]
    assert np.allclose(wp["frac"][n[0] + n[1]], [-1 / 3, -1 / 3, 0])   # the end of K is not a point: K' starts
    sp = P9.slice_points(4, 0.25)
    assert len(sp["frac_all"]) == 25 and len(sp["keep"]) == 16
    assert np.allclose(sp["frac_all"][1], [-0.25, -0.5, 0.25]) and np.allclose(sp["frac"].min(axis=0), [-0.5, -0.5, 0.25])


def test_path_and_map_calculators_on_postw90(fake_toy, toy):
    import prayoga_properties as P
    r = P.run(toy, "electronic.bands", {"path": PATH, "dk": 0.05}, engine="postw90", w90=fake_toy)
    x = np.array(r["data"]["x"])
    E = np.array(r["data"]["energies"])
    assert E.shape == (len(x), 4) and np.allclose(E[:, 1], 1.0 + x)       # 5 + b + x, minus the model's E_F (5)
    assert r["engine_info"]["engine"] == "postw90" and r["views"][0]["ticks"][2][1] == "K|K'"
    r = P.run(toy, "geometric.berry_curvature", {"path": PATH, "dk": 0.05, "component": "y"}, engine="postw90",
              w90=fake_toy)
    assert np.allclose(r["data"]["total_occupied"], 2 * np.array(r["data"]["x"]))   # postw90 writes -Ω
    r = P.run(toy, "geometric.berry_curvature", {"mode": "map", "nk": 6}, engine="postw90", w90=fake_toy)
    assert len(r["views"][0]["values"]) == 36
    r = P.run(toy, "geometric.spin_berry", {"path": PATH, "dk": 0.05, "units": "A2", "spin": "n", "spin_n": [0, 1, 1]},
              engine="postw90", w90=fake_toy)
    xs = np.array(r["data"]["x"])
    n = np.array([0, 1, 1]) / np.sqrt(2)
    assert np.allclose(r["data"]["total"], n[1] * (122 + xs) + n[2] * (123 + xs))
    assert r["engine_info"]["runs"] == 2 and r["engine_info"]["spin_current"] == "qiao"
    r = P.run(toy, "geometric.spin_berry", {"mode": "map", "nk": 5, "units": "A2"}, engine="postw90", w90=fake_toy)
    assert len(r["data"]["total"]) == 25 and np.allclose(sorted(set(np.round(r["data"]["total"], 6)))[:2], [123.0, 123.2])
    r = P.run(toy, "electronic.fermi_lines", {"nk": 20, "energy": 0.16}, engine="postw90", w90=fake_toy)
    # band 0: (u-1/2)² + (v-1/2)² = 0.16 on the grid (u, v) in [0, 1]: one closed circle of radius 0.4
    assert r["data"]["bands"] == [0] and r["data"]["n_lines"] == 1
    ln = r["views"][0]["lines"][0]
    assert ln["x"][0] == pytest.approx(ln["x"][-1]) and ln["y"][0] == pytest.approx(ln["y"][-1])


def test_dos_kubo_boltzwann_on_postw90(fake_toy, toy):
    import prayoga_properties as P
    r = P.run(toy, "electronic.dos", {"mesh": [6, 6, 1], "method": "gaussian", "sigma": 0.08,
                                      "energies": {"min": -1, "max": 1, "n": 21}}, engine="postw90", w90=fake_toy)
    assert np.allclose(r["data"]["dos"], 2.0) and r["engine_info"]["smearing_eV"] == 0.08
    r = P.run(toy, "optical.kubo", {"mesh": [4, 4, 1], "freqs": {"min": 0, "max": 2, "n": 21}}, w90=fake_toy)
    w = np.array(r["data"]["freqs"])
    assert r["engine"] == "postw90"                                           # its only engine, not asked for
    assert np.allclose(r["data"]["sigma_S"]["xx"][0], w) and np.allclose(r["data"]["sigma_S"]["xx"][1], -w)
    assert np.allclose(r["data"]["sigma_A"]["xy"][0], 0.5 * w) and np.allclose(r["data"]["jdos"], 3 * w)
    with pytest.raises(ValueError, match="from 0 eV"):
        P.run(toy, "optical.kubo", {"freqs": {"min": -1, "max": 2, "n": 5}}, w90=fake_toy)
    r = P.run(toy, "boltzmann.transport", {"mesh": [4, 4, 1], "mu": {"min": -0.2, "max": 0.2, "n": 5},
                                           "temperatures": [100, 200, 300], "component": "xx"}, engine="postw90",
              w90=fake_toy)
    mu, T = np.array(r["data"]["mu"]), np.array(r["data"]["temperatures"])
    assert np.allclose(mu, [-0.2, -0.1, 0, 0.1, 0.2]) and np.allclose(T, [100, 200, 300])
    sig = np.array(r["data"]["sigma"])
    assert np.allclose(sig[:, 0, 0, 0], 1e6 * (1 + mu + 5.0))                 # the stand-in's μ is absolute
    see = r["views"][1]["series"]
    assert see[2]["name"] == "T = 300 K" and np.allclose(see[2]["values"], 300.0)   # 1e-6 T V/K in μV/K
    with pytest.raises(ValueError, match="evenly spaced"):
        P.run(toy, "boltzmann.transport", {"temperatures": [100, 150, 300]}, engine="postw90", w90=fake_toy)
    with pytest.raises(ValueError, match="route w90"):
        P.run(toy, "boltzmann.transport", {}, engine="postw90")              # no files: nothing to run on


@pytest.fixture
def fake_collinear(fake, toy, tmp_path):
    """A collinear run's files: the channels x_up.* and x_dn.* (spinless, no .spn)."""
    cell = "\n".join(" ".join(f"{x:.10f}" for x in row) for row in np.asarray(toy.lattice, float))
    z = tmp_path / "xc_postw90_files.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for ch in ("up", "dn"):
            for ext, data in (("chk", b"\0" * 10), ("eig", b"1 1 0.0\n"), ("mmn", b"x"),
                              ("win", f"num_wann = 2\nbegin unit_cell_cart\nang\n{cell}\nend unit_cell_cart\n")):
                zf.writestr(f"x_{ch}.{ext}", data)
    return {"zip": str(z), "seed": "x", "efermi": 5.0, "spin": False, "ryoo": False, "collinear": True,
            "seeds": ["x_up", "x_dn"]}


def test_collinear_run_dos_and_boltzmann_add_the_channels(fake_collinear, toy):
    """A collinear run: each channel with one electron per state, the DOS, σ and K added and S = −σ⁻¹ (σS) of the
    sums (the σ-weighted mean of the channels' S); the optical conductivity adds the channels' σ and JDOS (issue 40); the calculations that do not add
    up are refused with the reason."""
    import prayoga_properties as P
    from prayoga_properties.engines import postw90 as P9
    r = P.run(toy, "electronic.dos", {"mesh": [6, 6, 1], "method": "gaussian", "sigma": 0.08,
                                      "energies": {"min": -1, "max": 1, "n": 21}}, engine="postw90", w90=fake_collinear)
    assert np.allclose(r["data"]["dos"], 4.0) and np.allclose(r["data"]["dos_up"], 1.0)    # 2 x (1/2 + 3/2)
    assert np.allclose(r["data"]["dos_down"], 3.0) and r["engine_info"]["spin_channels"] == ["up", "down"]
    assert r["engine_info"]["runs"] == 2 and any("collinear run" in n for n in r["notes"])
    r = P.run(toy, "boltzmann.transport", {"mesh": [4, 4, 1], "mu": {"min": -0.2, "max": 0.2, "n": 5},
                                           "temperatures": [100, 300], "component": "xx"}, engine="postw90",
              w90=fake_collinear)
    mu = np.array(r["data"]["mu"])
    sig, see, kap = (np.array(r["data"][k]) for k in ("sigma", "seebeck", "kappa"))
    assert np.allclose(sig[:, 0, 0, 0], 2e6 * (1 + mu + 5.0)) and np.allclose(sig[:, 0, 0, 1], 0)
    assert np.allclose(see[:, 1, 0, 0], (0.5 * 1 + 1.5 * 2) / 2.0 * 1e-6 * 300)       # σ-weighted: 1.75 μV/K per K
    assert np.allclose(kap[:, 1, 0, 0], 2 * 0.1 * 300)
    ch = r["data"]["channels"]
    assert np.allclose(np.array(ch["down"]["seebeck"])[:, 1, 0, 0], 2e-6 * 300)
    assert any("per spin channel" in v.get("title", "") for v in r["views"])
    r = P.run(toy, "optical.kubo", {"mesh": [4, 4, 1], "freqs": {"min": 0, "max": 2, "n": 21}}, w90=fake_collinear)
    w = np.array(r["data"]["freqs"])     # issue 40: each channel's output halved (postw90's kubo counts two electrons
    # per state in a spinless run whatever num_elec_per_state says), then added: two identical channels = one spinless
    assert np.allclose(r["data"]["sigma_S"]["xx"][0], w) and np.allclose(r["data"]["jdos"], 3 * w)
    ch = r["data"]["channels"]
    assert set(ch) == {"up", "down"} and np.allclose(ch["up"]["sigma_S"]["xx"][0], w / 2)
    assert np.allclose(ch["down"]["jdos"], 1.5 * w)
    assert r["engine_info"]["spin_channels"] == ["up", "down"] and r["engine_info"]["runs"] == 2
    chk = r["engine_info"]["sigma_A_check"]                 # the stand-in writes σ^A = w/2: reported and warned
    assert chk["up"] >= 0.5 and any("σ^A of a spin channel" in x for x in r["warnings"])
    assert any("per spin channel" in v.get("title", "") for v in r["views"])
    with pytest.raises(ValueError, match="collinear run"):
        P.run(toy, "geometric.ahc", {"mesh": [4, 4, 1]}, engine="postw90", w90=fake_collinear)
    assert P9.seebeck_from(np.zeros((1, 1, 3, 3)), np.ones((1, 1, 3, 3))).max() == 0.0     # no carriers: S = 0


def test_native_spin_berry_map_and_fermi_lines(toy):
    """The new native pieces: the spin Berry curvature map equals the path calculation at the same k-points; Fermi
    lines of graphene's π band near E_F are closed loops around K and K'."""
    import prayoga_properties as P
    from prayoga_properties.geometric import kubo
    from prayoga_properties.services import kspace
    from prayoga_properties.services.bloch import Kernel
    from prayoga_tb import textbook as T
    r = P.run(toy, "geometric.spin_berry", {"mode": "map", "nk": 8, "units": "A2"})
    k = np.array(r["data"]["k_cart"])
    om, E = kubo.spin_curvature(Kernel(toy), k, "z", "x", "y", 1e-4)
    assert np.allclose(r["data"]["total"], np.sum((E <= 0) * om, axis=1), atol=1e-9)
    g = P.run(T.graphene(), "electronic.fermi_lines", {"nk": 60, "energy": 0.3})
    assert g["data"]["bands"] == [1] and g["data"]["n_lines"] >= 2
    for ln in g["views"][0]["lines"]:
        kk = np.column_stack([ln["x"], ln["y"]])
        assert np.allclose(kk[0], kk[-1], atol=1e-9) or len(kk) > 3
    from prayoga_tb.model import TBModel
    fcc = TBModel(lattice=2.0 * np.array([[0, 1, 1], [1, 0, 1], [1, 1, 0]], float), species=["X"],
                  frac_coords=[[0, 0, 0]], site_orbitals=[["s"]], onsite=[np.zeros((1, 1), complex)],
                  hoppings={(0, 0, R): -np.ones((1, 1), complex) for R in
                            ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, -1, 0), (0, 1, -1), (1, 0, -1))}, kind="tb")
    with pytest.raises(ValueError, match="layer cell"):
        P.run(fcc, "geometric.berry_curvature", {"mode": "map", "nk": 4})
    c = P.run(fcc, "electronic.fermi_lines", {"nk": 30, "energy": 0.0})      # a 3D cell: its b1-b2 plane
    assert c["data"]["n_lines"] >= 1 and "b1" in c["views"][0]["x_label"]


def test_an_overflowed_postw90_value_is_missing_not_a_crash(fake):
    """postw90.x prints a value too large for its output field as asterisks (Fe AHC at 60³, kT = 0: "could not
    convert string to float: '************'" stopped the recipe). Now that energy is missing (NaN, null in the
    result), with a warning naming it; the other energies stand."""
    import prayoga_properties as P
    from prayoga_properties.engines import postw90 as P9
    from prayoga_tb import textbook as T
    from prayoga_tb.model import TBModel
    assert np.isnan(P9.fortran_float("************")) and P9.fortran_float("-1.5D+02") == -150.0
    with open(os.path.join(fake["dir"], "x.win"), "a") as fh:
        fh.write("! overflow\n")
    km = T.kane_mele(lam_so=0.1, lam_v=0.05)
    m = TBModel(lattice=km.lattice, species=km.species, frac_coords=km.frac_coords,
                site_orbitals=[km.orbital_labels(i) for i in range(2)], onsite=[km.onsite(i) for i in range(2)],
                hoppings=dict(km._hop), spinful=True, soc=True, kind="wannier", efermi=5.0)
    w90 = {k: v for k, v in fake.items() if k != "zip"}
    r = P.run(m, "geometric.ahc", {"mesh": [8, 8, 1], "energies": {"min": -0.1, "max": 0.1, "n": 2}, "smearing": 0,
                                   "component": "z"}, engine="postw90", w90=w90)
    s = r["data"]["sigma"]
    assert s[2] is None or not np.isfinite(s[2])
    assert np.allclose(s[:2], 3 * (np.array([-0.1, 0.0]) + 5))
    assert r["engine_info"]["postw90_overflow_eV"] == [0.1]
    assert any("could not print" in w and "+0.100" in w for w in r["warnings"])


def test_postw90s_own_adaptive_refinement(fake):
    """postw90.x's adaptive refinement of the AHC (berry_curv_adpt_kmesh / _thresh; Wannier90 tutorial 18: 5, 100 Å²)
    as p90_adpt_kmesh / p90_adpt_thresh - postw90 engine only; 1 = off."""
    import prayoga_properties as P
    from prayoga_properties.engines import postw90 as P9
    from prayoga_tb import textbook as T
    from prayoga_tb.model import TBModel
    lines = P9.task_lines("ahc", [8, 8, 8], [0.0, 0.1], adpt=(5, 100.0))
    assert "berry_curv_adpt_kmesh = 5" in lines and "berry_curv_adpt_kmesh_thresh = 100.0" in lines
    assert not [ln for ln in P9.task_lines("ahc", [8, 8, 8], [0.0, 0.1], adpt=(1, 100.0)) if "adpt" in ln]
    assert "berry_curv_adpt_kmesh = 3" not in P9.edit_win("berry_curv_adpt_kmesh = 3\nnum_wann = 2\n", [])
    km = T.kane_mele(lam_so=0.1, lam_v=0.05)
    m = TBModel(lattice=km.lattice, species=km.species, frac_coords=km.frac_coords,
                site_orbitals=[km.orbital_labels(i) for i in range(2)], onsite=[km.onsite(i) for i in range(2)],
                hoppings=dict(km._hop), spinful=True, soc=True, kind="wannier", efermi=5.0)
    w90 = {k: v for k, v in fake.items() if k != "zip"}
    inp = {"mesh": [8, 8, 1], "energies": {"min": -0.1, "max": 0.1, "n": 2}, "smearing": 0, "component": "z"}
    r = P.run(m, "geometric.ahc", {**inp, "p90_adpt_kmesh": 5}, engine="postw90", w90=w90)
    assert r["engine_info"]["refinement"] == {"berry_curv_adpt_kmesh": 5, "berry_curv_adpt_kmesh_thresh_A2": 100.0}
    assert any("berry_curv_adpt_kmesh = 5" in n for n in r["notes"]) and r["inputs"]["p90_adpt_kmesh"] == 5
    r = P.run(m, "geometric.ahc", inp, engine="postw90", w90=w90)
    assert r["engine_info"]["refinement"] == 0 and any("its own is p90_adpt_kmesh" in n for n in r["notes"])
    n = P.run(m, "geometric.ahc", {**inp, "refine": False}, engine="native")
    assert "p90_adpt_kmesh" not in n["inputs"]                       # the other engines do not record it


def test_fortran_numbers_with_a_three_digit_exponent():
    """postw90.x prints 1e-100 and smaller as -0.50552404-100 (Fortran drops the E when the exponent has three
    digits); found in a kubo output (issue 40)."""
    from prayoga_properties.engines.postw90 import fortran_float
    assert fortran_float("-0.50552404-100") == pytest.approx(-0.50552404e-100, rel=1e-12)
    assert fortran_float("0.12+101") == pytest.approx(0.12e101) and fortran_float("1.5D-03") == 1.5e-3
    assert fortran_float("-3.0") == -3.0 and np.isnan(fortran_float("*****"))
