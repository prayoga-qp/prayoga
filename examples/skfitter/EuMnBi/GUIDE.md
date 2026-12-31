# EuMn2Bi2-Magnetic-f: f, d and p orbitals, antiparallel moments and strong spin-orbit coupling

**Shows:** the most demanding set-up of the illustrative projects - three elements and ten atoms, Eu 4f, Mn 3d
and Bi 6p orbitals in one model, exchange splitting on two elements with antiparallel moments read from MAGMOM, the
large spin-orbit coupling of Bi - fitted to a **non-collinear** DFT run (one list of spinor bands, not up / down).

## The material and the DFT data

EuMn₂Bi₂ (Eu(MnBi)₂, trigonal, space group P-3m1): layers of Eu between MnBi slabs in which the Mn form a puckered
honeycomb. The cell is doubled along c (c = 15.8 Å) to hold the antiferromagnetic order: 2 Eu, 4 Mn, 4 Bi. VASP,
PBE + U (6.32 eV on Eu f, 4.16 eV on Mn d), spin-orbit coupling, non-collinear with the moments along z:

| Site | Moment (MAGMOM, z) |
| --- | --- |
| Eu1 (z = 0), Eu2 (z = ½) | +10, -10: Eu layers alternate |
| Mn3, Mn5 (one slab) and Mn4, Mn6 (the other) | +5, -5 and +5, -5: antiparallel within each slab |
| Bi | none |

The bands along Γ-M-K-Γ-A-L-H-A come in degenerate pairs: the antiferromagnetic order keeps the combination of
inversion and time reversal, so the bands cannot show the magnetism as up / down bands. The occupied Mn 3d (the flat
bands near -6 eV) and the empty Mn 3d (0.5 - 3.5 eV) are the two spin directions of the Mn moments; the occupied Eu
4f is the flat band near -2.7 eV; the empty 4f of Eu lies above all the computed bands (no f weight up to +3.2 eV).
Bi p makes the dispersive valence bands.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | VASP: `vasprun.xml`, `KPOINTS` | non-collinear with moments in MAGMOM: magnetic orbitals can be chosen |
| 2 Set-up | Eu: **f**; Mn: **d**; Bi: **p** | 46 orbitals, a 92 × 92 Hamiltonian |
| | **magnetic orbitals: Eu f, Mn d** | the model becomes magnetic; the model line shows **moments Eu1 ↑, Eu2 ↓, Mn3 ↑, Mn4 ↑, Mn5 ↓, Mn6 ↓** |
| | bands **29 below / 10 above** E_F (pairs) | below: Bi p (12 pairs), Eu 4f up (7), Mn 3d up (10); above: the empty Mn 3d |
| | **TB electrons 58** | the 58 states above - Bi p full, one spin of Eu 4f and of Mn 3d |
| | **13 shells** (cut-off 4.95 Å), fixed η = 2.5, orthogonal | see below |
| | **Harrison**; δ(Mn, d) from 7 eV (0 - 12); **δ(Eu, f) from 10 eV, at least 8 eV**; **λ(Bi, p) fixed at 1.25 eV** | see below |
| | least squares, **2 starts, 40 evaluations** | each evaluation diagonalises 140 matrices of 92 × 92: the budget keeps the fit to several minutes |
| 3 Result | - | about **160 meV**; δ(Mn, d) ≈ 6.5 eV; the occupied Eu 4f near -2.6 eV |
| 4 Export & properties | **Continue in Properties**: bands with element weights | Eu f, Mn d, Bi p |

## What makes the fit work

* **Magnetism from MAGMOM, not from the bands.** A non-collinear run has one list of spinor bands, so the fit
  cannot see the exchange splitting as distinct up and down bands. Ticking magnetic orbitals makes the model
  magnetic; each site's δ gets the sign of its moment in MAGMOM (z component). The model and the DFT run then
  have the same magnetic order, and the bands are still counted in pairs.
* **Neighbour shells are distinct distances.** Mn-Bi alone gives four shells (2.92 - 2.95 Å), Mn-Mn and Eu-Bi four
  more (3.37 - 3.42 Å). Bi-Bi and Mn-Mn in the plane (4.8 Å) need 13 shells; without them the Bi p bands have almost
  no dispersion (a test fit with 6 shells: about 280 meV).
* **δ(Eu, f) at least 8 eV.** With δ(Eu, f) free the fit reaches about 120 meV by pulling the empty Eu 4f down to
  about +1.3 eV, into the conduction bands where DFT has no f states at all - a better number, a wrong model. The
  lower bound keeps the empty 4f above the fitted window; the fit ends at the bound.
* **λ(Bi, p) fixed.** The fitted bands barely determine it (free fits end anywhere between 0.2 and 0.9 eV), while
  spin-orbit coupling of Bi 6p is large and well known; 1.25 eV is a typical atomic value. λ(Eu, f) and λ(Mn, d)
  are fitted.

## What the model shows

* Like DFT, the model's bands come in degenerate pairs (to 10⁻⁵ eV) although it is magnetic: inversion through a
  point between the layers takes every moment onto an opposite one, so inversion combined with time reversal is a
  symmetry. With all moments up (a ferromagnet) the same parameters split the pairs by up to 0.4 eV.
* Ordinary Berry curvature and anomalous Hall conductivity vanish for the same reason; the model can be used for
  spin Hall or spin Berry curvature calculations (in Properties, Advanced plan; slow for a 92-orbital model).
* **What the model gets wrong: E_F.** DFT has bands at E_F along the path (its smallest gap there is 4.5 meV); the
  model has a **gap of 0.61 eV** around E_F - its valence bands end 0.11 eV below E_F, its conduction bands start
  0.50 eV above. That is the large error within 0.5 eV of E_F (about 360 meV, against about 160 meV over the path).
  Use the model for the magnetic order, the Mn d and Eu f levels and the Bi p bands, not for quantities set at E_F
  (conductivities, Fermi-surface properties).

## Try next

* Untick Eu f as a magnetic orbital: one exchange splitting fewer; watch where the Eu 4f band goes.
* δ(Eu, f) free (bounds 0 - 14 eV): the lower RMSE (about 120 meV) and the misplaced empty 4f described above; the
  gap at E_F grows to 0.79 eV.
* Add **Eu d** (Eu: d, f): the empty Eu 5d bands (fitted near +2.8 eV) give the bands more dispersion - about 84 meV
  overall, 94 meV at the high-symmetry points and 129 meV within 0.5 eV of E_F - and the gap at E_F shrinks to
  0.38 eV, but stays open; λ(Eu, d) grows to about 0.58 eV, and the fit takes several times longer.
* Add **Mn s** (started at 6 eV, bounds 3 - 12 eV, as in MnTe-Altermagnet): the gap at E_F shrinks to 0.15 eV (about
  127 meV overall), but the Mn s energy of one of the two Mn classes - left free - ends at -0.5 eV: an empty 4s pulled
  down to E_F, the same trap as a free δ(Eu, f). With Eu d and Mn s together: about 79 meV overall, 115 meV near
  E_F, gap 0.33 eV.
* None of these closes the gap at E_F: it is a limitation of this basis. (Not tried: Bi s, or weighting the bands
  near E_F.)

## References

* The f-orbital Slater-Koster construction used here: `docs/SKFITTER_F_ORBITALS.md` in the PRAYOGA repository.
* W. A. Harrison, *Electronic Structure and the Properties of Solids* (Freeman, 1980; Dover, 1989) - the starting
  values.
