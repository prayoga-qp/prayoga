# SKFitter: starting values from published parameter sets

A least-squares fit needs reasonable starting values and bounds. In the fit set-up, **Starting values and bounds
from** fills the parameter table from a published tight-binding parameter set instead of the defaults (on-site
energies at the DFT band centres, fixed guesses for the integrals). The fit then starts close to a physical model.

## The sets

| Set | Gives | Elements |
| --- | --- | --- |
| DFTB.org mio-1-1 | on-site energies, integrals and overlaps (Slater-Koster tables) | H C N O P S |
| DFTB.org 3ob-3-1 | same | H C N O F Na Mg P S Cl K Ca Zn Br I |
| DFTB.org pbc-0-3 | same | H C N O F Si Fe |
| DFTB.org matsci-0-3 | same (with d for Ti, Cu) | H B C N O Na Al Si P Ti Cu |
| NIST atomic reference data | on-site energies only (s, p, d and f) | H - U |
| Harrison universal + NIST | integrals V = η ħ²/(m d²) for s and p (s-d, p-d, d-d once the admin imports r_d); NIST on-site energies | H - U |
| NRL tight-binding | environment-dependent on-site energies, integrals, overlaps | the files the admin imports |

The admin can add sets (for example more DFTB.org sets, or the NRL files) - see below.

## How a set becomes starting values

- **On-site energies**: the set's value for the element and orbital family (NRL: at the atom's density in this
  structure; t2g and eg separately). s* sits 6 eV above s. f on-site energies come from NIST (all sets with f) and from
  DFTB files in the extended format; f integrals from extended DFTB files (Harrison's universal scheme has none).
- **One shift for all on-site energies**: the sets' energies are atomic (or have their own zero), the DFT bands are
  measured from E_F. All on-site energies are shifted by one constant so that they match the DFT band centres of the
  orbitals (projection-weighted mean energies) as well as possible. Without orbital projections in the DFT data, the
  shift puts the highest occupied atomic level 1 eV below E_F.
- **Integrals** (`v_*_0`, `s_*_0`): SKFitter has one value per orbital pair for all bonds, at the nearest-neighbour
  distance d0. The set's value is taken for every nearest-neighbour bond that carries the orbital pair (e.g. s on one
  atom, p on the other) and averaged; with more than one neighbour shell it is referred to d0 with the model's
  (d0/r)^η law. **η** (`eta_*`) comes from the slope of the set's integral.
- **Bounds** around each value: on-site ± 4 eV; integrals ± max(1 eV, 60 %); overlaps ± max(0.1, 50 %) within ±0.95;
  η ± 1.5.
- Parameters the set has nothing for (s*, spin-orbit λ, exchange δ, elements not in the set) keep their defaults.
  The table's **From** column shows which values came from the set.

When a set is used, the page shows what it covered, the shift, and **the references to cite** (the DFTB.org sets are
licensed CC BY-SA 4.0 and require their references in publications).

The sets come from SKFitter (`skfitter.params`; the shipped sets are part of the SKFitter package, with their sources
and licences); SKFitter's command line offers the same sets. (The SKFitter desktop window that also offered them was
retired in Phase E; PRAYOGA has no desktop programs.)

## Admin: Parameter sets

Admin → **Parameter sets** lists the sets (shipped, changed, added; switched off). Opening one:

- **Values**: the on-site energies per element (editable, except NRL whose on-site energies depend on the
  structure); the DFTB pair tables; Harrison's coefficients and the r_d table (add / change / remove).
- **Pair check**: two elements and a distance → both atoms' on-site energies and every integral (H, S, η) at that
  distance, to compare with the literature.
- **Import files** (checked and converted before anything changes):
  - DFTB: `.skf` files named like `C-H.skf`, or a `.zip` of them (e.g. a set downloaded from dftb.org / the
    github.com/dftbparams repositories). Units are converted from Hartree and bohr; signs are brought to the usual
    convention.
  - NIST: the table in the format of `nist_raw.txt` (`Z|configuration|1s=LDA,ScRLDA;...`, Hartree).
  - Harrison: a CSV `element,r_d` in Å (switches on s-d, p-d, d-d), optionally with term values
    `element,r_d,e_s,e_p,e_d,e_f` in eV (they replace the NIST on-site energies of those elements).
  - NRL: single-element parameter files (e.g. `si_par.spd` from esd.cos.gmu.edu/tb), or a `.zip` of them. Files with
    two atom types are not read yet; unlike pairs use the sign-preserving geometric mean of the two like-atom
    integrals.
  - "Replace the whole set" starts from an empty set; otherwise the files add to it or replace the same entries.
- **Description & licence**: name, description (shown to users), source, link, licence, citation (shown to users
  when the set is used), notes; **Offered in the fit set-up** switches a set on or off.
- **History**: every change keeps the previous version (restorable). **Back to the shipped version** undoes all
  changes to a shipped set; for an added set it is **Remove this set**.

**New set** creates an empty set of a kind (or a copy of another one), to import files into.

Changed and added sets are stored on the server in `PRAYOGA_PARAM_SETS_DIR` (`/data/files/param-sets` in the Docker
set-up), which `deploy/backup.sh` includes. Every change is in the audit log.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
