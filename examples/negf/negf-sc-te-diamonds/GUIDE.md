# Te nanowire: Coulomb diamonds from rate equations on a continuum model

The gate map of the Te/PdₓTe measurements (slide 1, V_d × V_TG at B_z = 2 T) shows diamonds of zero conductance with
regular sizes: the wire, weakly coupled at both ends, is a **quantum dot** that changes its charge one carrier at a time.
A non-interacting NEGF calculation cannot give this - it needs the **charging energy** E_C. Here the wire's levels come
from a continuum model of the Te hole band, and constant-interaction **rate equations** give the current.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | continuum hole band: masses 0.11, 0.11, 0.26 mₑ, radial spin–orbit 20 meV nm | Te near H; fit it to the Wannier model for real numbers |
| Grid | 65 nm circle, 10 nm grid (37 points per slice), 30 slices = 300 nm | real size at small cost |
| Leads | PdₓTe (Δ 0.3 meV, B_c,z = 1.4 T) on both sides | at 2 T they are normal |
| Charging | E_C = 0.3 meV, lever arm 0.05 | the diamonds' scale |
| Levels | the 6 levels of the closed wire nearest μ (−2.6 meV, just inside the hole subbands) | with the 2 T Zeeman term |

## What to look for

* **Diamonds** of zero dI/dV, touching at zero bias where two charge states are degenerate.
* **Heights**: the addition energy E_C + Δε for each charge state (the result lists them).
* **Lines** outside the diamonds: excited levels entering the bias window.

## Subtleties

* **Sequential tunnelling only.** Γ ≪ kT: cotunnelling inside the diamonds, Kondo and Andreev processes are not included.
* **Levels from the model** include the field (Zeeman with the g-tensor of step 4) and the gate of step 4; the gate swept
  here is the lever-arm gate of the rate equations.
* **At zero field** the contacts are superconducting and the diamonds open by 2Δ per superconductor - try it.
* **The parameters** of the hole band are a starting point: fit them to the Te Wannier model at H (Model step, Continuum
  wire, "Fit to a band edge") after a scissor correction of the DFT gap.

## Try this

* **At zero field** - Coulomb blockade inside the superconducting gap.
* **A larger charging energy** - bigger diamonds.
* **Rates from the wavefunctions** - lines of different strength.
