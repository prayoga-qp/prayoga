# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The recipe Check warns when ibrav 0 vectors are nearly - not exactly - a cubic, hexagonal, tetragonal or
orthorhombic lattice, and names the ibrav to use (lattice.nearly_ibrav). Found in research runs
(Dec 2026): hexagonal cells written as rounded vectors stopped projwfc.x in the DOS projections ("d_matrix: D_S not
orthogonal"); the same cells as ibrav 4 ran."""
import copy
import math

import pytest

import _paths  # noqa: F401
import prayoga_dft.qe as Q

A, C = 4.2517, 5.5613                      # a made-up hexagonal (NiAs-type) cell


def _with_vectors(vectors):
    r = copy.deepcopy(Q.load_template("hbn"))
    r["structure"]["lattice"] = {"ibrav": 0, "vectors": vectors}
    return r


def _codes(recipe):
    return {i.code: i for i in Q.check_recipe(recipe)}


def hexagonal(a=A, c=C, digits=None, gamma=120):
    y = a * math.sqrt(3) / 2
    x = -a / 2 if gamma == 120 else a / 2
    if digits is not None:
        y, x = round(y, digits), round(x, digits)
    return [[a, 0.0, 0.0], [x, y, 0.0], [0.0, 0.0, c]]


def test_rounded_hexagonal_vectors_warn_and_name_ibrav_4():
    issues = _codes(_with_vectors(hexagonal(digits=4)))
    w = issues["lattice.nearly_ibrav"]
    assert w.level == "warning" and w.where == "structure.lattice.vectors"
    assert "nearly but not exactly hexagonal" in w.message and "ibrav 4" in w.message
    assert "a = 4.2517, c = 5.5613 A" in w.message and "d_matrix" in w.message
    assert not Q.errors(Q.check_recipe(_with_vectors(hexagonal(digits=4))))         # a warning, not an error


def test_exact_vectors_and_ibrav_4_give_no_warning():
    assert "lattice.nearly_ibrav" not in _codes(_with_vectors(hexagonal()))
    assert "lattice.nearly_ibrav" not in _codes(_with_vectors(hexagonal(gamma=60)))
    assert "lattice.nearly_ibrav" not in _codes(Q.load_template("hbn"))                # ibrav 4 itself


def test_hexagonal_at_60_degrees_says_the_positions_need_converting():
    w = Q.nearly_bravais(hexagonal(digits=3, gamma=60))
    assert "ibrav 4" in w and "60 deg apart" in w


@pytest.mark.parametrize("vectors, name, ib", [
    ([[5.43, 0, 0], [0, 5.4301, 0], [0, 0, 5.43]], "simple cubic", 1),
    ([[0, 2.715, 2.715], [2.715, 0, 2.7151], [2.715, 2.715, 0]], "face-centred cubic", 2),
    ([[3.2, 0, 0], [0, 3.2, 0], [0.001, 0, 5.1]], "tetragonal", 6),
    ([[3.0, 0, 0], [0.0004, 4.0, 0], [0, 0, 5.0]], "orthorhombic", 8),
])
def test_other_nearly_lattices(vectors, name, ib):
    w = Q.nearly_bravais(vectors)
    assert w and f"nearly but not exactly {name}" in w and f"ibrav {ib} " in w


@pytest.mark.parametrize("vectors", [
    [[5.0, 0, 0], [0.3, 6.0, 0], [0, 0, 7.0]],                               # monoclinic on purpose (3 deg)
    [[4.0, 0, 0], [-2.0, 3.4641016151377544, 0], [0, 0, 6.0]],               # exact hexagonal
    [[3.0, 0, 0], [0, 4.0, 0], [0, 0, 5.0]],                                 # exact orthorhombic
])
def test_no_warning_far_from_or_on_a_lattice(vectors):
    assert Q.nearly_bravais(vectors) is None
