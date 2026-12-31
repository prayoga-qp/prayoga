# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SKFitter recipe (prayoga_sk.recipe, prayoga-skfitter-recipe): skfitter.toml's key names (PRAYOGA's copy of
SKFitter's maps, compared with the installed SKFitter), unknown keys refused by name, defaults written out, the set-up
it gives SKFitter equal to the web form's for every illustrative project, skfitter.toml import, checks (one-sided max
for validation), hashes, and one real run (graphene-basic, ~20 s) that reproduces the project's reference fit."""
import json
import os
import shutil

import pytest

import _paths
from prayoga_sk import recipe as R

ROOT = _paths.ROOT
EXAMPLES = os.path.join(ROOT, "examples", "skfitter")

GOOD = {
    "format": "prayoga-skfitter-recipe", "version": 1, "name": "hBN pz",
    "source": {"code": "espresso", "files": {"xml": "qe_bands.xml"}},
    "model": {"orbitals": {"B": ["pz"], "N": ["pz"]}, "bands_below": 1, "bands_above": 1},
}


def _issues(rec, **kw):
    return [(i.level, i.where, i.message) for i in R.check_recipe(rec, **kw)]


def test_key_maps_are_skfitters():
    """PRAYOGA's copy of skfitter.toml's [model] / [fit] keys and defaults is the installed SKFitter's."""
    cli = pytest.importorskip("skfitter.cli")
    assert R.MODEL_KEYS == cli.MODEL_KEYS and R.FIT_KEYS == cli.FIT_KEYS
    assert {R.MODEL_KEYS[k]: v for k, v in R.MODEL_DEFAULTS.items()} == cli.MODEL_DEFAULTS
    assert set(R.MODEL_ORDER) == set(R.MODEL_KEYS) - {"neighbors"}


def test_defaults_written_out_and_aliases():
    norm = R.normalize(dict(GOOD, model={**GOOD["model"], "neighbors": 2}))
    assert list(norm) == ["format", "version", "name", "seed", "source", "model", "fit", "start", "checks"]
    assert norm["model"]["neighbours"] == 2 and "neighbors" not in norm["model"]
    assert norm["model"]["hopping"] == "decay" and norm["model"]["eta"] == 2.5 and norm["model"]["electrons"] is None
    assert norm["fit"] == {"method": "ls", "starts": 8, "refine_max_nfev": 300, "seed": 0}
    assert norm["start"] == {"set": "harrison"} and norm["seed"] == "hBN_pz"
    assert R.normalize(norm) == norm                                          # written out in full: a fixed point


@pytest.mark.parametrize("where, patch", [
    ("colour", {"colour": "blue"}),
    ("source.dir", {"source": {**GOOD["source"], "dir": "x"}}),
    ("source.files.outcar", {"source": {"code": "espresso", "files": {"xml": "a", "outcar": "b"}}}),
    ("model.orbital", {"model": {**GOOD["model"], "orbital": {"B": ["s"]}}}),
    ("fit.start_set", {"fit": {"start_set": "nist"}}),
    ("fit.speed", {"fit": {"speed": 2}}),
    ("start.overrides", {"start": {"overrides": {}}}),
    ("checks[0].units", {"checks": [{"quantity": "errors_meV.rmse", "value": 1, "abs": 1, "units": "meV",
                                     "source": "x"}]}),
])
def test_unknown_keys_are_refused_by_name(where, patch):
    errs = [i for i in _issues({**GOOD, **patch}) if i[0] == "error"]
    assert any(w == where for _, w, _ in errs), errs
    key = where.split(".")[-1].split("[")[0]
    assert any(key in m for _, _, m in errs)


def test_source_kinds_and_files(tmp_path):
    assert any(w == "source" for lv, w, _ in _issues({**GOOD, "source": {"code": "espresso"}}) if lv == "error")
    both = {**GOOD, "source": {"project": True, "files": {"xml": "a"}}}
    assert any("exactly one" in m for _, _, m in _issues(both))
    proj = R.normalize({**GOOD, "source": {"project": True, "spin": True}})
    assert proj["source"] == {"project": True, "spin": True}
    assert any("no DFT files" in m for _, _, m in _issues({**GOOD, "source": {"project": True}}, project_files={}))
    vasp = {**GOOD, "source": {"code": "vasp", "files": {"vasprun": "vasprun.xml"}}}
    assert any(w == "source.files.kpoints" for _, w, _ in _issues(vasp))
    # files relative to the recipe: missing ones, and a hash that does not match is a warning
    (tmp_path / "qe_bands.xml").write_text("<xml/>")
    rec = {**GOOD, "source": {"code": "espresso", "files": {"xml": "qe_bands.xml", "scf": "qe_scf.out"},
                              "sha256": {"xml": "0" * 64}}}
    got = _issues(rec, base_dir=str(tmp_path))
    assert ("error", "source.files.scf", "file not found: qe_scf.out") in got
    assert any(lv == "warning" and w == "source.sha256.xml" for lv, w, _ in got)
    rec["source"]["sha256"]["xml"] = R.file_sha256(str(tmp_path / "qe_bands.xml"))
    assert not any(w == "source.sha256.xml" for _, w, _ in _issues(rec, base_dir=str(tmp_path)))


def test_checks_max_only_for_validation_and_known_quantities():
    ok = {**GOOD, "checks": [{"quantity": "errors_meV.rmse", "max": 150, "kind": "validation", "source": "paper"},
                             {"quantity": "edges_eV.tb.gap", "value": 1.89, "abs": 0.1, "source": "PRAYOGA 1.0"}]}
    assert not [i for i in _issues(ok) if i[0] == "error"]
    bad = {**GOOD, "checks": [{"quantity": "errors_meV.rmse", "max": 150, "kind": "regression", "source": "x"},
                              {"quantity": "errors_meV.rmse", "max": 150, "value": 1, "abs": 1, "kind": "validation",
                               "source": "x"},
                              {"quantity": "sigma", "value": 1, "abs": 1, "source": "x"},
                              {"quantity": "errors_meV.rmse", "value": 1, "abs": 1, "kind": "symmetry"}]}
    errs = [(w, m) for lv, w, m in _issues(bad) if lv == "error"]
    assert ("checks[0].kind", "max (one-sided) is for validation checks; a regression check gives value +- abs / rel") \
        in errs
    assert any(w == "checks[1]" and "one-sided" in m for w, m in errs)
    assert any(w == "checks[2].quantity" and "not a fit quantity" in m for w, m in errs)
    assert any(w == "checks[3].kind" for w, _ in errs)
    from prayoga_core.checks import evaluate_check
    data = {"data": {"errors_meV": {"rmse": 120.0}, "edges_eV": {"tb": {"gap": 1.9}}}}
    norm = R.normalize(ok)
    assert [evaluate_check(c, data)["passed"] for c in norm["checks"]] == [True, True]
    assert not evaluate_check(norm["checks"][0], {"data": {"errors_meV": {"rmse": 151.0}}})["passed"]
    assert "at most 150" in evaluate_check(norm["checks"][0], data)["message"]


def test_engine_setup_uses_skfitters_names_and_rules():
    rec = {**GOOD, "model": {**GOOD["model"], "soc": True, "overlap": True, "hopping": "shell"},
           "fit": {"starts": 4, "fermi_weight": 10, "fermi_window": 1.5},
           "source": {"code": "espresso", "files": {"xml": "x"}, "extra": {"xml": "y", "weight": 2}}}
    cfg, opts = R.engine_setup(R.normalize(rec), ["B", "N"])
    assert cfg["orbital_config"] == {"B": ["pz"], "N": ["pz"]} and cfg["include_soc"] and cfg["non_orthogonal"]
    assert cfg["hopping_mode"] == "shell" and cfg["n_neighbors"] == 3
    assert cfg["extra_kpoints"] == {"weight": 2.0, "holdout": 0.0, "seed": 0}
    assert opts["n_starts"] == 4 and opts["add_weight_at_fermi_bands"] and opts["fermi_window"] == 1.5
    assert not opts["add_weight_at_symmetry_points"]
    with pytest.raises(ValueError, match="orbital_config must list orbitals for every element"):
        R.engine_setup(R.normalize(GOOD), ["B", "N", "C"])
    assert any(w == "model" and "every element" in m for _, w, m in _issues(GOOD, elements=["B", "C"]))


def _example(ex_id):
    with open(os.path.join(EXAMPLES, ex_id, "example.json"), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.mark.parametrize("ex_id", sorted(d for d in os.listdir(EXAMPLES) if os.path.isfile(
    os.path.join(EXAMPLES, d, "example.json"))))
def test_recipe_of_a_web_setup_gives_the_same_setup(ex_id):
    """from_setup (export, the illustrative projects' recipes) and back: SKFitter gets exactly the set-up the web
    form gives it (normalize_cfg / fit_options of the example's cfg and opts) and the same starting values."""
    from prayoga_sk import setup as S
    ex = _example(ex_id)
    els = sorted(e for e in ex["cfg"]["orbital_config"] if e not in (ex["cfg"].get("extra_sites") or {}))
    rec = R.from_setup(ex["cfg"], ex["opts"], name=ex["name"], seed=ex["seed"], start_set=ex.get("start_set"),
                       overrides=ex.get("overrides"))
    norm = R.normalize(rec)
    cfg, opts = R.engine_setup(norm, els)
    assert cfg == S.normalize_cfg(ex["cfg"], els)
    assert opts == S.fit_options(ex["opts"])
    assert norm["start"].get("set") == ex.get("start_set", "harrison")
    for k, (v, lo, hi) in (ex.get("overrides") or {}).items():
        assert norm["start"]["initial"][k] == v and norm["start"]["bounds"][k] == [lo, hi]


MNTE_TOML = '''# MnTe
name = "mnte"
output = "out"

[dft]
code = "espresso"
xml = "data/qe_bands.xml.gz"
projwfc = "data/qe_projwfc_up.gz"

[model]
orbitals = { Mn = ["s", "dz2", "d_e1", "d_e2"], Te = ["pz", "pxy"] }
magnetic_orbitals = { Mn = ["dz2", "d_e1", "d_e2"] }
bands_below = 22
neighbours = 5
hopping = "shell"

[fit]
starts = 2
fermi_weight = 10
start_from = "reference/mnte_fit.json"

[fit.bounds]
delta_spin_Mn_dz2 = [3, 12]

[[property]]
type = "ahc"
'''


def test_from_toml():
    rec, notes = R.from_toml(MNTE_TOML)
    assert rec["source"] == {"code": "espresso", "files": {"xml": "data/qe_bands.xml.gz",
                                                           "projwfc": "data/qe_projwfc_up.gz"}}
    assert rec["start"] == {"from": "reference/mnte_fit.json", "bounds": {"delta_spin_Mn_dz2": [3, 12]}}
    assert rec["fit"] == {"starts": 2, "fermi_weight": 10} and rec["model"]["hopping"] == "shell"
    assert any("[[property]]" in n for n in notes)
    norm = R.normalize(rec)
    assert norm["start"]["set"] == "harrison" and norm["fit"]["method"] == "ls"
    web, notes = R.from_toml(MNTE_TOML, keep_dft=False)
    assert web["source"] == {"project": True, "code": "espresso"} and any("[dft] is not used" in n for n in notes)
    with pytest.raises(ValueError, match="unknown table or key 'colour'"):
        R.from_toml('colour = "red"\n' + MNTE_TOML)


def test_start_parameters_embedded_or_by_file(tmp_path):
    fit = {"metrics": {}, "settings": {"hopping_mode": "decay"}, "parameters": {"e_B_pz": 1.0, "e_N_pz": -1.0}}
    (tmp_path / "prev_fit.json").write_text(json.dumps(fit))
    sha = R.parameters_sha256(fit)
    by_file = {**GOOD, "start": {"from": "prev_fit.json", "sha256": sha}}
    assert not [i for i in _issues(by_file, base_dir=str(tmp_path)) if i[0] != "note" and "files" not in i[1]
                and "source" not in i[1]]
    emb = {**GOOD, "start": {"parameters": fit, "sha256": "1" * 64}}
    assert any(lv == "warning" and w == "start.sha256" for lv, w, _ in _issues(emb))
    both = {**GOOD, "start": {"parameters": fit, "from": "prev_fit.json"}}
    assert any("exactly one of parameters" in m for _, _, m in _issues(both))
    rec = R.from_setup({"orbital_config": {"B": ["pz"], "N": ["pz"]}}, {"method": "ls"}, name="x",
                       parameters=fit)
    assert rec["start"]["sha256"] == sha and rec["start"]["parameters"] == fit


def test_command_line_check_and_from_toml(tmp_path, capsys):
    (tmp_path / "skfitter.toml").write_text(MNTE_TOML)
    assert R.main(["from-toml", str(tmp_path / "skfitter.toml")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("format: prayoga-skfitter-recipe") and "neighbours: 5" in out
    (tmp_path / "r.yaml").write_text(out)
    assert R.main(["check", str(tmp_path / "r.yaml")]) == 1          # the toml's data files are not there
    assert "file not found: data/qe_bands.xml.gz" in capsys.readouterr().out


def test_run_reproduces_the_illustrative_projects_reference_fit(tmp_path):
    """graphene-basic (VASP, pz, Harrison start, 8 least-squares starts: ~20 s) through the recipe gives the web's
    reference fit (reference_report.json: the same numbers, made by the web's jobs) and a model Properties reads."""
    from prayoga_sk.run import export_run, run_recipe
    from prayoga_tb.io import load_model, model_file_sha256
    ex = _example("graphene-basic")
    for f in ex["files"].values():
        shutil.copy(os.path.join(EXAMPLES, "graphene-basic", f), tmp_path / f)
    with open(os.path.join(EXAMPLES, "graphene-basic", "reference_report.json"), encoding="utf-8") as fh:
        ref = json.load(fh)
    rec = R.from_setup(ex["cfg"], ex["opts"], name=ex["name"], seed=ex["seed"], start_set=ex.get("start_set"),
                       source={"code": "vasp", "files": {"vasprun": "vasprun.xml", "kpoints": "KPOINTS"}},
                       checks=R.checks_from_report({"errors_meV": ref["errors_meV"]}, "reference_report.json")
                       + [VALIDATION])
    (tmp_path / "skfitter_recipe.yaml").write_text(R.dump_recipe(rec), encoding="utf-8")
    res = run_recipe(str(tmp_path / "skfitter_recipe.yaml"), base_dir=str(tmp_path), out_dir=str(tmp_path / "out"))
    assert res["checks"] and all(c["passed"] for c in res["checks"]), res["checks"]
    e = res["data"]["errors_meV"]
    assert abs(e["rmse"] - ref["errors_meV"]["rmse"]) < 1.0 and res["data"]["n_params"] == ref["n_params"]
    assert res["data"]["edges_eV"]["dft"] == ref["edges_eV"]["dft"]
    model = load_model(res["files"]["model"])
    assert model.source["recipe_sha256"] == res["sha256"] and model_file_sha256(res["files"]["model"]) == \
        res["model_sha256"]
    back = export_run(str(tmp_path / "out"), with_checks=True)
    assert back["start"]["parameters"]["parameters"] == pytest.approx(
        {k: v for k, v in R.read_parameter_file(res["files"]["fit"])["parameters"].items()})
    assert back["start"]["sha256"] == R.parameters_sha256(back["start"]["parameters"])
    assert [c["quantity"] for c in back["checks"]] == ["errors_meV.rmse", "errors_meV.near_fermi_1eV",
                                                        "errors_meV.symmetry_points", "errors_meV.near_fermi"]
    assert dict(back["checks"][3]) == VALIDATION                       # the recipe's validation check, as it was
    assert not [i for i in R.check_recipe(back, base_dir=str(tmp_path / "out")) if i.level == "error"]


VALIDATION = {"quantity": "errors_meV.near_fermi", "max": 50.0, "kind": "validation",
              "source": "what a pz model of graphene should reach near E_F"}


def test_export_keeps_the_recipes_checks():
    """Export (web and command line): a validation check of the recipe stays as it was (NiO's edges_eV.tb.gap 3.793
    +- 0.15 was dropped on the stack, 10 Dec); a regression check gets this fit's number; the usual errors are added
    as regression checks where the recipe had none; a regression check of a number the report lacks is kept."""
    data = {"errors_meV": {"rmse": 158.03, "symmetry_points": 186.77, "near_fermi_1eV": 40.0},
            "edges_eV": {"tb": {"gap": 3.79}, "dft": {"gap": 3.793}}}
    gap = {"quantity": "edges_eV.tb.gap", "value": 3.793, "abs": 0.15, "kind": "validation",
           "source": "DFT run 3 (U Ni 7.6 / O 2p 3.0)"}
    old = [gap, {"quantity": "errors_meV.rmse", "value": 190.0, "abs": 28.5, "kind": "regression", "source": "U 6.2"},
           {"quantity": "edges_eV.dft.gap", "value": 3.0, "abs": 0.1, "kind": "regression", "source": "old"},
           {"quantity": "n_params", "value": 40, "abs": 0.5, "kind": "regression", "source": "old"},
           {"quantity": "errors_meV.symmetry_points", "max": 250.0, "kind": "validation", "source": "limit"}]
    out = R.export_checks(old, data, "this fit")
    assert [(c["quantity"], c["kind"]) for c in out] == [
        ("edges_eV.tb.gap", "validation"), ("errors_meV.rmse", "regression"), ("edges_eV.dft.gap", "regression"),
        ("n_params", "regression"), ("errors_meV.symmetry_points", "validation"),
        ("errors_meV.near_fermi_1eV", "regression"), ("errors_meV.symmetry_points", "regression")]
    assert dict(out[0]) == gap and dict(out[4]) == old[4]                      # validation: untouched
    assert out[1]["value"] == 158.03 and out[1]["source"] == "this fit"         # regression: this fit's number
    assert out[2]["value"] == 3.793 and out[3] == old[3]                        # n_params not in the report: kept
    assert R.export_checks(None, data, "s") == R.checks_from_report(data, "s")  # no recipe checks: as before
    rec = R.from_setup({"orbital_config": {"C": ["pz"]}}, {}, name="x", seed="x", source={"project": True}, checks=out)
    assert not [i for i in R.check_recipe(rec) if i.level == "error"]


def test_file_hash_ignores_line_ends_and_packing(tmp_path):
    """A DFT file's SHA-256 in a recipe: the LF content's plain SHA-256, the same for a CRLF copy (a Windows checkout,
    a file saved on Windows) and for a gzipped copy - so a recipe made on Linux checks clean on Windows."""
    import gzip
    import hashlib
    text = b"&control\n  calculation = 'bands'\n/\n  1.0  2.0\n"
    lf, crlf, gz = tmp_path / "lf.in", tmp_path / "crlf.in", tmp_path / "lf.in.gz"
    lf.write_bytes(text)
    crlf.write_bytes(text.replace(b"\n", b"\r\n"))
    gz.write_bytes(gzip.compress(text.replace(b"\n", b"\r\n")))
    want = hashlib.sha256(text).hexdigest()
    assert R.file_sha256(str(lf)) == R.file_sha256(str(crlf)) == R.file_sha256(str(gz)) == want
    other = tmp_path / "other.in"
    other.write_bytes(text.replace(b"2.0", b"2.5"))
    assert R.file_sha256(str(other)) != want


def test_model_file_is_its_hash():
    """A fitted model is written in the form model_sha256 hashes, so sha256sum / Get-FileHash of the file is its
    model_sha256 (the stack's NiO zip: e876d3bf.. for the file vs 0b532290.. in the recipe, 10 Dec)."""
    import hashlib
    from prayoga_tb.io import model_bytes, model_sha256
    obj = {"format": "prayog-sk-model", "b": [1.0, 2.5e-9], "a": {"2": "Δ", "10": "λ"}, "t": (1, 2)}
    blob = model_bytes(obj)
    assert hashlib.sha256(blob).hexdigest() == model_sha256(blob) == model_sha256(json.dumps(obj, indent=1).encode())
    assert "Δ".encode() in blob and b" " not in blob


def test_start_notes_name_the_previous_fit_not_the_set_it_replaced(tmp_path):
    """The report's notes say where the starting values came from: a parameter set, or the previous fit - not both
    when the previous fit gave all of them; with some of them, the set is named for the others."""
    import skfitter.workflow as J
    from prayoga_sk.run import engine_side_data, starting_values
    ex = _example("graphene-basic")
    for f in ex["files"].values():
        shutil.copy(os.path.join(EXAMPLES, "graphene-basic", f), tmp_path / f)
    rec = R.from_setup(ex["cfg"], ex["opts"], name=ex["name"], seed=ex["seed"], start_set="harrison",
                       source={"code": "vasp", "files": {"vasprun": "vasprun.xml", "kpoints": "KPOINTS"}})
    norm = R.normalize(rec, str(tmp_path))
    out = str(tmp_path / "out")
    os.makedirs(out)
    J.write_project_file(out, dft_code="vasp")
    dft = J.prepare_project(out, "vasp", {R.FILE_KEYS["vasp"][k]: str(tmp_path / v)
                                         for k, v in norm["source"]["files"].items()}, lambda *a: None, lambda *a: None)
    meta = dft["meta"]
    cfg, _ = R.engine_setup(norm, meta["elements"], len(meta["sites"]))
    with J.captured(lambda *a: None):
        fitter = J.build_fitter(engine_side_data(norm, cfg, str(tmp_path)), out)
    keys = list(fitter._get_param_keys())
    notes = starting_values(norm, fitter, cfg, dft, str(tmp_path), log=lambda *a: None)[2]
    assert notes == ["starting values: parameter set harrison"]
    every = {"settings": {}, "parameters": {k: 0.1 for k in keys}}
    notes = starting_values({**norm, "start": {**norm["start"], "parameters": every}}, fitter, cfg, dft,
                            str(tmp_path), log=lambda *a: None)[2]
    assert notes == [f"{len(keys)} of {len(keys)} starting values from the previous fit"]
    some = {"settings": {}, "parameters": {keys[0]: 0.1}}
    notes = starting_values({**norm, "start": {**norm["start"], "parameters": some}}, fitter, cfg, dft,
                            str(tmp_path), log=lambda *a: None)[2]
    assert notes == [f"1 of {len(keys)} starting values from the previous fit; the other {len(keys) - 1} from "
                     "parameter set harrison"]
