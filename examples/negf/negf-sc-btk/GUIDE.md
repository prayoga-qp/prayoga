# Normal metal – superconductor contact: Andreev reflection and the BTK curves

An electron from the normal side with an energy inside the superconducting gap cannot enter the superconductor as
a quasiparticle. It is reflected as a hole, and a Cooper pair enters the superconductor: **Andreev reflection**,
which carries charge 2e. Blonder, Tinkham and Klapwijk (BTK, 1982) worked out the conductance of such a contact
with a barrier of any strength. Here the same physics comes out of the Bogoliubov–de Gennes (BdG) scattering
problem on a tight-binding chain, with no fitting.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | 1D chain, one s orbital, t = −1 eV | the simplest metal: one channel per spin |
| Device | 10 cells; left lead normal, right lead superconducting | the right lead *is* the superconductor |
| Superconductor | Δ = 0.2 meV | Δ ≪ bandwidth: the BTK limit |
| Barrier | 1 eV on cell 5 (gate of step 4) | transmission τ = 1 / (1 + (V/2t)²) = 0.8 |
| Calculation | G(V) of the left lead, −0.6 … 0.6 mV | G = (e²/h)(N − R_ee + R_he), shown in 2e²/h |

## What to look for

* **Inside the gap**, G = 2τ² / (2 − τ)² = 0.889 × 2e²/h: Andreev reflection, reduced by the barrier.
* **Coherence peaks** at |V| = Δ = 0.2 mV.
* **Far above the gap**, G tends to the normal-state value τ = 0.8.
* Show the Andreev part R_he / 2 in the legend: it carries all the subgap current.

## Subtleties

* **Units.** G is in 2e²/h; N, R_ee and R_he count both spins (e²/h each), so a clean contact gives G = 2 inside the gap.
* **Bias = energy.** The bias V is the energy eV of the incoming electrons; the superconductor is grounded.
* **Temperature** smears G(V) with the derivative of the Fermi function and shrinks Δ(T) if T_c is set.

## Try this

* **No barrier** - G = 2 inside the gap: every electron comes back as a hole.
* **A strong barrier** - tunnelling: G(V) follows the BCS density of states.
* **At 1 K** - the thermal smearing of the same curve.
