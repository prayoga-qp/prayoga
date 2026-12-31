# Si - an indirect gap

The textbook semiconductor: an indirect gap from Γ to near X, which PBE makes about half as large as measured.

**Result:** OK: 0.575 eV against 0.61 ± 0.15. **Reference:** PBE about 0.6 eV, indirect (Γ → near X); Materials Project mp-149. Experiment 1.17 eV.

**What it shows.** The valence band top is at Γ, the conduction band bottom about 85 % of the way to X, so the gap is
*indirect*. The density of states (DOS tab) shows the gap and the s-like bottom and p-like top of the valence band.

**Choices.** The *balanced* protocol: SSSP efficiency files, their tested cutoffs and a k-mesh with 0.2 Å⁻¹ between
points. Smearing (Marzari-Vanderbilt) works for an insulator too and lets the same recipe run metals; the gap is read
from the band path, not from the smearing.

**Lessons from the pilot.**
- PBE gives 0.58 eV against 1.17 eV measured: the "band-gap problem" of semi-local functionals, not an error of the run.
  Hybrid functionals or GW are needed for a quantitative gap.
- The checks once warned that 30 Ry was "below the 43.7 Ry suggested" by the file's header. SSSP tests its files and
  recommends 30 Ry: the library's tested value now counts, the header's only when no library lists the file.
- The run took longer than estimated (38 s against 23 s): for very short runs the start-up of each program dominates.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Si: Si.pbe-n-rrkjus_psl.1.0.0.UPF |
| Cutoffs | 30 / 240 Ry |
| SCF k-mesh | 11 × 11 × 11 |
| Spin | none |
| Bands (path) | 12 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 38.0 s (scf 4.0 s, bands 11.2 s, projwfc 2.0 s, dos 18.1 s, dos_projwfc 2.5 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
