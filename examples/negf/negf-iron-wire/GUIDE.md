# Ferromagnetic iron wire from a DFT run: spin-resolved transmission

The DFT illustrative project **bcc iron** (dft-fe, spin-polarised Quantum ESPRESSO) fitted in Tight Binding with an s d
model that has its own exchange splitting for each orbital family. The model is collinear-magnetic, so Kwant can keep
the two spins apart and the transmission comes per spin: T↑ and T↓.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | Fe s d, both magnetic (exchange splitting fitted), 2 neighbour shells; 5 bands below and 1 above E_F per spin | |
| Fit quality | RMSE ≈ 0.34 eV | an s d model without p orbitals and spin–orbit coupling: qualitative |
| Device | bcc Fe wire along a1, 2 × 2 cells across, 3 cells long | |
| Spin | automatic: spin-resolved when the model is a collinear magnet | |
| Energies | −3 … 3 eV, 121 points | the d bands around E_F |

## What to look for

* **T↑ ≠ T↓.** The two spins see different numbers of channels: the exchange splitting shifts the d bands of one spin
  against the other. At E_F: T↑ = 6, T↓ = 2.
* **The spin polarisation of the conductance**, P = (T↑ − T↓)/(T↑ + T↓) = (6 − 2)/8 = 0.5 at E_F.
* T↑ + T↓ = T (the total).

## Subtleties

* **Spin-resolved needs a collinear model.** With spin–orbit coupling, spin is not conserved and T cannot be split
  per spin (the Iron-Magnetic Tight Binding project adds SOC: then only the total T exists).
* **Which spin is "up".** "Up" is the spin the fit calls up; check the model's moments, not the label.
* **An s d fit of iron is rough** (no 4p, one band above E_F). It shows the physics - exchange-split d bands carry a
  spin-polarised current - not the numbers of real iron.
* **Leads are the same magnet.** Both leads are this ferromagnetic wire with parallel moments: this is not a spin valve.

## Try this

* **A thinner wire (1 × 1)** - T↑ = 5, T↓ = 1 at E_F: P = 0.67. The polarisation depends on the cross-section.
* **The total only** (spin off) - what a spin-blind calculation sees.
