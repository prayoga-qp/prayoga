# Platinum-SOC-QE: a per-shell fit of fully relativistic platinum and its spin Hall conductivity

**Shows:** the chain inside PRAYOGA - a Quantum ESPRESSO run with spin-orbit coupling (DFT project *Pt - strong
spin-orbit coupling in a metal*), a Slater-Koster fit with **hopping integrals per neighbour shell** and a fitted λ,
and the intrinsic spin Hall conductivity (SHC) in Properties.

## The material and the DFT data

fcc Pt, a = 3.943 Å, PBE, PseudoDojo fully relativistic file (5s 5p semicore, 18 electrons). The bands agree with the
VASP data of *Platinum-SOC* to 16 meV after a 0.09 eV shift of E_F.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | QE files of the DFT project | spinor bands, orbital projections |
| 2 Set-up | Pt: **s, p, d**; spin-orbit coupling **on**, λ fitted | the 5d splitting is large enough to be fitted |
| | bands **5 below / 0 above** E_F (10 valence spinor bands) | the semicore 5s 5p bands stay out |
| | **4 shells, hoppings per neighbour shell** (45 parameters) | fcc Pt needs more than a distance law |
| | **Emphasise the bands near E_F**: weight 10, window 1 eV | the SHC comes from the bands near E_F |
| | Starting values: a decay-law fit converted to the shells (in the parameter table) | a warm start (two stages) |
| 3 Result | - | about **28 meV** overall, **16 meV** within 0.5 eV of E_F; **λ(Pt, d) ≈ 0.57 eV** |
| 4 Export & properties | **Continue in Properties**: bands, spin Berry curvature, **SHC** on a 40³ mesh | σ^z_xy(E_F) ≈ **2100 (ħ/e) S/cm** |

## What makes the fit work

* **Hoppings per shell.** The decay law gives about 100 meV and puts the bands near E_F more than 100 meV off; the
  SHC then comes out at 1300 (ħ/e) S/cm. With independent integrals per shell the bands near E_F are within 16 meV.
* **λ is fitted.** Here the spin-orbit splittings (several tenths of an eV) are much larger than the band errors, so
  the fit determines λ(Pt, d) well (0.57-0.58 eV, close to the atomic 5d value). λ(Pt, p) runs to its bound: the p
  bands lie mostly outside the fitted window and it has little effect.

## How it compares

| | σ^z_xy(E_F) |
| --- | --- |
| this fit (QE) | 2113 (ħ/e) S/cm |
| the VASP-based fit (*Platinum-SOC*, per shell) | 2085 (ħ/e) S/cm |
| the decay-law fit of *Platinum-SOC* | 1321 (ħ/e) S/cm |
| first principles (Guo et al., Phys. Rev. Lett. 100, 096401 (2008)) | about 2000 (ħ/e) S/cm |

The two DFT codes agree through the model to 1.3 %, and both are within 6 % of the first-principles value.
