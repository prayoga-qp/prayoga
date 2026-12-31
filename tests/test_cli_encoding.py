# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The command lines print σ, Å, ħ, → ... also on a Windows console with a legacy code page: with
PYTHONIOENCODING=cp1252 (what a cp1252 console gives Python) print() of such a character fails unless the command
line switched its output to UTF-8 first (prayoga_tb.console.utf8_stdio)."""
import os
import subprocess
import sys

import pytest

import _paths

PATH = os.pathsep.join([_paths.COMPAT_DIR, _paths.TB_DIR, _paths.DFT_DIR, _paths.WANNIER_DIR, _paths.PROPERTIES_DIR,
                        _paths.NEGF_DIR, _paths.SKFITTER_DIR, _paths.CORE_DIR])
CLIS = ["prayoga_tb.__main__", "prayoga_dft.qe_run", "prayoga_dft.qe_library", "prayoga_wannier.__main__",
        "prayoga_negf.__main__", "prayoga_properties.recipe"]
TEXT = "σ_xy Å ħ → ≈"


def python(code: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
    env.update(PYTHONPATH=PATH, PYTHONIOENCODING="cp1252", PYTHONUTF8="0", MPLBACKEND="Agg")
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=300)


def test_cp1252_console_fails_without_the_switch():
    r = python(f"print({TEXT!r})")
    assert r.returncode != 0 and b"UnicodeEncodeError" in r.stderr


@pytest.mark.parametrize("module", CLIS)
def test_each_command_line_switches_to_utf8(module):
    r = python(f"import importlib\nm = importlib.import_module({module!r})\n"
               f"try:\n    m.main(['--help'])\nexcept SystemExit:\n    pass\nprint({TEXT!r})\n")
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert TEXT in r.stdout.decode("utf-8")
