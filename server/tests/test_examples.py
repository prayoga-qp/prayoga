# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Illustrative projects (examples/skfitter/<id>/): the examples are complete and consistent, the API lists them,
shows one with its guide and opens it as a project of the user's own (files copied, set-up filled in; opening it again
returns that project; expired files are put back); illustrative projects do not count against the project limit.
PRAYOGA_SLOW_EXAMPLES=1 also runs every example end to end through the web jobs (several minutes each)."""
import os
import re

import pytest

IDS = ["graphene-basic", "graphene-soc", "graphene-rashba", "hbn-valley", "graphene-on-hbn", "platinum-soc", "platinum-soc-qe",
       "iron-magnetic", "iron-soc-qe", "cerium-f", "ceria-f", "mos2-TMDC-2D", "MnTe-altermagnet", "EuMnBi"]


def base_limits():
    from prayoga_server.entitlements import builtin_plan_values, effective_limits
    return effective_limits(builtin_plan_values("base"))


def advanced_limits():
    from prayoga_server.entitlements import builtin_plan_values, effective_limits
    return effective_limits(builtin_plan_values("advanced"))


def presets_by_family(ex):
    """{family: [calculations]} that the example continues with in Properties (properties_continue)."""
    out = {}
    for c in (ex.get("properties_continue") or {}).get("calculations", []):
        out.setdefault(c["calculator"].split(".")[0], []).append(c)
    return out


@pytest.mark.parametrize("example_id", IDS)
def test_example_is_complete(env, example_id):
    import skfitter.workflow as J
    from prayoga_server import examples as EX
    from prayoga_server.entitlements import at_most
    from prayoga_server.products.skfitter import check_fit_options, normalize_cfg
    ex = EX.get_example(example_id)
    assert ex is not None
    for role, path in EX.file_paths(ex).items():
        assert role in J.PROJECT_FILES[ex["code"]] and os.path.isfile(path), (role, path)
    assert set(J.REQUIRED_FILES[ex["code"]]) <= set(ex["files"])
    assert EX.public(ex, with_guide=True)["guide"].startswith("# ")
    assert set(ex["cfg"]["orbital_config"]) and normalize_cfg(ex["cfg"], list(ex["cfg"]["orbital_config"]))
    check_fit_options(ex.get("opts") or {}, base_limits())                 # the fit runs on the Base plan
    assert "properties" not in ex                                         # step 4's property boxes retired (M3f)
    cont = ex["properties_continue"]                                      # what it continues with in Properties
    assert cont["what"] and cont["calculations"]
    from prayoga_tb.modifiers import check_modifier
    for m in cont.get("modifiers") or []:                                # model changes offered first: valid
        check_modifier(m)
    from prayoga_server.products.properties import check_calculations
    for family, calcs in presets_by_family(ex).items():                   # valid; within the Advanced plan's limits
        checked = check_calculations(family, {"model_file": "x", "calculations": calcs}, advanced_limits())
        if family == "electronic":
            check_calculations(family, {"model_file": "x", "calculations": calcs}, base_limits())
        for c in checked["calculations"]:
            mesh = c["inputs"].get("mesh")
            if isinstance(mesh, list):
                at_most(advanced_limits(), "properties.max_kpoints", int(__import__("numpy").prod(mesh)))
    assert set(ex.get("steps") or {}) <= {"dft", "setup", "result", "properties"}
    assert "Continue in Properties" in ex["steps"]["properties"]


def test_the_list_and_one_example(client, alice):
    rows = [r for r in client.get("/api/examples", headers=alice).json() if r["product"] == "skfitter"]
    assert [r["id"] for r in rows] == IDS
    assert rows[7]["name"] == "Iron-Magnetic" and rows[7]["material"] == "Iron (Fe) - BCC"
    assert "AHC" in rows[7]["speciality"] and all(r["project_id"] is None for r in rows)
    assert rows[8]["id"] == "iron-soc-qe" and rows[8]["name"] == "Iron-SOC-QE"
    one = client.get("/api/examples/platinum-soc", headers=alice).json()
    assert one["guide"].startswith("# Platinum-SOC") and one["files"] == ["KPOINTS", "vasprun.xml"]
    assert "_dir" not in one
    assert client.get("/api/examples/nope", headers=alice).status_code == 404
    gz = client.get("/api/examples/MnTe-altermagnet", headers=alice).json()     # kept gzipped, shown unpacked
    assert gz["files"] == ["KPOINTS", "vasprun.xml"]


def test_a_gzipped_file_is_given_unpacked(client, alice):
    import gzip
    from prayoga_server import examples as EX
    p = client.post("/api/examples/MnTe-altermagnet/open", headers=alice).json()
    fid = p["settings"]["skfitter"]["files"]["vasprun"]
    f = next(f for f in client.get(f"/api/projects/{p['id']}", headers=alice).json()["files"] if f["id"] == fid)
    with gzip.open(EX.file_paths(EX.get_example("MnTe-altermagnet"))["vasprun"], "rb") as fh:
        raw = fh.read()
    assert f["name"] == "vasprun.xml" and f["size"] == len(raw)
    body = client.get(f"/api/files/{fid}/download", headers=alice)
    assert body.status_code == 200 and body.content == raw


def test_open_an_example(client, alice):
    before = client.get("/api/me", headers=alice).json()["usage"]["projects"]
    p = client.post("/api/examples/hbn-valley/open", headers=alice).json()
    assert p["name"] == "hBN-Valley" and p["settings"]["example"] == "hbn-valley"
    mem = p["settings"]["skfitter"]
    assert mem["code"] == "espresso" and mem["seed"] == "hbn" and mem["start_set"] == "harrison"
    assert mem["cfg"]["model_states_only"] is True and mem["props_continue"].startswith("the Berry curvature map")
    assert "props_example" not in mem
    detail = client.get(f"/api/projects/{p['id']}", headers=alice).json()
    names = {f["id"]: f["name"] for f in detail["files"]}
    assert {names[fid] for fid in mem["files"].values()} == {"qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up"}
    assert all(f["status"] == "ready" and f["kind"] == "input" for f in detail["files"])
    # the same project again, not a second copy; it does not count as one of the plan's projects
    assert client.post("/api/examples/hbn-valley/open", headers=alice).json()["id"] == p["id"]
    assert client.get("/api/me", headers=alice).json()["usage"]["projects"] == before
    assert next(r for r in client.get("/api/examples", headers=alice).json() if r["id"] == "hbn-valley")["project_id"] == p["id"]
    # an expired (deleted) input file is put back, and the steps start again from the DFT data
    fid = mem["files"]["qe_xml"]
    assert client.delete(f"/api/files/{fid}", headers=alice).status_code in (200, 204)
    again = client.post("/api/examples/hbn-valley/open", headers=alice).json()
    assert again["id"] == p["id"] and again["settings"]["skfitter"]["files"]["qe_xml"] != fid
    assert "dft_job" not in again["settings"]["skfitter"]


def test_examples_need_the_program(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"skfitter.enabled": False}})
    r = client.post("/api/examples/graphene-basic/open", headers=alice)
    assert r.status_code == 403 and r.json()["limit"] == "skfitter.enabled"


# -- end to end: every example through the web jobs, as a user clicks through it ------------------------------------
def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


def run_example(client, h, example_id, properties=True, change=None):
    """Steps 1-3 with the set-up of the example (the web's table: parameter set + the example's fixed values), then
    step 4's "Continue in Properties" with the example's calculations. ``change(mem)`` edits the set-up first (a
    GUIDE's "Try next" variant)."""
    from prayoga_server import examples as EX
    ex = EX.get_example(example_id)
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    if change:
        change(mem)
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": mem["cfg"]}
    model = submit(client, h, p["id"], "skfitter.model", ref)
    assert model["status"] == "succeeded", model
    res = model["result"]
    initial, bounds = dict(res["initial"]), {k: list(v) for k, v in res["bounds"].items()}
    if mem.get("start_set", "default") != "default":
        sv = client.post("/api/skfitter/startvalues", headers=h, json={"model_job_id": model["id"], "set_id": mem["start_set"]}).json()
        initial, bounds = dict(sv["initial"]), {k: list(v) for k, v in sv["bounds"].items()}
    for k, (v, lo, hi) in (mem.get("overrides") or {}).items():
        assert k in initial, k
        initial[k], bounds[k] = v, [lo, hi]
    fit = submit(client, h, p["id"], "skfitter.fit", dict(ref, opts=mem.get("opts") or {}, initial=initial, bounds=bounds,
                                                          seed=mem["seed"]))
    assert fit["status"] == "succeeded", fit
    out = {"rmse_meV": fit["result"]["rmse_meV"], "report": fit["result"]["report"], "params": fit["result"]["params"],
           "report_extra": fit["result"]["report_extra"], "engine": fit["result"]["engine"],
           "bands": {k: fit["result"][k] for k in ("x", "ticks", "tick_labels", "e_dft", "e_tb")}}
    if properties:
        out["items"] = continue_in_properties(client, h, example_id, fit["id"])
    return out


def continue_in_properties(client, h, example_id, fit_job):
    """Step 4's "Continue in Properties": a Properties project of the fit with the example's calculations, run."""
    from prayoga_server import examples as EX
    ex = EX.get_example(example_id)
    p = client.post("/api/properties/continue", headers=h, json={"fit_job": fit_job}).json()
    assert p["product"] == "properties" and p["settings"]["continued_from"] == example_id, p
    mem = p["settings"]["properties"]
    assert mem["preset"]["calculations"] == [{"inputs": {}, **c} for c in ex["properties_continue"]["calculations"]]
    model = client.get(f"/api/jobs/{mem['model_job']}", headers=h).json()
    if ex["properties_continue"].get("modifiers"):          # the changes the project offers first ("Apply these changes")
        assert mem["preset"]["modifiers"] == ex["properties_continue"]["modifiers"]
        mod = submit(client, h, p["id"], "properties.modify", {"model_file": model["result"]["model_file"],
                                                                "modifiers": mem["preset"]["modifiers"]})
        assert mod["status"] == "succeeded", mod
        model = {"status": "succeeded", "result": mod["result"]}
    assert mem["calculator"] == \
        ex["properties_continue"]["calculations"][0]["calculator"]
    assert model["status"] == "succeeded", model
    items = {}
    for family, calcs in presets_by_family(ex).items():
        job = submit(client, h, p["id"], f"properties.{family}", {"model_file": model["result"]["model_file"],
                                                                  "calculations": calcs})
        assert job["status"] == "succeeded", job
        items.update({r["calculator"]["id"]: dict(r["summary"]) for r in job["result"]["results"]})
    return items


# -- reference fits (examples/skfitter/<id>/reference_report.json, tools/skfitter_examples/make_references.py) ----------
REFERENCE = "reference_report.json"
WRITE_REFERENCES = bool(os.environ.get("PRAYOGA_WRITE_REFERENCES"))   # read here: the env fixture clears PRAYOGA_*
ERRORS = (("rmse", "all"), ("symmetry_points", "symmetry_points"), ("near_fermi", "near_fermi"),
          ("near_fermi_1eV", "near_fermi_1eV"))


def reference_path(example_id):
    from prayoga_server import examples as EX
    return os.path.join(EX.get_example(example_id)["_dir"], REFERENCE)


def reference(example_id):
    import json
    with open(reference_path(example_id), encoding="utf-8") as f:
        return json.load(f)


def reference_report(example_id, out):
    """What a reference fit records: the errors (meV) of the fit as the web runs it, its size, the SKFitter release."""
    rep, extra = out["report"], out["report_extra"]
    gaps = extra.get("gaps_near_fermi") or {}
    return {
        "example": example_id,
        "skfitter": out["engine"]["version"],
        "made_by": "tools/skfitter_examples/make_references.py run (server/tests/test_examples.py::test_example_end_to_end)",
        "errors_meV": {name: (round(float(rep[key]), 2) if rep.get(key) is not None else None) for name, key in ERRORS},
        "gaps_near_fermi_rms_meV": gaps.get("rms_meV"),
        "n_params": int(extra["n_params"]),
        "at_bounds": len(extra.get("at_bounds") or []),
        "properties": sorted(out.get("items") or {}),
        "levels_eV": symmetry_levels(out["bands"]),
        "edges_eV": band_edges(out["bands"]),
        "params": {k: round(float(v), 6) for k, v in sorted(out["params"].items())},
    }


def band_edges(bands):
    """The highest fitted level at or below E_F and the lowest above it, anywhere on the path, for DFT and the model
    (eV from E_F): the gap of an insulator (cbm - vbm), and how far the model's levels at E_F are from DFT's."""
    import numpy as np
    out = {}
    for who, key in (("dft", "e_dft"), ("tb", "e_tb")):
        e = np.asarray(bands[key], float)
        e = e[np.isfinite(e)]
        lo, hi = e[e <= 0.0], e[e > 0.0]
        vbm = float(lo.max()) if lo.size else None
        cbm = float(hi.min()) if hi.size else None
        out[who] = {"vbm": _level(vbm) if vbm is not None else None, "cbm": _level(cbm) if cbm is not None else None,
                    "gap": _level(cbm - vbm) if vbm is not None and cbm is not None else None}
    return out


def _level(v):
    import math
    return round(float(v), 4) if math.isfinite(float(v)) else None     # None: a DFT state left out of the fit


def symmetry_levels(bands):
    """The fitted bands (eV from E_F) of DFT and of the model at the labelled k-points of the path: {label: {dft, tb}},
    the first point of each label (a label at a jump of the path is the same point twice)."""
    import numpy as np
    x = np.asarray(bands["x"], float)
    e_dft, e_tb = np.asarray(bands["e_dft"], float), np.asarray(bands["e_tb"], float)    # (band, k)
    out = {}
    for t, label in zip(bands["ticks"], bands["tick_labels"] or []):
        for name in str(label).split("|"):
            name = name.strip()
            if name and name not in out:
                i = int(np.argmin(np.abs(x - float(t))))
                out[name] = {"dft": [_level(v) for v in e_dft[:, i]], "tb": [_level(v) for v in e_tb[:, i]]}
    return out


def dumps_reference(data):
    """JSON with one-space indent, lists of numbers on one line."""
    import json
    import re
    text = json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False)
    flat = lambda m: "[" + ", ".join(x.strip() for x in m.group(1).split(",")) + "]"     # noqa: E731
    return re.sub(r"\[\s+([-0-9.eE,\snul]*?)\s+\]", flat, text) + "\n"


def fit_within(value, ref, rel=0.15, abs_meV=5.0):
    """A fit's error (meV) against its reference: at most 15 % or 5 meV above it, whichever is larger - room for the
    small differences of a multi-start fit between machines (BLAS, the order of floating-point sums); a lower error
    always passes."""
    return value <= ref + max(rel * ref, abs_meV)


def gap_within(value, ref, rel=0.15, abs_eV=0.05):
    """The model's gap on the path (eV) against its reference: within 15 % or 50 meV, whichever is larger, either way -
    a model that opens or closes its gap at E_F has changed even when its RMSE has not."""
    return abs(value - ref) <= max(rel * abs(ref), abs_eV)


def expected_rmse(example_id):
    """The largest RMSE (meV) an example's fit may have: its reference's, with fit_within's margin."""
    ref = reference(example_id)["errors_meV"]["rmse"]
    return ref + max(0.15 * ref, 5.0)


@pytest.mark.parametrize("example_id", IDS)
def test_examples_use_the_element_pair_names(env, example_id):
    """E6: no example keeps the old engine's parameter names (``v_dds_0``); make_references.py convert rewrote them."""
    from prayoga_server import examples as EX
    from prayoga_server.products.skfitter import has_legacy
    assert not has_legacy(EX.get_example(example_id).get("overrides") or {})


@pytest.mark.parametrize("example_id", IDS)
def test_every_example_has_a_reference(env, example_id):
    from prayoga_server import examples as EX
    ref = reference(example_id)
    assert ref["example"] == example_id and ref["skfitter"]
    e = ref["errors_meV"]
    assert e["rmse"] > 0 and all(v is None or v >= 0 for v in e.values())
    assert ref["n_params"] > 0
    assert all(ref["edges_eV"][who]["gap"] is not None for who in ("dft", "tb"))
    # the Properties calculations of the reference are the example's
    want = sorted({c["calculator"] for c in (EX.get_example(example_id).get("properties_continue") or {}).get("calculations", [])})
    assert not want or ref["properties"]


def hint_numbers(text):
    """The numbers a step hint quotes, by what they are: ("rmse" | "near_fermi", meV), ("gap", value, dft) in eV,
    ("delta" | "lambda", element, orbital, eV). Gaps first, so their meV are not taken for errors."""
    out = []
    for m in re.finditer(r"gap (?:at K )?(?:is )?(\d+(?:\.\d+)?) (meV|eV) \(DFT (\d+(?:\.\d+)?)(?: eV)?\)", text):
        f = 1e-3 if m.group(2) == "meV" else 1.0
        out.append(("gap", float(m.group(1)) * f, float(m.group(3)) * f))
    text = re.sub(r"gap (?:at K )?(?:is )?\d+(?:\.\d+)? (meV|eV) \(DFT [^)]*\)", "", text)
    text = re.sub(r"\d+(?:\.\d+)? eV gap at E_F", "", text)            # EuMnBi's gap, checked by the slow test
    for m in re.finditer(r"(δ|λ)\((\w+), (\w+)\) near (\d+(?:\.\d+)?) eV", text):
        out.append(("delta" if m.group(1) == "δ" else "lambda", m.group(2), m.group(3), float(m.group(4))))
    for m in re.finditer(r"(\d+(?:\.\d+)?) meV( near E_F| within 0\.5 eV of E_F)?", text):
        out.append(("near_fermi" if m.group(2) else "rmse", float(m.group(1))))
    return out


@pytest.mark.parametrize("example_id", IDS)
def test_step_hints_quote_the_reference(env, example_id):
    """The step-3 hint ("About 19 meV; the gap at K is 4.68 eV (DFT 4.70)") quotes the reference fit: errors within
    15 % or 5 meV, gaps within 15 % or 50 meV (DFT within 10 meV), δ / λ within 15 % - as the slow test compares."""
    from prayoga_server import examples as EX
    ref = reference(example_id)
    hint = (EX.get_example(example_id).get("steps") or {}).get("result", "")
    errors, params = ref["errors_meV"], ref["params"]
    bad = []
    for item in hint_numbers(hint):
        kind = item[0]
        if kind in ("rmse", "near_fermi"):
            if not fit_within(item[1], errors[kind]) or item[1] < errors[kind] - max(0.15 * errors[kind], 5.0):
                bad.append(f"{kind} {item[1]} meV, reference {errors[kind]}")
        elif kind == "gap":
            tb, dft = ref["edges_eV"]["tb"]["gap"], ref["edges_eV"]["dft"]["gap"]
            if not gap_within(item[1], tb) or abs(item[2] - dft) > 0.01:
                bad.append(f"gap {item[1]} (DFT {item[2]}) eV, reference {ref['edges_eV']['tb']['gap']} "
                           f"(DFT {ref['edges_eV']['dft']['gap']})")
        else:
            key = ("delta_spin" if kind == "delta" else "lambda") + f"_{item[1]}_{item[2]}"
            value = params.get(key)
            if value is None or abs(item[3] - value) > 0.15 * abs(value):
                bad.append(f"{key} {item[3]} eV, reference {value}")
    assert not bad, f"{example_id}: {hint!r}\n" + "\n".join(bad)


def test_hint_numbers():
    got = hint_numbers("About 160 meV (about 360 meV near E_F: the model has a 0.61 eV gap at E_F where DFT has none); "
                       "δ(Mn, d) near 6.5 eV, the gap at K is 33 meV (DFT 32), λ(Mo, d) near 0.12 eV.")
    assert ("gap", 0.033, 0.032) in got and ("delta", "Mn", "d", 6.5) in got and ("lambda", "Mo", "d", 0.12) in got
    assert ("rmse", 160.0) in got and ("near_fermi", 360.0) in got and len(got) == 5
    got = hint_numbers("About 200 meV overall and 24 meV within 0.5 eV of E_F.")
    assert got == [("rmse", 200.0), ("near_fermi", 24.0)]


def test_the_reference_margin():
    assert fit_within(10.0, 10.0) and fit_within(14.9, 10.0) and not fit_within(15.1, 10.0)
    assert fit_within(114.9, 100.0) and not fit_within(115.1, 100.0) and fit_within(1.0, 100.0)
    assert gap_within(1.9, 1.888) and gap_within(0.04, 0.0045) and not gap_within(0.06, 0.0045)
    assert gap_within(2.15, 1.888) and not gap_within(2.2, 1.888) and not gap_within(1.6, 1.888)


def run_example_recipe(client, h, example_id, properties=True):
    """The example through its SKFitter recipe (examples/skfitter/<id>/skfitter_recipe.yaml): step 1 as a user does it,
    then Load recipe -> Check (on the project's DFT run) -> Run the recipe (the fit job makes the starting values and
    evaluates the recipe's checks), then "Continue in Properties" with the example's calculations."""
    from prayoga_server import examples as EX
    ex = EX.get_example(example_id)
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    with open(os.path.join(ex["_dir"], "skfitter_recipe.yaml"), encoding="utf-8") as f:
        text = f.read()
    chk = client.post("/api/skfitter/recipes/check", headers=h, json={"dft_job_id": dft["id"], "recipe": text}).json()
    assert chk["ok"], chk["issues"]
    fit = submit(client, h, p["id"], "skfitter.fit", {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"],
                                                      "cfg": {}, "recipe": chk["recipe"], "seed": mem["seed"]})
    assert fit["status"] == "succeeded", fit
    out = {"recipe": fit["result"]["recipe"], "report_data": fit["result"]["report_data"]}
    if properties:
        out["items"] = continue_in_properties(client, h, example_id, fit["id"])
    return out


@pytest.mark.skipif(not os.environ.get("PRAYOGA_SLOW_EXAMPLES"), reason="slow: set PRAYOGA_SLOW_EXAMPLES=1")
@pytest.mark.parametrize("example_id", IDS)
def test_example_end_to_end(client, alice, admin, example_id):
    """Every example through its SKFitter recipe: every check of the recipe passes (the reference fit's errors within
    15 % or 5 meV, the model's gap within 15 % or 50 meV, DFT's gap, the number of parameters) and "Continue in
    Properties" gives the reference's calculations. PRAYOGA_WRITE_REFERENCES=1 writes the reference instead, through
    the set-up form as a user clicks (tools/skfitter_examples/make_references.py run, which then writes the recipes
    again); the form path itself is tested fast in test_skfitter_recipe_server.py."""
    import json
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    if not WRITE_REFERENCES:
        out = run_example_recipe(client, alice, example_id)
        print(example_id, json.dumps(out["report_data"]["errors_meV"]), sorted(out["items"]))
        failed = [c["message"] for c in out["recipe"]["checks"] if not c["passed"]]
        assert out["recipe"]["checks"] and not failed, failed
        assert sorted(out["items"]) == reference(example_id)["properties"]
        return
    out = run_example(client, alice, example_id)
    got = reference_report(example_id, out)
    print(example_id, json.dumps(got["errors_meV"]), got["properties"])
    with open(reference_path(example_id), "w", encoding="utf-8", newline="\n") as f:
        f.write(dumps_reference(got))


@pytest.mark.slow       # long (whole examples): slow.yml, not the fast checks
def test_continue_an_example_in_properties(client, alice, admin):
    """M3f: a fit of the user's copy of an illustrative project continues in Properties with the example's
    calculations; with the example's "Advanced plan" on, the Properties project gets the Advanced resources too (the
    Base plan has no Berry-phase family), and its settings.continued_from cannot be set by the client."""
    client.put("/api/admin/examples/hbn-valley", headers=admin, json={"all_users": True, "advanced": True})
    out = run_example(client, alice, "hbn-valley", properties=False)
    fit_job = next(j["id"] for p in client.get("/api/projects", headers=alice).json() if p["settings"].get("example") == "hbn-valley"
                   for j in client.get(f"/api/projects/{p['id']}", headers=alice).json()["jobs"]
                   if j["kind"] == "skfitter.fit" and j["status"] == "succeeded")
    assert out["rmse_meV"] <= expected_rmse("hbn-valley")
    items = continue_in_properties(client, alice, "hbn-valley", fit_job)
    assert set(items) == {"geometric.berry_curvature", "geometric.wilson", "geometric.chern"}
    pid = next(p["id"] for p in client.get("/api/projects", headers=alice).json() if p["product"] == "properties")
    detail = client.get(f"/api/projects/{pid}", headers=alice).json()
    assert detail.get("advanced_resources") and detail["limits"]["properties.geometric.enabled"]
    assert not client.get("/api/me", headers=alice).json()["limits"]["properties.geometric.enabled"]   # Base plan
    # the client cannot set or drop continued_from
    r = client.patch(f"/api/projects/{pid}", headers=alice, json={"settings": {"properties": {}}})
    assert r.json()["settings"]["continued_from"] == "hbn-valley"
    q = client.post("/api/projects", headers=alice, json={"product": "properties", "name": "x",
                                                          "settings": {"continued_from": "hbn-valley"}}).json()
    assert "continued_from" not in q["settings"]
    # without "Advanced plan" on the example, the geometric family is refused on the Base plan
    client.put("/api/admin/examples/hbn-valley", headers=admin, json={"all_users": True, "advanced": False})
    r = client.post("/api/jobs", headers=alice, json={"kind": "properties.geometric", "project_id": pid, "params": {
        "model_file": "x", "calculations": [{"calculator": "geometric.chern"}]}})
    assert r.status_code == 403 and r.json()["limit"] == "properties.geometric.enabled"


# step 4's ticked boxes before M3f (the example.json "properties" of PR #102), frozen here: the Properties presets that
# replace them must ask for the same calculations with the same settings
OLD_STEP4 = {
    "graphene-on-hbn": {"bc": {"modes": ["path", "wilson", "chern"], "component": "z", "dk": 0.001, "nk": 200, "k3": 0}},
    "hbn-valley": {"bc": {"modes": ["map", "wilson", "chern"], "component": "z", "dk": 0.005, "nk": 120, "k3": 0}},
    "graphene-soc": {"sbc": {"dk": 0.005}, "shc": {"nk": [120, 120, 1], "emin": -4, "emax": 1, "num_efermi": 251,
                                                  "smearing": 0.003, "refine": True}},
    "iron-magnetic": {"ahc": {"component": "z", "nk": [40, 40, 40], "emin": -2, "emax": 2, "num_efermi": 201,
                              "smearing": 0.02, "refine": True, "bands": "all"}},
    "mos2-TMDC-2D": {"shc": {"nk": [40, 40, 10], "emin": -2, "emax": 1, "num_efermi": 151, "smearing": 0.02,
                             "refine": True}},
    "platinum-soc": {"shc": {"nk": [40, 40, 40], "emin": -8, "emax": 5, "num_efermi": 261, "smearing": 0.02,
                             "refine": True}, "sbc": {"dk": 0.01}},
}


@pytest.mark.parametrize("example_id", sorted(OLD_STEP4))
def test_presets_keep_the_old_step4_settings(env, example_id):
    import prayoga_properties as P
    from prayoga_server import examples as EX
    got = {c["calculator"]: P.get(c["calculator"]).check(None, c.get("inputs") or {})
           for c in EX.get_example(example_id)["properties_continue"]["calculations"]}
    for box, f in OLD_STEP4[example_id].items():
        if box == "bc":
            for mode in f["modes"]:
                if mode in ("path", "map"):
                    i = got["geometric.berry_curvature"]
                    assert i["mode"] == mode and i["component"] == f["component"] and i["k3"] == f["k3"]
                    assert i["dk" if mode == "path" else "nk"] == f["dk" if mode == "path" else "nk"]
                elif mode == "wilson":
                    assert got["geometric.wilson"]["k3"] == f["k3"]
                else:
                    assert got["geometric.chern"]["nk"] == f["nk"]
        elif box == "sbc":
            assert got["geometric.spin_berry"]["dk"] == f["dk"]
        else:
            i = got[f"geometric.{box}"]
            assert list(i["mesh"]) == f["nk"] and i["smearing"] == f["smearing"] and i["refine"] == f["refine"]
            assert (i["energies"]["min"], i["energies"]["max"], i["energies"]["n"]) == (f["emin"], f["emax"], f["num_efermi"])
            if box == "ahc":
                assert i["component"] == f["component"] and i["bands"] == f["bands"]
