# Te nanowire with PdₓTe contacts: tunnel spectroscopy in a magnetic field

The measurements on Te nanowires with two Pd contacts (which alloy into superconducting PdₓTe) show a conductance gap
whose edge sits at about ±0.6–0.7 mV, closing near 1.2–1.5 T for B along the wire and near 0.8–1 T across it, with a
180° period when the field is rotated at 0.9 T. Peak conductances are only 0.1–0.3 × 2e²/h: the contacts are in the
**tunnel regime**. This project reproduces that regime with tier-2 tunnel spectroscopy.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | effective 1D chain, t = −10 meV | a stand-in for the wire's lowest band (see Subtleties) |
| Device | 10 cells, both leads superconducting (PdₓTe), the wire proximitized | S–wire–S |
| Contacts | Δ = 0.3 meV each, T_c = 4.5 K, critical fields 0.9, 0.9, 1.4 T | edge at Δ₁ + Δ₂ ≈ 0.6 mV; z closes at 1.5× the field of x, y |
| Method | tunnel spectroscopy: a BCS–Dynes contact (γ = 0.01 meV) tunnels into the wire, G_N = 0.25 × 2e²/h | the measured regime |
| Calculation | G(V, B) with B along z, 0 … 2 T, at 50 mK | slide 2 |

## What to look for

* **The gap edge** at ±0.6 mV at B = 0 (the probe's Δ plus the wire's induced Δ), G ≈ 0 inside.
* **Along z** the edge moves in and the gap closes near 1.4 T; above, G ≈ G_N everywhere.
* **Along x or y** (try them) it closes near 0.9 T; **rotating** 0.9 T in XZ modulates it with a 180° period.

## Subtleties

* **Two sources of anisotropy.** Here the critical-field tensor of the thin PdₓTe contacts makes z different from x and
  y; an anisotropic g-tensor of the wire is the other candidate (step 4, g-tensor). Both are quadratic in B, so both
  give a 180° period - the period alone does not tell them apart, nor does it prove a topological mode.
* **The model.** The chain is a placeholder for the wire's band. For an atomistic wire use the Te Wannier model
  (spinor Te p functions) with a scissor for the measured 0.33 eV gap; the contacts, field and tunnelling stay as here.
* **Coulomb diamonds** in the gate maps need the charging energy and rate equations (a later phase); the charging
  energy entered in step 4 is kept with each run.
* **Compare with measurement.** Open the measured map (CSV) under the result's "Compare with measurement" tab: the gap
  edges of both and their closing fields are fitted side by side.

## Try this

* **B along x**, **B along y** - the other two maps of slides 3 and 4.
* **0.9 T rotated in XZ** and **in XY** - the angle sweeps.
* **At 1.5 K** - Δ(T) and thermal broadening.
