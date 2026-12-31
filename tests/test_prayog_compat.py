# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""COMPAT(prayog): the names from before the PRAYOG -> PRAYOGA rename still work for one release
(compat/prayoga_legacy, docs/RENAME_PRAYOGA.md). Delete this file with the compatibility layer."""
import os
import subprocess
import sys

import _paths

import prayoga_legacy as L

PATH = os.pathsep.join([_paths.COMPAT_DIR, _paths.TB_DIR, _paths.DFT_DIR, _paths.WANNIER_DIR, _paths.PROPERTIES_DIR,
                        _paths.NEGF_DIR, _paths.SKFITTER_DIR, _paths.CORE_DIR])


def run(code: str, **env) -> subprocess.CompletedProcess:
    """Run code in a fresh interpreter (clean imports), with only the PRAYOG(A)_* variables given."""
    e = {k: v for k, v in os.environ.items() if not k.startswith(("PRAYOG_", "PRAYOGA_"))}
    e.update(env, PYTHONPATH=PATH, MPLBACKEND="Agg")
    r = subprocess.run([sys.executable, "-W", "always::DeprecationWarning", "-c", code], env=e,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    return r


def test_old_package_names_are_the_same_modules():
    r = run("import sys\n"
            "import prayog_tb, prayoga_tb\n"
            "import prayog_tb.model as a\n"
            "import prayoga_tb.model as b\n"
            "from prayog_tb.model import TBModel\n"
            "from prayog_tb import load_model\n"
            "assert prayog_tb is prayoga_tb and a is b and TBModel is b.TBModel and load_model is prayoga_tb.load_model\n"
            "assert b.__spec__.name == 'prayoga_tb.model' and b.__name__ == 'prayoga_tb.model'\n"
            "import prayog_dft.qe as q, prayoga_dft.qe as q2\n"
            "assert q is q2 and q.FORMAT == 'prayoga-qe-recipe'\n"
            "import prayog_wannier.recipe as w, prayoga_wannier.recipe as w2\n"
            "assert w is w2\n"
            "print('ok')\n")
    assert r.stdout.strip() == "ok"
    assert "prayog_tb is now prayoga_tb" in r.stderr and "prayog_dft is now prayoga_dft" in r.stderr


def test_old_variables_are_read_when_a_package_is_imported():
    r = run("import os, prayoga_tb\n"
            "print(os.environ.get('PRAYOGA_SLOW_EXAMPLES'), os.environ.get('PRAYOGA_DATA_ZIP'), "
            "os.environ.get('PRAYOGA_EDITION'))\n",
            PRAYOG_SLOW_EXAMPLES="1", PRAYOG_DATA_ZIP="old.zip", PRAYOG_EDITION="old", PRAYOGA_EDITION="new")
    assert r.stdout.split() == ["1", "old.zip", "new"]
    assert "PRAYOG_DATA_ZIP" in r.stderr and "PRAYOG_SLOW_EXAMPLES" in r.stderr
    assert "PRAYOG_EDITION" in r.stderr          # the conflict is reported; the new value wins


def test_promote_env_rules():
    env = {"PRAYOG_A": "1", "PRAYOG_B": "2", "PRAYOGA_B": "3", "PRAYOG_C": "4", "PRAYOGA_C": "4", "OTHER": "x"}
    moved = L.promote_env(env)
    assert moved == ["PRAYOG_A"]
    assert env["PRAYOGA_A"] == "1" and env["PRAYOGA_B"] == "3" and env["PRAYOGA_C"] == "4" and "PRAYOGA_OTHER" not in env


def test_promote_env_file(tmp_path):
    f = tmp_path / ".env"
    f.write_text('PRAYOG_SECRET_KEY="abc"\nPRAYOG_ENV=prod\nPRAYOGA_ENV=dev\n# PRAYOG_X=1\nPRAYOG_AUTH_MODE=dev\n')
    env = {"PRAYOGA_AUTH_MODE": "oidc"}
    moved = L.promote_env_file(str(f), env)
    assert env["PRAYOGA_SECRET_KEY"] == "abc" and env["PRAYOGA_ENV"] == "prod" and env["PRAYOGA_AUTH_MODE"] == "oidc"
    assert set(moved) == {"PRAYOG_SECRET_KEY", "PRAYOG_ENV"}
    assert L.promote_env_file(str(tmp_path / "missing.env"), {}) == []
