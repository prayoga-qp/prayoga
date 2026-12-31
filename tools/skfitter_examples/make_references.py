# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Slater-Koster illustrative projects (examples/skfitter/<id>/) and their reference fits.

    python tools/skfitter_examples/make_references.py convert [--only iron-soc-qe]
    python tools/skfitter_examples/make_references.py run [--only graphene-basic] [-- <pytest options>]
    python tools/skfitter_examples/make_references.py show
    python tools/skfitter_examples/make_references.py recipes [--only graphene-basic] [--check]

`convert` rewrites an example's fixed starting values that use the old engine's names (integrals shared by all
element pairs, ``v_dds_0``) with SKFitter's element-pair names (``v_Fe_d-Fe_d_dds_0``), on the model the example's
set-up builds (``SKFitter.convert_legacy_params``; the server does the same when it loads an example written the
old way). Values and bounds do not change.

`run` fits every example as a user clicks through it (server/tests/test_examples.py::test_example_end_to_end, the
web jobs: steps 1-4 and "Continue in Properties") and writes examples/skfitter/<id>/reference_report.json: the
RMSE on the k-path, at the symmetry points and near E_F, the gap at E_F on the path of DFT and of the model
(edges_eV), the number of parameters, the SKFitter release. Without
PRAYOGA_WRITE_REFERENCES the same test compares a fit with its reference instead (``fit_within``). It needs the
server's test database (PRAYOGA_TEST_DATABASE_URL), like the server tests.

`show` prints the references as a table.

`recipes` writes examples/skfitter/<id>/skfitter_recipe.yaml - the example as an SKFitter recipe
(prayoga-skfitter-recipe; prayoga_sk.recipe.from_setup of example.json's cfg / opts / start_set / overrides), its DFT
files by name with their SHA-256, and regression checks from reference_report.json with the slow test's margins: the
errors within 15 % or 5 meV, the model's gap within 15 % or 50 meV, DFT's gap within 1 meV, the number of parameters.
The slow example test runs these recipes; `run` writes them again after the references. `--check` only compares
(tests/test_sk_example_recipes.py does too).
"""
import argparse
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXAMPLES = os.path.join(ROOT, "examples", "skfitter")
SERVER = os.path.join(ROOT, "server")


def example_files(only=None):
    out = []
    for path in sorted(glob.glob(os.path.join(EXAMPLES, "*", "example.json"))):
        ex_id = os.path.basename(os.path.dirname(path))
        if not only or ex_id in only:
            out.append((ex_id, path))
    return out


def write_json(path, data):
    """The examples' JSON layout (one-space indent, UTF-8 kept), so a rewrite changes only what changed."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, indent=1, ensure_ascii=False))


def convert(only=None):
    sys.path.insert(0, SERVER)
    from prayoga_server import examples as EX
    from prayoga_server.products import skfitter as K
    for ex_id, path in example_files(only):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        ov = data.get("overrides")
        if not ov or not K.has_legacy(ov):
            continue
        ex = EX.get_example(ex_id)
        new = K.convert_legacy_overrides(ex["code"], EX.file_paths(ex), ex["cfg"], ov)
        lost = len(ov) - len(new)
        if lost:
            raise SystemExit(f"{ex_id}: {lost} fixed value(s) have no counterpart in the model; not rewritten")
        data["overrides"] = {k: [_num(x) for x in v] for k, v in new.items()}
        write_json(path, data)
        print(f"{ex_id}: {len(new)} fixed values on the element-pair names")


def _num(x):
    x = float(x)
    return int(x) if x.is_integer() else x


def run(only=None, pytest_args=()):
    env = dict(os.environ, PRAYOGA_SLOW_EXAMPLES="1", PRAYOGA_WRITE_REFERENCES="1")
    sel = "tests/test_examples.py::test_example_end_to_end"
    args = [sys.executable, "-m", "pytest", sel, "-q", "-p", "no:cacheprovider", *pytest_args]
    if only:
        args += ["-k", " or ".join(f"[{i}]" for i in only)]
    return subprocess.call(args, cwd=SERVER, env=env)


RECIPE = "skfitter_recipe.yaml"
# the recipe chain QE -> SKFitter -> Properties: the Properties project whose model this example's recipe made; its
# model's SHA-256 is written into the recipe (model_sha256), which the Properties recipe names (source.model_sha256)
CHAIN = {"graphene-on-hbn": "props-graphene-on-hbn"}
FILE_KEYS = {"qe_xml": "xml", "qe_bands_in": "bands_in", "qe_scf": "scf", "qe_projwfc": "projwfc", "vasprun": "vasprun",
             "kpoints": "kpoints"}


def recipe_of(ex_id: str) -> dict:
    """The SKFitter recipe of an illustrative project (see `recipes`)."""
    for sub in ("sk", "tb"):
        sys.path.insert(0, os.path.join(ROOT, sub))
    from prayoga_sk import recipe as R
    folder = os.path.join(EXAMPLES, ex_id)
    with open(os.path.join(folder, "example.json"), encoding="utf-8") as f:
        ex = json.load(f)
    with open(os.path.join(folder, "reference_report.json"), encoding="utf-8") as f:
        ref = json.load(f)
    unknown = sorted(set(ex["files"]) - set(FILE_KEYS))
    if unknown:
        raise SystemExit(f"{ex_id}: file role(s) {', '.join(unknown)} have no recipe key")
    files = {FILE_KEYS[role]: name for role, name in ex["files"].items()}
    source = {"code": ex["code"], "files": files,
              "sha256": {k: R.file_sha256(os.path.join(folder, v)) for k, v in files.items()}}
    src = f"reference fit of the web's jobs (reference_report.json, SKFitter {ref['skfitter']})"
    checks = R.checks_from_report({"errors_meV": ref["errors_meV"]}, src, quantities=(
        "errors_meV.rmse", "errors_meV.symmetry_points", "errors_meV.near_fermi", "errors_meV.near_fermi_1eV"))
    tb, dft = ref["edges_eV"]["tb"]["gap"], ref["edges_eV"]["dft"]["gap"]
    if tb is not None:
        checks += R.checks_from_report({"edges_eV": {"tb": {"gap": tb}}}, src, quantities=("edges_eV.tb.gap",))
    if dft is not None:
        checks.append({"quantity": "edges_eV.dft.gap", "value": dft, "abs": 0.001, "kind": "regression",
                       "source": "the DFT data (reference_report.json)"})
    checks.append({"quantity": "n_params", "value": ref["n_params"], "abs": 0.5, "kind": "regression", "source": src})
    rec = R.from_setup(ex["cfg"], ex.get("opts") or {}, name=ex["name"], description=ex.get("summary"),
                       seed=ex["seed"], source=source, start_set=ex.get("start_set"), overrides=ex.get("overrides"),
                       checks=checks)
    if ex_id in CHAIN:
        from prayoga_tb.io import model_file_sha256
        props = os.path.join(ROOT, "examples", "properties", CHAIN[ex_id])
        with open(os.path.join(props, "example.json"), encoding="utf-8") as f:
            model = json.load(f)["model"]
        rec["model_sha256"] = model_file_sha256(os.path.join(props, model))
    return R.normalize(rec, folder)


def recipe_text(ex_id: str) -> str:
    sys.path.insert(0, os.path.join(ROOT, "sk"))
    from prayoga_sk import recipe as R
    return (f"# examples/skfitter/{ex_id}: the illustrative project as an SKFitter recipe. Made by\n"
            f"# tools/skfitter_examples/make_references.py recipes from example.json and reference_report.json - run\n"
            f"# that again rather than editing this file.\n" + R.dump_recipe(recipe_of(ex_id)))


def recipes(only=None, check=False):
    stale = []
    for ex_id, _ in example_files(only):
        path = os.path.join(EXAMPLES, ex_id, RECIPE)
        text = recipe_text(ex_id)
        old = open(path, encoding="utf-8").read() if os.path.isfile(path) else None
        if old == text:
            continue
        stale.append(ex_id)
        if not check:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"{ex_id}: {RECIPE} written")
    if check and stale:
        print("out of date: " + ", ".join(stale))
        return 1
    return 0


def show():
    print(f"{'example':20s} {'RMSE':>8s} {'sym.pts':>8s} {'near E_F':>9s} {'±1 eV':>8s} {'params':>6s} {'gap DFT':>8s} {'gap TB':>7s}  SKFitter")
    for ex_id, _ in example_files():
        path = os.path.join(EXAMPLES, ex_id, "reference_report.json")
        if not os.path.isfile(path):
            print(f"{ex_id:20s} (no reference)")
            continue
        with open(path, encoding="utf-8") as f:
            r = json.load(f)
        e = r["errors_meV"]
        print(f"{ex_id:20s} {e['rmse']:8.1f} {e['symmetry_points']:8.1f} {e['near_fermi']:9.1f} "
              f"{e['near_fermi_1eV']:8.1f} {r['n_params']:6d} {r['edges_eV']['dft']['gap']:8.3f} "
              f"{r['edges_eV']['tb']['gap']:7.3f}  {r['skfitter']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["convert", "run", "show", "recipes"])
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--check", action="store_true", help="recipes: only compare, exit 1 if one is out of date")
    ap.add_argument("pytest_args", nargs="*")
    a = ap.parse_args(argv)
    if a.what == "convert":
        convert(a.only)
    elif a.what == "run":
        rc = run(a.only, a.pytest_args)
        return rc or recipes(a.only)
    elif a.what == "recipes":
        return recipes(a.only, a.check)
    else:
        show()
    return 0


if __name__ == "__main__":
    sys.exit(main())
