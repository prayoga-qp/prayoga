# 2H-MoS₂: spin-orbit splitting and the spin Hall conductivity

**Shows:** the spin-orbit splitting of a TMDC valence band and its spin Hall conductivity, on the fit of the Materials
illustrative project **MoS2-TMDC** (VASP, bulk 2H-MoS₂ with spin-orbit coupling; RMSE ≈ 148 meV).

Bulk 2H-MoS₂ has inversion symmetry (two layers per cell): with time reversal every band stays doubly degenerate and
the ordinary Berry curvature vanishes. The spin Berry curvature does not, and neither does the spin Hall
conductivity. The top valence band at K is split by spin-orbit coupling (0.15 eV in the DFT) - in a single layer the
same splitting makes K and K′ carry opposite spins (see the **MoS₂ three-band model**).

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of MoS2-TMDC | Mo d (trigonal prismatic sets), S p, spin-orbit; 44 orbitals |
| 2 Bands, ⟨σz⟩ | along the path | an indirect gap of about 1.0 eV on the path; the split valence band at K |
| 3 Spin Berry curvature | along the path | largest around K |
| 4 SHC | **40 × 40 × 10**, E − E_F from −2 to 1 eV, no refinement (about 20 s) | zero in the gap; finite once E_F is in the valence band (hole doping) |

## Try this

| Try | Result |
| --- | --- |
| With adaptive refinement | the hot spots sampled finely (as the Slater-Koster fit's former step 4 did): a more converged curve, several times slower |
| kT = 0.05 eV | the features washed out, the trend kept |

Fit it yourself in **MoS2-TMDC** (Tight Binding - Illustrative Projects) and press *Continue in Properties*.

## References

* W. Feng, Y. Yao, W. Zhu, J. Zhou, W. Yao and D. Xiao, Phys. Rev. B 86, 165108 (2012).
