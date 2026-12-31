# Fixed starting values with the old engine's names

The `overrides` of the illustrative projects iron-soc-qe and platinum-soc-qe as they were before E6: integral names
shared by all element pairs (`v_dds_0`, ...), from PRAYOGA's in-repo engine before SKFitter 1.1. E6 rewrote the
examples with SKFitter's element-pair names (`tools/skfitter_examples/make_references.py convert`). The server still
converts old names when it loads an example or a project saved before the swap; `test_skfitter_legacy.py` uses these
files to check that path and that it gives the values now in the examples.
