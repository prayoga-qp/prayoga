# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Importing a Wannier run made elsewhere (prayoga_wannier.importer): the one-file export, the run zip + postw90 zip,
a project archive (zips inside a zip); the structural checks that refuse, the band check (accept below 1 meV, warn up
to 50 meV, refuse above unless an administrator overrides), E_F, zip safety, the canonical model hash. Data: the
silicon sp3 illustrative run (examples/wannier/wannier-silicon-sp3: .chk, .eig, model, summary)."""
import gzip
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile

import numpy as np
import pytest

import _paths

pytest.importorskip("scipy")
from prayoga_wannier import importer as IM  # noqa: E402

SI = os.path.join(_paths.ROOT, "examples", "wannier", "wannier-silicon-sp3")
SEED = "silicon"


def _bytes(name):
    path = os.path.join(SI, "wannier", name)
    if os.path.exists(path):
        with open(path, "rb") as fh:
            return fh.read()
    with gzip.open(path + ".gz", "rb") as fh:
        return fh.read()


def _model_dict():
    return json.loads(_bytes(f"{SEED}_model.json"))


def _shifted_model(delta):
    """The run's model with every on-site energy raised by ``delta`` eV (another model)."""
    from prayoga_tb.io import model_from_dict
    m = model_from_dict(_model_dict())
    for i in range(len(m._onsite)):
        m._onsite[i] = m._onsite[i] + delta * np.eye(m._onsite[i].shape[0])
    return json.dumps(m.to_dict()).encode()


def run_zip(path, *, model=None, summary=None, extra=None, drop=()):
    s = summary if summary is not None else json.loads(_bytes("wannier_summary.json"))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n in (f"{SEED}.win", f"{SEED}.wout", f"{SEED}_hr.dat", f"{SEED}_centres.xyz"):
            if n not in drop:
                z.writestr(n, _bytes(n))
        z.writestr(f"{SEED}_model.json", model if model is not None else _bytes(f"{SEED}_model.json"))
        z.writestr("wannier_summary.json", json.dumps(s))
        with open(os.path.join(SI, "recipe.json"), "rb") as fh:
            z.writestr("recipe.json", fh.read())
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return str(path)


def postw90_zip(path, *, win=None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{SEED}.win", win if win is not None else _bytes(f"{SEED}.win"))
        z.writestr(f"{SEED}.chk", _bytes(f"{SEED}.chk"))
        z.writestr(f"{SEED}.eig", _bytes(f"{SEED}.eig"))
        z.writestr(f"{SEED}.mmn", b"stand-in: the import reads only its presence\n")
        z.writestr("README.txt", "postw90 files\n")
    return str(path)


def inspect(tmp_path, paths, **kw):
    rep = IM.inspect(paths, workdir=str(tmp_path / "work"), **kw)
    return rep


@pytest.fixture
def pair(tmp_path):
    return run_zip(tmp_path / f"{SEED}_wannier_run.zip"), postw90_zip(tmp_path / f"{SEED}_postw90_files.zip")


def test_run_zip_and_postw90_zip(tmp_path, pair):
    rep = inspect(tmp_path, list(pair))
    try:
        assert rep["verdict"] == "ok", IM.report_lines(rep)
        assert rep["seed"] == SEED and rep["num_wann"] == 8 and rep["spin"] == "none"
        assert rep["band_check"]["max_meV"] < 1 and rep["band_check"]["verdict"] == "ok"
        assert len(rep["band_check"]["k_points"]) == 8 and rep["band_check"]["k_points"][0] == [0, 0, 0]
        assert rep["efermi"] == 6.2026 and rep["efermi_source"] == "wannier_summary.json"
        assert rep["postw90"]["files"].keys() == {f"{SEED}.win", f"{SEED}.chk", f"{SEED}.eig", f"{SEED}.mmn"}
        from prayoga_tb.io import model_sha256
        assert rep["model_sha256"] == model_sha256(_bytes(f"{SEED}_model.json"))
        assert [s["name"] for s in rep["sources"]] == [f"{SEED}_wannier_run.zip", f"{SEED}_postw90_files.zip"]
        out = IM.materialise(rep, str(tmp_path / "kept"))
        assert zipfile.ZipFile(out["postw90_zip"]).namelist()[:3] == [f"{SEED}.win", f"{SEED}.chk", f"{SEED}.eig"]
        assert json.load(open(out["import.json"]))["verdict"] == "ok"
        assert os.path.basename(out["model"]) == f"{SEED}_model.json"
    finally:
        IM.close(rep)


def test_one_file_export_and_project_archive(tmp_path, pair):
    exp = IM.export_zip(str(tmp_path / f"{SEED}_wannier_export.zip"), run_zip=pair[0], postw90_zip=pair[1],
                        info={"seed": SEED})
    names = zipfile.ZipFile(exp).namelist()
    assert "export.json" in names and f"{SEED}_postw90_files.zip" in names
    assert zipfile.ZipFile(exp).getinfo(f"{SEED}_postw90_files.zip").compress_type == zipfile.ZIP_STORED
    assert zipfile.ZipFile(exp).testzip() is None
    blocks = list(IM.export_stream(run_zip=pair[0], postw90=open(pair[1], "rb"), postw90_name="p.zip",
                                   extra={"qe_scf.out": b"the Fermi energy is 6.2026 ev"}, chunk=4096))
    assert len(blocks) > 3 and zipfile.ZipFile(io.BytesIO(b"".join(blocks))).read("p.zip") == open(pair[1], "rb").read()
    rep = inspect(tmp_path, [exp])
    assert rep["verdict"] == "ok", IM.report_lines(rep)
    assert rep["export"]["format"] == IM.EXPORT_FORMAT
    IM.close(rep)
    arch = tmp_path / "Project.zip"                       # the project's "Download all": deflated zips in results/
    with zipfile.ZipFile(arch, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(pair[0], f"results/{SEED}_wannier_run.zip")
        z.write(pair[1], f"results/{SEED}_postw90_files.zip")
        z.writestr("inputs/notes.txt", "x")
    rep = inspect(tmp_path / "b", [str(arch)])
    assert rep["verdict"] == "ok", IM.report_lines(rep)
    assert rep["postw90"]["zip"].startswith("Project.zip:results/")
    IM.close(rep)


def test_band_check_thresholds_and_override(tmp_path):
    p90 = postw90_zip(tmp_path / "p.zip")
    for delta, verdict in ((0.02, "warn"), (0.08, "refuse")):
        d = tmp_path / f"d{delta}"
        d.mkdir()
        rep = inspect(d, [run_zip(d / "r.zip", model=_shifted_model(delta)), p90])
        assert rep["verdict"] == verdict, IM.report_lines(rep)
        assert abs(rep["band_check"]["max_meV"] - delta * 1e3) < 0.5
        IM.close(rep)
    d = tmp_path / "over"
    d.mkdir()
    rep = inspect(d, [run_zip(d / "r.zip", model=_shifted_model(0.08)), p90], override=True)
    assert rep["verdict"] == "warn" and rep["band_check"]["verdict"] == "override"
    assert any("override" in w for w in rep["warnings"])
    IM.close(rep)


def test_structural_mismatches_are_refused_even_with_override(tmp_path):
    p90 = postw90_zip(tmp_path / "p.zip")
    # another run's model (copper: 7 functions in another cell)
    with gzip.open(os.path.join(_paths.ROOT, "examples", "wannier", "wannier-copper-ds", "wannier",
                                "copper_model.json.gz")) as fh:
        cu = fh.read()
    rep = inspect(tmp_path / "a", [run_zip(tmp_path / "a.zip", model=cu), p90], override=True)
    assert rep["verdict"] == "refuse"
    assert any(e.startswith("num_wann") for e in rep["errors"]) and any(e.startswith("cell") for e in rep["errors"])
    IM.close(rep)
    # the .win says spinors
    win = _bytes(f"{SEED}.win").decode() + "\nspinors = true\n"
    rep = inspect(tmp_path / "b", [run_zip(tmp_path / "b.zip"), postw90_zip(tmp_path / "pb.zip", win=win)])
    assert rep["verdict"] == "refuse" and any(e.startswith("spin") for e in rep["errors"])
    IM.close(rep)
    # the recorded model hash differs
    s = json.loads(_bytes("wannier_summary.json"))
    s["model_sha256"] = "0" * 64
    rep = inspect(tmp_path / "c", [run_zip(tmp_path / "c.zip", summary=s), p90])
    assert rep["verdict"] == "refuse" and any("not the run's own" in e for e in rep["errors"])
    IM.close(rep)
    # the recorded hash matches: no note about it
    from prayoga_tb.io import model_sha256
    s["model_sha256"] = model_sha256(_bytes(f"{SEED}_model.json"))
    rep = inspect(tmp_path / "d", [run_zip(tmp_path / "d.zip", summary=s), p90])
    assert rep["verdict"] == "ok" and not any("sha256" in n for n in rep["notes"])
    IM.close(rep)


def test_missing_files_and_efermi(tmp_path, pair):
    rep = inspect(tmp_path / "a", [pair[0]])
    assert rep["verdict"] == "refuse" and "postw90" in rep["errors"][0] and f"{SEED}_postw90_files.zip" in rep["errors"][0]
    IM.close(rep)
    rep = inspect(tmp_path / "b", [pair[1]])
    assert rep["verdict"] == "refuse" and "wannier_summary.json is missing" in rep["errors"][0]
    IM.close(rep)
    s = json.loads(_bytes("wannier_summary.json"))
    s.pop("efermi_eV")
    r = run_zip(tmp_path / "c.zip", summary=s)
    rep = inspect(tmp_path / "c", [r, pair[1]])
    assert rep["verdict"] == "refuse" and "E_F is not in the files" in rep["errors"][0]
    IM.close(rep)
    rep = inspect(tmp_path / "d", [r, pair[1]], efermi=6.2026)
    assert rep["verdict"] == "ok" and rep["efermi_source"] == "given"
    IM.close(rep)
    rep = inspect(tmp_path / "e", list(pair), efermi=7.0)
    assert rep["verdict"] == "warn" and rep["efermi"] == 6.2026
    IM.close(rep)


def test_two_runs_need_a_seed_and_unsafe_names_are_refused(tmp_path, pair):
    s = json.loads(_bytes("wannier_summary.json"))
    arch = tmp_path / "two.zip"
    with zipfile.ZipFile(arch, "w") as z:
        z.write(pair[0], f"results/{SEED}_wannier_run.zip")
        z.write(pair[1], f"results/{SEED}_postw90_files.zip")
        z.writestr("results/other/wannier_summary.json", json.dumps({**s, "seed": "other"}))
    rep = inspect(tmp_path / "a", [str(arch)])
    assert rep["verdict"] == "refuse" and "2 Wannier runs (other, silicon)" in rep["errors"][0]
    IM.close(rep)
    rep = inspect(tmp_path / "b", [str(arch)], seed=SEED)
    assert rep["verdict"] == "ok", IM.report_lines(rep)
    IM.close(rep)
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.txt", "x")
    rep = inspect(tmp_path / "c", [str(bad)])
    assert rep["verdict"] == "refuse" and "unsafe member name" in rep["errors"][0]
    IM.close(rep)


def test_chk_reader_agrees_with_the_full_one(tmp_path):
    from prayoga_wannier.spin import read_chk
    p = tmp_path / "s.chk"
    p.write_bytes(_bytes(f"{SEED}.chk"))
    a, b = IM.read_chk(str(p)), read_chk(str(p))
    for k in ("num_bands", "num_wann", "num_kpts", "mp_grid", "have_disentangled"):
        assert a[k] == b[k], k
    for k in ("real_lattice", "kpt_latt", "u_matrix", "u_matrix_opt", "lwindow", "wannier_centres"):
        assert np.array_equal(a[k], b[k]), k


def test_one_canonical_model_hash():
    from prayoga_properties.recipe import bytes_sha256
    from prayoga_tb.io import model_sha256
    raw = _bytes(f"{SEED}_model.json")
    pretty = json.dumps(json.loads(raw), indent=3).replace("\n", "\r\n").encode()
    assert bytes_sha256(raw) == model_sha256(raw) == model_sha256(pretty) == model_sha256(gzip.compress(raw))


def test_command_line(tmp_path, pair):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    r = subprocess.run([sys.executable, "-m", "prayoga_wannier", "import-check", *pair, "--keep", str(tmp_path / "k")],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "verdict: ok" in r.stdout and "bands: largest difference" in r.stdout
    assert os.path.exists(tmp_path / "k" / f"{SEED}_postw90_files.zip")
    r = subprocess.run([sys.executable, "-m", "prayoga_wannier", "import-check", pair[0], "--json"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 1 and json.loads(r.stdout)["verdict"] == "refuse"


EXAMPLES = {"silicon": "wannier-silicon-sp3", "copper": "wannier-copper-ds", "gaas": "wannier-gaas-sp",
            "graphene": "wannier-graphene-pz", "bilayer": "wannier-bilayer-graphene"}


@pytest.mark.parametrize("seed", sorted(EXAMPLES))
def test_every_wannier_example_imports(tmp_path, seed):
    """Every illustrative Wannier run with a .chk imports with its own model below 1 meV - including the hexagonal
    cells, whose lattice matrix is not symmetric (the .chk's real_lattice rows are the lattice vectors)."""
    d = os.path.join(_paths.ROOT, "examples", "wannier", EXAMPLES[seed], "wannier")

    def raw(name):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return open(p, "rb").read()
        with gzip.open(p + ".gz", "rb") as fh:
            return fh.read()
    run, p90 = tmp_path / f"{seed}_wannier_run.zip", tmp_path / f"{seed}_postw90_files.zip"
    with zipfile.ZipFile(run, "w") as z:
        for n in (f"{seed}_model.json", "wannier_summary.json", f"{seed}.win"):
            z.writestr(n, raw(n))
    with zipfile.ZipFile(p90, "w") as z:
        for n in (f"{seed}.win", f"{seed}.chk", f"{seed}.eig"):
            z.writestr(n, raw(n))
        z.writestr(f"{seed}.mmn", b"stand-in")
    rep = IM.inspect([str(run), str(p90)], workdir=str(tmp_path / "w"))
    try:
        assert rep["verdict"] == "ok", IM.report_lines(rep)
        assert rep["band_check"]["max_meV"] < 0.1
    finally:
        IM.close(rep)


def test_renamed_duplicates_of_a_project_archive_are_found(tmp_path, pair):
    """A project archive names a second wannier_summary.json "<6 hex>_wannier_summary.json": still found."""
    arch = tmp_path / "Project.zip"
    with zipfile.ZipFile(arch, "w") as z:
        z.writestr("results/wannier_summary.json", json.dumps({"seed": "other", "seeds": ["other"]}))
        z.writestr("results/80ff17_wannier_summary.json", _bytes("wannier_summary.json"))
        z.writestr(f"results/{SEED}_model.json", _bytes(f"{SEED}_model.json"))
        z.write(pair[1], f"results/{SEED}_postw90_files.zip")
    rep = inspect(tmp_path / "a", [str(arch)], seed=SEED)
    assert rep["verdict"] == "ok", IM.report_lines(rep)
    assert rep["summary_entry"].endswith("80ff17_wannier_summary.json")
    IM.close(rep)



def test_files_are_linked_or_copied_never_symlinked(tmp_path, pair, monkeypatch):
    """materialise keeps the given postw90 zip as it is: a hard link on the same file system, a copy when linking
    fails (another file system, a read-only mount); never a symlink. The kept file survives the source."""
    import errno
    src = tmp_path / "src"
    src.mkdir()
    run, p90 = shutil.copy(pair[0], src), shutil.copy(pair[1], src)
    rep = inspect(tmp_path / "a", [run, p90])
    out = IM.materialise(rep, str(tmp_path / "kept_a"))
    IM.close(rep)
    kept = out["postw90_zip"]
    assert not os.path.islink(kept) and os.stat(kept).st_ino == os.stat(p90).st_ino        # linked
    real_link = os.link

    def refuse(a, b, **kw):
        raise OSError(errno.EXDEV, "Invalid cross-device link")
    monkeypatch.setattr(IM.os, "link", refuse)
    rep = inspect(tmp_path / "b", [run, p90])
    out = IM.materialise(rep, str(tmp_path / "kept_b"))
    IM.close(rep)
    copied = out["postw90_zip"]
    assert not os.path.islink(copied) and os.stat(copied).st_ino != os.stat(p90).st_ino   # copied
    monkeypatch.setattr(IM.os, "link", real_link)
    data = open(p90, "rb").read()
    os.remove(p90)                                                  # the source goes: both kept files stay whole
    for f in (kept, copied):
        assert open(f, "rb").read() == data and zipfile.ZipFile(f).testzip() is None
