# A Majorana wire: topological superconductivity, its gap closing and the quantized zero-bias peak

A semiconductor wire with spin–orbit coupling, on a superconductor and in a magnetic field, becomes a **topological
superconductor** when the Zeeman energy V_Z = g μB B / 2 exceeds √(Δ² + μ²) (Lutchyn et al., Oreg et al., 2010).
Its ends then hold Majorana zero modes, and a normal probe sees a **zero-bias peak of exactly 2e²/h** (resonant
Andreev reflection through the Majorana). This project shows the transition in a G(V, B) map.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | chain t = −10 meV, Rashba λ = 2.5 meV | an InSb-like wire; the spin–orbit field points along y |
| Device | 60 cells: barrier (cells 0–1), proximitized wire (2–59), superconducting lead | one wire end next to the probe |
| Superconductor | Δ = 0.25 meV (Al-like) on the wire and in the lead | the proximity gap |
| g, μ | g = 20, μ at the k = 0 band edge (−20 meV, where the Zeeman gap opens) | the transition at V_Z = √(Δ² + μ²) = Δ: B = 0.43 T |
| Field | B along x (the wire), no orbital effect | B across the spin–orbit field |
| Calculation | G(V, B), 0 … 1.5 T, with the wire's BdG gap | |

## What to look for

* **The gap closes and reopens** at B ≈ 0.43 T (tab "Gaps": the wire's BdG gap).
* **Above it**, a zero-bias peak of 1.000 × 2e²/h stays at V = 0 as B grows - quantized, not just a peak.
* **Below it**, the zero-bias conductance is small (the trivial gap).

## Subtleties

* **Topological or trivial?** A zero-bias peak alone is not proof: trivial Andreev bound states can stick to zero
  energy too. The signatures together are the gap closing and reopening, the quantized height, and the dependence on
  the field direction (try "B along the spin–orbit field").
* **The lead is part of the wire.** The superconducting lead continues the topological wire, so there is only one
  Majorana (at the probe end) and the peak is exactly 2e²/h. In a finite wire the two Majoranas overlap and split.
* **Scales.** Δ ≪ λ, t keeps the numbers realistic: B of a fraction of a tesla, biases of a fraction of a millivolt.

## Try this

* **B along the spin–orbit field** - no topological phase.
* **μ deep in the band** - the transition moves far beyond 1.5 T.
* **Rotate 1.2 T in the XY plane** - the peak disappears as B turns along y.
