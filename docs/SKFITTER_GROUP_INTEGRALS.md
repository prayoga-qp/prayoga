# Slater-Koster integrals per pair of orbital groups

SKFitter lets the orbitals of an element be split into symmetry groups: p into p_z and p_xy, d into dz2 / d_e1 / d_e2
(hexagonal and trigonal crystals) or d_t2g / d_eg (cubic), f into f_m0 ... f_m3. Each group gets its own on-site
energy, and can get its own exchange splitting (`magnetic_orbitals`, see `exchange_key`). Since October 2026 each
**pair of groups** also has its own two-centre integrals.

## The block of a bond

For group A (shell l1) on one site and group B (shell l2) on a site at R from it:

    H_AB(R) = sum_m V^{AB}_m U_m(R)[A, B]        m = sigma, pi, delta, phi  (0 ... min(l1, l2))

U_m are the Slater-Koster angular blocks of the whole shells (`sk_unit_blocks`, the general construction of
docs/SKFITTER_F_ORBITALS.md) restricted to the rows of A and the columns of B (`group_unit_blocks`). Reversed pairs
follow V_{l2 l1 m} = (-1)^(l1+l2) V_{l1 l2 m}.

## Names

* Between two whole families the integrals keep their standard names: `v_sps`, `v_pds`, `v_ddd`, `v_s*ps`, ...
* Otherwise `v_<A>.<B>.<m>` with the groups in key order (lower l first, then by name) and the group names without
  underscores: `v_pz.dz2.s`, `v_pxy.de1.p`, `v_dt2g.deg.d`, `v_s.pz.s`. Overlaps are `s_<...>`, per-shell integrals add
  `_<n>`, the decay law's exponent is `eta_<A>.<B>.<m>`.
* `family_integral_key` gives the standard integral a group-pair integral splits (`v_pz.dz2.s_1 -> v_pds_1`); the
  default bounds, starting values and parameter sets (Harrison, NIST, DFTB) use it.
* Only integrals that act on some bond are parameters: on a bond along z, for example, pz and pxy do not couple, and
  in-plane bonds do not couple dz2 and d_e1.

## Consistency

* With all integrals of the groups of a shell pair equal, the block is exactly the standard Slater-Koster block.
  `SKFitter.split_start(params)` turns a fit with coarser groups into starting values for the split model (every
  group-pair integral at the integral it splits, every group's on-site energy and exchange at its family's), so the
  split fit starts from the coarser model's bands.
* A split must respect the crystal symmetry: every group must be mapped onto itself by every symmetry operation of the
  crystal, in the Cartesian axes of the structure (`check_orbital_symmetry`; SKFitter refuses a model that breaks it).
  pz / pxy and dz2 / d_e1 / d_e2 need z along the 3-, 4- or 6-fold axis; d_t2g / d_eg need the cubic axes along x, y,
  z (a bcc cell given in rotated axes does not qualify).
* Spin-orbit coupling stays one lambda per family: L.S couples the groups of a shell (t2g with eg, pz with pxy).
* The split integrals go beyond the two-centre approximation: they take up crystal-field and three-centre effects that
  depend on how an orbital sits in the crystal. They stay labelled by symmetry, but they transfer less well to other
  bond geometries than the standard integrals.

## Older files

Fits and models from before this change named the split p integrals `v_pzpzs`, `v_pxpxp`, `v_spzs`, ...;
`migrate_legacy_keys` renames them on reading (the old p_xy-p_z cross term used the p_x-p_x integrals, so those also
start the new `v_pxy.pz.*`).

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
