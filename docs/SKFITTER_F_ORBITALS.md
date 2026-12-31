# SKFitter: f orbitals

SKFitter models can contain f orbitals (lanthanides, actinides, or any element), on the web and with SKFitter's command
line, with the same choices as for d.

## Orbitals

Real cubic harmonics in VASP's LORBIT = 11 order (m = -3 ... 3), so the DFT projections map one to one:

| name | fy3x2 | fxyz | fyz2 | fz3 | fxz2 | fzx2 | fx3 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| function | y(3x²−y²) | xyz | y(5z²−r²) | z(5z²−3r²) | x(5z²−r²) | z(x²−y²) | x(x²−3y²) |
| \|m\| | 3 | 2 | 1 | 0 | 1 | 2 | 3 |

Sets: `f` (all seven), `f_m0` (fz3), `f_m1` (fxz2, fyz2), `f_m2` (fxyz, fzx2), `f_m3` (fx3, fy3x2) - the sets that
stay together in uniaxial (hexagonal, trigonal, tetragonal) crystal fields - and the seven single orbitals. Quantum
ESPRESSO's l = 3 projections are mapped onto the same names. Presets: "f", "s + d + f", "p + f". Lanthanides and
actinides start with s + d + f (and "f" as the magnetic family).

## Parameters

* on-site `e_orbit<eq>_<El>_<set>` per chosen set;
* two-centre integrals (one per orbital pair and |m|, shared by all bonds, at d0; with overlaps `s_…` and distance
  exponents `eta_…` as for s, p, d): s-f `v_sfs` (`v_s*fs`), p-f `v_pfs` `v_pfp`, d-f `v_dfs` `v_dfp` `v_dfd`,
  f-f `v_ffs` `v_ffp` `v_ffd` `v_fff` (σ, π, δ, φ);
* spin-orbit `lambda_<El>_f` (λ L·S: j = 5/2 and 7/2, (7/2) λ apart), exchange `delta_spin_<El>_f`.

Defaults: f integrals start small with the usual Slater-Koster signs (sign (-1)^(l2+|m|+1)); bounds ±2 eV for f-f,
±4 eV for s/p/d-f, ±0.5 for f overlaps. The automatic electron count takes the s, d and f electrons of the free
rare-earth atom (e.g. Ce 4f¹ 5d¹ 6s²).

## How the f blocks are computed

The s, p and d Slater-Koster blocks are the usual closed forms. For f, SKFitter uses the general construction: along
the bond axis an orbital with (|m|, cos/sin) couples only to the same (|m|, cos/sin) on the other atom, with
V_{l1 l2 |m|}; for any other bond direction both shells are rotated into the bond frame
(`skfitter.sk_unit_blocks`, cached per direction). The same construction reproduces the s, p, d closed forms to
machine precision - checked by the tests for every pair and many directions - and the l = 3 angular-momentum
matrices come from the same polynomials (`skfitter.angular_momentum_matrices`; the generated p and d matrices equal
the hand-written ones). Reversed pairs follow V_{l2 l1 m} = (-1)^(l1+l2) V_{l1 l2 m}.

## Practical notes

* Include the neighbour shells that reach the f atoms: SKFitter's shells are global (the n shortest distances of
  the whole structure), so in compounds the rare-earth bonds may need more shells than the host.
* 4f bands are flat; the couplings are small. Spin-orbit is usually needed, and the f bands of DFT+U runs sit
  where U put them - the fit follows the DFT.
* Test data: `tests/test_skfitter_f.py`; a Quantum ESPRESSO f material (fcc Ce, CeO₂) can be made with
  `tools/qe_f_material/`.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
