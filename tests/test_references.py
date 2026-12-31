# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's bibtex reader (prayoga_core.references): SKFitter's and the Wannier module's .bib folders, numbered from 1,
tagged with what they are the source for."""
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import _paths

from prayoga_core import references as REFS  # noqa: E402

BIB = """@article{sk1954,
    author = {Slater, J. C. and Koster, G. F.},
    title = {Simplified LCAO Method for the Periodic Potential Problem},
    journal = {Physical Review}, volume = {94}, number = {6}, pages = {1498-1524}, year = {1954},
    doi = {10.1103/PhysRev.94.1498},
    keywords = {skfitter-berry; skfitter-fit, wannier-method},
}
"""


class Library(unittest.TestCase):
    def test_tags_and_used_for(self):
        (ref,) = REFS.parse_bibtex(BIB)
        self.assertEqual(REFS.tagged([ref], "skfitter-fit"), [ref])
        self.assertEqual(REFS.tagged([ref], "skfitter-ahc"), [])
        self.assertEqual(REFS.used_for(ref), ["maximally localised Wannier functions", "Slater-Koster tight-binding fit",
                                              "Berry curvature"])
        self.assertEqual(REFS.aps_citation(ref, number=1),
                         "[1] J. C. Slater and G. F. Koster, Phys. Rev. 94, 1498-1524 (1954). https://doi.org/10.1103/PhysRev.94.1498")
        self.assertEqual(REFS.numbering([ref]), {"sk1954": 1})

    def test_citation_without_journal_uses_the_title_and_note(self):
        (ref,) = REFS.parse_bibtex("@misc{q, author = {Doe, Jane}, title = {A Program}, year = {2026}}")
        self.assertEqual(REFS.aps_citation(ref), "J. Doe, A Program (2026).")
        (ref,) = REFS.parse_bibtex("@misc{q, title = {Only a title}}")
        self.assertEqual(REFS.aps_citation(ref), "Only a title.")
        (ref,) = REFS.parse_bibtex("@misc{p, author = {Doe, Jane}, title = {A Method}, note = {Patent No. 1}, "
                                   "year = {2026}, url = {https://example.org/p}}")
        self.assertEqual(REFS.aps_citation(ref, html=True),
                         'J. Doe, A Method, Patent No. 1 (2026). <a href="https://example.org/p">https://example.org/p</a>')

    def test_hyphenated_first_names(self):
        self.assertEqual(REFS.format_authors_aps(("Di Xiao", "Ming-Che Chang", "Ding-sheng Wang")),
                         "D. Xiao, M.-C. Chang, and D.-s. Wang")

    def test_skfitter_references_shipped(self):
        import skfitter_references
        self.assertIs(skfitter_references.bibtex(), REFS)
        refs = skfitter_references.get_references()
        self.assertEqual([r.key for r in refs][:2], ["slater1954simplified", "harrison1980electronic"])
        for tag, keys in (("skfitter-fit", 2), ("skfitter-berry", 2), ("skfitter-shc", 1), ("skfitter-ahc", 1)):
            self.assertEqual(len(REFS.tagged(refs, tag)), keys, tag)
        self.assertEqual(REFS.aps_citation(refs[2]),
                         "M. V. Berry, Proc. R. Soc. Lond. A 392, 45-57 (1984). https://doi.org/10.1098/rspa.1984.0023")

    def test_wannier_references_shipped(self):
        import prayoga_wannier
        refs = REFS.load_references(Path(prayoga_wannier.__file__).resolve().parent / "references")
        self.assertTrue(refs)
        self.assertTrue(all(REFS.used_for(r) for r in refs))

    def test_every_label_is_a_module_tag(self):
        self.assertTrue(all(t.startswith(("skfitter-", "wannier-", "dft-", "properties-", "negf-")) for t in REFS.TAG_LABELS))

    def test_surnames_of_several_words(self):
        """bibtex "Last, First": a surname of several words is kept whole ("M. J. van Setten", not "M. J. v. Setten")."""
        refs = REFS.parse_bibtex("@article{x, author = {van Setten, M. J. and Campo Jr., Vivaldo Leiria and "
                                 "Lopez Sancho, M. P.}, journal = {J}, year = {2018}}")
        self.assertEqual(REFS.format_authors_aps(refs[0].authors).replace("\u00a0", " "),
                         "M. J. van Setten, V. L. Campo Jr., and M. P. Lopez Sancho")

    def test_dft_properties_negf_references_shipped(self):
        """The References page's DFT, Properties and NEGF sections: each paper says what it is the source for."""
        import prayoga_dft
        import prayoga_negf
        import prayoga_properties
        for pkg, first, n in ((prayoga_dft, "hohenberg1964inhomogeneous", 14), (prayoga_properties, "xiao2010berry", 9),
                              (prayoga_negf, "landauer1957spatial", 7)):
            refs = REFS.load_references(Path(pkg.__file__).resolve().parent / "references")
            self.assertEqual((refs[0].key, len(refs)), (first, n), pkg.__name__)
            self.assertTrue(all(REFS.used_for(r) and r.doi for r in refs), pkg.__name__)

    def test_missing_folder_and_bad_file(self):
        self.assertEqual(REFS.load_references(Path(tempfile.gettempdir()) / "no-such-folder"), [])
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.bib"), "w", encoding="utf-8") as fh:
                fh.write(BIB)
            with open(os.path.join(d, "b.bib"), "wb") as fh:
                fh.write(b"\xff\xfe not utf-8 {")
            self.assertEqual([r.key for r in REFS.load_references(d)], ["sk1954"])


class Folders(unittest.TestCase):
    def test_skfitter_folder(self):
        import skfitter_references
        self.assertTrue((skfitter_references.DIR / "README.md").is_file())
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "x.bib"), "w", encoding="utf-8") as fh:
                fh.write(BIB)
            with unittest.mock.patch.object(skfitter_references, "DIR", Path(d)):
                self.assertEqual([r.key for r in skfitter_references.get_references()], ["sk1954"])


if __name__ == "__main__":
    unittest.main()
