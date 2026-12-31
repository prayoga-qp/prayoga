# MoS2-TMDC: a transition-metal dichalcogenide with spin-orbit coupling

**Shows:** the classic 2D semiconductor family (TMDCs) in its layered bulk form: Mo d orbitals split by the
trigonal-prismatic crystal field (entered as three separate orbital sets), S p, spin-orbit coupling, the
spin-orbit splitting of the valence band at K, and the spin Hall conductivity.

## The material and the DFT data

2H-MoS₂, the bulk crystal from which single MoS₂ layers are exfoliated (space group P6₃/mmc): two S-Mo-S layers
per cell, c = 12.44 Å, six atoms. VASP, PBE, spin-orbit coupling (non-collinear, no moments), bands along
Γ-M-K-Γ-A-L-H-A | L-M | H-K. The file is trimmed for the repository (the DOS block and the spin parts of the
projections removed, every third k-point of the path kept).

DFT: an indirect gap of **0.97 eV** (valence-band top at Γ, 0.5 eV below the E_F of the file; conduction-band
bottom between Γ and K), a direct gap of 1.64 eV at K, and at K the top valence band **split by 0.15 eV** - the
spin-orbit splitting that makes the K and K′ valleys of a MoS₂ layer carry opposite spins.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | VASP: `vasprun.xml`, `KPOINTS` | spin-orbit coupling detected: bands are counted in Kramers pairs |
| 2 Set-up | Mo: **dz², d_e2 (dxy, dx²-y²), d_e1 (dxz, dyz)**; S: **pxy, pz** | the crystal field of the trigonal prism splits Mo d into these three sets: one on-site energy each |
| | bands **4 below / 2 above** E_F (pairs) | the valence and conduction bands at the gap |
| | **5 shells** (cut-off 4.1 Å), fixed η = 2.5, orthogonal | includes the S-S hopping between the layers (3.59 Å) |
| | **TB electrons 28** | S p full (24), Mo d² (2 × 2): the model's E_F falls in the gap |
| | **Harrison**; on-site energies of Mo started at -1 / 0.5 / 3 eV with bounds (dz² below e′ below e″); λ(Mo, d) from 0.075 eV (0 - 0.3), λ(S, p) from 0.05 eV | see below |
| | least squares, **3 starts, 60 evaluations** | the fit stays within a few minutes |
| 3 Result | - | about **115 meV** over the window; **λ(Mo, d) ≈ 0.12 eV** |
| 4 Export & properties | **Continue in Properties**: bands with ⟨σz⟩; spin Berry curvature along the path; **spin Hall conductivity** σ^z_xy: k-mesh **40 × 40 × 10**, E − E_F from -2 to 1 eV, kT = 0.02 eV, refinement | |

## What makes the fit work

* **Symmetry-adapted d orbitals.** In the trigonal prism around Mo the five d orbitals split into dz² (a′₁),
  (dxy, dx²-y²) (e′) and (dxz, dyz) (e″). Entered as one set "d", they would share one on-site energy and the fit is
  much worse (RMSE about 270 meV). As three sets each has its own energy.
* **Bounds that keep the physical order** dz² < e′ < e″: without them the fit finds another minimum with a similar
  RMSE in which the valence band at K has the wrong orbital character - and then λ(Mo, d) has almost no effect on
  it, so the spin-orbit splitting at K is wrong. With the order kept, the valence band at K is Mo e′ and λ(Mo, d)
  sets its splitting, as in the three-band model of Liu et al.
* **A window at the gap** (4 + 2 pairs): the deeper S p bands would need a richer model; the bands that matter for
  transport and optics are fitted well.
* **5 shells**: with 3 shells the layers do not talk to each other and the bands have no dispersion along Γ-A.

## What the model shows

| | DFT | model |
| --- | --- | --- |
| indirect gap | 0.97 eV | 0.91 eV |
| direct gap at K | 1.64 eV | 1.52 eV |
| splitting of the top valence band at K | 0.15 eV | 0.25 eV |

* **Spin Hall conductivity** σ^z_xy vs E_F: zero in the gap and while E_F lies only in the valence band around Γ
  (down to about -1.0 eV); it switches on when E_F reaches the
  spin-split valence bands at K (-1.0 eV in the model, -1.07 eV in DFT) and is largest, about **-150 (ħ/e) S/cm**,
  near -1.8 eV. In a single layer the K valley is the top of the valence band, which is why hole-doped MoS₂ layers
  are studied for spin and valley Hall effects.
* Bulk 2H-MoS₂ has inversion symmetry and time reversal: every band is doubly degenerate and the ordinary Berry
  curvature is zero; the spin Berry curvature is not.

## Try next

* Orbitals Mo: **d** (one set) instead of the three sets: compare the RMSE.
* λ(Mo, d) fixed at 0.075 eV (bounds 0.0749 - 0.0751): the splitting at K becomes 0.15 eV, as in DFT, at the same
  RMSE (about 116 meV) - the bands of the window hardly determine λ, so the free fit can leave it too large.
* **Spin Berry curvature** along the path (in Properties): largest around K.

## References

* G.-B. Liu, W.-Y. Shan, Y. Yao, W. Yao and D. Xiao, Phys. Rev. B 88, 085433 (2013) - three-band model of MX₂.
* E. Cappelluti, R. Roldán, J. A. Silva-Guillén, P. Ordejón and F. Guinea, Phys. Rev. B 88, 075409 (2013) - tight-binding
  model of single- and multi-layer MoS₂.
* W. Feng, Y. Yao, W. Zhu, J. Zhou, W. Yao and D. Xiao, Phys. Rev. B 86, 165108 (2012) - intrinsic spin Hall effect in
  group-VI dichalcogenides.
* K. F. Mak, C. Lee, J. Hone, J. Shan and T. F. Heinz, Phys. Rev. Lett. 105, 136805 (2010) - MoS₂ becomes a direct-gap
  semiconductor as a single layer.
