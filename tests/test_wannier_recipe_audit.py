# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""tools/wb_audit/wannier_recipe_fields.py --folder: the read-only list of the Wannier recipes the strict reader would
refuse (an unknown top-level field), found in files, nested in exports and inside zips; its field list is the
reader's. The --server mode is tested in server/tests/test_wannier_recipe_audit_server.py."""
import importlib.util
import io
import json
import os
import zipfile

import _paths

import prayoga_wannier.recipe as W

SCRIPT = os.path.join(_paths.ROOT, "tools", "wb_audit", "wannier_recipe_fields.py")


def _tool():
    spec = importlib.util.spec_from_file_location("wannier_recipe_fields", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_its_fields_are_the_readers():
    assert _tool().FIELDS == W.FIELDS


def test_a_folder_is_read_and_the_refused_named(tmp_path, capsys):
    A = _tool()
    good = {"format": "prayog-wannier-recipe", "version": 1, "seed": "fe", "mesh": [4, 4, 4]}
    (tmp_path / "ok.json").write_text(json.dumps(good))
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "typo.yaml").write_text("format: prayoga-wannier-recipe\nversion: 1\nseed: si\nwindos: {}\n")
    export = {"project": "x", "jobs": [{"params": {"recipe": dict(good, seed="nested", notes="kept by hand")}}]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("run/recipe.json", json.dumps(export))
        z.writestr("run/model.json", json.dumps({"format": "prayog-tb-model"}))
    (tmp_path / "run.zip").write_bytes(buf.getvalue())
    (tmp_path / "qe.json").write_text(json.dumps({"format": "prayog-qe-recipe", "windos": 1}))   # not a Wannier recipe
    assert A.main(["--folder", str(tmp_path), "--all"]) == 0
    out, err = capsys.readouterr()
    rows = {(r.split(",")[0], r.split(",")[2]): r for r in out.strip().splitlines()[1:]}
    assert rows[("ok.json", "$")].endswith(",fe,accepted,")
    assert rows[(os.path.join("sub", "typo.yaml"), "$")].endswith(",si,refused,windos")
    assert rows[("run.zip", "$.jobs[0].params.recipe")].endswith(",nested,refused,notes")
    assert "run/recipe.json" in rows[("run.zip", "$.jobs[0].params.recipe")]
    assert "3 Wannier recipes read, 1 accepted, 2 would be refused (unknown fields: notes, windos)" in err
    assert "Allowed top-level fields: format, version, seed" in err
    A.main(["--folder", str(tmp_path)])                          # without --all: the refused ones only
    assert len(capsys.readouterr()[0].strip().splitlines()) == 3


def test_the_reader_names_the_field_and_the_allowed_ones():
    issues = W.normalize({"format": W.FORMAT, "version": 1, "seed": "si", "windos": {}})[1]
    msg = next(i.message for i in issues if i.code == "unknown_field")
    assert msg.startswith("unknown field 'windos' (fields: format, version, seed, source,") and "postw90" in msg
