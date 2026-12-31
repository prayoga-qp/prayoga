# Graphene-Spin-Orbit: spin-orbit coupling, spin Berry curvature and spin Hall conductivity

**Shows:** Quantum ESPRESSO files, an s + p model with spin-orbit coupling, fixing a parameter (λ) in the table, the
spin Berry curvature along the path and the spin Hall conductivity.

## The material and the DFT data

Graphene computed **fully relativistically** with Quantum ESPRESSO (PBE, `C.rel-pbe-n-kjpaw_psl.1.0.0`, 50/400 Ry,
24 × 24 k-points; `tools/qe_2d/run_qe_2d.sh graphene_soc`). Spin-orbit coupling shows in two places
(`soc_summary.txt`): the σ (px, py) bands at Γ split by **9.22 meV**, and a gap of **0.9 µeV** opens at the Dirac
point K (Kane-Mele). The bands are spinor bands: each band of a spin-free calculation appears twice.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | QE: `qe_bands.xml`, `qe_bands.in`, `qe_scf.out`, `qe_projwfc_up` | spin-orbit coupling is detected from the XML |
| 2 Set-up | C: **s, p**; spin-orbit coupling **on** | the atomic λ acts within the p shell |
| | bands **4 below / 1 above** E_F | 8 valence spinor bands and π\* |
| | 3 shells, fit η, non-orthogonal | |
| | Starting values: **Harrison**; **λ(C, p) fixed: start 0.0077, bounds 0.00769 - 0.00771** | see below |
| 3 Result | - | about **130 meV** overall, **7 meV** near E_F |
| 4 Export & properties | **Continue in Properties**: bands with ⟨σz⟩; **spin Berry curvature** (path spacing 0.005 1/Å); **spin Hall conductivity** k-mesh **120 × 120 × 1**, E − E_F from -4 to 1 eV, **kT = 0.003 eV** | |

## What makes the fit work

**λ is fixed, not fitted.** Spin-orbit effects in graphene are a few meV, far below the ~130 meV error of an s + p
fit, so the bands do not determine λ (a free λ ends at 0 or at its bound). It is taken from the one clear signature,
the 9.22 meV σ splitting at Γ. In the non-orthogonal model the overlap enlarges the splitting by about 1.2, so
**λ = 7.7 meV** reproduces 9.22 meV exactly. Fixing a value = giving it a very narrow range in the table.

## What makes the calculation work

* **Spin Berry curvature:** with time reversal the ordinary Berry curvature is zero, but the spin Berry curvature
  Ω^z_xy is not. Kramers pairs are summed. Sharp peaks appear where spin-orbit coupling splits bands that would
  otherwise touch: near Γ in the σ bands. A small path spacing (0.005 1/Å) is needed to see them.
* **Spin Hall conductivity:** a 2D cell needs **n × n × 1** k-points; 120 × 120 resolves the 9 meV features, and the
  smearing kT must be below them (0.003 eV). Result: a peak of about **60 (ħ/e) S/cm at -3.14 eV** (the σ bands at
  Γ), and **zero near E_F**: the µeV Kane-Mele gap is far too small for any k-mesh. The values are per volume of the
  cell with 20 Å of vacuum; multiply by 20 × 10⁻⁸ cm for the sheet conductivity.

## Try next

* Free λ (bounds 0 - 0.05) and fit: λ runs to a bound.
* Model at K: gap about 0.2 µeV vs 0.9 µeV in DFT - the rest comes from carbon d states, which the model lacks.

## References

* C. L. Kane and E. J. Mele, Phys. Rev. Lett. 95, 226801 (2005).
* M. Gmitra, S. Konschuh, C. Ertler, C. Ambrosch-Draxl and J. Fabian, Phys. Rev. B 80, 235431 (2009).
* G. Y. Guo, S. Murakami, T.-W. Chen and N. Nagaosa, Phys. Rev. Lett. 100, 096401 (2008).
