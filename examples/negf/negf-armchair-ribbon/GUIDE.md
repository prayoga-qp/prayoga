# Armchair graphene ribbon: metallic every third width

An armchair ribbon is metallic or semiconducting depending only on its width. In the nearest-neighbour p_z model a
ribbon with N dimer lines across is metallic when **N = 3p + 2** (5, 8, 11, 14, …) and has a gap otherwise. This
project is 8 dimer lines wide: metallic. The "try this" variations make the 6, 10 and 14 line ribbons, so the rule
can be checked by running four devices.

## The set-up and why

| Setting | Value | Why |
| --- | --- | --- |
| Model | textbook p_z graphene (t = −2.7 eV) | the rule is a property of this model |
| Cell | supercell rows (1 2 0), (1 0 0), (0 0 1) | a rectangular cell: its first vector a1 + 2 a2 runs along an armchair direction |
| Transport direction | the new a1 | the edges along it are armchair |
| Width | 4 cells along the new a2 = 8 dimer lines | each rectangular cell holds 2 dimer lines across |
| Energies | −1 … 1 eV, 201 points | the gap (or its absence) around E_F |

## What to look for

* **8 lines: T = 1 at E_F** - a single channel through the Dirac point, no gap.
* **6 or 10 lines: T = 0 in a window around E_F** - the gap: 1.34 eV for 6 lines (±0.67 eV), 0.92 eV for 10 lines
  (±0.46 eV); it shrinks roughly as 1/width.
* **14 lines: metallic again.**

## Subtleties

* **Counting the width.** The rule is in dimer lines, not in cells or atoms. With this supercell one cell across is
  2 dimer lines, so only even line numbers can be made: 6, 8, 10, 14 (8 and 14 are 3p + 2).
* **The cell must be re-chosen** (Device step → cell). In the fit's own cell, transport along a1 always gives zigzag
  edges. The supercell matrix has determinant −2: the new cell holds two of the original cells (4 atoms).
* **Beyond this model the rule softens.** With longer-range hoppings or edge relaxation (DFT), the "metallic" 3p + 2
  ribbons open a small gap too. A fit with more neighbours (Tight Binding illustrative projects) shows it.
* The gap is a **transport gap**: no channel of the lead exists there. A finite device could still have states
  inside it - not a perfect ribbon like this one.

## Try this

* **6, 10 and 14 dimer lines** - semiconducting, semiconducting, metallic.
