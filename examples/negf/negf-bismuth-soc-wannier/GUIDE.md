# Bismuth with spin–orbit coupling from Wannier90: spinors and Kramers pairs

Bismuth has strong spin–orbit coupling. Its Wannier model (10 spinor functions; TBmodels test data, Apache 2.0) mixes
the spins, so the model is a **spinor** model: every function has an up and a down component, and spin is not a good
quantum number.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | 10 spinor Wannier functions (5 Kramers pairs), hoppings above 10 meV kept | |
| Spin | spinor, partner order found automatically (interleaved: 1↑ 1↓ 2↑ 2↓ …) | the file does not say how the spins are ordered |
| Energies | as in the file (no Fermi energy given) | |
| Longest hopping | 4 cells | so the lead unit is 4 cells |
| Device | wire along a1, 2 × 2 cells across, 6 cells long | 240 orbitals |
| Energies | −8 … 6 eV, 71 points | |

## What to look for

* **Every T is even** (0, 2, 4, 8, 12): time-reversal symmetry pairs each channel with its Kramers partner.
* **A gap from −2.8 to 1.4 eV** - wider than the bulk bands' gap (−1.85 to 0.65 eV) because the wire is thin.
* **No T↑, T↓.** With spin–orbit coupling the spin-resolved transmission does not exist; only the total.
* The **Model step's yellow warning**: the Wannier centres sit up to 2.55 Å from the nearest atom.

## Subtleties

* **Random projections.** This Wannier90 run started from random projections, so the functions are not atomic
  orbitals: their centres lie between atoms, and all ten were assigned to one of the two Bi atoms. Bands and the
  transmission of a perfect wire are exact anyway. Where a device edge or a gate cuts, each function goes with the
  atom it was assigned to - for such a model, put gates and edges far from where it matters, or wannierise with atomic
  projections.
* **Spinor order.** Wannier90 writes the spinor functions either interleaved (1↑ 1↓ 2↑ …) or in blocks (all ↑, then all
  ↓). NEGF Transport tries both and keeps the one with the smaller spin-flip couplings; you can also set it.
* **No Fermi energy.** Energies are the DFT run's; the window is chosen from the bands.
* **Hubbard U** is not available for spin–orbit models (it would need non-collinear mean field).

## Try this

* **A thinner wire (1 × 1)** - fewer channels, still even.
