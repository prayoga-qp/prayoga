# Silicon from Wannier90: long hoppings and the lead unit

A model that did not come from a Slater-Koster fit: the Hamiltonian of bulk silicon in 8 sp³ Wannier functions (Quantum
ESPRESSO + Wannier90; the TBmodels test data, Apache 2.0). NEGF Transport reads the `_hr.dat` file with the geometry
(`.win` + `_centres.xyz`) and the `_wsvec.dat` file, and puts every Wannier function on its nearest atom.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | 8 Wannier functions (sp³ hybrids on the Si–Si bonds), hoppings above 10 meV kept | |
| Energy zero | the valence-band maximum (6.23 eV in the file) | Wannier90 files carry no Fermi energy: it is entered on import |
| Longest hopping | 3 cells along each lattice vector | Wannier functions spread: hoppings reach far |
| Lead unit | **3 cells** | must be at least the longest hopping along the transport direction |
| Device | wire along a1, 2 × 2 cells across, 5 cells long | |
| Energies | −4 … 4 eV, 81 points | |

## What to look for

* **No transport gap.** Bulk silicon has a gap of 0.6 eV above E = 0 in this model, but the wire conducts there: its
  bare surfaces carry **dangling bonds**, broken sp³ hybrids whose states lie in the gap, and they form bands along
  the wire. This is real physics of unpassivated surfaces - in experiments silicon wires are passivated with hydrogen
  or oxide, which moves these states out of the gap. A tight-binding model cut from bulk has no passivation unless
  you add it.
* The **Model step's summary**: kind Wannier90, longest hopping 3, 2 atoms with 4 functions each - the bond-centred
  functions were assigned to atoms 0.80 Å away, which is normal for sp³ hybrids (no warning).

## Subtleties

* **The lead unit.** Kwant couples a lead only to its neighbouring unit. A hopping that reaches 3 cells needs a lead
  unit of at least 3 cells; with 1 cell the device is refused and the Device step offers "Set the lead unit to 3"
  (try it: the "lead unit 1" variation).
* **The hopping cutoff trades accuracy for speed.** At 10 meV, 82 small blocks are dropped and the reach is 3; keep
  everything and the reach grows (and so does the device). Check the bands if you raise the cutoff.
* **A model is only valid where it was made.** These Wannier functions describe bulk silicon. At a surface the
  real electronic structure relaxes and reconstructs; the cut model keeps the bulk hoppings and simply removes the
  missing neighbours. Use such devices to learn the mechanics, and fit a surface or a passivated wire for numbers.
* **E_F.** Every energy in the files is the DFT run's absolute energy. Enter the Fermi energy (or, as here, the VBM)
  when importing, or the interesting window sits at +6 eV.

## Try this

* **Lead unit 1** - see the refusal and the fix offered.
* **A thicker wire (3 × 3)** - more bulk channels; the surface channels in the gap remain.
