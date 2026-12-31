# Zigzag edge magnetism: mean-field Hubbard U

The flat edge band of a zigzag ribbon is unstable to magnetism. With an on-site repulsion U (mean-field Hubbard
model), each edge becomes ferromagnetic and the two edges point opposite ways. A gap opens at E_F, and the ribbon
that was metallic becomes an insulator.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model / device | textbook p_z graphene, zigzag, 8 chains, 6 cells | |
| Hubbard U | 2.7 eV on C (U = \|t\|) | a common mean-field value for graphene |
| Starting state | automatic (staggered: the two sublattices opposite) | the antiferromagnetic ground state |
| Magnetic leads | yes | the leads are solved first, as the infinite ribbon, so device and leads agree |
| Electrostatics | off | magnetism alone: no gates, no Poisson |

## What to look for

* **Edge moments ±0.27 μB** on the outermost atoms (Moments tab), decaying into the ribbon; total moment 0.
* **A gap in T(E) from −0.22 to +0.22 eV** where the non-magnetic ribbon had T = 1.
* **T↑ = T↓**: in the antiferromagnetic state both spins see the same transmission.
* **Convergence in 1 device iteration**: the leads (11 iterations) already carry the answer.

## Subtleties

* **The starting state chooses the solution.** Mean field has several self-consistent states: antiferromagnetic
  (edges opposite), ferromagnetic (edges parallel) and non-magnetic. Each starting state converges to the nearest one.
  "Automatic" uses the staggered state on a bipartite lattice, which converges to the ground state here.
* **Leads must be magnetic too.** With non-magnetic leads, the device's edge magnetism would end abruptly at the leads,
  scattering both spins. Solving the leads first as the periodic ribbon avoids that.
* **Mean field overestimates order.** In a real ribbon quantum fluctuations reduce the moments, and in a narrow 1D
  system true long-range order is destroyed at finite temperature. The mean-field answer is the textbook picture
  (Fujita 1996; Son, Cohen, Louie 2006), not the last word.
* **Every U > 0 gives a moment** here: the edge band is flat, so the Stoner criterion is always met. The moment and the
  gap grow with U.

## Try this

* **U = 1.35 eV** - smaller moments (0.22 μB), a smaller gap (±0.10 eV).
* **Ferromagnetic start** - parallel edges: a metal (T↑ = T↓ = 1 at E_F), and T↑(E) = T↓(−E): the majority spin's
  edge band moved below E_F (3 channels from −0.34 to −0.26 eV), the minority's above (0.27 to 0.35 eV).
