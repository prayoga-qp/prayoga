# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The fit set-up keeps exchange splittings per symmetry subshell (magnetic_orbitals: d_t2g, d_eg, pz, ...)."""
import unittest

from prayoga_server.products import skfitter as P


class MagneticOrbitals(unittest.TestCase):
    def test_normalize_keeps_subshells(self):
        base = {"orbital_config": {"Fe": ["s", "d_t2g", "d_eg"]}}
        out = P.normalize_cfg({**base, "magnetic_orbitals": {"Fe": ["s", "d_t2g", "d_eg", "p"]}}, ["Fe"])
        self.assertEqual(out["magnetic_orbitals"], {"Fe": ["s", "d_t2g", "d_eg"]})
        out = P.normalize_cfg({**base, "orbital_config": {"Fe": ["s", "d"]},
                               "magnetic_orbitals": {"Fe": ["s", "d_t2g"]}}, ["Fe"])
        self.assertEqual(out["magnetic_orbitals"], {"Fe": ["s"]})      # no t2g subshell: dropped


if __name__ == "__main__":
    unittest.main()
