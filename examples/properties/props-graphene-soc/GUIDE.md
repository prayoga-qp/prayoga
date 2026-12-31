# Graphene with spin-orbit coupling: spin Berry curvature and spin Hall conductivity

**Shows:** the spin Berry curvature and the spin Hall conductivity of a spin-orbit-coupled model, on the s p fit of the
Tight Binding illustrative project **Graphene-Spin-Orbit** (Quantum ESPRESSO, λ fixed; RMSE ≈ 129 meV).

Graphene's intrinsic spin-orbit gap at K is only tens of μeV, but deeper in the bands the σ states at Γ (−3.1 eV)
are split by about **9 meV**: that is where the spin Berry curvature and the spin Hall conductivity live. With time
reversal and inversion every band is doubly degenerate: only the sum over a Kramers pair is meaningful.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Graphene-Spin-Orbit | C s p with spin, 16 orbitals |
| 2 Bands, ⟨σz⟩ | along the path | Kramers-degenerate bands; the σ bands meet at Γ near −3.1 eV |
| 3 Spin Berry curvature | path spacing 0.005 1/Å | Kramers pairs summed; largest around Γ near −3.1 eV |
| 4 SHC | **120 × 120 × 1**, E − E_F from −4 to 1 eV, **kT = 0.003 eV**, refinement | a peak of **≈ 60 (ħ/e) S/cm near −3.14 eV** |

## What makes the calculation work

* The 9 meV features need kT below them (0.003 eV) and a fine 2D mesh (n × n × 1); the refinement samples the hot
  spots.

## Try this

| Try | Result |
| --- | --- |
| SHC vs temperature at −3.14 eV | the peak washes out as kT passes the splitting |
| kT = 0.02 eV | a lower, broader peak |

Fit it yourself in **Graphene-Spin-Orbit** (Tight Binding - Illustrative Projects) and press *Continue in Properties*.
For the quantised spin Hall effect of a model gap, see the **Kane-Mele model**.
