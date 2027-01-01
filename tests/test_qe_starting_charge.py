# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Starting charges per species (a QE recipe's starting_charge; prayoga_dft.qe.starting_charges): a pseudopotential
whose atomic density (PP_RHOATOM over PP_RAB) holds Q electrons against its valence zp gets pw.x's starting_charge =
zp - zp^2 / Q in every input that starts from atomic charges, so each species starts from its own valence. A made-up
superlattice (tests/data/starting_charge/toy_superlattice_relax.yaml) with stand-in UPF v1 and v2 files whose atomic
densities hold less than their valence (V -1.0833, Co -0.5152, Ga -0.8525, Se none); PAW files whose density holds
their valence give none; the superlattice's relaxation then starts with its full electron count; overrides and the off
switch; files without PP_RHOATOM; a continued SCF and nscf runs have none. With PRAYOGA_QE_PSEUDO set to folders
holding the real pslibrary files, those are read too."""
import os

import pytest

import _paths

import prayoga_dft.qe as Q
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

DATA = os.path.join(_paths.ROOT, "tests", "data", "starting_charge")
JUNCTION = os.path.join(DATA, "toy_superlattice_relax.yaml")
# file -> (element, z_valence, atomic charge Q): the superlattice's made-up ultrasoft files and three pslibrary PAW files
FILES = {"v_toy.uspp.UPF": ("V", 13.0, 12.0), "co_toy.uspp.UPF": ("Co", 17.0, 16.5),
         "ga_toy.uspp.UPF": ("Ga", 13.0, 12.2), "se_toy.uspp.UPF": ("Se", 6.0, 6.0),
         "Fe.pbe-spn-kjpaw_psl.0.2.1.UPF": ("Fe", 16.0, 16.0), "Mg.pbe-n-kjpaw_psl.0.3.0.UPF": ("Mg", 10.0, 10.0),
         "O.pbe-n-kjpaw_psl.0.1.UPF": ("O", 6.0, 6.0)}
EXPECTED = {"V": -1.0833, "Co": -0.5152, "Ga": -0.8525}


def mesh(q, n=1201, rmax=12.0):
    """A radial mesh and an atomic density whose Simpson integral is exactly q (rho = A r^2 (R - r): cubic)."""
    h = rmax / (n - 1)
    r = [i * h for i in range(n)]
    a = 12.0 * q / rmax ** 4
    return r, [h] * n, [a * x * x * (rmax - x) for x in r]


def fmt(xs):
    return "\n".join(" ".join(f"{x:.15E}" for x in xs[i:i + 4]) for i in range(0, len(xs), 4))


def upf2(el, z, q, rho=True):
    r, rab, rh = mesh(q)
    return (f'<UPF version="2.0.1">\n<PP_INFO>\n stand-in\n</PP_INFO>\n<PP_HEADER generated="test" element="{el}" '
            f'pseudo_type="US" relativistic="scalar" has_so="F" functional="SLA PW PBX PBC" z_valence="{z:.15E}" '
            f'wfc_cutoff="4.0E+01" rho_cutoff="3.2E+02" number_of_wfc="1"/>\n<PP_MESH mesh="{len(r)}">\n'
            f'<PP_R type="real" size="{len(r)}">\n{fmt(r)}\n</PP_R>\n<PP_RAB type="real" size="{len(r)}">\n{fmt(rab)}\n'
            f'</PP_RAB>\n</PP_MESH>\n<PP_PSWFC>\n<PP_CHI.1 type="real" size="10" label="4S" l="0" occupation="1.0">\n'
            f'0.0\n</PP_CHI.1>\n</PP_PSWFC>\n'
            + (f'<PP_RHOATOM type="real" size="{len(r)}">\n{fmt(rh)}\n</PP_RHOATOM>\n' if rho else "") + '</UPF>\n')


def upf1(el, z, q):
    r, rab, rh = mesh(q)
    return (f"<PP_INFO>\n stand-in\n</PP_INFO>\n<PP_HEADER>\n   0                   Version Number\n  {el}"
            f"                    Element\n   US                  Ultrasoft pseudopotential\n    F                  "
            f"Nonlinear Core Correction\n SLA  PW   PBX  PBC    PBE  Exchange-Correlation functional\n"
            f"    {z:.11f}       Z valence\n    0.00000000000      Total energy\n    0.0000000    0.0000000 "
            f"Suggested cutoff for wfc and rho\n    2                  Max angular momentum component\n"
            f"  {len(r)}                  Number of points in mesh\n    1    0             Number of Wavefunctions, "
            f"Number of Projectors\n Wavefunctions         nl  l   occ\n                       4S  0  2.00\n"
            f"</PP_HEADER>\n<PP_MESH>\n  <PP_R>\n{fmt(r)}\n  </PP_R>\n  <PP_RAB>\n{fmt(rab)}\n  </PP_RAB>\n"
            f"</PP_MESH>\n<PP_RHOATOM>\n{fmt(rh)}\n</PP_RHOATOM>\n")


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    d = tmp_path_factory.mktemp("pseudo")
    for name, (el, z, q) in FILES.items():
        (d / name).write_text(upf2(el, z, q), encoding="utf-8")
    return PseudoLibrary([str(d)])


def test_rhoatom_charge_v1_v2_and_none():
    for maker in (upf1, upf2):
        info = Q.read_upf_info(maker("V", 14.0, 13.0))
        assert info["format"] == ("upf1" if maker is upf1 else "upf2")
        assert info["rhoatom_charge"] == pytest.approx(13.0, abs=1e-9) and info["z_valence"] == 14.0
    assert Q.read_upf_info(upf2("V", 14.0, 13.0, rho=False))["rhoatom_charge"] is None
    assert Q.simpson([1.0] * 4, [1.0] * 4) == pytest.approx(2.0)          # an even mesh drops its last point, as pw.x


def test_the_four_values_and_none_for_the_paw_files(library):
    norm = Q.normalize(Q.load_recipe(JUNCTION))[0]
    charges, why = Q.starting_charges(norm, library)
    got = {Q.element_of(k): round(v, 4) for k, v in charges.items()}
    assert got == EXPECTED                                                # Se: none
    assert {w["label"] for w in why} == {"V1", "V2", "Co1", "Co2", "Ga"}
    paw = {"structure": {"lattice": {"ibrav": 1, "a": 4.0}, "positions": "crystal",
                         "atoms": [["Fe", 0, 0, 0], ["Mg", 0.5, 0.5, 0.5], ["O", 0.5, 0, 0]]},
           "species": {"Fe": {"pseudo": "Fe.pbe-spn-kjpaw_psl.0.2.1.UPF"}, "Mg": {"pseudo": "Mg.pbe-n-kjpaw_psl.0.3.0.UPF"},
                       "O": {"pseudo": "O.pbe-n-kjpaw_psl.0.1.UPF"}}, "format": "prayoga-qe-recipe", "version": 1,
           "cutoffs": {"ecutwfc": 40}}
    assert Q.starting_charges(Q.normalize(paw)[0], library) == ({}, [])


def test_the_superlattice_starts_with_its_full_electron_count(library):
    rec = Q.load_recipe(JUNCTION)
    inputs = Q.render_inputs(rec, prefix="j", outdir="./o", pseudo_dir="./p", pseudos=library)
    norm = Q.normalize(rec)[0]
    labels = [s["label"] for s in norm["species"]]
    for name in ("relax.in", "scf.in"):
        p = Q.parse_pw_input(inputs[name])["namelists"]["SYSTEM"]
        got = {labels[int(k[16:-1]) - 1]: float(str(v).replace("d", "e")) for k, v in p.items()
               if k.startswith("starting_charge(")}
        assert {Q.element_of(k): round(v, 4) for k, v in got.items()} == EXPECTED, name
        # pw.x scales species s's atomic charge by (zp - c) / zp: Q (zp - c) / zp = zp for each, so the start is
        # the full valence count with no uniform rescaling
        start = nelec = 0.0
        for a in norm["structure"]["atoms"]:
            el, z, q = FILES[next(s["pseudo"] for s in norm["species"] if s["label"] == a["species"])]
            c = got.get(a["species"], 0.0)
            start += q * (z - c) / z
            nelec += z
        assert start == pytest.approx(nelec, abs=1e-6) and nelec == Q.valence_electrons(norm, library)
    for name in ("qe_bands.in", "dos_nscf.in"):                         # nscf runs: none
        assert "starting_charge" not in inputs[name]
    cont = R.start_from_density(inputs["scf.in"])                        # a continued SCF: the density as it is
    assert "starting_charge" not in cont and "startingpot = 'file'" in cont


def test_check_note_overrides_and_off(library):
    rec = Q.load_recipe(JUNCTION)
    notes = {i.code: i.message for i in Q.check_recipe(rec, pseudos=library) if i.level == "note"}
    assert "V1 - v_toy.uspp.UPF holds 12.0000 of 13 electrons, starting_charge -1.0833" in \
        notes["pseudo.starting_charge"]
    rec["species"]["Ga"]["starting_charge"] = -0.5
    rec["species"]["Co1"]["starting_charge"] = "off"
    ch = Q.starting_charges(Q.normalize(rec)[0], library)[0]
    assert ch["Ga"] == -0.5 and "Co1" not in ch and "Co2" in ch
    rec["starting_charge"] = "off"
    assert Q.starting_charges(Q.normalize(rec)[0], library) == ({}, [])
    assert "starting_charge" not in Q.render_inputs(rec, prefix="j", outdir="./o", pseudo_dir="./p",
                                                    pseudos=library)["scf.in"]
    rec["starting_charge"] = "sometimes"
    assert "starting_charge" in {i.code for i in Q.normalize(rec)[1] if i.level == "error"}
    rec = Q.load_recipe(JUNCTION)
    rec["extra"]["electrons"]["startingpot"] = "file"                    # the recipe starts from a density itself
    assert "starting_charge" not in Q.render_inputs(rec, prefix="j", outdir="./o", pseudo_dir="./p",
                                                    pseudos=library)["scf.in"]


def test_a_file_without_rhoatom_is_skipped_with_a_note(tmp_path):
    for name, (el, z, q) in FILES.items():
        (tmp_path / name).write_text(upf2(el, z, q, rho=not name.startswith("v_")), encoding="utf-8")
    lib = PseudoLibrary([str(tmp_path)])
    rec = Q.load_recipe(JUNCTION)
    ch = Q.starting_charges(Q.normalize(rec)[0], lib)[0]
    assert not [k for k in ch if k.startswith("V")] and "Ga" in ch
    notes = {i.code: i.message for i in Q.check_recipe(rec, pseudos=lib) if i.level == "note"}
    assert notes["pseudo.no_rhoatom"].startswith("V1, V2: the file has no atomic density")


def test_an_imported_input_keeps_its_starting_charge(library):
    inp = Q.render_inputs(Q.load_recipe(JUNCTION), prefix="j", outdir="./o", pseudo_dir="./p", pseudos=library)["scf.in"]
    rec, _ = Q.recipe_from_pw_inputs(inp)
    assert rec["species"]["Ga"]["starting_charge"] == pytest.approx(-0.8525, abs=1e-4)


REAL = [d for d in os.environ.get("PRAYOGA_QE_PSEUDO", "").split(os.pathsep) if d and os.path.isdir(d)]


@pytest.mark.skipif(not REAL, reason="needs PRAYOGA_QE_PSEUDO (folders with the real UPF files)")
def test_the_real_files():
    lib = PseudoLibrary(REAL)
    seen = 0
    for name, (el, z, _) in FILES.items():
        info = lib.get(name)
        if info is None:
            continue
        seen += 1
        q = info["rhoatom_charge"]
        if el in EXPECTED:
            assert round(z - z * z / q, 4) == EXPECTED[el], name
        else:
            assert abs(q - info["z_valence"]) <= Q.STARTING_CHARGE_TOL, (name, q)
    if not seen:
        pytest.skip("none of the files is in PRAYOGA_QE_PSEUDO")
