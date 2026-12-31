# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties illustrative projects (examples/properties/props-<id>/, phase M3g): every example is complete and
consistent (model, calculations within the Advanced plan's limits, tries, counterpart), the API opens it as a project
of the user's own and makes its "try this" projects, and the numbers the guides quote come out. The calculations on
the 3D metals and the large meshes run only with PRAYOGA_SLOW_EXAMPLES=1."""
import os

import numpy as np
import pytest

from conftest import ROOT

IDS = ["props-haldane", "props-kane-mele", "props-graphene-fields", "props-graphene-qah", "props-hbn-valley", "props-graphene-on-hbn",
       "props-graphene-rashba", "props-graphene-soc", "props-mos2-layer", "props-mos2-three-band", "props-iron-ahc", "props-iron-ahc-qe",
       "props-platinum-shc", "props-platinum-shc-qe",
       "props-graphene-basic", "props-ceria-f", "props-cubic-mass"]
SLOW = pytest.mark.skipif(not os.environ.get("PRAYOGA_SLOW_EXAMPLES"), reason="slow: set PRAYOGA_SLOW_EXAMPLES=1")


def advanced_limits():
    from prayoga_server.entitlements import builtin_plan_values, effective_limits
    return effective_limits(builtin_plan_values("advanced"))


def by_family(calcs):
    out = {}
    for c in calcs:
        out.setdefault(c["calculator"].split(".")[0], []).append({"calculator": c["calculator"], "inputs": c["inputs"]})
    return out


def check_memory(mem):
    from prayoga_server.products.properties import check_calculations, check_engine
    import prayoga_properties as P
    for family, calcs in by_family(mem["preset"]["calculations"]).items():
        check_calculations(family, {"model_file": "x", "calculations": calcs}, advanced_limits())
    for cid, engine in (mem.get("engines") or {}).items():
        check_engine(P.get(cid), engine)
    assert mem["calculator"] in mem["inputs"]


@pytest.mark.slow       # long (whole examples): slow.yml, not the fast checks
@pytest.mark.parametrize("example_id", IDS)
def test_example_is_complete(env, example_id):
    from prayoga_server import examples as EX
    ex = EX.get_example(example_id)
    assert ex is not None and ex["product"] == "properties"
    pub = EX.public(ex, with_guide=True)
    assert pub["guide"].startswith("# ") and pub["calculations"] and pub["expect"]
    model, name = EX.properties_model(ex)
    assert name == f"{ex['seed']}_model.json" and model.n_sites >= 1
    check_memory(EX.properties_memory(ex))
    if ex.get("counterpart"):                             # the Materials project it continues, and back
        mat = EX.get_example(ex["counterpart"])
        assert mat is not None and mat["product"] == "skfitter"
        assert EX.properties_counterpart(mat["id"]) == example_id
        assert EX.public(mat)["properties_counterpart"] == example_id
        if "skfitter_recipe" in model.source:              # the recipe chain's model (Graphene-on-hBN)
            assert model.source["skfitter_recipe"] == mat["name"]
        else:
            assert model.source.get("illustrative_project") == mat["id"]    # its own fit (make_models.py)
        mine = {c["calculator"] for c in ex["calculations"]}
        assert {c["calculator"] for c in mat["properties_continue"]["calculations"]} - {"electronic.bands"} <= mine
    assert ex.get("tries")
    for t in ex["tries"]:                                 # every try makes a model and valid calculations
        m, _ = EX.properties_model(ex, t["change"])
        mem = EX.properties_memory(ex, t["change"])
        check_memory(mem)
        assert m is not None and (not t["change"].get("calculator") or mem["calculator"] == t["change"]["calculator"])


def test_the_list_and_open(client, alice, admin):
    rows = [r for r in client.get("/api/examples", headers=alice).json() if r["product"] == "properties"]
    assert [r["id"] for r in rows] == IDS
    hal = client.get("/api/examples/props-haldane", headers=alice).json()
    assert hal["textbook"] == "haldane" and hal["files"] == [] and len(hal["tries"]) == 5
    hbn = client.get("/api/examples/props-hbn-valley", headers=alice).json()
    assert hbn["counterpart"] == "hbn-valley" and hbn["files"] == ["hbn_model.json"]
    assert client.get("/api/examples/hbn-valley", headers=alice).json()["properties_counterpart"] == "props-hbn-valley"
    before = client.get("/api/me", headers=alice).json()["usage"]["projects"]
    p = client.post("/api/examples/props-haldane/open", headers=alice).json()
    assert p["product"] == "properties" and p["settings"]["example"] == "props-haldane"
    mem = p["settings"]["properties"]
    assert mem["calculator"] == "electronic.bands" and mem["preset"]["kind"] == "example"
    assert mem["summary"]["orbitals_per_cell"] == 2 and mem["source"]["example"] == "props-haldane"
    files = {f["id"]: f["name"] for f in client.get(f"/api/projects/{p['id']}", headers=alice).json()["files"]}
    assert files[mem["model_file"]] == "haldane_model.json"
    assert client.post("/api/examples/props-haldane/open", headers=alice).json()["id"] == p["id"]
    assert client.get("/api/me", headers=alice).json()["usage"]["projects"] == before      # examples do not count
    # the Base plan has no Berry-phase family: the example's "Advanced plan" resources cover it and its tries
    client.put("/api/admin/examples/props-haldane", headers=admin, json={"all_users": True, "advanced": True})
    j = client.post("/api/jobs", headers=alice, json={"kind": "properties.geometric", "project_id": p["id"], "params": {
        "model_file": mem["model_file"], "calculations": [{"calculator": "geometric.chern", "inputs": {"nk": 30}}]}}).json()
    assert j["status"] == "succeeded", j
    assert j["result"]["results"][0]["data"]["occupied"]["C"] == pytest.approx(-1.0, abs=1e-6)
    t = client.post("/api/examples/props-haldane/try/phi-minus", headers=alice).json()
    assert t["settings"]["continued_from"] == "props-haldane" and "example" not in t["settings"]
    tm = t["settings"]["properties"]
    assert tm["from_example"]["try"] == "phi-minus" and tm["calculator"] == "geometric.chern"
    j = client.post("/api/jobs", headers=alice, json={"kind": "properties.geometric", "project_id": t["id"], "params": {
        "model_file": tm["model_file"], "calculations": [{"calculator": "geometric.chern", "inputs": {"nk": 30}}]}}).json()
    assert j["status"] == "succeeded", j
    assert j["result"]["results"][0]["data"]["occupied"]["C"] == pytest.approx(1.0, abs=1e-6)
    assert client.post("/api/examples/props-haldane/try/nope", headers=alice).status_code == 404
    # a fitted model is copied in as it is shipped
    q = client.post("/api/examples/props-hbn-valley/open", headers=alice).json()
    assert q["settings"]["properties"]["preset"]["calculations"][0]["inputs"] == {"mode": "map", "nk": 120}


def test_textbook_model_source(client, alice, project_props):
    cat = client.get("/api/properties/textbook", headers=alice).json()
    assert set(cat) == {"haldane", "kane_mele", "graphene", "mos2_three_band", "cubic_s"}
    assert cat["haldane"]["params"]["phi_deg"]["default"] == 90.0
    j = client.post("/api/jobs", headers=alice, json={"kind": "properties.model", "project_id": project_props, "params": {
        "textbook": {"name": "kane_mele", "params": {"lam_v": 0.1}}}}).json()
    assert j["status"] == "succeeded", j
    assert j["result"]["summary"]["orbitals_per_cell"] == 4 and j["result"]["textbook"]["params"]["lam_v"] == 0.1
    for bad, text in (({"name": "nope"}, "Unknown textbook model"), ({"name": "haldane", "params": {"M": "x"}}, "a number"),
                      ({"name": "cubic_s", "params": {"t": -1}}, "between"), ({"name": "haldane", "params": {"q": 1}}, "unknown")):
        r = client.post("/api/jobs", headers=alice, json={"kind": "properties.model", "project_id": project_props,
                                                          "params": {"textbook": bad}})
        assert r.status_code == 422 and text in r.text, r.text


@pytest.fixture
def project_props(client, alice):
    return client.post("/api/projects", headers=alice, json={"product": "properties", "name": "tb"}).json()["id"]


# -- the numbers of the guides -----------------------------------------------------------------------------------
def run(example_id, calc, try_id=None, **override):
    """The example's (or one try's) calculation ``calc`` on its model, with the inputs it sets (and ``override``)."""
    import prayoga_properties as P
    from prayoga_server import examples as EX
    ex = EX.get_example(example_id)
    change = next(t["change"] for t in ex["tries"] if t["id"] == try_id) if try_id else {}
    model, _ = EX.properties_model(ex, change)
    mem = EX.properties_memory(ex, change)
    return P.run(model, calc, {**mem["inputs"].get(calc, {}), **override},
                 engine=(mem.get("engines") or {}).get(calc, "native"))


def chern(r):
    return r["data"]["occupied"]["C"], r["data"]["occupied"]["C_K"], r["data"]["occupied"]["C_Kp"]


def sheet(r, e=0.0):
    from prayoga_server.products.properties import _P
    i = int(np.argmin(np.abs(np.array(r["data"]["efermi"]) - e)))
    s = next(x for x in r["views"][0]["series"] if isinstance(x, dict) and x.get("axis") == 2)
    return s["values"][i]


def test_haldane_and_its_phase_diagram(env):
    C, K, Kp = chern(run("props-haldane", "geometric.chern"))
    assert C == pytest.approx(-1, abs=1e-6) and K == pytest.approx(-0.5, abs=0.01) and Kp == pytest.approx(-0.5, abs=0.01)
    assert sheet(run("props-haldane", "geometric.ahc", mesh=[60, 60, 1])) == pytest.approx(1.0, abs=0.01)
    assert chern(run("props-haldane", "geometric.chern", "phi-minus"))[0] == pytest.approx(1, abs=1e-6)
    assert chern(run("props-haldane", "geometric.chern", "mass-small"))[0] == pytest.approx(-1, abs=1e-6)
    assert chern(run("props-haldane", "geometric.chern", "mass-large"))[0] == pytest.approx(0, abs=1e-6)
    r = run("props-haldane", "geometric.chern", "mass-critical")
    assert "not defined" in dict(r["summary"])["Chern number C, occupied bands"]
    C, K, Kp = chern(run("props-haldane", "geometric.chern", "phi-zero"))
    assert C == pytest.approx(0, abs=1e-6) and K == pytest.approx(-Kp, abs=1e-6) and abs(K) > 0.4


def test_kane_mele(env):
    def shc0(try_id=None):
        r = run("props-kane-mele", "geometric.shc", try_id, energies={"min": 0, "max": 0, "n": 1})
        from prayoga_properties.services.units import E2_OVER_H, sheet_factor
        from prayoga_server import examples as EX
        m, _ = EX.properties_model(EX.get_example("props-kane-mele"),
                                   next((t["change"] for t in EX.get_example("props-kane-mele")["tries"] if t["id"] == try_id), {}))
        return r["data"]["sigma"][0] * sheet_factor(m) * 1e-8 / E2_OVER_H
    assert shc0() == pytest.approx(-1.0, abs=0.01)
    assert shc0("lamv-02") == pytest.approx(-1.0, abs=0.01)
    assert shc0("lamv-04") == pytest.approx(0.0, abs=0.01)
    assert chern(run("props-kane-mele", "geometric.chern"))[0] == pytest.approx(0, abs=1e-6)


def test_graphene_with_fields(env):
    C, K, Kp = chern(run("props-graphene-fields", "geometric.chern"))
    assert C == pytest.approx(0, abs=1e-6) and K == pytest.approx(-0.485, abs=0.005) and Kp == pytest.approx(0.485, abs=0.005)
    assert chern(run("props-graphene-fields", "geometric.chern", "mass-1"))[1] == pytest.approx(-0.427, abs=0.005)
    assert chern(run("props-graphene-fields", "geometric.chern", "one-site"))[1] == pytest.approx(K, abs=1e-6)
    assert abs(sheet(run("props-graphene-fields", "geometric.ahc", mesh=[60, 60, 1]))) < 1e-6
    r = run("props-graphene-fields", "electronic.bands", "zeeman")
    assert [m["kind"] for m in r["model"]["modifiers"]] == ["spinful", "zeeman"]      # spinful added for the spin term


def test_graphene_quantum_anomalous_hall(env):
    C, K, Kp = chern(run("props-graphene-qah", "geometric.chern"))
    assert C == pytest.approx(2, abs=1e-6) and K == pytest.approx(1, abs=0.01) and Kp == pytest.approx(1, abs=0.01)
    r = run("props-graphene-qah", "geometric.ahc", energies={"min": -0.05, "max": 0.05, "n": 3})
    assert all(sheet(r, e) == pytest.approx(-2.0, abs=0.01) for e in (-0.05, 0.0, 0.05))
    assert chern(run("props-graphene-qah", "geometric.chern", "reverse"))[0] == pytest.approx(-2, abs=1e-6)
    # exchange in the plane: the 3rd and 4th bands touch (gap < 1e-11 eV near K'), so the Chern number of the occupied
    # bands is not defined; the plaquettes at the touching carry flux ±π, whose sign rounding decides (C came out 0, 1
    # or 2 with the mesh and the summation order). The calculator says so; no number is asserted.
    r = run("props-graphene-qah", "geometric.chern", "inplane")
    assert any("close to ±π" in n for n in r["notes"])
    r = run("props-graphene-qah", "geometric.ahc", "norashba", energies={"min": 0, "max": 0, "n": 1})
    assert abs(r["data"]["sigma"][0]) < 1e-8


@pytest.mark.slow       # long (whole examples): slow.yml, not the fast checks
def test_graphene_rashba_fit(env):
    """The fit of Graphene-Rashba with proximity-sized Rashba and exchange: C = 2, σ_xy = −2 e²/h; the field's own
    λ_R (11 μeV) leaves no visible gap."""
    C, K, Kp = chern(run("props-graphene-rashba", "geometric.chern"))
    assert C == pytest.approx(2, abs=1e-6) and K == pytest.approx(1, abs=0.01)
    r = run("props-graphene-rashba", "geometric.ahc", energies={"min": -0.05, "max": 0.05, "n": 3})
    assert all(sheet(r, e) == pytest.approx(-2.0, abs=0.01) for e in (-0.05, 0.0, 0.05))
    r = run("props-graphene-rashba", "electronic.edges", "dft-field")
    assert float(dict(r["summary"])["gap"].split()[0]) < 1e-3
    assert chern(run("props-graphene-rashba", "geometric.chern", "reverse"))[0] == pytest.approx(-2, abs=1e-6)


def test_mos2_three_band(env):
    C, K, Kp = chern(run("props-mos2-three-band", "geometric.chern"))
    assert C == pytest.approx(0, abs=1e-6) and K == pytest.approx(-1.08, abs=0.01)
    r = run("props-mos2-three-band", "geometric.ahc", "zeeman")
    E, s = np.array(r["data"]["efermi"]), np.array(r["data"]["sigma"])
    assert abs(s[np.argmin(np.abs(E + 0.6))]) < 1e-6 and -1.2 < s[np.argmin(np.abs(E + 0.85))] < -0.4


def test_cubic_masses(env):
    m = lambda t=None: run("props-cubic-mass", "electronic.masses", t)["data"]["point"]["masses"]   # noqa: E731
    assert m() == pytest.approx([0.4233] * 3, abs=1e-3)
    assert m("t2") == pytest.approx([0.2117] * 3, abs=1e-3)
    assert m("a4") == pytest.approx([0.2381] * 3, abs=1e-3)


def test_hbn_and_graphene_on_hbn(env):
    r = run("props-hbn-valley", "geometric.berry_curvature")
    assert max(r["data"]["total_occupied"]) == pytest.approx(2.0, abs=0.1)
    assert min(r["data"]["total_occupied"]) == pytest.approx(-2.0, abs=0.1)
    C, K, Kp = chern(run("props-hbn-valley", "geometric.chern"))
    assert C == pytest.approx(0, abs=1e-6) and K == pytest.approx(-0.1435, abs=0.002)
    C, K, Kp = chern(run("props-graphene-on-hbn", "geometric.chern"))
    assert C == pytest.approx(0, abs=1e-6) and K == pytest.approx(-0.718, abs=0.01)   # the SKFitter recipe's model
    r = run("props-graphene-on-hbn", "geometric.berry_curvature")
    assert np.max(np.abs(r["data"]["total_occupied"])) == pytest.approx(5.44e4, rel=0.05)


def test_wannierberri_tries(env):
    from prayoga_properties import engines
    if not engines.status()["wannierberri"]["ok"]:
        pytest.skip("needs WannierBerri")
    a = run("props-hbn-valley", "geometric.berry_curvature", "wannierberri")
    b = run("props-hbn-valley", "geometric.berry_curvature", None, nk=60)
    assert a["engine"] == "wannierberri"
    # a non-orthogonal fit: its H(R) for WannierBerri is sampled on a mesh (bands within ~1e-6 eV): Ω to ~1e-4 Å²
    assert np.max(np.abs(np.subtract(a["data"]["omega"], b["data"]["omega"]))) < 1e-3
    assert any("Non-orthogonal model" in n for n in a["notes"])


@SLOW
def test_materials_numbers(env):
    def at(r, e):
        E = np.array(r["data"]["efermi"])
        return np.array(r["data"]["sigma"])[np.argmin(np.abs(E - e))]
    # iron: the values the current code produces after PR #133 (1582feb, 11 Oct: the exchange splitting lowers the
    # spin-up states); the +610 / +630 recorded on 8-9 Oct were produced before it (testing-log issues 34, 36).
    # Sign convention: DFT spin polarization (QE / VASP "magnetization", the spin density) along +z -> sigma_xy < 0
    # (wannier-iron-soc ~ -700 S/cm); Wannier90 tutorial 18 uses -z (starting_magnetization(1) = -1) -> +757 S/cm.
    r = run("props-iron-ahc", "geometric.ahc")
    assert at(r, 0) == pytest.approx(-607.6, rel=0.03)
    r = run("props-platinum-shc", "geometric.shc")
    assert at(r, 0) == pytest.approx(1300, rel=0.05)
    r = run("props-platinum-shc-qe", "geometric.shc")                 # QE -> per-shell fit -> SHC (first principles ~2000)
    assert at(r, 0) == pytest.approx(2110, rel=0.05)
    r = run("props-iron-ahc-qe", "geometric.ahc")                     # QE -> per-shell fit, lambda from the splittings
    assert at(r, 0) == pytest.approx(-629.3, rel=0.05)
    r = run("props-graphene-soc", "geometric.shc")
    E, s = np.array(r["data"]["efermi"]), np.array(r["data"]["sigma"])
    assert abs(E[np.argmax(np.abs(s))] + 3.14) < 0.1 and np.max(np.abs(s)) == pytest.approx(60, rel=0.1)
    r = run("props-mos2-layer", "geometric.shc")
    assert abs(at(r, 0)) < 1.0                                    # zero in the gap


def _all_tries():
    import json
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "examples",
                        "properties")
    out = []
    for ex_id in IDS:
        with open(os.path.join(root, ex_id, "example.json"), encoding="utf-8") as fh:
            out += [(ex_id, t["id"]) for t in json.load(fh)["tries"]]
    return out


@SLOW
@pytest.mark.parametrize("example_id,try_id", _all_tries())
def test_every_try_runs(env, example_id, try_id):
    """Each "try this" project's first calculation runs on its model, with no error."""
    from prayoga_server import examples as EX
    ex = EX.get_example(example_id)
    mem = EX.properties_memory(ex, next(t["change"] for t in ex["tries"] if t["id"] == try_id))
    r = run(example_id, mem["calculator"], try_id)
    assert r["calculator"]["id"] == mem["calculator"] and r["views"], r["warnings"]


def test_iron_ahc_sign_convention(env):
    """The sign of iron's anomalous Hall conductivity (testing-log issues 34, 36). Convention: QE spin polarization
    (reported as "magnetization": the spin density, not the physical moment) along +z -> sigma_xy ~ -700 S/cm.
    Wannier90 tutorial 18 uses -z (starting_magnetization(1) = -1) -> +757 S/cm, and that tutorial's Wannier model
    gives sigma_xy > 0 in PRAYOGA. Checked here: the Slater-Koster fit (props-iron-ahc) and the first-principles Wannier
    model wannier-iron-soc (QE spin-orbit run, spin polarization along +z) both have their spin majority along +z and
    give sigma_xy < 0, natively and in WannierBerri. Yao et al.'s 751 S/cm is a size only. Coarse meshes: signs only."""
    import gzip
    import json
    import prayoga_properties as P
    from prayoga_properties import engines
    from prayoga_properties.services.bloch import Kernel
    from prayoga_tb.model import TBModel
    from prayoga_server import examples as EX
    with gzip.open(os.path.join(ROOT, "examples", "wannier", "wannier-iron-soc", "wannier", "fe_soc_model.json.gz"),
                   "rt", encoding="utf-8") as fh:
        wannier = TBModel.from_dict(json.load(fh))
    sk, _ = EX.properties_model(EX.get_example("props-iron-ahc"))
    inputs = {"mesh": [12, 12, 12], "energies": {"min": -0.2, "max": 0.2, "n": 3}, "refine": False}
    for model in (sk, wannier):
        K = Kernel(model)
        f = np.arange(4) / 4
        k = np.array(np.meshgrid(f, f, f, indexing="ij")).reshape(3, -1).T @ (
            2 * np.pi * np.linalg.inv(np.asarray(model.lattice, float)).T)
        w, U = np.linalg.eigh(K.H(k))
        sz = np.real(np.einsum("kab,kac,kcb->kb", U.conj(), K.spin(k, "z"), U))
        assert sz[w < 0].mean() > 0.2                                   # spin majority along +z
        assert np.array(P.run(model, "geometric.ahc", inputs)["data"]["sigma"])[1] < -300
    if engines.status()["wannierberri"]["ok"]:
        assert np.array(P.run(wannier, "geometric.ahc", inputs, engine="wannierberri")["data"]["sigma"])[1] < -300


@SLOW
def test_example_recipes_run_and_pass_their_checks():
    """The illustrative projects' recipes that carry checks (properties_recipe.yaml) run through the library and
    every check passes: the Properties projects' and wannier-iron-soc's (the paper's Fig. 3 / issue 37: native
    60^3 refined AHC, validation -750 +- 10 S/cm; WannierBerri tb 40^3 at kT = 0, regression)."""
    from prayoga_properties import recipe as R
    paths = [os.path.join(ROOT, "examples", group, d, "properties_recipe.yaml")
             for group in ("properties", "wannier") for d in sorted(os.listdir(os.path.join(ROOT, "examples", group)))]
    ran = 0
    for path in paths:
        d = os.path.basename(os.path.dirname(path))
        if not os.path.isfile(path):
            continue
        rec = R.load_recipe(path)
        if not any(c.get("check") for c in rec["calculations"]):
            continue
        rec["calculations"] = [c for c in rec["calculations"] if c.get("check")]   # only the checked calculations
        out = R.run_recipe(rec, base_dir=os.path.dirname(path))
        assert out["checks"] and all(c["passed"] for c in out["checks"]), (d, out["checks"])
        assert not out["warnings"], (d, out["warnings"])
        ran += 1
    assert ran == 7                        # + props-graphene-on-hbn (the recipe chain's Chern numbers)
