# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The root tests run where only the root packages are installed (CI's root job: pip install ".[test]" ./wbdriver -
no pydantic-settings, fastapi, celery, ...). After main 1b4d941 three tests imported prayoga_server.config and failed
there (20 Dec 2026). So: a root test that imports prayoga_server must first skip without the server's packages - a
pytest.importorskip(<one of server/requirements.txt>) in the same function (or at module level, before it); anything
else reads the server's source (ast), as tests/test_deploy_compose.py does for config.Settings."""
import ast
import glob
import os
import re

import _paths

R = _paths.ROOT
ALIASES = {"pydantic-settings": "pydantic_settings", "pyjwt": "jwt", "python-multipart": "multipart",
           "psycopg": "psycopg", "pyyaml": "yaml"}


def server_modules() -> set:
    """The import names of server/requirements.txt's packages."""
    out = set()
    with open(os.path.join(R, "server", "requirements.txt"), encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"\s*([A-Za-z0-9_.-]+)", line.split("#")[0])
            if m:
                name = m.group(1).lower()
                out.add(ALIASES.get(name, name.replace("-", "_")))
    return out


def _imports_server(node) -> bool:
    if isinstance(node, ast.Import):
        return any(a.name == "prayoga_server" or a.name.startswith("prayoga_server.") for a in node.names)
    if isinstance(node, ast.ImportFrom):
        return bool(node.module) and (node.module == "prayoga_server" or node.module.startswith("prayoga_server."))
    return False


def _skips(body, wanted: set, before_line: int) -> bool:
    for n in body:
        for c in ast.walk(n):
            if (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "importorskip"
                    and c.args and isinstance(c.args[0], ast.Constant) and c.args[0].value in wanted
                    and c.lineno < before_line):
                return True
    return False


def shown(path: str) -> str:
    """A path as the report shows it: relative to the repository, or as it is when it cannot be (another drive on
    Windows - CI's repository on D:, its temporary folders on C:)."""
    try:
        return os.path.relpath(path, R)
    except ValueError:
        return os.path.abspath(path)


def unguarded(path: str, wanted: set) -> list:
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    bad = []
    scopes = [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for scope in scopes:
        for n in (scope.body if scope is tree else ast.walk(scope)):
            if _imports_server(n):
                ok = _skips(scope.body, wanted, n.lineno) or _skips(tree.body, wanted, n.lineno)
                if not ok:
                    bad.append(f"{shown(path)}:{n.lineno}")
    return sorted(set(bad))


def test_server_modules_are_known():
    mods = server_modules()
    assert {"fastapi", "pydantic_settings", "celery", "sqlalchemy"} <= mods


def test_root_tests_import_the_server_only_behind_a_skip():
    wanted = server_modules()
    bad = [x for p in sorted(glob.glob(os.path.join(R, "tests", "*.py"))) for x in unguarded(p, wanted)]
    assert not bad, ("root tests importing prayoga_server without pytest.importorskip(<a server package>) first - "
                     "they fail in CI's root job; read the source instead (ast) or skip:\n" + "\n".join(bad))


def test_the_check_finds_an_unguarded_import(tmp_path):
    p = tmp_path / "test_x.py"
    p.write_text("import pytest\n\ndef test_a():\n    from prayoga_server.config import Settings\n\n"
                 "def test_b():\n    pytest.importorskip('celery')\n    from prayoga_server import worker\n")
    assert unguarded(str(p), server_modules()) == [f"{shown(str(p))}:4"]


def test_a_path_on_another_drive_is_shown_whole(monkeypatch, tmp_path):
    """os.path.relpath raises ValueError for two drives (Windows): the report shows the absolute path instead."""
    p = str(tmp_path / "test_x.py")
    assert shown(os.path.join(R, "tests", "test_x.py")) == os.path.join("tests", "test_x.py")

    def other_drive(path, start=None):
        raise ValueError("path is on mount 'C:', start on mount 'D:'")
    monkeypatch.setattr(os.path, "relpath", other_drive)
    assert shown(p) == os.path.abspath(p)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("def test_a():\n    import prayoga_server\n")
    assert unguarded(p, server_modules()) == [f"{os.path.abspath(p)}:2"]
