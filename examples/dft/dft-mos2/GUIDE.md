# MoS2 - a 2D layer

A monolayer with vacuum: the gap becomes direct at K.

**Result:** OK: 1.794 eV against 1.67 ± 0.15. **Reference:** PBE (no spin-orbit) about 1.65-1.75 eV, direct at K. Experiment (optical) about 1.9 eV.

**What it shows.** In the monolayer the gap is direct at K (in the bulk it is indirect). One k-point along the vacuum,
the path Γ-M-K-Γ in the plane.

**Choices.** 20 Å between layers (vacuum about 17 Å), the bulk's in-plane lattice (3.16 Å).

**Lessons from the pilot.** 1.79 eV is a little above the usual 1.67-1.75 eV: the gap depends on the lattice constant
and the pseudopotentials (relaxed PBE lattices are slightly larger). With spin-orbit coupling the valence band at K
splits by about 0.15 eV - the "valley" physics of TMDCs (see *Try this*).

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Mo: Mo_ONCV_PBE-1.0.oncvpsp.upf, S: s_pbe_v1.4.uspp.F.UPF |
| Cutoffs | 35 / 280 Ry |
| SCF k-mesh | 12 × 12 × 1 |
| Spin | none |
| Bands (path) | 22 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 77.2 s (scf 12.1 s, bands 61.5 s, projwfc 3.5 s) |

Warnings of the run: bands: pw.x reported 2 eigenvalues not fully converged (usually among the highest empty bands; harmless unless they lie in the fitted window - then raise bands.nbnd)

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
