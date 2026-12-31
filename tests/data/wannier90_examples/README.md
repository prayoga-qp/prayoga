# Wannier90 tutorial data for the Wannier engine (prayoga_wannier)

Taken from the Wannier90 3.1.0 release (https://github.com/wannier-developers/wannier90, `examples/` and
`test-suite/`), GNU General Public License version 2 (`LICENSE-Wannier90.txt`). Unchanged except that the large text
files are gzip-compressed.

| Files | From | Used for |
|---|---|---|
| `si11.win`, `si11.amn.gz`, `si11.mmn.gz`, `si11.eig.gz` | `test-suite/tests/testw90_example11_1` | route B (interface files → `wannier90.x`): bulk Si, 12 bands → 4 bond-centred Wannier functions (`select_projections`), 4×4×4 mesh, `length_unit = bohr` |
| `si11_benchmark.wout.gz` | the same test's `benchmark.out.default.inp=silicon.win` | the reference final state: Ω = 22.738497 bohr² |
| `ex03_silicon.win`, `ex04_copper.win`, `ex08_iron_up.win` | `examples/example03`, `04`, `08` | the `.win` written from a recipe has the same keywords and values (Si sp³ with disentanglement, Cu d + s, bcc Fe s p d spin up) |
| `ex11_silicon.nscf` | `examples/example11` | the full k-mesh list (as `utility/kmesh.pl` writes it) |
