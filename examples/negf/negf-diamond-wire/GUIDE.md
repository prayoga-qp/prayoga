# Diamond wire from a DFT run: from Quantum ESPRESSO to transport

The whole chain of PRAYOGA in one project. The DFT illustrative project **Diamond - a wide gap** (dft-c, Quantum
ESPRESSO, PBE) was fitted in Tight Binding with an s p d Slater–Koster model, and that fit is the model here. The device
is a thin diamond wire, 2 × 2 cells across.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | C s p d, 2 neighbour shells, orthogonal; fitted to 4 valence + 4 conduction bands of dft-c | |
| Fit quality | RMSE ≈ 0.8 eV over the 8 bands | diamond is hard for a short-range SK model (see below) |
| Device | transport along a1, 2 × 2 cells across, 3 cells long | 216 orbitals: seconds to run |
| Energies | −10 … 10 eV, 201 points | the valence bands, the gap and the conduction bands |

## What to look for

* **A transport gap from −3.8 to 0.15 eV**: T = 0 there. Below, the valence channels; above, the conduction ones.
* **Many channels away from the gap** (up to 8): a 3D wire has many sub-bands.
* Energies are relative to **E_F of the DFT run**, which for an insulator Quantum ESPRESSO places near the top of the
  valence band; the gap therefore sits mostly *below* E = 0 here, not around it.

## Subtleties

* **The model is only as good as the fit.** An s p model with nearest neighbours cannot reproduce diamond's
  conduction bands (the textbook remedy is an extra s* orbital); adding d orbitals and a second shell brings the RMSE
  down to 0.8 eV but the conduction bands are still approximate. For transport near the band edges, fit fewer
  conduction bands or check the fit's bands first (open the DFT and Tight Binding illustrative projects to see).
* **Surfaces.** The wire's surfaces are bare: the model has no passivating hydrogen. Here the surface states lie
  outside the gap; in other materials (silicon) dangling bonds put states inside it.
* **A wire is not bulk.** Confinement in 2 × 2 cells (≈ 5 Å) changes the gap; a thicker wire approaches the bulk value
  (try 3 × 3, slower).
* **Non-orthogonal cell.** The fcc primitive vectors are at 60°: the wire's cross-section is a rhombus, not a square
  (see the 3D device view).

## Try this

* **A thicker wire (3 × 3)** - more channels, a gap closer to bulk (≈ 30 s).
* **LDOS in the gap** - which atoms carry states near the band edges.
