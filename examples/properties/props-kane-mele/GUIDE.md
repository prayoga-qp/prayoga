# Kane-Mele model: the quantum spin Hall effect

**Shows:** a time-reversal-invariant topological insulator: no charge Hall effect (C = 0), but a spin Hall conductivity
quantised at −e²/h per sheet - and the transition to a trivial insulator.

The Kane-Mele model (PRL 95, 226801 (2005); here without the Rashba term) puts graphene's intrinsic spin-orbit coupling
on the next-nearest-neighbour bonds, i λ_SO ν σ_z: spin up sees a Haldane model with φ = 90°, spin down its
time-reversed copy. S_z is conserved, so the two spins can be counted separately. With **λ_SO = 0.06 eV** the gap is
6√3 λ_SO ≈ **0.62 eV**.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | Textbook model: Kane-Mele, λ_SO = 0.06 eV, λ_v = 0 | 4 orbitals (p_z up and down on A and B) |
| 2 Bands, ⟨σz⟩ | along the path | every band doubly degenerate (time reversal and inversion) |
| 3 Spin Berry curvature | path spacing 0.005 1/Å | peaks at K and K′ |
| 4 SHC | **240 × 240 × 1**, E − E_F from −1 to 1 eV, kT = 0.002 eV, refinement | **σ^z_xy = −1 e²/h per sheet** in the gap |
| 5 Chern numbers | 60 × 60 | **C = 0**: the two spins cancel |

## What makes the calculation work

* The spin Hall conductivity converges slowly near a small gap: 60 × 60 gives about −1.2 e²/h for λ_v = 0.2 eV; with
  **240 × 240 and adaptive refinement** it is −1.000. Keep the refinement on.
* The quantisation holds because S_z is conserved; with a Rashba term (M3h) it would not be exact.
* σ in (ħ/e) S/cm uses the cell volume with 20 Å of vacuum; the sheet value is in e²/h.

## Try this

| Try | Result |
| --- | --- |
| λ_v = 0.2 eV | still topological (λ_v < 3√3 λ_SO = 0.31 eV): −1 e²/h, a smaller gap |
| λ_v = 0.4 eV | trivial: σ^z_xy = 0 in the gap |
| λ_SO = 0 | plain graphene with spin: no gap, no spin Berry curvature |

## References

* C. L. Kane and E. J. Mele, Phys. Rev. Lett. 95, 226801 (2005) and 95, 146802 (2005).
