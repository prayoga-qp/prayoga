# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Import a finished Wannier run made elsewhere (another PRAYOGA server, a laptop) so Properties can use it as if it
had run here - route w90 (WannierBerri on the .chk / .eig / .mmn [.spn .sHu .sIu]), symmetrisation, the spin currents.

What it accepts (one or two files; zips may hold the others, up to MAX_DEPTH levels deep):

* the one-file export (``<seed>_wannier_export.zip``: the run zip's files, ``export.json`` and the postw90 zip);
* the run zip (``<seed>_wannier_run.zip``) together with the postw90 zip (``<seed>_postw90_files.zip``);
* a project archive (the project's "Download all": results/ holds both zips).

    rep = inspect(["fe_wannier_run.zip", "fe_postw90_files.zip"], workdir="tmp")
    rep["verdict"]            # "ok" | "warn" | "refuse"
    out = materialise(rep, "imported")     # {"postw90_zip", "model", "summary", ...}: the files to keep

Checks, in this order (decisions of 21 Nov 2026):

* structural - refused when they fail: one seed (or <seed>_up / _dn) throughout; num_wann the same in the summary,
  the .chk and the model; the cell of the .chk equal to the model's (1e-4 Å); the spin setting (none / collinear /
  spinor) the same in the summary, the model and the .win; the .chk, .eig, .mmn of every seed present; the model's
  canonical sha256 equal to the summary's ``model_sha256`` when the run recorded one;
* bands - the energies of the Wannier subspace from the .chk + .eig, (U_opt U)^+ diag(E) (U_opt U), against the
  model's at Gamma and up to seven more k-points of the Wannierisation mesh (there any correct Fourier transform of the
  run's H(R) is exact, so a difference means another model or other files): below BAND_OK accepted, up to
  BAND_REFUSE accepted with a warning that every result shows, above refused unless an administrator overrides;
* zip safety: no absolute or ``..`` member names, size and compression-ratio limits; nothing is extracted except the
  few files needed (the postw90 zip itself is copied as it is).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import posixpath
import re
import shutil
import struct
import zipfile
from typing import Iterable, Optional

import numpy as np
from prayoga_branding.formats import same_format

EXPORT_FORMAT = "prayoga-wannier-export"
EXPORT_VERSION = 1
BAND_OK = 1e-3                    # eV: below, accepted
BAND_REFUSE = 50e-3               # eV: above, refused (an administrator may override)
CELL_TOL = 1e-4                   # Å
MAX_DEPTH = 2                     # zips inside zips
MAX_MEMBERS = 50_000
MAX_RATIO = 400                   # uncompressed / compressed, per member above 64 MB
BIG = 64 << 20
N_KPOINTS = 8                     # Gamma + up to 7 more mesh points for the band check
P90_SUFFIXES = (".win", ".nnkp", ".chk", ".eig", ".mmn", ".spn", ".sHu", ".sIu", ".uHu")
WANT_NAMES = ("wannier_summary.json", "recipe.json", "export.json", "qe_recipe.json")


class ImportProblem(ValueError):
    """The files cannot be imported (the message says why)."""


# == zip catalogue ===================================================================================================
def _safe(name: str) -> bool:
    n = name.replace("\\", "/")
    return not (n.startswith("/") or re.match(r"^[A-Za-z]:", n) or ".." in n.split("/"))


def _check_zip(z: zipfile.ZipFile, label: str) -> None:
    infos = z.infolist()
    if len(infos) > MAX_MEMBERS:
        raise ImportProblem(f"{label}: {len(infos)} members, more than {MAX_MEMBERS}")
    for i in infos:
        if not _safe(i.filename):
            raise ImportProblem(f"{label}: unsafe member name {i.filename!r}")
        if i.file_size > BIG and i.compress_size and i.file_size / i.compress_size > MAX_RATIO:
            raise ImportProblem(f"{label}: {i.filename} expands {i.file_size / i.compress_size:.0f}-fold "
                                f"(more than {MAX_RATIO}): not a Wannier run's file")


class Catalogue:
    """Every member of the given files (and of the zips inside them) by base name: (zip path, member) or a plain
    file. Inner zips are copied to ``workdir`` (streamed) and opened from there."""

    def __init__(self, paths: Iterable[str], workdir: str):
        self.workdir = workdir
        os.makedirs(workdir, exist_ok=True)
        self.entries: dict = {}            # base name -> list of {"zip": path, "member": name, "size": n, "where": text}
        self.sources = []
        self.zips = []
        for p in paths:
            self.sources.append({"name": os.path.basename(p), "bytes": os.path.getsize(p), "sha256": sha256_file(p)})
            if zipfile.is_zipfile(p):
                # the zip itself too: a postw90 zip given as it is is kept as it is (linked or copied, not rebuilt)
                self._add(os.path.basename(p), {"file": p, "size": os.path.getsize(p), "where": os.path.basename(p)})
                self._add_zip(p, os.path.basename(p), 0)
            else:
                self._add(os.path.basename(p), {"file": p, "size": os.path.getsize(p), "where": os.path.basename(p)})

    def _add(self, base, entry):
        self.entries.setdefault(base, []).append(entry)
        m = re.match(r"^[0-9a-f]{6}_(.+)$", base)       # a project archive renames a second file of the same name
        if m and "zip" in entry:                          # "<6 hex of its id>_<name>": found under its name too
            self.entries.setdefault(m.group(1), []).append(entry)

    def _add_zip(self, path, label, depth):
        z = zipfile.ZipFile(path)
        _check_zip(z, label)
        self.zips.append(z)
        for i in z.infolist():
            if i.is_dir():
                continue
            base = posixpath.basename(i.filename.replace("\\", "/"))
            where = f"{label}:{i.filename}"
            if base.lower().endswith(".zip") and depth < MAX_DEPTH and _wanted_zip(base):
                inner = os.path.join(self.workdir, f"z{len(self.zips)}_{base}")
                with z.open(i) as src, open(inner, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                if zipfile.is_zipfile(inner):
                    self._add(base, {"file": inner, "size": i.file_size, "where": where, "inner": True})
                    self._add_zip(inner, where, depth + 1)
                    continue
            self._add(base, {"zip": z, "member": i.filename, "size": i.file_size, "where": where,
                             "dir": posixpath.dirname(i.filename.replace("\\", "/"))})

    def find(self, base: str):
        return self.entries.get(base) or []

    def one(self, base: str):
        e = self.find(base)
        return e[0] if e else None

    def read(self, entry) -> bytes:
        if "file" in entry:
            with open(entry["file"], "rb") as fh:
                return fh.read()
        with entry["zip"].open(entry["member"]) as fh:
            return fh.read()

    def extract(self, entry, dest: str) -> str:
        """``entry`` written to ``dest``. A file on disk (an upload in the work folder, an inner zip, a file of the
        server's import folder) is hard-linked when the file system allows it, else copied - never symlinked, so
        ``dest`` stays whole whatever happens to the source. Either way the job then stores its own copy
        (storage.put_file: a new file, or an S3 object), so an imported run never depends on the source file."""
        if "file" in entry:
            src = entry["file"]
            if os.path.abspath(src) != os.path.abspath(dest):
                if os.path.lexists(dest):
                    os.remove(dest)
                try:
                    os.link(src, dest)                # same file system: no second copy of a few GB
                except OSError:                       # another file system (EXDEV), a read-only mount, no permission
                    shutil.copyfile(src, dest)
            return dest
        with entry["zip"].open(entry["member"]) as src, open(dest, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        return dest

    def close(self):
        for z in self.zips:
            z.close()


def _wanted_zip(base: str) -> bool:
    b = base.lower()
    return b.endswith(("_postw90_files.zip", "_wannier_run.zip", "_wannier_export.zip")) or b == "export.zip"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# == Wannier90 files =================================================================================================
def _records(fh):
    """Fortran unformatted sequential records (gfortran: 4-byte markers; records above 2 GB come as subrecords with
    a negative leading marker): yields (offset of the data, its length) and leaves the file after the record."""
    while True:
        parts, total = [], 0
        while True:
            head = fh.read(4)
            if len(head) < 4:
                if parts:
                    raise ImportProblem("the .chk ends inside a record")
                return
            n = struct.unpack("<i", head)[0]
            start = fh.tell()
            parts.append((start, abs(n)))
            total += abs(n)
            fh.seek(abs(n), 1)
            fh.read(4)
            if n >= 0:
                break
        yield parts, total


def _read_parts(fh, parts) -> bytes:
    out = bytearray()
    for off, n in parts:
        fh.seek(off)
        out += fh.read(n)
    return bytes(out)


def read_chk(path: str) -> dict:
    """The parts of Wannier90's checkpoint the import needs (header, k-points, lattice, U_opt, U, centres) without
    loading the M matrix (often the largest record)."""
    with open(path, "rb") as fh:
        recs = _records(fh)

        def take(dtype=None):
            parts, _ = next(recs)
            pos = fh.tell()
            data = _read_parts(fh, parts)
            fh.seek(pos)
            return data if dtype is None else np.frombuffer(data, dtype=dtype)

        def skip():
            next(recs)
        try:
            header = take().decode(errors="replace").strip()
            nb = int(take("<i4")[0])
            take("<i4")
            excl = take("<i4")
            real_lat = take("<f8").reshape(3, 3, order="F")
            take("<f8")
            nk = int(take("<i4")[0])
            mp = take("<i4")
            kpt = take("<f8").reshape(nk, 3)
            take("<i4")
            nw = int(take("<i4")[0])
            take()
            dis = bool(take("<i4")[0])
            out = {"header": header, "num_bands": nb, "exclude_bands": [int(x) for x in excl], "real_lattice": real_lat,
                   "num_kpts": nk, "mp_grid": [int(x) for x in mp], "kpt_latt": kpt, "num_wann": nw,
                   "have_disentangled": dis}
            if dis:
                take("<f8")
                out["lwindow"] = take("<i4").reshape(nk, nb).astype(bool)
                take("<i4")
                out["u_matrix_opt"] = take("<c16").reshape(nk, nw, nb).transpose(0, 2, 1)
            out["u_matrix"] = take("<c16").reshape(nk, nw, nw).transpose(0, 2, 1)
            skip()                                                   # m_matrix
            out["wannier_centres"] = take("<f8").reshape(nw, 3)
        except (StopIteration, ValueError) as exc:
            raise ImportProblem(f"{os.path.basename(path)} is not a Wannier90 checkpoint this reader understands "
                                f"(unformatted, Wannier90 3.x): {exc}") from None
    return out


def subspace_energies(chk: dict, eig: np.ndarray, ks: Iterable[int]) -> list:
    """Eigenvalues of (U_opt U)^+ diag(E) (U_opt U) at the mesh k-points ``ks`` (eV, sorted)."""
    from .spin import gauge
    V = gauge(chk)
    out = []
    for k in ks:
        H = V[k].conj().T @ np.diag(eig[k]) @ V[k]
        out.append(np.linalg.eigvalsh(0.5 * (H + H.conj().T)))
    return out


def read_eig(data: bytes, num_bands: int, num_kpts: int) -> np.ndarray:
    arr = np.loadtxt(io.BytesIO(data))
    if arr.ndim != 2 or arr.shape[0] != num_bands * num_kpts:
        raise ImportProblem(f"the .eig has {arr.shape[0] if arr.ndim == 2 else 0} rows, the .chk needs "
                            f"{num_bands} bands x {num_kpts} k-points")
    return arr[:, 2].reshape(num_kpts, num_bands)


def win_spinors(text: str) -> Optional[bool]:
    m = re.search(r"^\s*spinors\s*[=:\s]\s*(\S+)", text, re.I | re.M)
    if not m:
        return False
    return m.group(1).strip().lower().strip(".") in ("true", "t")


def win_fermi(text: str) -> Optional[float]:
    m = re.search(r"^\s*fermi_energy\s*[=:\s]\s*([-+0-9.eEdD]+)", text, re.I | re.M)
    return float(m.group(1).replace("d", "e").replace("D", "e")) if m else None


def qe_fermi(text: str) -> Optional[float]:
    m = re.findall(r"the Fermi energy is\s+([-+0-9.]+)\s*ev", text, re.I)
    return float(m[-1]) if m else None


def pick_kpoints(kpt: np.ndarray, n: int = N_KPOINTS) -> list:
    """Gamma (or the point nearest to it) and up to n - 1 more mesh points spread over the zone (farthest first)."""
    k = np.asarray(kpt, float)
    red = k - np.round(k)
    first = int(np.argmin(np.linalg.norm(red, axis=1)))
    chosen = [first]
    while len(chosen) < min(n, len(k)):
        d = np.min(np.stack([np.linalg.norm(red - red[c], axis=1) for c in chosen]), axis=0)
        chosen.append(int(np.argmax(d)))
    return chosen


# == inspect =========================================================================================================
def inspect(paths, *, workdir: str, efermi: Optional[float] = None, seed: Optional[str] = None,
            override: bool = False) -> dict:
    """Read and check the given files (module docstring). Never raises for a bad import: the report says
    ``verdict: refuse`` with the errors. ``override`` (administrators): a band difference above BAND_REFUSE is
    accepted with a warning instead of refused; structural errors are never overridden."""
    errors, warnings, notes = [], [], []
    rep = {"format": "prayoga-wannier-import", "version": 1, "errors": errors, "warnings": warnings, "notes": notes}
    try:
        cat = Catalogue(list(paths), workdir)
    except (ImportProblem, zipfile.BadZipFile, OSError) as exc:
        errors.append(str(exc))
        rep["verdict"] = "refuse"
        return rep
    rep["sources"] = cat.sources
    rep["_catalogue"] = cat
    try:
        _inspect(cat, rep, efermi, seed, override)
    except ImportProblem as exc:
        errors.append(str(exc))
    if errors:
        rep["verdict"] = "refuse"
    else:
        rep["verdict"] = "warn" if warnings else "ok"
    return rep


def _json(cat, entry):
    try:
        return json.loads(cat.read(entry).decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ImportProblem(f"{entry['where']} is not valid JSON ({exc})") from None


def _inspect(cat, rep, efermi, want_seed, override):
    errors, warnings, notes = rep["errors"], rep["warnings"], rep["notes"]
    # -- the run: its summary (one run, or the one asked for) -------------------------------------------------------
    sums = [(e, _json(cat, e)) for e in cat.find("wannier_summary.json")]
    sums = [(e, s) for e, s in sums if isinstance(s, dict) and s.get("seed")]
    if want_seed:
        sums = [(e, s) for e, s in sums if s.get("seed") == want_seed]
    seeds_found = sorted({s["seed"] for _, s in sums})
    if not sums:
        raise ImportProblem("no Wannier run here: wannier_summary.json is missing (give the run's zip - \"Download "
                            "the run\" or \"Export for another server\" - not only the postw90 files)"
                            + (f" for the seed {want_seed!r}" if want_seed else ""))
    if len(seeds_found) > 1:
        raise ImportProblem(f"these files hold {len(seeds_found)} Wannier runs ({', '.join(seeds_found)}): choose "
                            "one (seed)")
    sum_entry, summary = sums[0]
    seed = summary["seed"]
    seeds = list(summary.get("seeds") or [seed])
    spin = summary.get("spin") or "none"
    rep.update(seed=seed, seeds=seeds, spin=spin, summary_entry=sum_entry["where"])
    export = cat.one("export.json")
    rep["export"] = _json(cat, export) if export else None
    if rep["export"] and not same_format(rep["export"].get("format"), EXPORT_FORMAT):
        warnings.append(f"export.json has the format {rep['export'].get('format')!r}, expected {EXPORT_FORMAT!r}")
    # -- the model ------------------------------------------------------------------------------------------------
    mentry = cat.one(f"{seed}_model.json") or cat.one(f"{seed}_model.json.gz")
    if mentry is None:
        raise ImportProblem(f"the model file {seed}_model.json is missing")
    mbytes = cat.read(mentry)
    from prayoga_tb.io import model_sha256, model_from_dict
    rep["model_entry"], rep["model_sha256"] = mentry["where"], model_sha256(mbytes)
    data = mbytes
    if data.startswith(b"\x1f\x8b"):
        import gzip
        data = gzip.decompress(data)
    try:
        model = model_from_dict(json.loads(data.decode("utf-8")))
    except Exception as exc:  # noqa: BLE001
        raise ImportProblem(f"{mentry['where']} is not a model file PRAYOGA reads ({exc})") from None
    recorded = summary.get("model_sha256")
    if recorded and recorded != rep["model_sha256"]:
        errors.append(f"the model is not the run's own: its sha256 {rep['model_sha256'][:12]}… differs from the one the "
                      f"run recorded ({recorded[:12]}…)")
    elif not recorded:
        notes.append("the run did not record its model's sha256 (made before 21 Nov 2026): the band check stands for it")
    # -- the postw90 files ---------------------------------------------------------------------------------------
    p90_zip = cat.one(f"{seed}_postw90_files.zip")
    files = {}
    for s in seeds:
        for suf in P90_SUFFIXES:                  # the copy in the postw90 zip first (the one WannierBerri reads)
            ents = sorted(cat.find(s + suf), key=lambda e: "_postw90_files.zip" not in e["where"])
            if ents:
                files[s + suf] = ents[0]
    missing = [s + suf for s in seeds for suf in (".chk", ".eig", ".mmn") if s + suf not in files]
    if missing:
        raise ImportProblem("the postw90 files are missing " + ", ".join(missing) + (
            f" (the run zip does not hold them: add {seed}_postw90_files.zip, or use \"Export for another server\")"
            if p90_zip is None else ""))
    rep["postw90"] = {"zip": p90_zip["where"] if p90_zip else None,
                      "files": {n: int(e["size"]) for n, e in files.items()},
                      "total_bytes": int(sum(e["size"] for e in files.values()))}
    names = set(files)
    rep["flags"] = {"spin": f"{seed}.spn" in names or all(f"{s}.spn" in names for s in seeds),
                    "ryoo": {f"{seed}.sHu", f"{seed}.sIu"} <= names, "uhu": f"{seed}.uHu" in names}
    # -- structure ------------------------------------------------------------------------------------------------
    win_text = cat.read(files[seeds[0] + ".win"]).decode("utf-8", "replace") if seeds[0] + ".win" in files else ""
    chks = {}
    for s in seeds:
        path = cat.extract(files[s + ".chk"], os.path.join(cat.workdir, s + ".chk"))
        chks[s] = read_chk(path)
        os.remove(path)
    nw = chks[seeds[0]]["num_wann"]
    nw_sum = summary.get("num_wann")
    dims = int(sum(model.norbs(i) for i in range(model.n_sites)))
    want_dim = nw * (2 if spin == "collinear" else 1)
    if nw_sum is not None and int(nw_sum) != nw:
        errors.append(f"num_wann: the summary says {nw_sum}, the .chk {nw}")
    if dims != want_dim:
        errors.append(f"num_wann: the model has {dims} functions, the .chk {nw}"
                      + (" per spin channel" if spin == "collinear" else ""))
    for s in seeds[1:]:
        if chks[s]["num_wann"] != nw:
            errors.append(f"num_wann: {s}.chk has {chks[s]['num_wann']}, {seeds[0]}.chk {nw}")
    lat = chks[seeds[0]]["real_lattice"]                          # rows a_i (as Wannier90 stores real_lattice(i, :))
    if np.abs(lat - np.asarray(model.lattice)).max() > CELL_TOL:
        errors.append(f"cell: the .chk's lattice differs from the model's by {np.abs(lat - model.lattice).max():.2e} Å")
    model_spin = "spinor" if model.soc else ("collinear" if model.spinful else "none")
    if model_spin != spin:
        errors.append(f"spin: the summary says {spin}, the model is {model_spin}")
    for w in cat.find(seeds[0] + ".win"):           # every copy of the .win (run zip and postw90 zip)
        sp = win_spinors(cat.read(w).decode("utf-8", "replace"))
        if (spin == "spinor") != bool(sp):
            errors.append(f"spin: {w['where']} has spinors = {str(bool(sp)).lower()}, the summary says {spin}")
            break
    src_seed = ((model.source or {}).get("seed") if isinstance(model.source, dict) else None)
    if src_seed and src_seed != seed:
        errors.append(f"seed: the model was made from {src_seed!r}, the run is {seed!r}")
    rep["num_wann"] = nw
    if errors:
        return
    # -- E_F --------------------------------------------------------------------------------------------------
    ef_sources = []
    if summary.get("efermi_eV") is not None:
        ef_sources.append(("wannier_summary.json", float(summary["efermi_eV"])))
    for base, ents in cat.entries.items():
        if base.endswith(".out") and any(e.get("dir", "").endswith("dft") or base.startswith("qe_") for e in ents):
            v = qe_fermi(cat.read(ents[0]).decode("utf-8", "replace"))
            if v is not None:
                ef_sources.append((ents[0]["where"], v))
                break
    if win_text and win_fermi(win_text) is not None:
        ef_sources.append((f"{seeds[0]}.win fermi_energy", win_fermi(win_text)))
    if ef_sources:
        rep["efermi"], rep["efermi_source"] = ef_sources[0][1], ef_sources[0][0]
        if efermi is not None and abs(float(efermi) - rep["efermi"]) > 1e-3:
            warnings.append(f"E_F: {efermi} eV was given, the run's files say {rep['efermi']} eV ({rep['efermi_source']}): "
                            "the files' value is used")
    elif efermi is not None:
        rep["efermi"], rep["efermi_source"] = float(efermi), "given"
    else:
        raise ImportProblem("E_F is not in the files (no wannier_summary.json efermi_eV, QE output or .win "
                            "fermi_energy): give it")
    if model.efermi is not None and abs(float(model.efermi) - rep["efermi"]) > 1e-3:
        warnings.append(f"E_F: the model was shifted by {model.efermi} eV, the run's E_F is {rep['efermi']} eV")
    # -- bands ------------------------------------------------------------------------------------------------
    ks = pick_kpoints(chks[seeds[0]]["kpt_latt"])
    B = 2 * np.pi * np.linalg.inv(np.asarray(model.lattice, float)).T
    sub_e = None
    for s in seeds:
        ch = chks[s]
        E = read_eig(cat.read(files[s + ".eig"]), ch["num_bands"], ch["num_kpts"])
        e_s = subspace_energies(ch, E, ks)
        sub_e = e_s if sub_e is None else [np.concatenate([a, b]) for a, b in zip(sub_e, e_s)]
    worst = 0.0
    shift = float(model.efermi or 0.0)
    for j, k in enumerate(ks):
        em = np.linalg.eigvalsh(model.bloch(chks[seeds[0]]["kpt_latt"][k] @ B)) + shift
        worst = max(worst, float(np.abs(np.sort(sub_e[j]) - np.sort(em)).max()))
    meV = worst * 1e3
    rep["band_check"] = {"max_meV": round(meV, 4), "k_points": [chks[seeds[0]]["kpt_latt"][k].round(6).tolist()
                                                                for k in ks],
                         "ok_meV": BAND_OK * 1e3, "refuse_meV": BAND_REFUSE * 1e3}
    if worst <= BAND_OK:
        rep["band_check"]["verdict"] = "ok"
    elif worst <= BAND_REFUSE:
        rep["band_check"]["verdict"] = "warn"
        warnings.append(f"model vs .chk / .eig: the bands differ by up to {meV:.1f} meV at the Wannierisation mesh "
                        f"(accepted between {BAND_OK * 1e3:g} and {BAND_REFUSE * 1e3:g} meV)")
    elif override:
        rep["band_check"]["verdict"] = "override"
        warnings.append(f"model vs .chk / .eig: the bands differ by up to {meV:.1f} meV (above {BAND_REFUSE * 1e3:g} meV); "
                        "imported by an administrator's override")
    else:
        rep["band_check"]["verdict"] = "refuse"
        errors.append(f"model vs .chk / .eig: the bands differ by up to {meV:.1f} meV (above {BAND_REFUSE * 1e3:g} meV): "
                      "the model is not made from these files")
    # -- recipes (symmetrisation) ----------------------------------------------------------------------------------
    rec_entry = cat.one("recipe.json")
    rep["recipe"] = _json(cat, rec_entry) if rec_entry else None
    qe = cat.one("qe_recipe.json")
    qe_rec = _json(cat, qe) if qe else ((rep["recipe"] or {}).get("source") or {}).get("qe_recipe")
    if not isinstance(qe_rec, dict):
        qe_rec = None
        scf = next((cat.one(n) for n in ("scf.in", "qe_scf.in", "wannier_nscf.in") if cat.one(n)), None)
        if scf is not None:
            try:
                import prayoga_dft.qe as Q
                qe_rec = Q.recipe_from_pw_inputs(cat.read(scf).decode("utf-8", "replace"))[0]
                notes.append(f"the QE recipe (for symmetrisation) was read back from {scf['where']}")
            except Exception:  # noqa: BLE001
                qe_rec = None
    rep["qe_recipe"] = qe_rec
    if qe_rec is None:
        notes.append("no QE recipe in the files: WannierBerri's symmetrisation will not be offered")
    scf_out = cat.one("qe_scf.out")
    rep["scf_out_entry"] = scf_out["where"] if scf_out else None
    rep["summary"] = {k: summary.get(k) for k in ("format", "version", "route", "seed", "seeds", "spin", "efermi_eV",
                                                  "num_wann", "wannier90_version", "spin_matrices", "model_sha256")}
    rep["wannier90_version"] = summary.get("wannier90_version")


# == materialise ======================================================================================================
def materialise(rep: dict, outdir: str) -> dict:
    """The files an accepted import keeps, in ``outdir``: the postw90 zip (copied as it is when there is one, else
    made from the loose files, stored), the model, wannier_summary.json, recipe.json, qe_recipe.json, qe_scf.out,
    import.json (the report without the catalogue)."""
    if rep.get("verdict") == "refuse":
        raise ImportProblem("; ".join(rep.get("errors") or ["refused"]))
    cat: Catalogue = rep["_catalogue"]
    os.makedirs(outdir, exist_ok=True)
    seed = rep["seed"]
    out = {}
    z = cat.one(f"{seed}_postw90_files.zip")
    p90 = os.path.join(outdir, f"{seed}_postw90_files.zip")
    if z is not None:
        cat.extract(z, p90)
    else:
        with zipfile.ZipFile(p90, "w", zipfile.ZIP_STORED, allowZip64=True) as zz:
            for name in rep["postw90"]["files"]:
                e = sorted(cat.find(name), key=lambda x: "_postw90_files.zip" not in x["where"])[0]
                with zz.open(name, "w", force_zip64=True) as dst:
                    if "file" in e:
                        with open(e["file"], "rb") as src:
                            shutil.copyfileobj(src, dst, 1 << 20)
                    else:
                        with e["zip"].open(e["member"]) as src:
                            shutil.copyfileobj(src, dst, 1 << 20)
    out["postw90_zip"] = p90
    m = cat.one(f"{seed}_model.json") or cat.one(f"{seed}_model.json.gz")
    out["model"] = cat.extract(m, os.path.join(outdir, posixpath.basename(m.get("member") or m["file"])))
    for base in ("wannier_summary.json", "recipe.json", "qe_scf.out"):
        e = next((x for x in cat.find(base) if base != "wannier_summary.json" or x["where"] == rep["summary_entry"]),
                 None)
        if e is not None:
            out[base] = cat.extract(e, os.path.join(outdir, base))
    if rep.get("qe_recipe"):
        out["qe_recipe.json"] = os.path.join(outdir, "qe_recipe.json")
        with open(out["qe_recipe.json"], "w", encoding="utf-8") as fh:
            json.dump(rep["qe_recipe"], fh, indent=1)
    out["import.json"] = os.path.join(outdir, "import.json")
    with open(out["import.json"], "w", encoding="utf-8") as fh:
        json.dump(public(rep), fh, indent=1)
    return out


def public(rep: dict) -> dict:
    """The report without the open catalogue (JSON)."""
    return {k: v for k, v in rep.items() if not k.startswith("_")}


def close(rep: dict) -> None:
    cat = rep.get("_catalogue")
    if cat is not None:
        cat.close()


# == export ==========================================================================================================
class _Sink:
    """A write-only stream for zipfile (no seek: zipfile then writes data descriptors), drained by the generator."""

    def __init__(self):
        self.buf = bytearray()
        self.pos = 0

    def write(self, b):
        self.buf += b
        self.pos += len(b)
        return len(b)

    def tell(self):
        return self.pos

    def flush(self):
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def export_stream(*, run_zip: str, postw90, postw90_name: str, qe_recipe: Optional[dict] = None,
                  extra: Optional[dict] = None, info: Optional[dict] = None, chunk: int = 1 << 20):
    """The one-file "Export for another server" as a stream of bytes (a server sends it while it is made): the run
    zip's files at the top, ``extra`` {name: bytes} (e.g. qe_scf.out), qe_recipe.json (the DFT run's recipe:
    symmetrisation), export.json, and the postw90 zip (``postw90``: a path or a readable stream) stored as it is."""
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as out:
        seen = set()
        with zipfile.ZipFile(run_zip) as rz:
            for i in rz.infolist():
                if i.is_dir() or not _safe(i.filename):
                    continue
                seen.add(i.filename)
                with rz.open(i) as src, out.open(i.filename, "w", force_zip64=True) as dst:
                    for block in iter(lambda: src.read(chunk), b""):
                        dst.write(block)
                        yield sink.take()
        for name, data in (extra or {}).items():
            if name not in seen:
                out.writestr(name, data)
        if qe_recipe:
            out.writestr("qe_recipe.json", json.dumps(qe_recipe, indent=1))
        out.writestr("export.json", json.dumps({"format": EXPORT_FORMAT, "version": EXPORT_VERSION, **(info or {})},
                                               indent=1))
        yield sink.take()
        zi = zipfile.ZipInfo(postw90_name, date_time=(2026, 1, 1, 0, 0, 0))
        zi.compress_type = zipfile.ZIP_STORED
        src = open(postw90, "rb") if isinstance(postw90, str) else postw90
        try:
            with out.open(zi, "w", force_zip64=True) as dst:
                for block in iter(lambda: src.read(chunk), b""):
                    dst.write(block)
                    yield sink.take()
        finally:
            if isinstance(postw90, str):
                src.close()
    yield sink.take()


def export_zip(dest: str, *, run_zip: str, postw90_zip: str, qe_recipe: Optional[dict] = None,
               info: Optional[dict] = None, extra: Optional[dict] = None) -> str:
    """export_stream written to a file."""
    with open(dest, "wb") as fh:
        for block in export_stream(run_zip=run_zip, postw90=postw90_zip, postw90_name=os.path.basename(postw90_zip),
                                   qe_recipe=qe_recipe, info=info, extra=extra):
            fh.write(block)
    return dest


def report_lines(rep: dict) -> list:
    """The report as text lines (command line, logs)."""
    L = [f"verdict: {rep.get('verdict')}"]
    if rep.get("seed"):
        L.append(f"run {rep['seed']} ({rep.get('spin')}), {rep.get('num_wann')} Wannier functions"
                 + (f", E_F {rep['efermi']} eV ({rep.get('efermi_source')})" if rep.get("efermi") is not None else ""))
    bc = rep.get("band_check")
    if bc:
        L.append(f"bands: largest difference {bc['max_meV']:.3f} meV at {len(bc['k_points'])} mesh points ({bc['verdict']})")
    if rep.get("model_sha256"):
        L.append(f"model sha256 {rep['model_sha256']}")
    for s in rep.get("sources") or []:
        L.append(f"source {s['name']}: {s['bytes'] / 1e6:.1f} MB, sha256 {s['sha256']}")
    L += [f"error: {e}" for e in rep.get("errors") or []]
    L += [f"warning: {w}" for w in rep.get("warnings") or []]
    L += [f"note: {n}" for n in rep.get("notes") or []]
    return L
