# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT module's structure databases (G-1b) against stand-in services (httpx.MockTransport): the COD (search by
formula, elements, name or id; its CIF), an OPTIMADE provider (computed structures, disorder refused) and the
Materials Project (only with an API key - the admin's, or a user's own for one project, stored encrypted and never
sent back). An entry then reads like an opened structure file. Also: cache, per-user limit, readable errors, the
databases the server offers, and keys that can no longer be read after the site's secret key changed."""
import json
import os
import sys
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from conftest import ROOT

for p in (os.path.join(ROOT, "skfitter"),):
    if p not in sys.path:
        sys.path.insert(0, p)
pytest.importorskip("pymatgen")

GOOD_KEY = "goodkey1234567890abcdef"
OPT = "Alexandria (PBE)"


def _ceo2():
    from pymatgen.core import Lattice, Structure
    return Structure.from_spacegroup("Fm-3m", Lattice.cubic(5.411), ["Ce", "O"], [[0, 0, 0], [0.25, 0.25, 0.25]])


def _si():
    from pymatgen.core import Lattice, Structure
    return Structure.from_spacegroup("Fd-3m", Lattice.cubic(5.431), ["Si"], [[0, 0, 0]]).get_primitive_structure()


def _optimade_entry(st, eid, disorder=False):
    species = [{"name": el.symbol, "chemical_symbols": [el.symbol], "concentration": [1.0]} for el in st.composition]
    if disorder:
        species[0] = {"name": species[0]["name"], "chemical_symbols": [species[0]["name"], "Ge"],
                      "concentration": [0.5, 0.5]}
    return {"id": eid, "type": "structures", "attributes": {
        "chemical_formula_reduced": st.composition.reduced_formula, "nsites": len(st), "nelements": len(st.composition),
        "lattice_vectors": st.lattice.matrix.tolist(), "cartesian_site_positions": st.cart_coords.tolist(),
        "species_at_sites": [s.specie.symbol for s in st], "species": species, "dimension_types": [1, 1, 1],
        "nperiodic_dimensions": 3, "structure_features": ["disorder"] if disorder else []}}


MC2D_MOS2 = {"id": "beef06e3-fdac-47df-a4ed-2aa97da5dcce", "type": "structures", "links": None, "attributes": {
    "nelements": 2, "chemical_formula_descriptive": "MoS2", "chemical_formula_reduced": "MoS2", "dimension_types": [1, 1, 0],
    "nperiodic_dimensions": 2, "lattice_vectors": [[3.1867374979, 0, 0], [-1.5933687489, 2.7597956285, 0], [0, 0, 23.1892369035]],
    "cartesian_site_positions": [[0, 1.8398637524, 11.5946151394], [0, 0, 13.1833034026], [1.5933687489, 0.9199318762, 10.0059368132]],
    "nsites": 3, "species": [{"name": "S", "chemical_symbols": ["S"], "concentration": [1], "mass": None, "original_name": None,
                              "attached": None, "nattached": None},
                             {"name": "Mo", "chemical_symbols": ["Mo"], "concentration": [1], "mass": None, "original_name": None,
                              "attached": None, "nattached": None}],
    "species_at_sites": ["Mo", "S", "S"], "structure_features": []}}


class Services:
    """The stand-in COD, OPTIMADE provider and Materials Project; ``calls`` lists (host, path, query)."""

    def __init__(self):
        from pymatgen.io.cif import CifWriter
        self.calls = []
        self.down = False
        self.cif = str(CifWriter(_ceo2(), symprec=0.01))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = urlparse(str(request.url))
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.calls.append((url.netloc, url.path, q))
        if self.down:
            raise httpx.ConnectError("no route to host", request=request)
        if url.netloc == "www.crystallography.net":
            if url.path == "/cod/result":
                rows = [
                    {"file": 1000001, "formula": "- Ce O2 -", "sg": "F m -3 m", "sgNumber": 225, "a": "5.4113(2)",
                     "b": "5.4113", "c": "5.4113", "alpha": "90", "beta": "90", "gamma": "90", "year": "1995",
                     "authors": "Wolcyrz, M., Kepinski, L.", "journal": "J. Solid State Chem.", "celltemp": "293"},
                    {"file": 9009008, "formula": "- Ce O2 -", "sg": "F m -3 m", "a": "5.411", "b": "5.411", "c": "5.411",
                     "alpha": "90", "beta": "90", "gamma": "90", "year": "2004", "mineral": "Cerianite-(Ce)",
                     "authors": "Wyckoff, R. W. G.", "journal": "Crystal Structures"},
                    {"file": 2002315, "formula": "- Ce2 O3 -", "sg": "P -3 m 1", "a": "3.89", "b": "3.89", "c": "6.06",
                     "alpha": "90", "beta": "90", "gamma": "120", "year": "2010"},
                ]
                if q.get("id"):
                    rows = [r for r in rows if str(r["file"]) == q["id"]]
                return httpx.Response(200, json=rows)
            if url.path == "/cod/9009008.cif":
                return httpx.Response(200, text=self.cif)
            return httpx.Response(404, text="no such file")
        if url.netloc == "broken.example.org":            # a provider whose own database fails (as Alexandria PBE did)
            return httpx.Response(500, json={"errors": [{"status": "500", "title": "OperationalError", "detail":
                                  "current transaction is aborted, commands ignored until end of transaction block\n"}]})
        if url.netloc == "optimade.materialscloud.org":   # a real MC2D entry (1T-MoS2 monolayer, October 2026)
            return httpx.Response(200, json={"data": [MC2D_MOS2], "meta": {"data_returned": 1}})
        if url.netloc == "alexandria.icams.rub.de":
            flt = q.get("filter", "")
            data = [_optimade_entry(_si(), "agm001"), _optimade_entry(_si(), "agm002", disorder=True)]
            if flt.startswith("id="):
                data = [d for d in data if f'"{d["id"]}"' in flt]
            return httpx.Response(200, json={"data": data, "meta": {"data_returned": len(data),
                                                                    "more_data_available": False}})
        if url.netloc == "api.materialsproject.org":
            if request.headers.get("x-api-key") != GOOD_KEY:
                return httpx.Response(401, json={"detail": "invalid key"})
            if "structure" in q.get("_fields", ""):
                st = _ceo2().get_primitive_structure()
                st.add_site_property("magmom", [0.0] * len(st))
                return httpx.Response(200, json={"data": [{"material_id": q["material_ids"], "formula_pretty": "CeO2",
                                                           "structure": st.as_dict()}]})
            rows = [{"material_id": "mp-20194", "formula_pretty": "CeO2", "symmetry": {"symbol": "Fm-3m", "number": 225},
                     "nsites": 3, "energy_above_hull": 0.0, "band_gap": 1.9, "is_stable": True, "theoretical": False},
                    {"material_id": "mp-1234", "formula_pretty": "CeO2", "symmetry": {"symbol": "P2_1/c", "number": 14},
                     "nsites": 12, "energy_above_hull": 0.12, "band_gap": 1.5, "is_stable": False, "theoretical": True}]
            return httpx.Response(200, json={"data": rows[::-1], "meta": {"total_doc": 2}})
        return httpx.Response(404)


@pytest.fixture
def services(env, monkeypatch):
    from prayoga_server import structure_db as SDB
    svc = Services()
    monkeypatch.setattr(SDB, "TRANSPORT", httpx.MockTransport(svc))
    env(PRAYOGA_OPTIMADE_PROVIDERS=json.dumps({OPT: "https://alexandria.icams.rub.de/pbe",
                                              "Broken": "https://broken.example.org/x",
                                              "MC2D": "https://optimade.materialscloud.org/main/mc2d"}),
        PRAYOGA_REDIS_URL="redis://127.0.0.1:1/0")
    SDB.reset()
    yield svc
    SDB.reset()


def project(client, h, name="ceo2", product="dft"):
    return client.post("/api/projects", headers=h, json={"product": product, "name": name}).json()["id"]


def search(client, h, **body):
    return client.post("/api/dft/databases/search", headers=h, json=body)


def test_materials_project_needs_a_key(services, client, alice, admin, login):
    pid = project(client, alice)
    dbs = {d["id"]: d for d in client.get(f"/api/dft/databases?project_id={pid}", headers=alice).json()["databases"]}
    assert dbs["cod"]["available"] and dbs["optimade"]["providers"] == [OPT, "Broken", "MC2D"]
    assert not dbs["mp"]["available"] and dbs["mp"]["key"] is None
    r = search(client, alice, database="mp", project_id=pid, kind="formula", value="CeO2")
    assert r.status_code == 403 and "API key" in r.json()["detail"]

    # the admin's key: checked with the Materials Project first, stored encrypted, never shown
    r = client.put("/api/admin/services/materials_project", headers=admin, json={"key": "wrongkey123456"})
    assert r.status_code == 403 and "API key" in r.json()["detail"]
    r = client.put("/api/admin/services/materials_project", headers=admin, json={"key": GOOD_KEY})
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["materials_project_key"]["stored"] and st["materials_project_key"]["hint"] == "…cdef"
    assert st["materials_project_key"]["updated_by"] == "admin@example.org"
    assert GOOD_KEY not in r.text and GOOD_KEY not in client.get("/api/admin/services", headers=admin).text
    from prayoga_server import db as D
    from prayoga_server.models import AuditLog, Secret
    with D.session_factory()() as s:
        row = s.query(Secret).one()
        assert row.project_id is None and GOOD_KEY not in row.value
        assert GOOD_KEY not in json.dumps([a.detail for a in s.query(AuditLog).all()])
    assert client.post("/api/admin/services/materials_project/test", headers=admin).json() == {"ok": True}
    assert client.get("/api/admin/services", headers=alice).status_code == 403

    dbs = {d["id"]: d for d in client.get(f"/api/dft/databases?project_id={pid}", headers=alice).json()["databases"]}
    assert dbs["mp"]["available"] and dbs["mp"]["key"] == "site"
    r = search(client, alice, database="mp", project_id=pid, kind="formula", value="ceO2")
    assert r.status_code == 422 and "capital" in r.json()["detail"]
    rows = search(client, alice, database="mp", project_id=pid, kind="formula", value="CeO2").json()["results"]
    assert [x["id"] for x in rows] == ["mp-20194", "mp-1234"]                 # most stable first
    assert rows[0]["spacegroup"] == "Fm-3m (225)" and "gap 1.90 eV" in rows[0]["detail"]
    assert "predicted" in rows[1]["detail"]
    assert services.calls[-1][2]["formula"] == "CeO2"
    search(client, alice, database="mp", project_id=pid, kind="elements", value="O, Ce")
    assert services.calls[-1][2]["chemsys"] == "Ce-O"

    f = client.post("/api/dft/databases/fetch", headers=alice, json={"database": "mp", "project_id": pid,
                                                                      "id": "mp-20194"}).json()
    assert f["filename"] == "mp-20194.vasp" and f["source"]["label"] == "Materials Project mp-20194"
    r = client.post("/api/dft/structure/read", headers=alice, json={"text": f["text"], "filename": f["filename"],
                                                                     "source": f["source"]["label"]})
    assert r.status_code == 200, r.text
    assert r.json()["info"]["spacegroup"]["symbol"] == "Fm-3m"
    assert r.json()["recipe"]["description"].startswith("From Materials Project mp-20194: CeO2")

    client.delete("/api/admin/services/materials_project", headers=admin)
    dbs = {d["id"]: d for d in client.get("/api/dft/databases", headers=alice).json()["databases"]}
    assert not dbs["mp"]["available"]


def test_a_users_own_key_for_one_project(services, client, alice, login):
    pid = project(client, alice)
    other = project(client, alice, "other")
    bob = login("bob@example.org")
    r = client.put(f"/api/dft/projects/{pid}/mp_key", headers=alice, json={"key": "bad key"})
    assert r.status_code == 422
    r = client.put(f"/api/dft/projects/{pid}/mp_key", headers=alice, json={"key": "wrongkey123456"})
    assert r.status_code == 403
    r = client.put(f"/api/dft/projects/{pid}/mp_key", headers=alice, json={"key": GOOD_KEY})
    assert r.status_code == 200 and r.json()["hint"] == "…cdef" and GOOD_KEY not in r.text
    assert client.put(f"/api/dft/projects/{pid}/mp_key", headers=bob, json={"key": GOOD_KEY}).status_code == 404
    sk = project(client, alice, "fit", product="skfitter")
    assert client.put(f"/api/dft/projects/{sk}/mp_key", headers=alice, json={"key": GOOD_KEY}).status_code == 422

    got = client.get(f"/api/dft/databases?project_id={pid}", headers=alice).json()
    assert {d["id"]: d for d in got["databases"]}["mp"]["key"] == "project" and got["project_key"]["stored"]
    assert GOOD_KEY not in json.dumps(got)
    # the key is this project's only: another project (and another user) has no Materials Project
    assert not {d["id"]: d for d in client.get(f"/api/dft/databases?project_id={other}", headers=alice)
                .json()["databases"]}["mp"]["available"]
    assert search(client, alice, database="mp", project_id=other, kind="id", value="mp-149").status_code == 403
    assert search(client, bob, database="mp", project_id=pid, kind="id", value="mp-149").status_code == 404
    r = search(client, alice, database="mp", project_id=pid, kind="id", value="mp-149")
    assert r.status_code == 200 and services.calls[-1][2]["material_ids"] == "mp-149"
    r = search(client, alice, database="mp", project_id=pid, kind="id", value="MP-AAABXFQH")   # the newer ids
    assert r.status_code == 200 and services.calls[-1][2]["material_ids"] == "mp-aaabxfqh"
    assert search(client, alice, database="mp", project_id=pid, kind="id", value="mp 149").status_code == 422
    f = client.post("/api/dft/databases/fetch", headers=alice, json={"database": "mp", "project_id": pid,
                                                                     "id": "mp-aaabxfqh"})
    assert f.status_code == 200 and f.json()["filename"] == "mp-aaabxfqh.vasp", f.text

    # a member of the project (collaboration C3): the key is the owner's - not used for their searches, not settable
    from prayoga_server import db as D
    from prayoga_server.models import ProjectMember, Secret
    bob_id = client.get("/api/me", headers=bob).json()["id"]
    with D.session_factory()() as s:
        s.add(ProjectMember(project_id=pid, user_id=bob_id, role="editor", added_by=None))
        s.commit()
    got = client.get(f"/api/dft/databases?project_id={pid}", headers=bob).json()
    assert not {d["id"]: d for d in got["databases"]}["mp"]["available"] and not got["project_key"]["stored"]
    assert search(client, bob, database="mp", project_id=pid, kind="id", value="mp-149").status_code == 403
    assert client.put(f"/api/dft/projects/{pid}/mp_key", headers=bob, json={"key": GOOD_KEY}).status_code == 403
    assert client.delete(f"/api/dft/projects/{pid}/mp_key", headers=bob).status_code == 403

    # removed with the project
    client.delete(f"/api/projects/{pid}", headers=alice)
    with D.session_factory()() as s:
        assert s.query(Secret).count() == 0


def test_cod_search_and_structure(services, client, alice):
    rows = search(client, alice, database="cod", kind="formula", value="CeO2").json()
    assert [x["id"] for x in rows["results"]] == ["9009008", "1000001"]       # CeO2 only, newest first
    first = rows["results"][0]
    assert first["name"] == "Cerianite-(Ce)" and first["abc"] == [5.411] * 3
    assert rows["results"][1]["spacegroup"] == "Fm-3m (225)" and rows["results"][1]["temperature_K"] == 293
    assert rows["results"][1]["detail"] == "Wolcyrz et al., J. Solid State Chem., 1995"
    q = services.calls[-1][2]
    assert (q["el1"], q["el2"], q["strictmin"], q["strictmax"]) == ("Ce", "O", "2", "2")
    n = len(services.calls)
    search(client, alice, database="cod", kind="formula", value="Ce O2")             # the same search: cached
    assert len(services.calls) == n
    search(client, alice, database="cod", kind="elements", value="ce o", only=False)
    assert "strictmax" not in services.calls[-1][2]
    search(client, alice, database="cod", kind="text", value="cerianite")
    assert services.calls[-1][2]["text"] == "cerianite"
    assert search(client, alice, database="cod", kind="id", value="12").status_code == 422
    assert search(client, alice, database="cod", kind="id", value="9009008").json()["total"] == 1
    assert search(client, alice, database="optimade", provider=OPT, kind="text", value="silicon").status_code == 422

    f = client.post("/api/dft/databases/fetch", headers=alice, json={"database": "cod", "id": "9009008"}).json()
    assert f["filename"] == "cod-9009008.cif" and f["source"]["url"].endswith("/cod/9009008.html")
    r = client.post("/api/dft/structure/read", headers=alice, json={"text": f["text"], "filename": f["filename"],
                                                                     "source": "COD 9009008", "cell": "conventional"})
    assert r.status_code == 200, r.text
    info = r.json()["info"]
    assert info["format"] == "cif" and info["atoms"]["used"] == 12 and info["spacegroup"]["number"] == 225
    assert r.json()["recipe"]["description"].startswith("From COD 9009008:")
    r = client.post("/api/dft/databases/fetch", headers=alice, json={"database": "cod", "id": "1000001"})
    assert r.status_code == 404


def test_optimade_provider(services, client, alice):
    r = search(client, alice, database="optimade", provider=OPT, kind="elements", value="Si")
    assert r.status_code == 200, r.text
    rows = r.json()["results"]
    assert services.calls[-1][2]["filter"] == 'elements HAS ALL "Si" AND nelements=1'
    assert rows[0]["usable"] and rows[0]["spacegroup"] == "Fd-3m (227)" and rows[0]["nsites"] == 2
    assert not rows[1]["usable"] and "disorder" in rows[1]["problem"]
    search(client, alice, database="optimade", provider=OPT, kind="formula", value="O2Ce")
    assert services.calls[-1][2]["filter"] == 'chemical_formula_reduced="CeO2"'
    assert search(client, alice, database="optimade", provider="Nowhere", kind="formula", value="Si").status_code == 422

    f = client.post("/api/dft/databases/fetch", headers=alice,
                    json={"database": "optimade", "provider": OPT, "id": "agm001"}).json()
    assert f["filename"] == "agm001.vasp" and f["source"]["provider"] == OPT
    r = client.post("/api/dft/structure/read", headers=alice, json={"text": f["text"], "filename": f["filename"]})
    assert r.status_code == 200, r.text
    assert r.json()["info"]["spacegroup"]["symbol"] == "Fd-3m" and r.json()["info"]["atoms"]["used"] == 2
    r = client.post("/api/dft/databases/fetch", headers=alice,
                    json={"database": "optimade", "provider": OPT, "id": "agm002"})
    assert r.status_code == 422 and "disorder" in r.json()["detail"]


def test_limits_errors_and_set_up(services, client, alice, login, monkeypatch):
    pid = project(client, alice)
    services.down = True
    r = search(client, alice, database="cod", kind="formula", value="Bi2Se3")
    assert r.status_code == 502 and "Could not reach the COD" in r.json()["detail"]
    services.down = False
    assert search(client, alice, database="cod", kind="elements", value="Xx").status_code == 422

    from prayoga_server import structure_db as SDB
    from prayoga_server.config import get_settings
    monkeypatch.setattr(get_settings(), "db_searches_per_minute", 2)
    monkeypatch.setattr(get_settings(), "structure_databases", ["cod"])
    SDB.reset()
    assert search(client, alice, database="cod", kind="formula", value="CeO2").status_code == 200
    assert search(client, alice, database="cod", kind="formula", value="CeO2").status_code == 200   # cached: free
    assert search(client, alice, database="cod", kind="formula", value="SiO2").status_code == 200
    r = search(client, alice, database="cod", kind="formula", value="TiO2")
    assert r.status_code == 429 and "a minute" in r.json()["detail"]
    assert search(client, login("bob@example.org"), database="cod", kind="formula", value="TiO2").status_code == 200
    r = search(client, alice, database="optimade", provider=OPT, kind="formula", value="Si")
    assert r.status_code == 403 and "not offered" in r.json()["detail"]
    dbs = {d["id"]: d for d in client.get("/api/dft/databases", headers=alice).json()["databases"]}
    assert dbs["cod"]["available"] and not dbs["optimade"]["available"] and not dbs["mp"]["enabled"]


def test_keys_after_the_secret_key_changed(services, client, alice, login, monkeypatch):
    pid = project(client, alice)
    assert client.put(f"/api/dft/projects/{pid}/mp_key", headers=alice, json={"key": GOOD_KEY}).status_code == 200
    from prayoga_server.config import get_settings
    monkeypatch.setattr(get_settings(), "secret_key", "another-secret-that-is-at-least-32-bytes")
    alice = login("alice@example.org")                    # dev logins are signed with the secret key too
    got = client.get(f"/api/dft/databases?project_id={pid}", headers=alice).json()
    assert got["project_key"] == {**got["project_key"], "stored": True, "readable": False}
    assert not {d["id"]: d for d in got["databases"]}["mp"]["available"]
    assert client.delete(f"/api/dft/projects/{pid}/mp_key", headers=alice).json()["removed"]


def test_element_names_and_provider_errors(services, client, alice):
    r = search(client, alice, database="optimade", provider=OPT, kind="elements", value="Sulphur")
    assert r.status_code == 200 and services.calls[-1][2]["filter"] == 'elements HAS ALL "S" AND nelements=1'
    search(client, alice, database="optimade", provider=OPT, kind="elements", value="molybdenum, s", only=False)
    assert services.calls[-1][2]["filter"] == 'elements HAS ALL "Mo","S"'
    r = search(client, alice, database="optimade", provider=OPT, kind="elements", value="Kryptonite")
    assert r.status_code == 422 and "names" in r.json()["detail"]
    r = search(client, alice, database="optimade", provider="Broken", kind="elements", value="S")
    assert r.status_code == 502
    assert r.json()["detail"] == ("Broken has a problem on its side (500: current transaction is aborted, commands "
                                  "ignored until end of transaction block): try again later, or another provider.")


def test_a_real_2d_entry(services, client, alice):
    """A Materials Cloud MC2D entry as the service sends it: a 2D layer (dimension_types [1, 1, 0]) with its vacuum."""
    rows = search(client, alice, database="optimade", provider="MC2D", kind="formula", value="MoS2").json()["results"]
    assert rows[0]["usable"] and rows[0]["detail"] == "2D periodic" and rows[0]["spacegroup"] == "P-3m1 (164)"     # 1T-MoS2
    f = client.post("/api/dft/databases/fetch", headers=alice,
                    json={"database": "optimade", "provider": "MC2D", "id": rows[0]["id"]}).json()
    r = client.post("/api/dft/structure/read", headers=alice, json={"text": f["text"], "filename": f["filename"],
                                                                     "source": f["source"]["label"]})
    assert r.status_code == 200, r.text
    info = r.json()["info"]
    assert info["dimensionality"] == "2D" and info["vacuum_axes"] == [2] and info["atoms"]["used"] == 3
    assert info["path_labels"][0] == "G" and "K" in info["path_labels"] and info["kmesh"][2] == 1
