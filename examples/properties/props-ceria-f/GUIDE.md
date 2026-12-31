# Ceria: the empty 4f band

**Shows:** bands with s / p / d / f weights and the projected DOS of a material with a narrow f band, on the fit of
the Tight Binding illustrative project **Ceria-f** (Quantum ESPRESSO; Ce d f, O p; RMSE ≈ 105 meV).

In CeO₂ cerium gives up its four valence electrons: the O 2p band is full and the Ce 4f band is empty, a narrow band
in the gap between O 2p and Ce 5d.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Ceria-f | Ce d f, O p; 18 orbitals |
| 2 Bands, s / p / d / f weights | along the path | the flat f band **2.07 eV** above the O 2p band top |
| 3 Projected DOS by l | 24 × 24 × 24 | a sharp f peak; 12 electrons per cell below E_F (O 2p full) |

## Try this

| Try | Result |
| --- | --- |
| Scissor +0.5 eV | the empty states moved up (as a DFT+U or hybrid correction would): the gap on the path grows from 2.07 to 2.57 eV, the O 2p band unchanged |

Fit it yourself in **Ceria-f** (Tight Binding - Illustrative Projects) and press *Continue in Properties*.
