# SKFitter references

Every `.bib` file in this folder is read (file-name order, then the order in the file); the papers are numbered
[1], [2], ... in that order. The web References page and the Slater-Koster pages use these numbers (read with
`prayoga_core.references`).

To add a paper, put its BibTeX entry in a `.bib` file here (any name, e.g. `skfitter.bib`) with a `keywords` field
naming what it is the source for:

| keyword | shown next to |
| --- | --- |
| `skfitter-fit` | the Slater-Koster tight-binding fit (the fit set-up) |
| `skfitter-soc` | "Include spin-orbit coupling" |
| `skfitter-wannier` | the Wannier90 / WannierBerri export |
| `skfitter-berry` | Berry curvature |
| `skfitter-ahc` | anomalous Hall conductivity |
| `skfitter-shc` | spin Hall conductivity (also vs temperature) |

Example:

```bibtex
@article{slater1954,
    author   = {Slater, J. C. and Koster, G. F.},
    title    = {Simplified LCAO Method for the Periodic Potential Problem},
    journal  = {Physical Review},
    volume   = {94}, number = {6}, pages = {1498--1524}, year = {1954},
    doi      = {10.1103/PhysRev.94.1498},
    keywords = {skfitter-fit},
}
```

An entry without keywords is still listed, just without a marker. Fields read: author, title, journal, volume,
number, pages, year, doi, url, keywords (the reader: `core/prayoga_core/references.py`). The labels of the
keywords are in `TAG_LABELS` there. The starting-value parameter sets cite their own references (shown when a set is
used); they are not listed here.
