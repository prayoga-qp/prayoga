# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Issue 38 (PRAYOGA's side; SKFitter 1.1.4 did its own). Step 1: every PRAYOGA reader accepts a file-format marker in
both spellings, prayog-X and prayoga-X. Step 2 (1.0): the writers write prayoga-X, and files from before 1.0
(prayog-X, e.g. the examples) still load. prayoga_branding.formats has the rule (the same as skfitter.formats)."""
import json
import os
import tempfile
import unittest

import _paths  # noqa: F401

from prayoga_branding import formats as F


def renamed(d: dict) -> dict:
    return {**d, "format": F.new_spelling(d["format"])}


def older(d: dict) -> dict:
    """The same contents with the marker as written before 1.0 (prayog-X)."""
    return {**d, "format": F.canonical_format(d["format"])}


class Writers(unittest.TestCase):
    def test_every_written_marker_is_the_new_spelling(self):
        from prayoga_dft import qe, qe_defect_states, qe_results
        from prayoga_properties.core import runner
        from prayoga_properties import recipe as PR
        from prayoga_sk import recipe as SR
        from prayoga_tb import continuum, io, model, modifiers, sk
        from prayoga_wannier import bands, importer, recipe as WR, runner as WRUN
        written = [qe.FORMAT, qe_defect_states.FORMAT, qe_results.FORMAT, qe_results.SPIN_FORMAT, runner.FORMAT,
                   PR.FORMAT, SR.FORMAT, continuum.CONTINUUM_FORMAT, *io.FORMATS, model.TB_FORMAT, modifiers.FORMAT,
                   sk.FORMAT, bands.FORMAT, importer.EXPORT_FORMAT, WR.FORMAT, WRUN.SUMMARY_FORMAT]
        self.assertEqual([m for m in written if not m.startswith(F.NEW_PREFIX)], [])
        self.assertEqual(set(F.MARKERS) - {F.canonical_format(m) for m in written}, set())


class Rule(unittest.TestCase):
    def test_spellings(self):
        self.assertEqual(F.canonical_format("prayoga-tb-model"), "prayog-tb-model")
        self.assertEqual(F.canonical_format("prayog-tb-model"), "prayog-tb-model")
        self.assertEqual(F.new_spelling("prayog-tb-model"), "prayoga-tb-model")
        self.assertEqual(F.new_spelling("prayoga-tb-model"), "prayoga-tb-model")
        self.assertTrue(F.same_format("prayoga-properties-recipe", "prayoga-properties-recipe"))
        self.assertTrue(F.same_format("prayog-properties-recipe", "prayoga-properties-recipe"))
        self.assertFalse(F.same_format("prayoga-tb-model", "prayog-sk-model"))
        self.assertFalse(F.is_format(None, "prayog-tb-model"))
        self.assertEqual(F.canonical_format(None), None)

    def test_the_same_rule_as_skfitter(self):
        try:
            import skfitter.formats as S
        except ImportError:
            self.skipTest("SKFitter < 1.1.4")
        for m in S.MARKERS + F.MARKERS:
            for spelling in (m, F.new_spelling(m)):
                self.assertEqual(F.canonical_format(spelling), S.canonical_format(spelling))
        self.assertTrue(set(S.MARKERS) <= set(F.MARKERS))


class Readers(unittest.TestCase):
    def test_models(self):
        from prayoga_tb import io, textbook
        from prayoga_tb.continuum import ContinuumModel
        m = textbook.haldane(t2=0.1, M=0.1)
        d = m.to_dict()
        self.assertEqual(d["format"], "prayoga-tb-model")                   # written in the new spelling (step 2)
        back = io.model_from_dict(older(d))                                  # a file from before 1.0
        self.assertEqual(back.to_dict()["format"], "prayoga-tb-model")
        self.assertTrue(json.dumps(back.to_dict(), sort_keys=True) == json.dumps(d, sort_keys=True))
        with self.assertRaises(ValueError):
            io.model_from_dict({**d, "format": "prayoga-sk-modelx"})
        from prayoga_tb import modifiers
        md = modifiers.apply(m, [{"kind": "onsite_shift", "shift": 0.1, "sites": [0]}]).to_dict()
        self.assertEqual((md["format"], md["base"]["format"]), ("prayoga-modified-model", "prayoga-tb-model"))
        self.assertEqual(io.model_from_dict(older(md)).to_dict()["format"], "prayoga-modified-model")
        for fmt in (F.new_spelling(m) for m in ("prayog-sk-model", "prayog-continuum-model")):
            self.assertIn(fmt, io.FORMATS)
        cd = {"format": "prayoga-continuum-model", "version": 1, "params": {}, "source": {}}
        try:
            ContinuumModel.from_dict(cd)
        except ValueError as exc:                                            # its parameters, not its marker
            self.assertNotIn("Not a continuum model file", str(exc))
        except Exception:  # noqa: BLE001 - incomplete parameters: past the marker check
            pass

    def test_property_result(self):
        import prayoga_properties as P
        from prayoga_properties.core.runner import load_result, save_result
        from prayoga_tb import textbook
        r = P.run(textbook.haldane(t2=0.1, M=0.1), "geometric.chern", {"nk": 12})
        self.assertEqual(r["format"], "prayoga-property-result")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(older(r), fh)
            self.assertEqual(load_result(path)["data"], r["data"])

    def test_recipes(self):
        import prayoga_dft.qe as Q
        from prayoga_wannier import recipe as WR
        from prayoga_properties import recipe as PR
        q = Q.load_template("hbn")
        norm, issues = Q.normalize(older(q))
        self.assertFalse([i for i in issues if i.code == "format"])
        self.assertEqual(norm["format"], "prayoga-qe-recipe")                # normalised: the new spelling
        w = {"format": "prayoga-wannier-recipe", "version": 1, "seed": "x", "mesh": [4, 4, 4],
             "projections": {"C": ["pz"]}, "source": {"qe_recipe": "x.yaml"}}
        _, wi = WR.normalize(w)
        self.assertFalse([i for i in wi if i.code == "format"])
        pr = {"format": "prayog-properties-recipe", "version": PR.VERSION, "source": {"model": "m.json"},
              "calculations": [{"calculator": "geometric.chern", "inputs": {"nk": 12}}]}
        self.assertNotIn("recipe.format", {i.code for i in PR.check_recipe(pr)})
        self.assertEqual(PR.normalize(pr)["format"], "prayoga-properties-recipe")

    def test_wannier_band_plot_and_spin_texture(self):
        from prayoga_wannier.bands import FORMAT, load_band_plot
        from prayoga_dft import qe_results as QR
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "b.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"format": F.new_spelling(FORMAT), "version": 1}, fh)
            self.assertIsNotNone(load_band_plot(path))
        QR.check_spin_texture({"format": F.new_spelling(QR.SPIN_FORMAT), "version": QR.SPIN_VERSION})
        with self.assertRaises(QR.SpinTextureError):
            QR.check_spin_texture({"format": "prayoga-qe-recipe", "version": 1})


if __name__ == "__main__":
    unittest.main()
