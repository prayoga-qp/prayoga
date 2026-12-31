# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""tools/wb_audit/wannier_recipe_fields.py --server: the Wannier jobs' stored recipes (jobs.params, product wannier),
read in one read-only transaction; the refused ones named with the job and the unknown field."""
import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "tools", "wb_audit", "wannier_recipe_fields.py")


def test_stored_wannier_recipes_are_listed(capsys):
    from sqlalchemy import create_engine, text
    spec = importlib.util.spec_from_file_location("wannier_recipe_fields", SCRIPT)
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    eng = create_engine("sqlite://")
    ok = {"format": "prayog-wannier-recipe", "version": 1, "seed": "fe", "source": {"dft_run": "d1"}}
    with eng.begin() as c:
        c.execute(text("CREATE TABLE jobs (id TEXT, owner_id INT, project_id TEXT, product TEXT, kind TEXT, "
                       "status TEXT, created_at TEXT, params TEXT)"))
        for i, (product, params) in enumerate((("wannier", {"recipe": ok}),
                                               ("wannier", {"recipe": dict(ok, seed="x", windos={})}),
                                               ("dft", {"recipe": dict(ok, windos={})}))):
            c.execute(text("INSERT INTO jobs VALUES (:i, 3, 'p', :pr, 'wannier.qe', 'succeeded', '2026-11-0' || :d, :pa)"),
                      {"i": f"j{i}", "pr": product, "d": str(i + 1), "pa": json.dumps(params)})
    with eng.connect() as c:
        assert A.main(["--all"], conn=c) == 0
        assert c.execute(text("SELECT count(*) FROM jobs")).scalar() == 3            # nothing written
    out, err = capsys.readouterr()
    lines = out.strip().splitlines()[1:]
    assert len(lines) == 2                                       # the dft job is not a Wannier job
    assert any(ln.startswith('"job j1 (wannier.qe, succeeded, owner 3, 2026-11-02)",,params.recipe,x,refused,windos')
               for ln in lines)
    assert "2 Wannier recipes read, 1 accepted, 1 would be refused (unknown fields: windos)" in err
