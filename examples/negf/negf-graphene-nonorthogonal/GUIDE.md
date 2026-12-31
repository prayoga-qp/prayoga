# Graphene from a non-orthogonal fit: overlap S and broken symmetry

The same zigzag ribbon as the Zigzag-Ribbon project, but the model is a real fit: the p_z bands of the
Graphene-Basic illustrative project (VASP), fitted with three neighbour shells and a **non-orthogonal** basis (an
overlap S between neighbouring orbitals). Two things change: the transport equations carry S, and the
electron-hole symmetry of the textbook model is gone.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | p_z, 3 neighbour shells, overlap S, fitted to VASP (RMSE ≈ 81 meV on the p_z bands) | a fit, not a textbook model |
| Device | zigzag, 8 chains, 4 cells | the same as Zigzag-Ribbon, for a direct comparison |
| Energies | −3 … 3 eV, 301 points | |

## What to look for

* **T = 1 from −0.40 to 0.98 eV** - the edge-state channel survives, but no longer centred on E_F.
* **T(E) ≠ T(−E).** Overlap and longer-range hoppings break the particle-hole symmetry: the staircase above E_F differs
  from the one below (compare with the Zigzag-Ribbon project's T(E)).
* **Even plateaus (2, 4, 6, 8) appear.** With third-neighbour hoppings the edge band is no longer flat: it disperses
  (3 channels from −0.92 to −0.40 eV, where the textbook ribbon had 1) and crosses energies where other sub-bands are
  open, so channels need not come in pairs.

## Subtleties

* **How S enters.** Kwant solves (E − H)ψ = 0. For a non-orthogonal basis the equation is (E·S − H)ψ = 0, so every
  hopping is given to Kwant as H_ij − E·S_ij, evaluated at each energy. The transmission is then exact; densities and the
  LDOS are **Mulliken populations** n_i = Re(ρS)_ii, which include the overlap with neighbours - so the LDOS of a
  non-orthogonal model can be slightly negative on some atoms at some energies. That is a property of Mulliken
  analysis, not an error.
* **The fit decides the physics far from E_F.** The fit used only the p_z bands near E_F (model-states filter); above
  ≈ 2 eV the model is extrapolating.
* Everything else - LDOS, self-consistent gates, Hubbard U - works with S too (try the LDOS).

## Try this

* **LDOS at E_F** - the edge states with Mulliken populations.
* **The armchair ribbon** of the same model - 8 dimer lines: is it still metallic once longer-range hoppings are in?
