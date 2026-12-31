# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The References page: SKFitter's and the Wannier, DFT, Properties and NEGF modules' own .bib folders, numbered from
1, with "used for"."""
import skfitter_references

from prayoga_server.api import references as API

BIB = """@article{sk1954,
    author = {Slater, J. C. and Koster, G. F.},
    title = {Simplified LCAO Method for the Periodic Potential Problem},
    journal = {Physical Review}, volume = {94}, number = {6}, pages = {1498-1524}, year = {1954},
    doi = {10.1103/PhysRev.94.1498},
    keywords = {skfitter-fit, skfitter-soc},
}
@article{plain, author = {Doe, Jane}, title = {No keywords}, journal = {Nature}, volume = {1}, pages = {2}, year = {2020}}
"""


def test_sections(client, alice, tmp_path, monkeypatch):
    sk = tmp_path / "sk"
    sk.mkdir()
    (sk / "a.bib").write_text(BIB, encoding="utf-8")
    monkeypatch.setattr(skfitter_references, "DIR", sk)
    API._sections.cache_clear()
    try:
        body = client.get("/api/references", headers=alice).json()
        # the public References page (polish-0021): the same, without signing in
        assert client.get("/api/public/references").json() == body
    finally:
        API._sections.cache_clear()
    assert [s["key"] for s in body] == ["skfitter", "wannier", "dft", "properties", "negf"]   # no Quantum Transport / QTetris
    assert [s["program"] for s in body][2:] == ["DFT (Quantum ESPRESSO)", "Properties", "NEGF Transport"]
    assert all(s["references"] and all(r["used_for"] and r["url"] for r in s["references"]) for s in body[2:])
    sections = {s["key"]: s for s in body}
    assert sections["skfitter"]["program"] == "Tight Binding (Slater-Koster)"
    first, second = sections["skfitter"]["references"]
    assert first["number"] == 1 and first["key"] == "sk1954"
    assert first["citation"] == "J. C. Slater and G. F. Koster, Phys. Rev. 94, 1498-1524 (1954)."
    assert first["url"] == "https://doi.org/10.1103/PhysRev.94.1498"
    assert first["tags"] == ["skfitter-fit", "skfitter-soc"]
    assert first["used_for"] == ["Slater-Koster tight-binding fit", "spin-orbit coupling"]
    assert second["number"] == 2 and second["used_for"] == [] and second["url"] == ""
    assert sections["wannier"]["references"][0]["number"] == 1


def test_shipped_folders_are_found():
    """The shipped folders exist and read without error."""
    assert (skfitter_references.DIR / "README.md").is_file()
    assert API.wannier_dir().is_dir()
    assert isinstance(skfitter_references.get_references(), list)
