# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum ESPRESSO charge densities in either of QE's two file formats.

pw.x stores the charge density of a run in ``<prefix>.save/`` as

- ``charge-density.dat``: Fortran unformatted records, when QE is built without HDF5 (PRAYOGA's QE worker image
  compiles QE 7.5 from its source, without HDF5), or
- ``charge-density.hdf5``: when QE is built with HDF5 (conda-forge's QE packages, and so PRAYOGA's images before QE
  was compiled from source, and the conda environment some illustrative examples were made with).

A QE build reads only its own format: a build without HDF5 stops in read_rhog ("Error in routine read_rhog (1)") on
a density stored as .hdf5, and the other way round. The two hold the same numbers, so a density is converted to the
format of the QE that will read it (``match_local``, used by ``qe_run.restore_density``), exactly: the G-vectors and
the complex coefficients are copied, not interpolated.

Both layouts (QE 6.x / 7.x, Modules/io_base.f90, write_rhog / read_rhog):

- .dat, little-endian sequential records (4-byte length markers):
  1. gamma_only (logical, 4 bytes), ngm_g, nspin (int32);
  2. b1, b2, b3 (9 doubles, units 2π/alat);
  3. the Miller indices, 3 × ngm_g int32 (h, k, l of each G in turn);
  4. one record of ngm_g complex doubles per component: ρ (all nspin); then ρ↑ − ρ↓ (nspin 2) or m_x, m_y, m_z
     (nspin 4).
- .hdf5: attributes gamma_only ('.TRUE.' / '.FALSE.', a Fortran string), ngm_g, nspin (int32); dataset
  MillerIndices (ngm_g, 3) int32 with attributes bg1, bg2, bg3 (3 doubles each); datasets rhotot_g, then rhodiff_g
  (nspin 2) or m_x, m_y, m_z (nspin 4), each 2·ngm_g doubles (real and imaginary parts in turn).

h5py (BSD-3-Clause) reads and writes the .hdf5 files; it is needed only when a conversion involves one.
"""
from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

DAT = "charge-density.dat"
HDF5 = "charge-density.hdf5"
FORMATS = ("dat", "hdf5")
FILES = {"dat": DAT, "hdf5": HDF5}
ENV = "PRAYOGA_QE_DENSITY_FORMAT"        # dat / hdf5: the local QE's format, when it should not be detected
COMPONENTS = {1: ("rhotot_g",), 2: ("rhotot_g", "rhodiff_g"), 4: ("rhotot_g", "m_x", "m_y", "m_z")}


class DensityFormatError(ValueError):
    """A charge density this QE cannot read and that could not be converted; the message says what to do."""


@dataclass
class Density:
    gamma_only: bool
    nspin: int
    b: np.ndarray                         # (3, 3): b1, b2, b3 in 2π/alat
    mill: np.ndarray                      # (ngm_g, 3) int32
    rho: list = field(default_factory=list)   # len(COMPONENTS[nspin]) arrays of ngm_g complex128

    @property
    def ngm_g(self) -> int:
        return int(self.mill.shape[0])

    def check(self) -> "Density":
        if self.nspin not in COMPONENTS:
            raise ValueError(f"nspin = {self.nspin}: QE's charge density has nspin 1, 2 or 4")
        if self.mill.ndim != 2 or self.mill.shape[1] != 3 or self.b.shape != (3, 3):
            raise ValueError("the Miller indices are not (ngm, 3) or the reciprocal vectors not 3 × 3")
        if len(self.rho) != len(COMPONENTS[self.nspin]) or any(r.shape != (self.ngm_g,) for r in self.rho):
            raise ValueError(f"nspin = {self.nspin} needs {len(COMPONENTS[self.nspin])} components of {self.ngm_g} "
                             "coefficients")
        return self


# ------------------------------------------------------------------------------------------------ .dat
def _records(raw: bytes) -> list:
    out, pos = [], 0
    while pos < len(raw):
        if pos + 4 > len(raw):
            raise ValueError("a truncated record marker")
        n = struct.unpack("<i", raw[pos:pos + 4])[0]
        end = pos + 4 + n
        if n < 0 or end + 4 > len(raw) or struct.unpack("<i", raw[end:end + 4])[0] != n:
            raise ValueError("not a Fortran sequential file (record markers do not match)")
        out.append(raw[pos + 4:end])
        pos = end + 4
    return out


def read_dat(path: str) -> Density:
    with open(path, "rb") as fh:
        recs = _records(fh.read())
    if len(recs) < 4 or len(recs[0]) != 12 or len(recs[1]) != 72:
        raise ValueError(f"{os.path.basename(path)}: not a QE charge density (.dat)")
    gamma, ngm, nspin = struct.unpack("<iii", recs[0])
    if nspin not in COMPONENTS or len(recs) != 3 + len(COMPONENTS[nspin]):
        raise ValueError(f"{os.path.basename(path)}: nspin = {nspin} with {len(recs) - 3} density records")
    mill = np.frombuffer(recs[2], "<i4")
    if mill.size != 3 * ngm:
        raise ValueError(f"{os.path.basename(path)}: {mill.size // 3} Miller indices, ngm_g = {ngm}")
    rho = [np.frombuffer(r, "<c16").astype(np.complex128) for r in recs[3:]]
    return Density(bool(gamma), nspin, np.frombuffer(recs[1], "<f8").reshape(3, 3).copy(),
                   mill.reshape(ngm, 3).astype(np.int32), rho).check()


def write_dat(d: Density, path: str) -> None:
    d.check()

    def rec(fh, data: bytes):
        fh.write(struct.pack("<i", len(data)))
        fh.write(data)
        fh.write(struct.pack("<i", len(data)))
    with open(path, "wb") as fh:
        rec(fh, struct.pack("<iii", 1 if d.gamma_only else 0, d.ngm_g, d.nspin))
        rec(fh, np.ascontiguousarray(d.b, "<f8").tobytes())
        rec(fh, np.ascontiguousarray(d.mill, "<i4").tobytes())
        for r in d.rho:
            rec(fh, np.ascontiguousarray(r, "<c16").tobytes())


# ------------------------------------------------------------------------------------------------ .hdf5
def _h5py():
    try:
        import h5py
    except ImportError:
        raise DensityFormatError("converting a charge density between QE's .dat and .hdf5 formats needs the Python "
                                 "package h5py, which is not installed here") from None
    return h5py


def read_hdf5(path: str) -> Density:
    h5py = _h5py()
    with h5py.File(path, "r") as f:
        g = f.attrs["gamma_only"]
        g = (g.decode() if isinstance(g, bytes) else str(g)).strip().upper()
        nspin = int(f.attrs["nspin"])
        if nspin not in COMPONENTS:
            raise ValueError(f"{os.path.basename(path)}: nspin = {nspin}")
        m = f["MillerIndices"]
        b = np.array([np.asarray(m.attrs[k], float).reshape(3) for k in ("bg1", "bg2", "bg3")])
        mill = np.asarray(m[()], np.int32).reshape(-1, 3)
        rho = []
        for name in COMPONENTS[nspin]:
            if name not in f:
                raise ValueError(f"{os.path.basename(path)}: nspin = {nspin} but no dataset {name}")
            v = np.ascontiguousarray(f[name][()], "<f8").reshape(-1)
            if v.size % 2:
                raise ValueError(f"{os.path.basename(path)}: {name} holds an odd number of values")
            rho.append(v.view("<c16").astype(np.complex128))          # exact, signed zeros included
        ngm = int(f.attrs["ngm_g"])
    if mill.shape[0] != ngm:
        raise ValueError(f"{os.path.basename(path)}: {mill.shape[0]} Miller indices, ngm_g = {ngm}")
    return Density(g in (".TRUE.", "T", "TRUE"), nspin, b, mill, rho).check()


def write_hdf5(d: Density, path: str) -> None:
    """The layout pw.x writes (attributes and datasets as above; the Fortran string space-padded)."""
    h5py = _h5py()
    d.check()
    with h5py.File(path, "w") as f:
        text = ".TRUE." if d.gamma_only else ".FALSE."
        t = h5py.h5t.C_S1.copy()
        t.set_size(len(text))
        t.set_strpad(h5py.h5t.STR_SPACEPAD)
        aid = h5py.h5a.create(f.id, b"gamma_only", t, h5py.h5s.create(h5py.h5s.SCALAR))
        aid.write(np.array(text.encode(), dtype=f"S{len(text)}"), mtype=t)
        f.attrs.create("ngm_g", np.int32(d.ngm_g), dtype="<i4")
        f.attrs.create("nspin", np.int32(d.nspin), dtype="<i4")
        m = f.create_dataset("MillerIndices", data=np.ascontiguousarray(d.mill, "<i4"))
        vec = h5py.h5t.array_create(h5py.h5t.IEEE_F64LE, (3,))
        for k, row in zip(("bg1", "bg2", "bg3"), d.b):
            a = h5py.h5a.create(m.id, k.encode(), vec, h5py.h5s.create(h5py.h5s.SCALAR))
            a.write(np.asarray(row, "<f8").reshape(1, 3), mtype=vec)
        for name, r in zip(COMPONENTS[d.nspin], d.rho):
            f.create_dataset(name, data=np.ascontiguousarray(r, "<c16").view("<f8"))


READ = {"dat": read_dat, "hdf5": read_hdf5}
WRITE = {"dat": write_dat, "hdf5": write_hdf5}


# ------------------------------------------------------------------------------------------------ a .save folder
def save_format(save_dir: str) -> Optional[str]:
    """'dat' or 'hdf5': the format of the density in a <prefix>.save folder (None: none there)."""
    have = [k for k in FORMATS if os.path.isfile(os.path.join(save_dir, FILES[k]))]
    if len(have) > 1:
        raise ValueError(f"{save_dir} holds both {DAT} and {HDF5}")
    return have[0] if have else None


def zip_format(zip_path: str) -> Optional[str]:
    """The format of the density in a qe_density.zip (None: none there)."""
    import zipfile
    with zipfile.ZipFile(zip_path) as z:
        names = {n.rsplit("/", 1)[-1] for n in z.namelist()}
    have = [k for k in FORMATS if FILES[k] in names]
    return have[0] if len(have) == 1 else None


def convert_save(save_dir: str, to: str) -> Optional[str]:
    """Convert the density in a <prefix>.save folder to ``to`` ('dat' / 'hdf5'), in place: the new file is written
    and checked (read back, the same numbers) before the old one is removed. The format it had (None: no density)."""
    if to not in FORMATS:
        raise ValueError(f"density format {to!r} (one of {', '.join(FORMATS)})")
    have = save_format(save_dir)
    if have is None or have == to:
        return have
    src, dst = os.path.join(save_dir, FILES[have]), os.path.join(save_dir, FILES[to])
    d = READ[have](src)
    tmp = dst + ".part"
    WRITE[to](d, tmp)
    back = READ[to](tmp)
    if not (back.nspin == d.nspin and back.gamma_only == d.gamma_only and np.array_equal(back.mill, d.mill)
            and np.array_equal(back.b, d.b) and all(np.array_equal(x, y) for x, y in zip(back.rho, d.rho))):
        os.remove(tmp)
        raise ValueError("the converted charge density does not read back the same")
    os.replace(tmp, dst)
    os.remove(src)
    return have


# ------------------------------------------------------------------------------------------------ the local QE
_LOCAL: dict = {}


def executable(command) -> Optional[str]:
    """The program file of a command (a path or name, or a command list such as qe_run's programs["pw.x"]: its last
    element when that is a program, else its first). None: not found."""
    if command is None:
        command = ["pw.x"]
    parts = [command] if isinstance(command, str) else list(command)
    for c in (parts[-1:] + parts[:1]) if parts else []:
        p = shutil.which(c) or (c if os.path.isfile(c) else None)
        if p:
            return p
    return None


def local_format(pw=None) -> Optional[str]:
    """The density format the local pw.x reads (``pw``: its path or command, default pw.x on PATH): the environment's
    PRAYOGA_QE_DENSITY_FORMAT (dat / hdf5) if set; otherwise 'hdf5' when pw.x links an HDF5 library (ldd, or its file
    names one), else 'dat'. None: no pw.x here."""
    env = (os.environ.get(ENV) or "").strip().lower()
    if env:
        if env not in FORMATS:
            raise ValueError(f"{ENV}={env!r}: dat or hdf5")
        return env
    pw = executable(pw)
    if not pw:
        return None
    pw = os.path.realpath(pw)
    if pw not in _LOCAL:
        _LOCAL[pw] = "hdf5" if _links_hdf5(pw) else "dat"
    return _LOCAL[pw]


def _links_hdf5(exe: str) -> bool:
    try:
        out = subprocess.run(["ldd", exe], capture_output=True, text=True, timeout=30).stdout
        if out.strip():
            return bool(re.search(r"libhdf5", out))
    except (OSError, subprocess.SubprocessError):
        pass
    try:                                        # no ldd (or a static build): the library or HDF5's own symbols
        with open(exe, "rb") as fh:
            data = fh.read()
        return b"libhdf5" in data or b"H5Fopen" in data
    except OSError:
        return False


def match_local(save_dir: str, pw=None, log=None) -> Optional[str]:
    """Make the density in a restored <prefix>.save readable by the local pw.x (converting if it is in the other
    format). The format it was in. Raises DensityFormatError, with what to do, when that fails."""
    have = save_format(save_dir)
    want = local_format(pw)
    if have is None or want is None or have == want:
        return have
    try:
        convert_save(save_dir, want)
    except Exception as exc:  # noqa: BLE001  (one message for the user, whatever went wrong)
        raise DensityFormatError(refusal(have, want, str(exc))) from exc
    if log:
        log(f"[density] the earlier run's charge density was stored as {FILES[have]}; converted to {FILES[want]}, "
            f"the format this Quantum ESPRESSO reads (the same numbers)")
    return have


def refusal(have: str, want: str, why: str = "") -> str:
    return (f"The earlier run's charge density is stored as {FILES[have]} (Quantum ESPRESSO built "
            f"{'with' if have == 'hdf5' else 'without'} HDF5), and this server's Quantum ESPRESSO reads only "
            f"{FILES[want]}" + (f"; converting it failed ({why})" if why else "") +
            ". Run the SCF again (DFT → Run, same recipe) and start this run from the new SCF.")


# ------------------------------------------------------------------------------------------------ a qe_density.zip
def convert_zip(zip_path: str, to: str, out: Optional[str] = None) -> Optional[str]:
    """Convert the density in a qe_density.zip (qe_run.save_density's archive) to ``to``, into ``out`` (default: in
    place, through a temporary file). The other entries are copied unchanged, with their dates; the density entry
    keeps the date of the one it replaces. The format it had (None: no density in it; nothing written)."""
    import tempfile
    import zipfile
    have = zip_format(zip_path)
    if have is None or to not in FORMATS:
        if to not in FORMATS:
            raise ValueError(f"density format {to!r} (one of {', '.join(FORMATS)})")
        return None
    if have == to:
        if out and os.path.abspath(out) != os.path.abspath(zip_path):
            shutil.copyfile(zip_path, out)
        return have
    out = os.fspath(out or zip_path)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(zip_path) as z:
        entries = z.infolist()
        den = next(i for i in entries if i.filename.rsplit("/", 1)[-1] == FILES[have])
        src = os.path.join(tmp, "in")
        with open(src, "wb") as fh:
            fh.write(z.read(den))
        dst = os.path.join(tmp, "out")
        WRITE[to](READ[have](src), dst)
        new = den.filename[:-len(FILES[have])] + FILES[to]
        part = out + ".part"
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as w:
            for i in sorted(entries, key=lambda e: new if e is den else e.filename):
                if i is den:
                    info = zipfile.ZipInfo(new, date_time=den.date_time)
                    info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, den.external_attr
                    with open(dst, "rb") as fh:
                        w.writestr(info, fh.read())
                else:
                    w.writestr(i, z.read(i))
    os.replace(part, out)
    return have


def main(argv=None) -> int:
    """python -m prayoga_dft.qe_density [--to dat|hdf5] [--check] ZIP_OR_SAVE ...: convert qe_density.zip archives
    (or <prefix>.save folders) in place to the given format, default the local pw.x's; --check only lists formats."""
    import argparse
    ap = argparse.ArgumentParser(prog="python -m prayoga_dft.qe_density", description=main.__doc__)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--to", choices=FORMATS)
    ap.add_argument("--check", action="store_true", help="list each density's format; change nothing")
    a = ap.parse_args(argv)
    to = a.to or local_format()
    if not a.check and to is None:
        ap.error("no pw.x here: say --to dat or --to hdf5")
    bad = 0
    for p in a.paths:
        try:
            have = save_format(p) if os.path.isdir(p) else zip_format(p)
            if a.check or have is None or have == to:
                print(f"{p}: {have or 'no density'}" + ("" if a.check or have is None else " (unchanged)"))
                continue
            (convert_save if os.path.isdir(p) else convert_zip)(p, to)
            print(f"{p}: {have} -> {to}")
        except Exception as exc:  # noqa: BLE001  (go on with the others; the exit status says)
            bad += 1
            print(f"{p}: FAILED: {exc}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
