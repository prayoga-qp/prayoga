# Cu - a metal

A simple metal: bands crossing the Fermi level and a full d band below it.

**Result:** OK: a metal. **Reference:** A non-magnetic metal; the d band lies about 2-5 eV below E_F.

**What it shows.** Bands crossing E_F (no gap), and in the DOS tab the narrow, full 3d band a few eV below E_F with the
broad s band through it.

**Choices.** Smearing is essential for a metal (Marzari-Vanderbilt, 0.01 Ry); the density of states is computed on a
denser k-mesh (0.1 Å⁻¹) in an extra non-self-consistent run.

**Lessons from the pilot.** The DOS runs (pw.x nscf plus projwfc.x) cost about as much as the SCF here; the run-time
estimate includes them.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Cu: Cu.paw.z_11.ld1.psl.v1.0.0-low.upf |
| Cutoffs | 90 / 720 Ry |
| SCF k-mesh | 16 × 16 × 16 |
| Spin | none |
| Bands (path) | 13 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 72.8 s (scf 10.1 s, bands 10.2 s, projwfc 2.5 s, dos 46.7 s, dos_projwfc 3.0 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
