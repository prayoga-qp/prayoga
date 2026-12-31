## What this project shows

Gallium arsenide has the same bonds as silicon, but two different atoms - so instead of sp³ hybrids on the bonds,
this project puts **s and p functions on each atom**: eight in all, from the four valence bands and the bottom of the
conduction band. Gallium brings a full **3d shell** about 15 eV below E_F; those five bands are not part of the
model, so they are left out with **exclude_bands** before Wannier90 sees anything.

| Choice | Value | Why |
| --- | --- | --- |
| DFT run | the recipe of the DFT illustrative project *GaAs (zinc blende)* | its charge density is kept: a new run starts at the nscf |
| Mesh | 8 × 8 × 8 | 512 k-points (Advanced plan) |
| Projections | Ga: s, p; As: s, p | eight functions on the atoms |
| Bands | exclude 1-5, num_bands 14 | the Ga 3d bands out; the valence, conduction and a few more to choose from |
| Windows | outer −14 … 14.5 eV, frozen up to E_F + 1 eV | valence and the conduction-band bottom kept exactly |

## What to look at

* **Spreads and centres:** Ω = 17.42 Å²; every centre on its atom (s about 1.3–1.6 Å², p 2.1–2.7 Å²). Both the
  disentanglement and the localisation converge.
* **Results → Bands:** the valence bands within 2 meV RMS (10 meV at most) of DFT along the whole path. The
  conduction bands follow DFT, except a few states at the very top of the frozen window (up to 135 meV off at
  +0.9 eV) - the window ends inside the conduction band.
* **The run's warnings:** "the Davidson diagonalisation failed ... ran it again with diagonalization = 'cg'". The
  nscf on the full mesh without symmetry asks pw.x for many empty bands, which its default solver does not converge
  for GaAs; PRAYOGA switches to the slower, robust solver by itself (the DFT illustrative project met the same in
  its band step).
* **PBE gap:** about 0.5 eV, against 1.5 eV measured - the model inherits DFT's gap; a scissor in Model tools opens it.

## Try this

* **Frozen window up to E_F + 2 eV:** more of the conduction band is kept exactly; compare the band error above the
  gap. The check warns that the window's top cuts a band: GaAs's conduction bands leave no gap to put it in.
* **A coarser mesh (6 × 6 × 6):** 216 k-points, within the Base plan - faster, and the errors between mesh points grow.

Each "try this" project starts from this project's DFT run (its charge density included), so only the nscf,
pw2wannier90.x and wannier90.x run: about 15 minutes on 12 processes (most of it the nscf with the cg solver).
