# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT module's pseudopotential libraries, protocols and a project's own UPF files (G-2), on the server: the
libraries and protocols the page offers, a protocol applied to a recipe, the choices per element with a library, a
structure file read with a protocol, and a user's own file - listed with what it is, used in the checks and in a run
(the worker fetches it like any input file), refused with the reason when it cannot be used."""
import json
import os
import sys

import pytest

from conftest import ROOT, upload

TESTS = os.path.join(ROOT, "tests")
for p in (TESTS, os.path.join(ROOT, "tools", "qe_pseudo")):
    if p not in sys.path:
        sys.path.insert(0, p)
from test_dft_web import advanced, project, qe, submit  # noqa: E402,F401  (fixtures and helpers)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")
SSSP = "SSSP 1.3.0 PBE efficiency"
DOJO_SR = "PseudoDojo 0.4 PBE SR standard"


@pytest.fixture
def libs(qe, tmp_path):
    """The test library plus SSSP and PseudoDojo installed from stand-in archives (tests/test_qe_libraries.py)."""
    import install_libraries as IL
    from test_qe_libraries import make_archives
    arch = tmp_path / "archives"
    arch.mkdir()
    make_archives(str(arch))
    IL.install(list(IL.LIBRARIES), qe, IL.Getter(str(arch), log=lambda m: None), log=lambda m: None)
    return qe


def bise():
    from test_qe_libraries import recipe
    return recipe()


def test_libraries_and_protocols(libs, client, advanced):
    alice = advanced
    st = client.get("/api/dft", headers=alice).json()
    names = [d["name"] for d in st["libraries"]]
    assert names[:2] == [SSSP, "SSSP 1.3.0 PBE precision"] and DOJO_SR in names
    fr = next(d for d in st["libraries"] if d["name"] == "PseudoDojo 0.4 PBE FR standard")
    assert fr["relativistic"] == "full" and fr["licence"] == "CC BY 4.0" and fr["elements"] == 3
    assert [(p["id"], p["library"]) for p in st["protocols"]] == [
        ("fast", SSSP), ("balanced", SSSP), ("precise", "SSSP 1.3.0 PBE precision")]

    r = client.post("/api/dft/protocol", headers=alice, json={"recipe": bise(), "protocol": "precise"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["recipe"]["species"]["Bi"]["pseudo"] == "Bi.pbe-pre-test.UPF"
    assert out["recipe"]["protocol"] == {"name": "precise", "library": "SSSP 1.3.0 PBE precision"}
    assert "protocol:" in out["yaml"]
    assert client.post("/api/dft/check", headers=alice, json={"recipe": out["recipe"]}).json()["ok"]
    r = client.post("/api/dft/protocol", headers=alice, json={"recipe": bise(), "protocol": "fast", "library": "GBRV"})
    assert r.status_code == 422 and "GBRV" in r.json()["detail"]
    r = client.post("/api/dft/protocol", headers=alice,
                    json={"recipe": dict(bise(), spin="soc"), "protocol": "balanced", "library": DOJO_SR})
    assert r.json()["recipe"]["species"]["Bi"]["pseudo"] == "Bi.dojo04-pbe-fr.upf"
    assert any("fully relativistic" in n for n in r.json()["notes"])

    opts = client.get(f"/api/dft/pseudos?elements=Bi,Se&library={DOJO_SR}", headers=alice).json()["options"]
    assert opts["Bi"][0]["file"] == "Bi.dojo04-pbe-sr.upf" and opts["Bi"][0]["source"] == DOJO_SR
    assert client.get("/api/dft/pseudos?elements=Bi&library=Nope", headers=alice).status_code == 422


def test_structure_file_with_a_protocol(libs, client, alice):
    from pymatgen.core import Lattice, Structure
    from pymatgen.io.cif import CifWriter
    cif = str(CifWriter(Structure.from_spacegroup("Fm-3m", Lattice.cubic(5.411), ["Ce", "O"],
                                                  [[0, 0, 0], [0.25, 0.25, 0.25]])))
    r = client.post("/api/dft/structure/read", headers=alice, json={"text": cif, "filename": "CeO2.cif"})
    assert r.status_code == 200, r.text
    rec, info = r.json()["recipe"], r.json()["info"]
    assert rec["protocol"] == {"name": "balanced", "library": SSSP}
    assert rec["species"]["O"]["pseudo"] == "O.pbe-eff-test.UPF" and rec["cutoffs"]["ecutwfc"] == 55
    r = client.post("/api/dft/structure/read", headers=alice,
                    json={"text": cif, "filename": "CeO2.cif", "protocol": "fast", "library": DOJO_SR})
    rec, info = r.json()["recipe"], r.json()["info"]
    assert rec["species"]["O"]["pseudo"] == "O.dojo04-pbe-sr.upf"
    assert rec["species"]["Ce"]["pseudo"] == "Ce.pbe-eff-test.UPF"                    # PseudoDojo 0.4 has no Ce
    assert any(n.startswith("Ce: not in PseudoDojo") for n in info["notes"])
    assert info["kmesh"] == rec["scf"]["kmesh"] and info["protocol"]["name"] == "fast"
    assert client.post("/api/dft/structure/read", headers=alice,
                       json={"text": cif, "filename": "CeO2.cif", "protocol": "x"}).status_code == 422


def _upf(element, rel="scalar"):
    from _qe_fixtures import upf_text
    return upf_text(element, "PAW", rel, 3.0 if element == "B" else 5.0, 35.0, 280.0, [("2S", 0), ("2P", 1)]).encode()


def test_a_users_own_pseudopotentials(qe, client, advanced, login):
    h = advanced
    pid = project(client, h)
    f = upload(client, h, pid, "B.mine.UPF", _upf("B")).json()
    upload(client, h, pid, "N.pbe-n-kjpaw_psl.1.0.0.UPF", _upf("N"))               # the library has this name
    upload(client, h, pid, "Junk.upf", b"nothing\n")
    upload(client, h, pid, "notes.txt", b"not a pseudopotential\n")                 # not listed
    rows = {r["name"]: r for r in client.get(f"/api/dft/projects/{pid}/pseudos", headers=h).json()}
    assert set(rows) == {"B.mine.UPF", "N.pbe-n-kjpaw_psl.1.0.0.UPF", "Junk.upf"}
    assert rows["B.mine.UPF"]["element"] == "B" and rows["B.mine.UPF"]["problem"] is None
    assert rows["B.mine.UPF"]["orbitals"] == "2S 2P" and rows["B.mine.UPF"]["file_id"] == f["id"]
    assert "rename yours" in rows["N.pbe-n-kjpaw_psl.1.0.0.UPF"]["problem"]
    assert "not a readable UPF file" in rows["Junk.upf"]["problem"] or "not a UPF" in rows["Junk.upf"]["problem"]
    bob = login("bob@example.org")
    assert client.get(f"/api/dft/projects/{pid}/pseudos", headers=bob).status_code == 404

    opts = client.get(f"/api/dft/pseudos?elements=B&project_id={pid}", headers=h).json()["options"]["B"]
    assert [o["source"] for o in opts if o["file"] == "B.mine.UPF"] == ["your file"]
    recipe = client.get("/api/dft/templates/hbn", headers=h).json()["recipe"]
    recipe["species"]["B"]["pseudo"] = "B.mine.UPF"
    assert not client.post("/api/dft/check", headers=h, json={"recipe": recipe}).json()["ok"]        # not without it
    chk = client.post("/api/dft/check", headers=h, json={"recipe": recipe, "project_id": pid}).json()
    assert chk["ok"], [i for i in chk["issues"] if i["level"] == "error"]
    bad = dict(recipe, species={**recipe["species"], "N": {"pseudo": "Junk.upf"}})
    chk = client.post("/api/dft/check", headers=h, json={"recipe": bad, "project_id": pid}).json()
    assert chk["issues"][0]["code"] == "pseudo.user_file" and "Junk.upf" in chk["issues"][0]["message"]

    # a run: the server finds the file in the project (whatever the request says), the worker fetches it
    job = submit(client, h, pid, {"recipe": recipe, "seed": "mine", "pseudo_files": {"B.mine.UPF": "somebody-else"}})
    assert job.status_code == 201, job.text
    job = job.json()
    assert job["status"] == "succeeded", (job.get("error"), job.get("log", "")[-1500:])
    assert job["params"]["pseudo_files"] == {"B.mine.UPF": f["id"]}
    assert "_user_pseudo_paths" not in job["params"]
    r = submit(client, h, pid, {"recipe": bad, "seed": "bad"})
    assert r.status_code == 422 and "Junk.upf cannot be used" in r.json()["detail"]
    other = project(client, h, "other")                                               # another project: not there
    r = submit(client, h, other, {"recipe": recipe, "seed": "x"})
    assert r.status_code == 422 and "B.mine.UPF" in r.json()["detail"]
