# Properties recipes (`prayoga-properties-recipe`, version 1)

A Properties recipe lists the property calculations of one model in a small YAML or JSON file. It is the third
recipe, after the Quantum ESPRESSO recipe (`docs/QE_RECIPES.md`) and the Wannier recipe (`docs/WANNIER.md`), so an
illustrative project or a paper's results are reproducible from three files. Like the others, it never names server
files or folders. Library: `prayoga_properties.recipe`.

## Example

```yaml
format: prayoga-properties-recipe
version: 1
name: 'Iron: anomalous Hall conductivity from QE'
source:
  model: fe_qe_model.json                 # relative to the recipe
  model_sha256: 7f53e50b…                  # optional; another model gives a warning, not an error
calculations:
- calculator: electronic.bands
  engine: native
  inputs: {path: auto, dk: 0.02, weights: spin, emin: -6.0, emax: 6.0}
- calculator: geometric.ahc
  engine: native
  inputs: {mesh: [40, 40, 40], energies: {min: -2.0, max: 2.0, n: 201}, refine: true, …}
  note: σ_xy(E_F) ≈ −629 S/cm …
  check:
  - {quantity: sigma, at: {efermi: 0.0}, value: -629.3, rel: 0.05, kind: regression,
     source: 'PRAYOGA main f9a1839: slow example tests'}
```

Every illustrative project under `examples/properties/` has one (`properties_recipe.yaml`, written by
`tools/properties_examples/make_recipes.py` from its `example.json`; `tests/test_properties_example_recipes.py` keeps
them up to date).

## Fields

| Field | Meaning |
|---|---|
| `format`, `version` | `prayoga-properties-recipe`, `1` |
| `name` | optional title |
| `source` | the model, exactly one of: `model` (a model file, relative to the recipe; library and command line), `textbook` `{name, params}` (`prayoga_tb.textbook`), `wannier_run` / `model_job` (a job id: the server), `project: current` (the project's model: the server). Optional: `modifiers` (a list of `prayoga_tb.modifiers`; on the server apply them with Modify model first), `model_sha256` |
| `model_sha256` | SHA-256 of the model the recipe was made with. A JSON model (also `.json.gz`) is hashed by content: the parsed JSON written with sorted keys, no spaces and non-ASCII characters as they are, in UTF-8 (Python: `json.dumps(model, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")` - Γ, not `\u0393`), so layout and line ends do not count; other files by their bytes. Fitted SKFitter models are written in exactly that form, so their plain SHA-256 is the same. Running on another model gives a warning |
| `calculations` | in order: `calculator` (an id, e.g. `geometric.ahc`), `engine` (`native`, `wannierberri`, `postw90`: one of the calculator's), `inputs` (missing ones take the defaults), `note`, `check` (one or a list) |
| `check` | `quantity`: a path into the result's `data` (`sigma`, `edges.gap`, `masses.0`); `at`: optional axis → value (an axis is a 1D array of the data, e.g. `efermi`; the nearest grid point is taken and must lie on the grid); `value`; exactly one of `rel` and `abs`; `kind`: `regression` (this code's own number) or `validation` (an outside one: another code, an engine, an experiment or a paper); `source`: where the value comes from (needed for a validation check) |

A recipe is *normalized* when the engine and every input that engine uses are written out (`normalize`): later
changes of a default cannot change what it means. Inputs the chosen engine does not use are left out, in recipes and
in results (`Calculator.engine_skips`; e.g. Boltzmann transport with `postw90` records no `doping`, `doping_unit`,
`tdf_smearing`, `degen` or `n_occupied`); a recipe that sets one gets the warning `calculation.input_unused`.
Exports are normalized; a recipe may be written by hand with only the inputs that differ.
The paper's validation table is the `kind: validation` checks.

## Library and command line

```python
from prayoga_properties import recipe as R
issues = R.check_recipe("recipe.yaml", model=model, model_sha256=R.file_sha256("model.json"))
out = R.run_recipe(R.load_recipe("recipe.yaml"), base_dir=".")      # {recipe, results, checks, warnings}
rec = R.export_recipe(out["results"], source={"model": "model.json"})  # the same recipe again
```

```
python -m prayoga_properties.recipe check recipe.yaml [--model model.json] [--normalized]
python -m prayoga_properties.recipe run recipe.yaml [--model model.json] [--out results/]   # exit 1 when a check fails
python -m prayoga_properties.recipe run recipe.yaml --out results/ --only boltzmann.transport  # or --parts 3, "1,2"
python -m prayoga_properties.recipe run recipe.yaml --out results/ --figures   # + one PNG (300 dpi) and SVG per plot
python -m prayoga_properties.recipe export results/*.json --model model.json [--json]
```

Each result records `recipe` {sha256, name, index, count, note, check} and, with checks, `checks` (each with `got`,
`at_used`, `passed`, `message`); `export_recipe` reads them back. A failed check is a result to review, not an error: the
result is saved with it (on the server the job succeeds, its zip is kept and the next part runs; the command line
writes `--out` first and then exits 1).

### Running selected calculations (26 Nov 2026)

`--only` (alias `--parts`; comma-separated or repeated) runs some of a recipe's calculations: a number as listed
(1-based) or a calculator id (every calculation of it). `run_recipe(..., only=[...])` and `select_calculations` do the
same in Python. The others are **skipped by choice**, not failed: the run lists them (`skipped`), and their checks are
`not_run` (neither passed nor failed). Result files keep the calculation's number in the recipe (`3_boltzmann_…`).

With `--out`, `recipe_run.yaml` in that folder records which calculations of which recipe (SHA-256) have run there.
Running the rest later from the same recipe file into the same folder adds up; the command prints
`recipe complete: n of n` once every calculation has run, else what is still to run. A folder holding another recipe's
results is refused (exit 2). The record is YAML so that `export results/*.json` still reads the results only.

## On the web server

Properties step → **Properties recipe**: open or paste a recipe, **Check** (issues by field, each calculation's cost
and verdict against the plan, the jobs it becomes), tick the calculations to run, **Queue selected**, the project's
recipe runs with one status each and their checks, and **Download the project's recipe**.

After Check every calculation has a tick box. One that cannot run here (not in the plan, or a postw90 engine on a server
without the Quantum ESPRESSO worker) is unticked with the reason, and no longer blocks the others. One this recipe has
already run in the project (same SHA-256, same model) is unticked and marked *ran before*. The calculations left out are
recorded on the run as skipped by choice; their checks count as not run. Running them later from the same recipe file,
in the same project and on the same model, completes the recipe: the runs show *recipe complete* once every
calculation has succeeded in some run.

- `POST /api/properties/recipe/check` `{project_id, model_file, recipe}`: source `wannier_run` / `model_job` use that
  job's model; `model`, `textbook` and `project` use the model chosen in the Model step (with a warning for `model` and
  `textbook`). `ok`: every calculation can run. For choosing: `runnable`, `done` (already run in the project),
  `default_selection` (runnable, not done; 0-based), `can_run`, `sha256` and `progress` (as `/recipe/recipes`).
- `POST /api/properties/recipe/run`: one job per run of same-family calculations (at most 8 each), sharing a recipe
  id. Only the first is queued; the worker queues each next part when the one before has succeeded, as its owner under
  the limits of then. A part that cannot be queued stops the recipe (`stopped`, with the reason). `only`: the
  calculations to run (1-based numbers or calculator ids, as on the command line); without it every calculation must be
  able to run. The job's `recipe` record keeps `selected` (0-based) and `skipped` [{index, calculator, reason,
  checks}].
- `GET /api/properties/recipe/runs?project_id=`: the recipe runs, with one status: queued, running, succeeded, failed,
  cancelled or stopped, `selected`, `skipped`, the checks passed / failed / not_run, and `recipe` (the recipe over all
  its runs in the project: done, remaining, complete).
- `GET /api/properties/recipe/recipes?project_id=`: one entry per recipe (SHA-256) and model, however many runs it
  took: done / remaining calculations, `complete`, the run ids and the checks passed / failed / not_run.
- `GET /api/properties/recipe/export?project_id=[&recipe_id=][&fmt=json]`: the recipe of the finished calculations
  (one run, or all if they ran on one model); `source` is the model's Wannier run or model job (else
  `project: current`) with `model_sha256`.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
