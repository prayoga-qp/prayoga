# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""QE charge densities in either format (prayoga_dft.qe_density): .dat (QE without HDF5, PRAYOGA's QE worker image)
and .hdf5 (QE with HDF5, conda-forge). The conversion is exact both ways (nspin 1 / 2 / 4, gamma_only), checked on
real files: the copper example's .dat (QE 6.7, no HDF5) comes back byte for byte, and the HDF5 files of QE 7.6
(iron-soc, nspin 4; the fixture, nspin 2 + Gamma) come back with the same h5dump. A restored density is converted to
the format of the local pw.x; when that cannot be done the run says so before it starts.

With pw.x on PATH and PRAYOGA_QE_DENSITY_SCF=1, test_converted_iron_soc_density_gives_the_scf_energy runs one SCF
iteration of the iron-soc example from its density stored in the other format (about a minute on 2 processes)."""
import json
import os
import shutil
import subprocess
import zipfile

import numpy as np
import pytest

import _paths

import prayoga_dft.qe_density as D
import prayoga_dft.qe_run as R

EX = os.path.join(_paths.ROOT, "examples", "wannier")
FIX = os.path.join(_paths.ROOT, "tests", "fixtures", "qe_density")
h5py = pytest.importorskip("h5py")


def _same(a: D.Density, b: D.Density) -> bool:
    return (a.nspin == b.nspin and a.gamma_only == b.gamma_only and np.array_equal(a.mill, b.mill)
            and np.array_equal(a.b, b.b) and len(a.rho) == len(b.rho)
            and all(np.array_equal(x.view("<f8"), y.view("<f8")) and
                    np.array_equal(np.signbit(x.view("<f8")), np.signbit(y.view("<f8"))) for x, y in zip(a.rho, b.rho)))


def _synthetic(nspin, gamma=False, ngm=57, seed=0):
    rng = np.random.default_rng(seed)
    rho = [rng.normal(size=ngm) + 1j * rng.normal(size=ngm) for _ in D.COMPONENTS[nspin]]
    rho[0][0] = -0.0 + 0.0j                                     # a signed zero survives
    return D.Density(gamma, nspin, rng.normal(size=(3, 3)), rng.integers(-9, 9, size=(ngm, 3)).astype(np.int32), rho)


@pytest.mark.parametrize("nspin", [1, 2, 4])
@pytest.mark.parametrize("gamma", [False, True])
def test_round_trip(tmp_path, nspin, gamma):
    d = _synthetic(nspin, gamma)
    D.write_dat(d, tmp_path / "a.dat")
    D.write_hdf5(D.read_dat(tmp_path / "a.dat"), tmp_path / "b.hdf5")
    back = D.read_hdf5(tmp_path / "b.hdf5")
    assert _same(d, back)
    D.write_dat(back, tmp_path / "c.dat")
    assert (tmp_path / "a.dat").read_bytes() == (tmp_path / "c.dat").read_bytes()
    with h5py.File(tmp_path / "b.hdf5") as f:
        assert sorted(f) == sorted(("MillerIndices",) + D.COMPONENTS[nspin])
        assert f.attrs["gamma_only"] == (b".TRUE." if gamma else b".FALSE.") and int(f.attrs["nspin"]) == nspin


def test_wrong_inputs_are_refused(tmp_path):
    d = _synthetic(2)
    d.rho = d.rho[:1]
    with pytest.raises(ValueError, match="nspin = 2 needs 2"):
        D.write_dat(d, tmp_path / "x.dat")
    (tmp_path / "junk.dat").write_bytes(b"fake charge density\n")
    with pytest.raises(ValueError, match="record markers|not a QE"):
        D.read_dat(tmp_path / "junk.dat")


def _unzip(zip_path, dest):
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dest)
        top = z.namelist()[0].split("/", 1)[0]
    return os.path.join(dest, top)


def _h5dump_equal(a, b):
    """The same file content: attributes (with their HDF5 types), datasets and values."""
    with h5py.File(a) as fa, h5py.File(b) as fb:
        def attrs(obj):
            return {k: (obj.attrs.get_id(k).get_type().get_class(), obj.attrs.get_id(k).get_type().get_size(),
                        np.asarray(obj.attrs[k]).tobytes()) for k in obj.attrs}
        if attrs(fa) != attrs(fb) or sorted(fa) != sorted(fb):
            return False
        return all(attrs(fa[k]) == attrs(fb[k]) and fa[k].dtype == fb[k].dtype and fa[k].shape == fb[k].shape
                   and fa[k][()].tobytes() == fb[k][()].tobytes() for k in fa)


def test_real_dat_comes_back_byte_for_byte(tmp_path):
    """The copper example's density, written by pw.x 6.7 without HDF5: .dat -> .hdf5 -> .dat is the same file."""
    save = _unzip(os.path.join(EX, "wannier-copper-ds", "dft", "qe_density.zip"), tmp_path)
    src = os.path.join(save, D.DAT)
    d = D.read_dat(src)
    assert (d.nspin, d.gamma_only, d.ngm_g) == (1, False, 26133)
    D.write_hdf5(d, tmp_path / "cu.hdf5")
    D.write_dat(D.read_hdf5(tmp_path / "cu.hdf5"), tmp_path / "cu.dat")
    assert open(src, "rb").read() == (tmp_path / "cu.dat").read_bytes()


def test_real_hdf5_comes_back_the_same(tmp_path):
    """pw.x 7.6's own HDF5 (nspin 2 and gamma_only: the fixture) -> .dat -> .hdf5: the same attributes, types and
    numbers (gamma_only as a 6-character Fortran string, rhodiff_g)."""
    src = os.path.join(FIX, "fe_nspin2_gamma.hdf5")
    d = D.read_hdf5(src)
    assert (d.nspin, d.gamma_only, d.ngm_g) == (2, True, 1903)
    D.write_dat(d, tmp_path / "fe.dat")
    D.write_hdf5(D.read_dat(tmp_path / "fe.dat"), tmp_path / "fe.hdf5")
    assert _h5dump_equal(src, tmp_path / "fe.hdf5")


def test_iron_soc_example_both_ways(tmp_path):
    """iron-soc (nspin 4, converted from pw.x 7.5's HDF5 on 29 Nov 2026): .dat -> .hdf5 -> .dat exactly; its
    first coefficient is the electron count / volume."""
    save = _unzip(os.path.join(EX, "wannier-iron-soc", "dft", "qe_density.zip"), tmp_path)
    d = D.read_dat(os.path.join(save, D.DAT))
    assert (d.nspin, d.ngm_g, len(d.rho)) == (4, 10425, 4)
    assert np.array_equal(d.mill[0], [0, 0, 0]) and d.rho[0][0].real > 0 and d.rho[3][0].real > 0   # m_z > 0: +z
    D.write_hdf5(d, tmp_path / "x.hdf5")
    D.write_dat(D.read_hdf5(tmp_path / "x.hdf5"), tmp_path / "x.dat")
    assert open(os.path.join(save, D.DAT), "rb").read() == (tmp_path / "x.dat").read_bytes()


def test_every_example_density_is_dat():
    """The QE worker image's QE (7.5 compiled without HDF5) reads only .dat: every illustrative density is .dat
    (wannier-iron-soc, -iron-spd and -gaas-sp were .hdf5 until 29 Nov 2026: issue 37's read_rhog failure)."""
    zips = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(_paths.ROOT, "examples")) for f in fs
            if f.endswith("qe_density.zip")]
    assert len(zips) >= 7
    assert {z: D.zip_format(z) for z in zips} == {z: "dat" for z in zips}


def test_convert_zip_keeps_the_other_entries(tmp_path):
    src = os.path.join(EX, "wannier-copper-ds", "dft", "qe_density.zip")
    z = shutil.copy(src, tmp_path / "d.zip")
    assert D.convert_zip(z, "hdf5") == "dat" and D.zip_format(z) == "hdf5"
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(z) as b:
        old = {i.filename: (i.date_time, a.read(i)) for i in a.infolist() if not i.filename.endswith(D.DAT)}
        new = {i.filename: (i.date_time, b.read(i)) for i in b.infolist() if not i.filename.endswith(D.HDF5)}
        assert old == new and R.density_prefix(z) == "copper"
    assert D.convert_zip(z, "dat") == "hdf5"
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(z) as b:
        assert a.read("copper.save/charge-density.dat") == b.read("copper.save/charge-density.dat")
    assert D.main(["--check", str(z)]) == 0


def test_restore_converts_to_the_local_format(tmp_path, monkeypatch):
    src = os.path.join(EX, "wannier-copper-ds", "dft", "qe_density.zip")
    logs = []
    monkeypatch.setenv(D.ENV, "hdf5")
    assert R.restore_density(src, str(tmp_path / "a"), log=logs.append) == "copper"
    save = tmp_path / "a" / "qe_scratch" / "copper.save"
    assert D.save_format(save) == "hdf5" and not (save / D.DAT).exists()
    assert any("converted to charge-density.hdf5" in s for s in logs)
    monkeypatch.setenv(D.ENV, "dat")
    R.restore_density(src, str(tmp_path / "b"))
    assert D.save_format(tmp_path / "b" / "qe_scratch" / "copper.save") == "dat"
    monkeypatch.setenv(D.ENV, "bogus")
    with pytest.raises(ValueError, match="dat or hdf5"):
        D.local_format()


def test_local_format_of_a_program(tmp_path, monkeypatch):
    monkeypatch.delenv(D.ENV, raising=False)
    fake = tmp_path / "pw.x"
    fake.write_bytes(b"#!/bin/sh\n# links libhdf5_fortran.so\n")
    assert D.local_format(str(fake)) == "hdf5"
    plain = tmp_path / "pw2.x"
    plain.write_bytes(b"#!/bin/sh\n")
    assert D.local_format([str(plain)]) == "dat"
    assert D.local_format(["python3", "fake_qe.py", "pw"]) in ("dat", "hdf5")      # the stand-in's interpreter


def test_a_density_that_cannot_be_converted_is_refused_first(tmp_path, monkeypatch):
    """No h5py on the worker: the run stops before pw.x with what to do, not in read_rhog after the nscf."""
    src = os.path.join(EX, "wannier-copper-ds", "dft", "qe_density.zip")
    monkeypatch.setenv(D.ENV, "hdf5")

    def no_h5py():
        raise D.DensityFormatError("converting ... needs the Python package h5py, which is not installed here")
    monkeypatch.setattr(D, "_h5py", no_h5py)
    why = R.density_readable(src)
    assert why and "stored as charge-density.dat" in why and "reads only charge-density.hdf5" in why
    assert "Run the SCF again" in why
    with pytest.raises(D.DensityFormatError, match="Run the SCF again"):
        R.restore_density(src, str(tmp_path / "x"))
    monkeypatch.setenv(D.ENV, "dat")
    assert R.density_readable(src) is None


@pytest.mark.skipif(not (shutil.which("pw.x") and os.environ.get("PRAYOGA_QE_DENSITY_SCF")),
                    reason="set PRAYOGA_QE_DENSITY_SCF=1 with pw.x on PATH")
def test_converted_iron_soc_density_gives_the_scf_energy(tmp_path):
    """The iron-soc density stored in the format the local pw.x does NOT read (the example as it was: .hdf5, for
    QE without HDF5; .dat for QE with it), restored (converted) and read by pw.x: the first SCF iteration from it
    has the example's converged energy (-250.64568967 Ry) and an estimated accuracy below 1e-6 Ry (QE 7.6 with HDF5,
    from the .dat, 29 Nov 2026: converged in that one iteration, about 45 s on 2 processes)."""
    import prayoga_dft.qe as Q
    from prayoga_dft.qe_library import PseudoLibrary
    ex = os.path.join(EX, "wannier-iron-soc", "dft")
    other = "hdf5" if D.local_format() == "dat" else "dat"
    z = shutil.copy(os.path.join(ex, "qe_density.zip"), tmp_path / "dens.zip")
    D.convert_zip(z, other)
    work = tmp_path / "w"
    prefix = R.restore_density(str(z), str(work), log=print)
    save = work / "qe_scratch" / f"{prefix}.save"
    assert D.save_format(save) == D.local_format()
    pdir = work / "qe_pseudo"
    pdir.mkdir()
    for f in os.listdir(save):
        if f.lower().endswith(".upf"):
            shutil.copy(save / f, pdir / f)
    rec = json.load(open(os.path.join(ex, "recipe.json")))
    text = Q.render_inputs(rec, prefix=prefix, outdir=R.OUTDIR, pseudo_dir=R.PSEUDO_DIR,
                           pseudos=PseudoLibrary([str(pdir)]))["scf.in"]
    text = text.replace("&ELECTRONS", "&ELECTRONS\n  startingpot = 'file'\n  electron_maxstep = 1", 1)
    assert "startingpot = 'file'" in text
    (work / "scf.in").write_text(text)
    n = os.environ.get("PRAYOGA_QE_NP", "2")
    cmd = (["mpirun", "-np", n] if int(n) > 1 and shutil.which("mpirun") else []) + ["pw.x", "-in", "scf.in"]
    out = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=3600,
                         env={**os.environ, **R.MPI_ENV, "OMP_NUM_THREADS": "1"}).stdout
    assert "The initial density is read from file" in out, out[-3000:]
    e = [float(ln.split("=")[1].split()[0]) for ln in out.splitlines() if ln.lstrip("! ").startswith("total energy")]
    acc = [float(ln.split("<")[1].split()[0]) for ln in out.splitlines() if "estimated scf accuracy" in ln]
    assert e and acc, out[-3000:]
    print(f"first iteration: {e[0]:.8f} Ry, estimated accuracy {acc[0]:.1e} Ry")
    assert abs(e[0] - (-250.64568967)) < 1e-5 and acc[0] < 1e-6



@pytest.mark.skipif(not (shutil.which("pw.x") and os.environ.get("PRAYOGA_QE_DENSITY_SCF")),
                    reason="set PRAYOGA_QE_DENSITY_SCF=1 with pw.x on PATH")
def test_continued_scf_converges_at_once(tmp_path):
    """P2 (continue an SCF from a kept density): the iron-soc example's density restored and its SCF input made by
    qe_run.start_from_density, run to convergence with a tighter conv_thr (1e-11 Ry): pw.x reads the density, and
    converges within 5 iterations at the example's energy (-250.64568967 Ry) within 1e-6 Ry."""
    import prayoga_dft.qe as Q
    from prayoga_dft.qe_library import PseudoLibrary
    ex = os.path.join(EX, "wannier-iron-soc", "dft")
    z = shutil.copy(os.path.join(ex, "qe_density.zip"), tmp_path / "dens.zip")
    work = tmp_path / "w"
    prefix = R.restore_density(str(z), str(work), log=print)
    save = work / "qe_scratch" / f"{prefix}.save"
    pdir = work / "qe_pseudo"
    pdir.mkdir()
    for f in os.listdir(save):
        if f.lower().endswith(".upf"):
            shutil.copy(save / f, pdir / f)
    rec = json.load(open(os.path.join(ex, "recipe.json")))
    rec.setdefault("electrons", {})["conv_thr"] = 1e-11
    text = R.start_from_density(Q.render_inputs(rec, prefix=prefix, outdir=R.OUTDIR, pseudo_dir=R.PSEUDO_DIR,
                                                pseudos=PseudoLibrary([str(pdir)]))["scf.in"])
    (work / "scf.in").write_text(text)
    n = os.environ.get("PRAYOGA_QE_NP", "2")
    cmd = (["mpirun", "-np", n] if int(n) > 1 and shutil.which("mpirun") else []) + ["pw.x", "-in", "scf.in"]
    out = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=3600,
                         env={**os.environ, **R.MPI_ENV, "OMP_NUM_THREADS": "1"}).stdout
    assert "The initial density is read from file" in out, out[-3000:]
    m = [ln for ln in out.splitlines() if "convergence has been achieved in" in ln]
    assert m, out[-3000:]
    iters = int(m[-1].split("in")[1].split()[0])
    final = [float(ln.split("=")[1].split()[0]) for ln in out.splitlines() if ln.startswith("!")]
    print(f"converged in {iters} iterations: {final[-1]:.8f} Ry")
    assert iters <= 5 and abs(final[-1] - (-250.64568967)) < 1e-6


@pytest.mark.skipif(not (shutil.which("pw.x") and shutil.which("projwfc.x") and os.environ.get("PRAYOGA_QE_DENSITY_SCF")),
                    reason="set PRAYOGA_QE_DENSITY_SCF=1 with pw.x and projwfc.x on PATH (the stack's QE worker)")
def test_run_recipe_continues_the_scf_from_the_density(tmp_path):
    """P2 end to end through the runner (stack check, 20 Dec 2026: g6_si's continued SCF read the density and converged
    in 3 iterations, ~9 from scratch): the iron-soc example's SCF continued with scf_mode 'continue' (a short band path,
    no DOS) - its SCF output says "The initial density is read from file", it converges within 5 iterations at the
    example's energy, the summary records density_read and the iterations, and no warning says otherwise."""
    from prayoga_dft.qe_library import PseudoLibrary
    ex = os.path.join(EX, "wannier-iron-soc", "dft")
    z = shutil.copy(os.path.join(ex, "qe_density.zip"), tmp_path / "dens.zip")
    pdir = tmp_path / "pseudo"
    pdir.mkdir()
    with zipfile.ZipFile(z) as zz:
        for n in zz.namelist():
            if n.lower().endswith(".upf"):
                (pdir / os.path.basename(n)).write_bytes(zz.read(n))
    rec = json.load(open(os.path.join(ex, "recipe.json")))
    rec.setdefault("electrons", {})["conv_thr"] = 1e-11
    pts = rec["bands"]["path"]["points"][:2]
    rec["bands"]["path"]["points"] = [pts[0][:3] + [4] + pts[0][4:], pts[1][:3] + [1] + pts[1][4:]]
    for k in ("dos", "spin_texture"):
        rec.pop(k, None)
    n = int(os.environ.get("PRAYOGA_QE_NP", "2"))
    logs = []
    res = R.run_recipe(rec, str(tmp_path / "w"), PseudoLibrary([str(pdir)]), nprocs=n, log=logs.append,
                       keep_density=True, scf_mode="continue", scf_from={"density_zip": str(z), "job_id": "example"})
    sf = res.summary["scf_from"]
    out = open(tmp_path / "w" / "qe_scf.out", encoding="utf-8").read()
    print(f"continued SCF: {sf}")
    assert R.DENSITY_READ in out and sf["density_read"] is True
    assert sf["iterations"] <= 5
    assert not any("did not say it read" in w for w in res.summary["warnings"])
    final = [float(ln.split("=")[1].split()[0]) for ln in out.splitlines() if ln.startswith("!")]
    assert abs(final[-1] - (-250.64568967)) < 1e-6
    assert R.DENSITY_FILE in res.files
