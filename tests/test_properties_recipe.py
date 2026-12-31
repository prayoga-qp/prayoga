# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Properties recipe (prayoga_properties.recipe, format prayoga-properties-recipe): checks, defaults, families,
running with checks, export back to the same recipe, and the command line."""
import copy
import json
import os
import subprocess
import sys

import numpy as np
import pytest

import _paths

import prayoga_properties as P
from prayoga_properties import recipe as R
from prayoga_tb import textbook

PATH = os.pathsep.join([_paths.COMPAT_DIR, _paths.TB_DIR, _paths.DFT_DIR, _paths.WANNIER_DIR, _paths.PROPERTIES_DIR,
                        _paths.NEGF_DIR, _paths.SKFITTER_DIR, _paths.CORE_DIR])
AHC = {"mesh": [24, 24, 1], "energies": {"min": -0.5, "max": 0.5, "n": 11}}


def recipe(**extra):
    r = {"format": "prayoga-properties-recipe", "version": 1, "name": "Haldane",
         "source": {"model": "haldane_model.json"},
         "calculations": [{"calculator": "electronic.bands", "inputs": {"dk": 0.05}},
                          {"calculator": "electronic.dos", "inputs": {"mesh": [12, 12, 1]}},
                          {"calculator": "geometric.ahc", "inputs": dict(AHC)}]}
    r.update(extra)
    return r


@pytest.fixture
def model_file(tmp_path):
    m = textbook.haldane(t2=0.1, M=0.0)
    path = str(tmp_path / "haldane_model.json")
    m.save(path)
    return path


def codes(issues):
    return {i.code for i in issues if i.level == "error"}


def test_normalize_writes_every_input_and_engine():
    n = R.normalize(recipe())
    assert list(n) == ["format", "version", "name", "source", "calculations"]
    ahc = n["calculations"][2]
    assert ahc["engine"] == "native" and ahc["inputs"]["mesh"] == [24, 24, 1]
    assert list(ahc["inputs"]) == P.get("geometric.ahc").used_inputs("native")   # the defaults written out
    assert "wb_route" not in ahc["inputs"]                                    # a WannierBerri-only input
    assert R.normalize(n) == n                                                # idempotent
    for fmt in ("yaml", "json"):
        assert R.normalize(R.load_recipe(R.dump_recipe(n, fmt), fmt)) == n
    assert R.recipe_sha256(n) == R.recipe_sha256(json.loads(json.dumps(n)))


POSTW90_ONLY_NATIVE = ("doping", "doping_unit", "tdf_smearing", "degen", "n_occupied")


def test_engine_skips_name_real_inputs_and_engines():
    for d in P.registry()["calculators"]:
        calc = P.get(d["id"])
        for engine, names in calc.engine_skips.items():
            assert engine in calc.engines, (calc.id, engine)
            assert set(names) <= set(calc.inputs), (calc.id, engine, set(names) - set(calc.inputs))
        assert d["engine_skips"] == {e: list(v) for e, v in calc.engine_skips.items()}


def test_postw90_recipe_records_only_the_inputs_it_uses():
    """Boltzmann transport with postw90: no native-only settings in the normalized recipe; every input postw90 uses
    written out in full; one that is set anyway gives a warning and is left out."""
    r = recipe(calculations=[{"calculator": "boltzmann.transport", "engine": "postw90",
                              "inputs": {"mesh": [48, 48, 48], "tau": 10.0}}])
    n = R.normalize(r)
    inp = n["calculations"][0]["inputs"]
    calc = P.get("boltzmann.transport")
    assert list(inp) == calc.used_inputs("postw90")
    assert not set(POSTW90_ONLY_NATIVE) & set(inp)
    assert {"mesh", "against", "mu", "temperatures", "tau", "component", "tdf_step"} <= set(inp)
    assert inp["mesh"] == [48, 48, 48] and inp["tdf_step"] == 0.005          # given and default, both written
    assert R.normalize(n) == n
    # the same calculation with the native engine keeps them
    native = R.normalize(recipe(calculations=[{"calculator": "boltzmann.transport", "inputs": {}}]))
    assert set(POSTW90_ONLY_NATIVE) <= set(native["calculations"][0]["inputs"])
    # set anyway (e.g. a recipe exported before this change): a warning, and left out
    old = recipe(calculations=[{"calculator": "boltzmann.transport", "engine": "postw90",
                                "inputs": {**inp, "degen": 1e-4, "doping": [0.0]}}])
    issues = R.check_recipe(old)
    unused = [i for i in issues if i.code == "calculation.input_unused"]
    assert len(unused) == 1 and unused[0].level == "warning"
    assert "degen" in unused[0].message and "doping" in unused[0].message
    assert R.normalize(old)["calculations"][0]["inputs"] == inp


def test_results_record_the_engines_inputs(model_file):
    """The runner records the inputs of the engine that ran (native AHC: no WannierBerri options)."""
    from prayoga_tb.io import load_model
    m = load_model(model_file)
    res = P.run(m, "geometric.ahc", dict(AHC))
    assert list(res["inputs"]) == P.get("geometric.ahc").used_inputs("native")
    assert not {"wb_route", "wb_compare", "wb_symmetrize"} & set(res["inputs"])
    exported = R.export_recipe([res], source={"model": "haldane_model.json"})
    assert exported["calculations"][0]["inputs"] == res["inputs"]


def test_errors_are_reported_by_field():
    bad = recipe(format="properties-recipe", extra=1,
                 source={"model": "a.json", "project": "current", "model_sha256": "xyz"})
    bad["calculations"] += [{"calculator": "geometric.nothing"},
                            {"calculator": "geometric.ahc", "inputs": {"mesh": [24, 24, 1], "colour": 1}},
                            {"calculator": "electronic.bands", "engine": "wannierberri"},
                            {"calculator": "geometric.ahc", "inputs": dict(AHC),
                             "check": [{"quantity": "sigma", "value": 1, "rel": 0.1, "abs": 1, "kind": "validation"},
                                       {"quantity": "sigma", "value": "x", "abs": 1, "kind": "guess"}]}]
    c = codes(R.check_recipe(bad))
    assert {"recipe.format", "recipe.unknown_key", "source.kind", "source.model_sha256", "calculation.unknown",
            "calculation.input", "calculation.engine", "check.tolerance", "check.source", "check.value",
            "check.kind"} <= c
    with pytest.raises(R.RecipeError):
        R.normalize(bad)
    ok = R.check_recipe(recipe())
    assert not codes(ok)


def test_regression_check_without_source_is_a_warning():
    r = recipe()
    r["calculations"][2]["check"] = {"quantity": "sigma", "at": {"efermi": 0}, "value": 1.0, "abs": 0.1}
    issues = R.check_recipe(r)
    assert not codes(issues) and any(i.code == "check.source" and i.level == "warning" for i in issues)
    assert R.normalize(r)["calculations"][2]["check"][0]["kind"] == "regression"


def test_family_groups_follow_the_order():
    r = recipe()
    r["calculations"].append({"calculator": "electronic.dos", "inputs": {"mesh": [6, 6, 1]}})
    groups = R.family_groups(R.normalize(r))
    assert [(f, [i for i, _ in calcs]) for f, calcs in groups] == [("electronic", [0, 1]), ("geometric", [2]),
                                                                   ("electronic", [3])]


def test_run_checks_and_export_round_trip(model_file):
    direct = P.run(textbook.haldane(t2=0.1, M=0.0), "geometric.ahc", AHC)
    s0 = float(np.array(direct["data"]["sigma"])[np.argmin(np.abs(np.array(direct["data"]["efermi"])))])
    r = recipe()
    r["source"]["model_sha256"] = R.file_sha256(model_file)
    r["calculations"][2]["note"] = "Chern insulator: e²/h per sheet in the gap"
    r["calculations"][2]["check"] = [
        {"quantity": "sigma", "at": {"efermi": 0}, "value": s0, "rel": 1e-9, "kind": "regression",
         "source": "this test (direct run)"},
        {"quantity": "sigma", "at": {"efermi": 0.0}, "value": s0 * 2, "rel": 0.01, "kind": "validation",
         "source": "a wrong number on purpose"}]
    out = R.run_recipe(r, base_dir=os.path.dirname(model_file))
    assert len(out["results"]) == 3 and not out["warnings"]
    assert [c["passed"] for c in out["checks"]] == [True, False]
    assert out["checks"][0]["at_used"] == {"efermi": 0.0} and out["checks"][0]["index"] == 2
    ref = out["results"][2]["recipe"]
    assert ref["index"] == 2 and ref["count"] == 3 and ref["sha256"] == R.recipe_sha256(out["recipe"])
    back = R.export_recipe(out["results"], source=out["recipe"]["source"])
    assert back == out["recipe"]


def test_a_different_model_warns(model_file, tmp_path):
    r = recipe()
    r["source"]["model_sha256"] = "0" * 64
    r["calculations"] = r["calculations"][:1]
    out = R.run_recipe(r, base_dir=os.path.dirname(model_file))
    assert any("SHA-256 differs" in w for w in out["warnings"])
    issues = R.check_recipe(r, model_sha256=R.file_sha256(model_file))
    assert any(i.code == "source.model_changed" and i.level == "warning" for i in issues)


def test_check_messages():
    res = {"data": {"efermi": [-0.1, 0.0, 0.1], "sigma": [1.0, 2.0, 3.0], "edges": {"gap": 0.5}}}
    ok = R.evaluate_check({"quantity": "edges.gap", "value": 0.51, "abs": 0.02}, res)
    assert ok["passed"] and ok["got"] == 0.5
    out = R.evaluate_check({"quantity": "sigma", "at": {"efermi": 0.5}, "value": 3, "abs": 1}, res)
    assert not out["passed"] and "outside" in out["message"]
    out = R.evaluate_check({"quantity": "sigma", "value": 3, "abs": 1}, res)
    assert not out["passed"] and "give 'at'" in out["message"]
    out = R.evaluate_check({"quantity": "nothing", "value": 3, "abs": 1}, res)
    assert not out["passed"] and "nothing" in out["message"]


def run_cli(*args, cwd):
    env = {**os.environ, "PYTHONPATH": PATH, "MPLBACKEND": "Agg", "PYTHONIOENCODING": "cp1252"}   # a Windows console
    return subprocess.run([sys.executable, "-m", "prayoga_properties.recipe", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=600)


def test_command_line(model_file, tmp_path):
    d = os.path.dirname(model_file)
    r = recipe()
    r["calculations"][2]["check"] = {"quantity": "sigma", "at": {"efermi": 0}, "value": 0.0, "abs": 1e30,
                                     "kind": "regression", "source": "anything"}
    r["calculations"][2]["note"] = "σ_xy in the gap: e²/h per sheet"        # printed by check --normalized
    with open(os.path.join(d, "recipe.yaml"), "w", encoding="utf-8") as fh:
        fh.write(R.dump_recipe(r))
    c = run_cli("check", "recipe.yaml", "--model", "haldane_model.json", "--normalized", cwd=d)
    assert c.returncode == 0 and "OK: 3 calculation(s)" in c.stdout and "σ_xy in the gap" in c.stdout, c.stdout + c.stderr
    run = run_cli("run", "recipe.yaml", "--out", "out", cwd=d)
    assert run.returncode == 0 and "check PASS" in run.stdout, run.stdout + run.stderr
    files = sorted(os.listdir(os.path.join(d, "out")))
    assert "recipe.yaml" in files and any(f.startswith("3_geometric_ahc") and f.endswith(".json") for f in files)
    results = sorted(os.path.join("out", f) for f in files if f.endswith(".json"))
    exp = run_cli("export", *results, "--model", "haldane_model.json", "--json", cwd=d)
    assert exp.returncode == 0, exp.stderr
    back = json.loads(exp.stdout)
    want = R.normalize({**r, "source": {"model": "haldane_model.json", "model_sha256": R.file_sha256(model_file)}})
    assert back == want
    bad = copy.deepcopy(r)
    bad["calculations"][2]["check"]["abs"] = 1e-30
    bad["calculations"][2]["check"]["value"] = 12345.0
    with open(os.path.join(d, "bad.yaml"), "w", encoding="utf-8") as fh:
        fh.write(R.dump_recipe(bad))
    assert run_cli("run", "bad.yaml", cwd=d).returncode == 1


def test_the_command_line_saves_the_results_when_a_check_fails(tmp_path):
    """run exits 1 on a failed check, after writing every result and the recipe (a mesh rerun compares from them)."""
    from prayoga_properties import recipe as R
    from prayoga_tb import textbook
    model = tmp_path / "haldane.json"
    model.write_text(json.dumps(textbook.haldane(t2=0.1, M=0.0).to_dict()))
    rec = {"format": "prayoga-properties-recipe", "version": 1, "source": {"model": "haldane.json"},
           "calculations": [{"calculator": "geometric.ahc",
                             "inputs": {"mesh": [8, 8, 1], "energies": {"min": -0.5, "max": 0.5, "n": 5}},
                             "check": {"quantity": "sigma", "at": {"efermi": 0}, "value": 1e9, "abs": 1.0,
                                       "kind": "regression"}}]}
    (tmp_path / "r.yaml").write_text(R.dump_recipe(rec))
    out = tmp_path / "out"
    assert R.main(["run", str(tmp_path / "r.yaml"), "--out", str(out)]) == 1
    saved = json.loads((out / "1_geometric_ahc.json").read_text())
    assert saved["checks"][0]["passed"] is False and (out / "recipe.yaml").exists()


# == running selected calculations (--only / --parts) =================================================================
def test_select_calculations_by_number_and_calculator():
    n = R.normalize(recipe())
    assert R.select_calculations(n) == [0, 1, 2] and R.select_calculations(n, []) == [0, 1, 2]
    assert R.select_calculations(n, [3]) == [2] and R.select_calculations(n, "3") == [2]
    assert R.select_calculations(n, ["geometric.ahc", "1"]) == [0, 2]
    assert R.select_calculations(n, ["1,electronic.dos"]) == [0, 1]
    for bad in (["4"], [0], ["boltzmann.transport"], [True]):
        with pytest.raises(ValueError):
            R.select_calculations(n, bad)


def test_skipped_calculations_are_skipped_by_choice_and_their_checks_not_run(model_file):
    r = recipe()
    r["calculations"][2]["check"] = {"quantity": "sigma", "at": {"efermi": 0}, "value": 0.0, "abs": 1e30,
                                     "kind": "regression", "source": "anything"}
    out = R.run_recipe(r, base_dir=os.path.dirname(model_file), only=["electronic.bands"])
    assert out["selected"] == [0] and [res["recipe"]["index"] for res in out["results"]] == [0]
    assert out["skipped"] == [{"index": 1, "calculator": "electronic.dos", "checks": 0},
                              {"index": 2, "calculator": "geometric.ahc", "checks": 1}]
    assert out["checks"] == [] and len(out["not_run"]) == 1
    assert out["not_run"][0]["index"] == 2 and out["not_run"][0]["status"] == "not run"


def test_the_command_line_completes_a_recipe_in_two_sessions(model_file):
    d = os.path.dirname(model_file)
    r = recipe()
    r["calculations"][2]["check"] = {"quantity": "sigma", "at": {"efermi": 0}, "value": 0.0, "abs": 1e30,
                                     "kind": "regression", "source": "anything"}
    with open(os.path.join(d, "recipe.yaml"), "w", encoding="utf-8") as fh:
        fh.write(R.dump_recipe(r))
    first = run_cli("run", "recipe.yaml", "--out", "out", "--only", "1,2", cwd=d)
    assert first.returncode == 0, first.stdout + first.stderr
    assert "3. geometric.ahc: skipped by choice" in first.stdout and "check NOT RUN" in first.stdout
    assert "still to run: 3" in first.stdout
    rec = R.read_run_record(os.path.join(d, "out"))
    assert rec["done"] == [0, 1] and not rec["complete"] and rec["sha256"] == R.recipe_sha256(R.normalize(r))
    second = run_cli("run", "recipe.yaml", "--out", "out", "--parts", "geometric.ahc", cwd=d)
    assert second.returncode == 0 and "check PASS" in second.stdout and "recipe complete: 3 of 3" in second.stdout
    rec = R.read_run_record(os.path.join(d, "out"))
    assert rec["complete"] and [x["selected"] for x in rec["runs"]] == [[0, 1], [2]]
    files = sorted(os.listdir(os.path.join(d, "out")))
    assert any(f.startswith("3_geometric_ahc") for f in files) and any(f.startswith("1_electronic_bands") for f in files)
    results = sorted(os.path.join("out", f) for f in files if f.endswith(".json"))     # the record is not a result
    exp = run_cli("export", *results, "--model", "haldane_model.json", "--json", cwd=d)
    assert exp.returncode == 0, exp.stderr
    assert json.loads(exp.stdout)["calculations"] == R.normalize(r)["calculations"]
    other = copy.deepcopy(r)                                  # another recipe into the same folder: refused
    other["calculations"][1]["inputs"]["mesh"] = [10, 10, 1]
    with open(os.path.join(d, "other.yaml"), "w", encoding="utf-8") as fh:
        fh.write(R.dump_recipe(other))
    bad = run_cli("run", "other.yaml", "--out", "out", "--only", "2", cwd=d)
    assert bad.returncode == 2 and "another recipe" in bad.stderr
    assert run_cli("run", "recipe.yaml", "--only", "9", cwd=d).returncode == 2
