# QE recipes for the remaining Fig. 2 systems (SKFitter paper)

Quantum ESPRESSO recipes (prayog-qe-recipe v1) for MoS2, MnTe and EuMn2Bi2 at the structures of the VASP
examples in examples/skfitter (mos2-TMDC-2D, MnTe-altermagnet, EuMnBi), so that every Fig. 2 fit runs
QE -> SKFitter -> Properties inside PRAYOGA (as tools/qe_soc_metals does for Fe and Pt).

| recipe          | spin          | U (eV)                 | pseudopotentials                       |
|-----------------|---------------|------------------------|----------------------------------------|
| mos2.json       | soc           | -                      | PseudoDojo 0.4 FR (Mo, S)              |
| mnte.json       | collinear AFM | Mn 3d 4.0              | PseudoDojo 0.4 SR (Mn, Te)             |
| eumn2bi2.json   | soc, AFM || z | Eu 4f 6.32, Mn 3d 4.16 | Dojo FR (Mn, Bi); SSSP PAW Eu (scalar) |

Eu has no fully relativistic file in the bundled libraries; pw.x runs the mixed set with Eu treated without
spin-orbit coupling (Eu2+ 4f7 has L = 0, the spin-orbit physics of EuMn2Bi2 is in Bi 6p). The recipe check
reports this as the warning pseudo.scalar_in_soc (an error only when no species is fully relativistic).

Submit them one at a time to the DFT project (one QE job per user), e.g. from the page with /api/jobs
{kind: "dft.qe", project_id, params: {recipe}} after /api/dft/check.
