## What this project shows

With **spin-orbit coupling** spin is no longer a good quantum number: up and down mix, and each Wannier function is
a two-component **spinor**. Iron's eighteen s, p, d spinors come from one Wannier90 run, and PRAYOGA keeps their
**spin matrices σ(R)** with the model, so a Zeeman or exchange field acts on the real spin of each function rather
than on a "pure up / pure down" guess. This is the model for spin-orbit physics of a ferromagnet - magnetic
anisotropy and the anomalous Hall effect in Properties.

| Choice | Value | Why |
| --- | --- | --- |
| DFT run | the recipe of the DFT illustrative project *Fe with spin-orbit coupling* (moment along z) | its charge density is kept; its spin (spin-orbit) gives spinors |
| Mesh | 8 × 8 × 8 | 512 k-points (Advanced plan) |
| Projections | Fe: s, p, d | eighteen spinor functions |
| Bands | exclude 1-8, num_bands 32 | the 3s, 3p semicore spinors out |
| Windows | outer −10 … 32 eV, frozen up to E_F + 6 eV | as for collinear iron |

## What to look at

* **Spreads:** Ω = 16.04 Å²; the ten d spinors about 0.45 Å² on the atom, the eight s and p spinors 1.4-1.5 Å²
  and 1.3 Å from it, as in collinear iron.
* **Results → Bands:** 7.8 meV RMS along the path in the frozen window, 75 meV at most - closer to DFT than the
  collinear model, on a coarser mesh. The spin-orbit gaps where bands of opposite spin cross are in the model.
* **Spin degeneracy:** the check stays off - with a magnetic moment, time reversal is broken and the DFT states do
  not come in Kramers pairs (the report says so). For a non-magnetic spin-orbit material it would measure how well
  the model keeps them.
* **Spin matrices:** the results list σ(R); a Zeeman field in Model tools uses them.
* **The warnings:** "the disentanglement did not converge" comes from how this run was written, not from the model:
  PRAYOGA before issue 39 wrote the recipe's `dis_conv_tol: 1e-9` into the .win as 0, so wannier90 ran all 6000
  iterations (its .wout shows "Convergence tolerence 0.000E+00"). Ω_I had stopped changing (last fractional change
  3.9 × 10⁻¹⁰, below 1e-9): with the tolerance written correctly the disentanglement stops early and the warning does
  not appear; the model shipped here is unchanged. Also: two of the s-p spinors (3 and 4, 1.48-1.49 Å²)
  sit just above the "3 × the median spread" mark, and 2.2 meV hoppings at the edge of the
  Wigner-Seitz supercell say that 10³ would describe the model's range better.

## The anomalous Hall conductivity (Properties recipe)

The recipe behind the paper's Fig. 3 is in PRAYOGA's repository,
`examples/wannier/wannier-iron-soc/properties_recipe.yaml`: σ_xy of this model with the native engine, 60 × 60 × 60
with three levels of adaptive refinement, kT = 0.01 eV, E_F ± 0.2 eV - **−749.8 S/cm at E_F**, checked against
−750 ± 10 S/cm (the converged value of issue 37, from 60³ to 120³ and two refinement thresholds; Wannier90's
tutorial 18 gives 757 in size and Wang et al. 2006 about 750). The magnetisation is along +z, so σ_xy is negative
(tutorial 18 is magnetised along −z). A second calculation is the engine check: WannierBerri's tb route on 40³ at
kT = 0 without refinement (−629.35 S/cm), the same number the native engine gives on that mesh. Open it in
Properties → Properties recipe with this project's Wannier run as the model; about 5 minutes on 2 cores. Without
refinement a single mesh is not converged here (hot spots near E_F): compare 40³ and 60³ unrefined.

## Try this

* **A finer mesh (10 × 10 × 10):** shorter hoppings at the supercell edge - about an hour on 12 processes.
* **Frozen window up to E_F + 4 eV:** fewer s-p states kept exactly; compare the band error and the s-p spreads.

The DFT run took about 6 minutes on 12 processes; the Wannier run (nscf, pw2wannier90.x, wannier90.x) about 4
minutes on 24 processes, two thirds of it wannier90.x. This project does not include the
.chk (34 MB) and the subspace spin: "more iterations" needs a run of your own; the model file keeps σ(R) and r(R),
and "the model again" keeps them.
