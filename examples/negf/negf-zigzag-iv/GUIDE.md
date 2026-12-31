# Zigzag ribbon I–V: the even-width blocking

The Landauer current through a perfect zigzag ribbon with a bias V between its leads. With a **linear potential
drop** across the device, an even-width zigzag ribbon (6 chains here) carries much less current than the rigid-band
picture predicts, while an odd-width one (5 chains) carries all of it. The reason is a symmetry selection rule, not
a barrier.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | textbook p_z graphene | |
| Device | zigzag, 6 chains wide, 6 cells long | even width: the blocking shows |
| Calculation | I–V, −1 … 1 V, 11 points | |
| Potential | linear drop | the bias falls linearly from +V/2 (left lead) to −V/2 (right lead) across the device |
| Temperature | 300 K | the leads' Fermi functions |
| dE | 5 meV | the energy step of the bias window |

## What to look for

* **6 chains, linear drop: I(1 V) ≈ 19 μA**, against ≈ 77 μA in the rigid-band picture (try "Rigid band").
* **5 chains, linear drop: I(1 V) ≈ 70 μA**, close to its rigid-band value (try "Odd width").
* **I(−V) = −I(V)** in every case: the device is symmetric.

## Why

At E_F the single channel of a zigzag ribbon is the edge-state band. Its states have a definite parity under the
mirror through the ribbon's centre line: below E_F (π) one parity, above E_F (π*) the other. Under bias the left
lead's occupied states that fall in the bias window are π* states while the right lead offers π states at the same
energies. For an **even** number of chains the mirror is a symmetry of the whole device, so π and π* cannot couple:
the transmission in the bias window is suppressed (Z. Li et al., Phys. Rev. Lett. 100, 206802 (2008)). For an odd
number of chains the mirror maps the ribbon onto a shifted copy and the rule does not apply.

## Subtleties

* **Rigid band vs linear drop.** "Rigid band" shifts the leads' Fermi levels and nothing else: I = (2e/h)∫T(E)[f_L − f_R]dE
  with the zero-bias T. It cannot see the blocking. "Linear drop" puts the bias potential on every atom of the device
  and recomputes T(E, V) at each bias - slower (≈ 20 s here) but it is the first step towards a self-consistent
  calculation (the SC I–V of the gated-ribbon project).
* **The linear drop is an assumption.** A real ribbon screens the bias; the self-consistent potential decides where
  it drops.
* **dE.** The bias window is integrated on a grid of step dE: 5 meV is fine at 300 K; at 4 K use 1 meV or less.
* Currents are for **both spins** (factor 2 in G₀ = 2e²/h).

## Try this

* **Odd width (5 chains)** - no blocking.
* **Rigid band** - the same 6-chain ribbon without the potential in the device: no blocking.
