# Zigzag graphene ribbon: conductance quantisation

A perfect zigzag ribbon, 8 carbon chains wide, between two leads made of the same ribbon. Nothing scatters, so
the transmission T(E) counts the open channels: a staircase of whole numbers. It is the first calculation to run
in NEGF Transport, and the reference every other device is compared with.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | textbook p_z graphene: nearest neighbours, t = −2.7 eV, on-site 0 | one orbital per atom; the exact answer is known |
| Transport direction | a1 | along a1 the edges of the ribbon are zigzag |
| Width | 8 cells along a2 (8 zigzag chains, 16 atoms) | wide enough for several plateaus, small enough to run in seconds |
| Length | 4 cells | for a perfect ribbon the length does not matter: T is the same for 1 cell or 100 |
| Lead unit | 1 cell | nearest-neighbour hoppings reach only the next cell |
| Energies | −3 … 3 eV, 301 points | the plateaus around E_F; the step 0.02 eV resolves them |

## What to look for

* **T = 1 from −1.33 to 1.33 eV.** One channel, carried by the **edge states**: zigzag edges have a nearly flat
  band at E = 0 localised on the edge atoms. A ribbon this narrow is never insulating in this model.
* **Odd plateaus: 1, 3 (from 1.33 eV), 5 (from 2.06 eV), 7 (from 2.54 eV).** Every new pair of sub-bands adds two
  channels. Each step sits where a sub-band of the ribbon starts (a band edge of the lead). Near ±2.7 eV = |t| (the van
  Hove energy of graphene, where the bands are flattest) the count briefly reaches 8.
* **T(E) = T(−E).** The p_z model with only nearest-neighbour hopping is particle-hole symmetric (a bipartite lattice,
  on-site 0). The non-orthogonal illustrative project breaks this symmetry.
* The **open channels** in the result equal T exactly: in a perfect device every channel transmits fully.

## Subtleties

* **Which edge you get depends on the cell, not on a switch.** The fitted graphene cell has a1 and a2 at 60°: a ribbon
  along a1, repeated along a2, has zigzag edges. Armchair edges need a re-chosen (rectangular) cell - see the
  armchair illustrative project.
* **Energies are relative to E_F of the model** (here the Dirac point, E = 0).
* **Step edges are sharp.** At an energy exactly on a band edge the lead is singular; the program then moves that
  point by 10⁻⁷ eV. A non-integer T right at a step (6.55 at ±2.70 eV) is a point on the edge, not a mistake.
* T counts **one spin** for a spin-degenerate model: the conductance is G = (2e²/h)·T.

## Try this

* **A wider ribbon** - more plateaus, closer together (sub-band spacing ∝ 1/width).
* **The LDOS at 0.05 eV** - where the channel at E_F lives: on the two zigzag edges.
* **A longer lead unit** - T does not change: a lead is only the periodic ribbon, however its unit is chosen.
