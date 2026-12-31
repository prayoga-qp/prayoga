# MnTe-Altermagnet: spin-split bands without a net moment

**Shows:** an altermagnet - a collinear antiferromagnet whose bands are nevertheless spin-split along some
directions - and a model in which every magnetic site has its own sign of the exchange splitting, read from the
MAGMOM of the DFT run.

## The material and the DFT data

Hexagonal MnTe (NiAs structure, space group P6₃/mmc): two Mn and two Te in the cell. VASP, PBE + U (U = 4 eV on
Mn d), collinear and spin-polarised, with the two Mn moments antiparallel (`MAGMOM = 4.5 -4.5 0 0`), so the net
moment is zero. The bands are computed in the plane kz = 0.3 (in units of the reciprocal vector) along Γ-K-Γ-M.

What makes MnTe an **altermagnet**: the two Mn sublattices are not related by a translation or by inversion, but by
a rotation (a six-fold screw axis) that also turns the Te octahedra around them. In an ordinary antiferromagnet
the up and down bands are the same everywhere. Here they are the same only on some lines and planes of the
Brillouin zone - Γ-K in this data - and split on others - Γ-M at kz ≠ 0, by up to about 0.8 eV. The
splitting is the same size as a ferromagnet's but comes with no net magnetisation and without spin-orbit coupling.

In step 1, choose **Spin: Overlaid** (or side by side): the spin-up and spin-down bands lie on top of each other
from Γ to K and back, and separate from Γ to M.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | VASP: `vasprun.xml`, `KPOINTS` | spin-polarised: the model is spin-doubled |
| 2 Set-up | Mn: **s, d**; Te: **p**; **magnetic orbitals: Mn d** | one exchange splitting δ(Mn, d); Mn s, see below |
| | bands **22 below / 8 above** E_F (all Te p and Mn d states, both spins) | |
| | **3 shells**, fixed η = 2.5, orthogonal, **Harrison**, δ(Mn, d) from 4 eV (0 - 8 eV), **Mn s from 6 eV (3 - 12 eV)** | |
| 3 Result | - | about **140 meV** (about **165 meV** within 0.5 eV of E_F); **δ(Mn, d) ≈ 7 eV** |
| 4 Export & properties | **Continue in Properties**: bands with spin weights | the spin splitting without a net moment |

The model line of step 2 reads **moments Mn1 ↑, Mn2 ↓**: the signs come from MAGMOM.

## What makes the fit work

* **The sign of each moment.** The exchange splitting adds +δ/2 to the spin-up and -δ/2 to the spin-down on-site
  energies of a site with its moment up, and the reverse on a site with its moment down. Both Mn share the one
  parameter δ(Mn, d) - they are the same kind of site, the symmetry of the crystal makes them equivalent - but with
  opposite signs. With the same sign on both (a ferromagnet) the model's up and down bands would split everywhere.
* **The window** holds every Te p and Mn d state, both spins: 22 below E_F (Te p, the occupied spin-up d of Mn1
  and spin-down d of Mn2) and the 8 computed above it (the empty d; the DFT run has only 23 bands per spin).
* **Where the splitting comes from.** Up and down electrons see the same hoppings but opposite on-site energies
  on Mn1 and Mn2. Their bands would be the same if a symmetry of the crystal swapped Mn1 and Mn2 while keeping k;
  the Te octahedra around the two Mn are rotated against each other, so on Γ-M no such symmetry exists and the
  bands split. The Slater-Koster hoppings carry the directions of the bonds, so the model knows this.
* **3 neighbour shells** (cut-off 4.27 Å): Mn-Te (2.96 Å), Mn-Mn along c (3.38 Å, opposite moments) and the Te-Te
  and in-plane Mn-Mn pairs (4.2 Å, same moments). With 2 shells the last two are missing and the fit fails (RMSE
  above 500 meV); 4 shells give the same result as 3.
* **Mn s, kept above the fitted bands.** The empty Mn 4s orbital is not among the fitted bands, but its hopping to
  Te p and Mn d shapes the upper valence bands: with it the error within 0.5 eV of E_F falls from about 215 to about
  165 meV, and at the high-symmetry points from about 220 to about 140 meV. It must start high (6 eV, bounds
  3 - 12 eV; it ends at the lower bound, 3 eV, just above the window): Harrison's set puts it about 2 eV above E_F, among the empty Mn d bands of the
  window, and the fit then pairs the wrong bands (about 310 meV). An exchange splitting on Mn s gains nothing.
* δ ≈ 7 eV is large because PBE + U pushes the occupied Mn d far below and the empty ones far above E_F.

## What the model shows

* On **Γ-K** the up and down bands of the model are degenerate (to 10⁻⁵ eV), as in DFT.
* On **Γ-M** they split, by up to about 0.65 eV (DFT 0.8 eV) - the altermagnetic splitting, reproduced by a model
  that knows only the crystal structure and the opposite signs of δ on the two Mn.
* The spin splitting of an altermagnet changes sign between directions (here: g-wave symmetry) and averages to zero
  over the Brillouin zone - no net moment.
* **What the model gets wrong: the gap.** On the path the model's gap is **1.89 eV**, DFT's **1.24 eV**: the top of
  the valence band lies about 0.2 eV too low and the bottom of the conduction band about 0.45 eV too high. That is
  why the error within 0.5 eV of E_F (about 165 meV) is larger than over the whole path (about 140 meV). The point of
  this example is the altermagnetic splitting, which the model reproduces; for anything that depends on the band
  edges (optical onset, doped transport) compare with the DFT bands first. With Mn d only (Try next) the gap is
  larger still, 2.16 eV.

## Try next

* **Mn d only** (untick Mn s): the fit takes under a minute instead of a few, with about 160 meV overall and 215 meV
  near E_F - compare the valence bands around Γ and towards M.
* Mn s from the set's starting value (remove the 6 eV start): about 310 meV - the s band sits in the window.
* Fit η (Set-up: fit the distance decay): more parameters, a slower fit and here no better result.
* 2 neighbour shells instead of 3: without the Te-Te and in-plane Mn-Mn hoppings the fit breaks down.

## References

* L. Šmejkal, J. Sinova and T. Jungwirth, Phys. Rev. X 12, 031042 (2022) - altermagnetism.
* J. Krempaský et al., Nature 626, 517 (2024) - the altermagnetic splitting of MnTe seen by photoemission.
* S. Lee et al., Phys. Rev. Lett. 132, 036702 (2024) - broken Kramers degeneracy in MnTe.
