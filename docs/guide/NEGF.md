# NEGF Transport: electrons through devices

**NEGF Transport** computes how electrons pass through a device - a ribbon, a wire, a junction - made from a
tight-binding model: the transmission T(E) and its open channels, current-voltage curves, where the states sit (LDOS),
and, self-consistently, the potential and charge under gates, magnetism at edges, and superconducting contacts.
It uses [Kwant](https://kwant-project.org) with the MUMPS solver on the server. The model comes from a Slater-Koster
fit, a Wannier90 run or a model file - so a path runs **DFT → Tight Binding (or Wannier functions) → NEGF Transport**,
all in PRAYOGA.

A project has five steps: **Model**, **Device**, **Gates**, **Contacts & fields**, **Calculation**. The walk-through
uses the illustrative project **Zigzag-Ribbon** (*NEGF Transport → Illustrative projects*): a perfect zigzag graphene
ribbon whose transmission counts its channels.

## 1 Model

| Source | What |
| --- | --- |
| Slater-Koster fit | a saved fit of one of your Tight Binding projects (a fit's **Use in NEGF Transport →** does the same) |
| Wannier run | a finished run of your Wannier projects (the model is copied in) |
| Wannier90 files | `_hr.dat` (two for a collinear spin-polarised run) with the `.wout`, or the `.win` and `_centres.xyz`; spin: none, collinear, spinors (the partner order is found); the DFT Fermi energy; a hopping cut-off and range |
| Model file | a `prayoga-tb-model` or `prayoga-sk-model` file |
| Continuum wire | a k·p band fitted to a band edge, on a grid (for large devices) |
| Textbook model | graphene, MoS₂, chains and the other textbook models, with their parameters |
| Wannier run (zip) | a Wannier run exported from another PRAYOGA server |

The step shows the model: atoms, orbitals per cell, spin (degenerate, collinear magnet, spin-orbit), orthogonal or not,
the cell. **Modify model** adds fields and shifts, as in Properties; **Find the edges** locates band edges. The
zigzag ribbon uses textbook p_z graphene: t = −2.7 eV, nearest neighbours, one orbital per atom.

## 2 Device

A two-probe device: a **transport direction** (a1, a2 or a3), the **length** of the central region, the **width**
along the other axes, the **lead unit** (how many cells make one period of a lead), and optionally a re-chosen cell (an
integer supercell matrix - armchair ribbons need a rectangular cell). The view draws the device by region (left lead,
device, right lead; 2D for flat devices, 3D otherwise) with its size in orbitals against your plan.

The **lead unit must be at least as long as the longest hopping** of the model: a Wannier model whose hoppings reach
three cells needs a lead unit of 3 (the *Silicon-Wannier90* project shows what happens otherwise).

Zigzag ribbon: direction **a1** (the edges are zigzag along a1 in graphene's 60° cell), width **8 cells** along a2
(8 chains, 16 atoms), length 4 cells, lead unit 1.

## 3 Gates (self-consistent runs)

Plane gates below, above or beside the device (distance, thickness, voltage, extent, the permittivity of the layer
between), presets (back, finger, split gates), temperature, Fermi level, doping, the grid of the Poisson solver and the
convergence. Magnetism: a mean-field Hubbard U per element and the starting state (electrostatics can be switched off
for Hubbard U alone). Side and top views show the atoms with the gates and dielectrics.

## 4 Contacts & fields

Superconducting contacts (the gap Δ, a tunnel barrier, temperature), a magnetic field B with the g-tensor, rotated in
a plane or swept, for normal-superconductor junctions, Majorana wires and Coulomb-blockaded dots.

## 5 Calculation

| Calculation | Gives |
| --- | --- |
| Transmission | T(E) with the open channels (spin-resolved T↑ / T↓ for a magnet) |
| I-V | Landauer current with a rigid band or a linear drop across the device; dI/dV in 2e²/h |
| LDOS | the local density of states per atom at one energy |
| Self-consistent | the NEGF-Poisson potential and charge (maps, cross-section, convergence), T(E) on it next to the flat-band T(E), moments with Hubbard U; a self-consistent bias sweep (I-V, potential profiles) |
| Superconducting | conductance with Andreev reflection, maps over field and energy, Coulomb diamonds over the gate |

The form shows the energies (or biases, fields, gate voltages) against your plan. **Run** shows progress, then the
plots and the numbers; **Download data (.zip)** (spec, result, CSV) and **Download figures (.zip)** (every plot as PNG
and SVG with a footer naming the calculation, the model's SHA-256, the project and the run). Earlier runs of the
project are listed below.

Zigzag ribbon, −3 … 3 eV in 301 points:

- **T = 1 from −1.33 to 1.33 eV**: one channel, carried by the zigzag **edge states** (the LDOS *Try this* shows them
  on the two edges);
- then **3 (from 1.33 eV), 5 (from 2.06 eV), 7 (from 2.54 eV)**: each new pair of sub-bands adds two channels;
- **T(E) = T(−E)**: nearest-neighbour p_z graphene is particle-hole symmetric (the *Graphene-Non-Orthogonal* project
  breaks it);
- T counts one spin: G = (2e²/h)·T.

Non-orthogonal fits work in every calculation: the overlap S enters the transmission (H − E·S) and the densities as
Mulliken populations.

## Illustrative projects

| Project | Shows |
| --- | --- |
| Zigzag-Ribbon, Armchair-Ribbon | conductance quantisation; armchair ribbons conduct only for 3p + 2 dimer lines |
| Graphene-Non-Orthogonal | a real fit with an overlap: T(E) loses its symmetry about E_F |
| Diamond-Wire-from-DFT, Iron-Spin-Wire-from-DFT | wires from fits of the DFT illustrative runs: a wide gap; two spins with different numbers of channels |
| Silicon-Wannier90, Bismuth-SOC-Wannier90 | Wannier models: the lead unit and the hopping range; spinor transmission in Kramers pairs |
| Zigzag-IV-Parity | with the bias across the device, an even-width zigzag ribbon carries a quarter of the rigid-band current |
| Gated-Ribbon-SCF | a finger gate: potential and charge found together, and how the screened gate changes T(E) |
| Zigzag-Edge-Magnetism | Hubbard U = \|t\|: opposite ferromagnetic edges, ±0.27 μB, a gap at E_F |
| NS-Contact-BTK, Majorana-Wire, Te-PdTe-Tunnel, Te-Wire-Coulomb-Diamonds | superconducting contacts: Andreev reflection, a topological wire, the regime of the Te/PdₓTe measurements |

Technical reference: docs/WEB_PLATFORM.md (NEGF Transport) and `negf/prayoga_negf`.

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
