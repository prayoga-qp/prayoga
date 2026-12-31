# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum ESPRESSO inputs of the Wannier steps of route A: the nscf on the full uniform mesh, made from the scf
input of the same run, and the pw2wannier90.x inputs (one per spin channel of a collinear run)."""
from __future__ import annotations

import re
from typing import Optional

from .kmesh import nscf_kpoints

_KCARD = re.compile(r"^\s*K_POINTS\b.*$", re.I | re.M)


def _fortran_real(x) -> str:
    """A real for a Fortran namelist: the shortest digits that read back as the same double, with a d exponent when
    there is one (1d-09); never a fixed number of decimals (issue 39)."""
    t = repr(float(x))
    if "e" in t:
        mant, exp = t.split("e")
        return f"{mant if '.' in mant else mant + '.0'}d{int(exp)}"
    return t


def _replace_kpoints(text: str, card: str) -> str:
    m = _KCARD.search(text)
    if not m:
        return text.rstrip("\n") + "\n" + card
    head = text[:m.start()]
    rest = text[m.end() + 1:].splitlines(keepends=True)
    kind = m.group(0).lower()
    if "gamma" in kind:
        n_skip = 0
    elif "automatic" in kind:
        n_skip = 1
    else:                                                  # tpiba / crystal / ...: a count, then that many lines
        n = int(rest[0].split()[0]) if rest else 0
        n_skip = 1 + n
    return head + card + "".join(rest[n_skip:])


def _in_namelist(text: str, name: str, set_lines: dict, drop: tuple = ()) -> str:
    """Set (or add) `key = value` lines in &NAME and drop the keys in `drop`."""
    m = re.search(rf"&{name}\b(.*?)\n\s*/\s*\n", text, re.I | re.S)
    if not m:
        raise ValueError(f"the scf input has no &{name} namelist")
    body = m.group(1)
    keys = {k.lower() for k in set_lines} | {k.lower() for k in drop}
    kept = [ln for ln in body.splitlines()
            if not (ln.strip() and re.match(r"\s*([A-Za-z_]+)", ln) and
                    re.match(r"\s*([A-Za-z_]+)", ln).group(1).lower() in keys)]
    new = "\n".join(kept).rstrip("\n") + "\n" + "".join(f"  {k} = {v}\n" for k, v in set_lines.items())
    return text[:m.start(1)] + new.rstrip("\n") + text[m.end(1):]


def nscf_input(scf_text: str, mesh, nbnd: int, *, spinor: bool = False) -> str:
    """The nscf input of a Wannierisation from the scf input of the same calculation (same prefix and outdir):
    calculation 'nscf', no symmetry (nosym, noinv), nbnd bands, all of them converged tightly (diago_full_acc), the
    full mesh with weights 1/N."""
    t = re.sub(r"(calculation\s*=\s*)['\"]scf['\"]", r"\1'nscf'", scf_text, flags=re.I)
    if "'nscf'" not in t:
        t = _in_namelist(t, "CONTROL", {"calculation": "'nscf'"})
    t = _in_namelist(t, "CONTROL", {}, drop=("disk_io",))
    t = _in_namelist(t, "SYSTEM", {"nbnd": int(nbnd), "nosym": ".true.", "noinv": ".true."})
    # every band converged as tightly as the occupied ones: the empty bands enter the overlaps (Wannier90's examples)
    t = _in_namelist(t, "ELECTRONS", {"diago_full_acc": ".true."})
    return _replace_kpoints(t, nscf_kpoints(mesh))


def scf_settings(scf_text: str) -> dict:
    """prefix and outdir of an scf input (pw2wannier90.x needs them)."""
    def get(key, default):
        m = re.search(rf"\b{key}\s*=\s*['\"]([^'\"]+)['\"]", scf_text, re.I)
        return m.group(1) if m else default
    return {"prefix": get("prefix", "pwscf"), "outdir": get("outdir", "./")}


def pw2wannier90_input(seed: str, prefix: str, outdir: str, *, spin_component: Optional[str] = None,
                       write_spn: bool = False, scdm: Optional[dict] = None, efermi: float = 0.0,
                       spn_formatted: bool = True, write_shu: bool = False, write_siu: bool = False,
                       write_uhu: bool = False, write_amn: bool = True) -> str:
    """pw2wannier90.x's input. scdm: {entanglement, mu, sigma} (mu relative to efermi, eV) - SCDM projections
    (Damle, Lin, Ying 2015; Vitale et al. 2020) in the .amn instead of the .nnkp's trial orbitals.
    For postw90 / WannierBerri: spn_formatted = False writes the .spn unformatted (Wannier90 3.1's default
    spn_formatted = .false.); write_shu / write_siu the .sHu and .sIu of Ryoo et al.'s spin Hall conductivity
    (pw2wannier90 of QE 7.0 or newer); write_uhu the .uHu (orbital moment, gyrotropic), all unformatted."""
    lines = ["&inputpp", f"  outdir = '{outdir}'", f"  prefix = '{prefix}'", f"  seedname = '{seed}'",
             f"  write_amn = {'.true.' if write_amn else '.false.'}", "  write_mmn = .true.", "  write_unk = .false."]
    if spin_component:
        lines.append(f"  spin_component = '{spin_component}'")
    if write_spn:                                          # spinors: <psi_m|sigma|psi_n>
        lines += ["  write_spn = .true.", f"  spn_formatted = {'.true.' if spn_formatted else '.false.'}"]
    if write_shu:
        lines += ["  write_sHu = .true.", "  sHu_formatted = .false."]
    if write_siu:
        lines += ["  write_sIu = .true.", "  sIu_formatted = .false."]
    if write_uhu:
        lines += ["  write_uHu = .true.", "  uHu_formatted = .false."]
    if scdm:
        lines += ["  scdm_proj = .true.", f"  scdm_entanglement = '{scdm['entanglement']}'"]
        if scdm["entanglement"] != "isolated":
            lines += [f"  scdm_mu = {_fortran_real(efermi + float(scdm['mu']))}",
                      f"  scdm_sigma = {_fortran_real(float(scdm['sigma']))}"]
    return "\n".join(lines) + "\n/\n"


PROJ_NAME = "wannier_proj"                                 # projwfc.x's filproj on the Wannier mesh (W4b)


def projwfc_input(prefix: str, outdir: str) -> str:
    """projwfc.x on the nscf of the Wannier mesh: the projectability of every state (projectability
    disentanglement); no symmetrisation, no density of states written."""
    return ("&PROJWFC\n" + f"  prefix = '{prefix}'\n" + f"  outdir = '{outdir}'\n" + f"  filproj = '{PROJ_NAME}'\n"
            + "  filpdos = 'wannier_pdos'\n  lsym = .false.\n/\n")


def seeds_for(seed: str, spin: str) -> list:
    """The Wannier90 seednames of a run: one, or seed_up and seed_dn for a collinear run (the same nscf)."""
    return [f"{seed}_up", f"{seed}_dn"] if spin == "collinear" else [seed]
