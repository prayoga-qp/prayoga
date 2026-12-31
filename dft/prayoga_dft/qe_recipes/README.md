# Ready-made Quantum ESPRESSO recipes

Recipes (docs/QE_RECIPES.md) for the materials of the illustrative projects that were calculated with
Quantum ESPRESSO. Each gives the same inputs as the script it came from (tests/test_qe_recipe.py checks this).

| Recipe | Material | From | Illustrative project |
| --- | --- | --- | --- |
| `graphene_soc` | graphene, spin-orbit coupling | `tools/qe_2d/run_qe_2d.sh graphene_soc` | graphene-soc |
| `hbn` | monolayer hBN | `tools/qe_2d/run_qe_2d.sh hbn` | hbn-valley |
| `graphene_hbn` | graphene on hBN (1x1) | `tools/qe_2d/run_qe_2d.sh graphene_hbn` | graphene-on-hbn |
| `ce` | fcc Ce (4f metal) | `tools/qe_f_material/run_qe_f.sh ce` | cerium-f |
| `ceo2` | CeO2 fluorite | `tools/qe_f_material/run_qe_f.sh ceo2` | ceria-f |

The pseudopotential file names are the ones the user's runs used; the server's library must hold them.
