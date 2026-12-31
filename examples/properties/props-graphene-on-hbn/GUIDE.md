# Graphene on hBN: tall Berry curvature from a small gap

**Shows:** how a small gap concentrates the Berry curvature into very tall, narrow peaks - and why the path spacing
must resolve them - on the fit of the Tight Binding illustrative project **Graphene-on-hBN** (Quantum ESPRESSO; RMSE
≈ 73 meV overall, ≈ 3 meV near E_F), made by that project's SKFitter recipe: the last step of a recipe chain (below).

The hBN substrate makes graphene's two carbon sites inequivalent: a gap of **33 meV** opens at K and K′. The
curvature of a massive Dirac cone peaks at ~(ħv/Δ)², so a gap a hundred times smaller than hBN's makes peaks ten
thousand times taller.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Graphene-on-hBN | C, B, N p_z |
| 2 Berry curvature, path | **spacing 0.001 1/Å** | peaks of the occupied bands up to **~5.4 × 10⁴ Å²** at K and K′, opposite in sign |
| 3 Wilson loops | circles around K and K′ | Berry phases ∓1.2 π (occupied bands, largest loop) |
| 4 Chern numbers | 200 × 200 | **C = 0**; valley Chern **∓0.72** |

## What makes the calculation work

* The peaks are a few thousandths of 1/Å wide: with the default spacing of 0.01 1/Å the path steps over them (Try
  this). 200 × 200 plaquettes resolve the valley Chern numbers.
* Some bands touch away from K (the per-band Chern numbers are marked "not defined"); the occupied set is gapped.

## Try this

| Try | Result |
| --- | --- |
| Path spacing 0.01 1/Å | the peaks missed or cut |
| WannierBerri cross-check | the same tall peaks |

Fit it yourself in **Graphene-on-hBN** (Tight Binding - Illustrative Projects) and press *Continue in Properties*.

## The recipe chain: Quantum ESPRESSO -> SKFitter -> Properties

Each step of this example is a recipe, and each names what it starts from by its SHA-256:

| Step | Recipe | Starts from |
| --- | --- | --- |
| DFT | the Quantum ESPRESSO recipe `graphene_hbn` (DFT module, ready-made recipes) | the structure |
| Tight Binding | `examples/skfitter/graphene-on-hbn/skfitter_recipe.yaml` | the DFT run's files (`source.sha256`) |
| Properties | `properties_recipe.yaml` (this project) | the fitted model (`source.model_sha256` = the SKFitter recipe's `model_sha256`) |

The model of this project is the one the SKFitter recipe made (its `source` names the recipe), with the carbon above
boron lower in energy - as DFT's projections at K say (98 % of the valence state there). **The fit itself does not
fix which carbon is lower:** it matches band energies, and both carbons are species C, so the swapped ordering fits
the bands about as well and a rerun can land on either. A rerun gives a model with a different SHA-256 - the
Properties recipe then warns and runs. A model with the carbons swapped still gives C = 0 and C_K = −C_K′, but not
this project's valley Chern: v1.0.0rc1's rerun of the recipe (23 Dec 2026) gave +0.28 instead of −0.72. Check which
carbon is lower (the fit's on-site energies) before using a refit's valley numbers.
