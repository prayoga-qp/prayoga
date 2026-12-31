# MnTe from SKFitter's examples (SKFitter recipe test)

`skfitter.toml`, `data/` and `reference/` are SKFitter 1.1.4's `examples/mnte`, unchanged (line ends LF): the MnTe altermagnet
(Mn s d with A1 / E1 / E2 subshells, Te pz / pxy, hoppings per neighbour shell) of the SKFitter paper, its Quantum
ESPRESSO data and the published fit (`reference/mnte_fit.json`, `reference/mnte_report.json`). CC BY 4.0,
Copyright (c) 2026 Sundeep Kapila, Bhaskaran Muralidharan and Satadeep Bhattacharjee (DATA_LICENSE.md).

`skfitter_recipe.yaml` is `python -m prayoga_sk.recipe from-toml skfitter.toml` with checks added:
`tests/test_sk_recipe_mnte.py` keeps it equal to the conversion and runs it (slow: `PRAYOGA_SLOW_EXAMPLES=1`, about
3 minutes on two cores) - the fit starts from the published parameters and must give SKFitter's reported errors
(validation) and the model gap of the 10 Dec 2026 run (regression; the model's gap is wider than DFT's, a known limit
of this model).
