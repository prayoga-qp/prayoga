# Fe - a ferromagnet

Spin-polarised bands and DOS, and a magnetic moment close to experiment.

**Result:** OK: a metal; 2.30 μB against 2.2 ± 0.15. **Reference:** PBE 2.2-2.3 μB per atom (experiment 2.22 μB).

**What it shows.** Spin-up and spin-down bands split by about 2 eV; the DOS tab shows the exchange-split d band, and
the run summary the moment (total, absolute and on the atom).

**Choices.** Collinear spin with a starting magnetisation of 0.5 on Fe (Magnetism tab). Without a starting moment pw.x
would stay non-magnetic.

**Lessons from the pilot.** 2.30 μB against 2.22 μB measured - the usual PBE result for iron. The magnetisation is now
read from pw.x's output and shown with each run.

## The run

| | |
| --- | --- |
| Protocol | balanced (SSSP 1.3.0 PBE efficiency) |
| Pseudopotentials | Fe: Fe.pbe-spn-kjpaw_psl.0.2.1.UPF |
| Cutoffs | 90 / 1080 Ry |
| SCF k-mesh | 16 × 16 × 16 |
| Spin | collinear |
| Bands (path) | 17 |
| Quantum ESPRESSO | 7.5 on 4 processes |
| Time | 172.8 s (scf 34.2 s, bands 22.2 s, projwfc 3.0 s, dos 107.9 s, dos_projwfc 5.0 s) |

The run's inputs and outputs are in *Download the run*; *Provenance* lists the files (with md5) and what to cite.
