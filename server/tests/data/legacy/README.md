Saved fits made with PRAYOGA's old in-repo Slater-Koster engine (skfitter/skfitter_jobs.py at commit b5da347, before
the switch to SKFitter 1.1.0), used by test_skfitter_legacy.py to check that old fits are converted to SKFitter's
element-pair parameter names when they are loaded.

- graphene_old_fit.json: examples/skfitter/graphene-basic (p_z, non-orthogonal, decay law, 3 shells)
- pt_old_fit.json: examples/skfitter/platinum-soc-qe (s p d, spin-orbit coupling, per-shell integrals, 4 shells),
  started from that example's old overrides (v_dds_0, ...)
Both are short fits (few evaluations): only the conversion is tested, not the fit quality.
