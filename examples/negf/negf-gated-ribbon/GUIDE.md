# Gated ribbon: a self-consistent NEGF–Poisson calculation

A finger gate under the middle of a zigzag ribbon pulls charge into the ribbon (or pushes it out). The ribbon screens
the gate: the potential it feels and the charge it holds are found together, by iterating NEGF (charge from the
potential) and Poisson (potential from the charge) until they agree.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model / device | textbook p_z graphene, zigzag, 6 chains, 10 cells (≈ 30 Å) long | long enough for a gate that does not touch the leads |
| Fermi level μ | +0.3 eV | the ribbon is slightly n-doped, so it has carriers to screen with |
| Gate | below the ribbon, 5 Å away, 2 Å thick, +1 V, from x = 8 to 16 Å | a finger gate over the middle third |
| Dielectric | εr = 3.9 (SiO₂) between gate and ribbon | |
| Grid | 1 Å spacing, 6 Å of vacuum around the atoms | |
| Temperature | 300 K | |
| Convergence | max change of the potential < 1 meV, mixing 0.3 | |

## What to look for

* **Convergence in ≈ 6 iterations** (Convergence tab): the change of the potential falls from ≈ 800 meV to below 1 meV.
* **The potential map** - a well of ≈ −0.2 eV above the gate (electron energy lowered by +1 V), screened by the ribbon:
  far less than the 1 V on the gate.
* **Induced charge ≈ +0.6 electrons** in the device.
* **T(E) on the self-consistent potential vs the flat band**: the same staircase except a dip from −0.15 to 0 eV: there
  the gated region's edge band is pushed out of alignment with the leads', so the single channel is partly reflected.

## Subtleties

* **Why μ = 0.3 eV.** At μ = 0 (the Dirac point) an ideal zigzag ribbon still has its edge band and screens, but a
  doped ribbon converges faster and shows the effect more clearly.
* **Grid spacing.** 1 Å is enough for a p_z model; halving it costs 8 × the grid points (the plan limits the grid). The
  vacuum must hold the gate: the program extends the grid to reach it.
* **Mixing.** 0.3 is safe; at low temperature or high doping lower it if the history oscillates.
* **Leads are neutral and fixed.** The leads keep the bulk ribbon's potential; the gate must stay away from them
  (x range inside the device), or the device–lead boundary carries an artificial step.
* **Sign convention.** The plots show the potential energy of an electron, U = −eφ: a positive gate gives a negative U.

## Try this

* **Gate at −1 V** - a barrier instead of a well: −0.6 electrons, and the dip moves above E_F (0 to 0.13 eV).
* **A back gate over the whole length (+0.5 V)** - a shallower well under the whole device (≈ −0.12 eV): the leads are
  not gated, so the device still differs from them and a dip remains (−0.1 to 0 eV).
