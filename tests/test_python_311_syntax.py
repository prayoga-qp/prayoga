# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Every tracked .py file is Python 3.11 syntax: prayoga-core and prayoga-wb require >= 3.11 and the server images
run 3.11, while laptops run 3.12+, which accepts more. Found by CI on main d673a27: f"results/{mem["seed"]}..." -
nested quotes of the f-string's own kind (PEP 701) are 3.12 only.

On Python 3.11 each file is compiled. On 3.12+ (where compile() accepts the newer syntax) the PEP 701 forms are found
from the tokens - inside an f-string's replacement field: a string with the f-string's own quote, a backslash in a
string, a comment - and the parser's 3.11 mode (ast.parse feature_version) catches the rest it knows (type parameter
lists, `type` statements). New 3.12+ library functions are not syntax and are not found here."""
import ast
import io
import os
import subprocess
import sys
import tokenize

import pytest

import _paths

ROOT = _paths.ROOT
OLDEST = (3, 11)


def tracked_python_files() -> list:
    try:
        out = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        files = [f for f in out.splitlines() if f]
    except (OSError, subprocess.CalledProcessError):
        files = []
    if not files:                                         # not a git checkout: every .py under the root
        for d, dirs, names in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in (".git", "node_modules", ".venv", "venv", "__pycache__")]
            files += [os.path.relpath(os.path.join(d, n), ROOT) for n in names if n.endswith(".py")]
    return sorted(files)


def _quote(tok: str) -> str:
    body = tok.lstrip("rRbBuUfF")
    return body[:3] if body[:3] in ('"""', "'''") else body[:1]


def pep701_problems(source: str) -> list:
    """[(line, what)] of f-string forms Python 3.11 refuses (3.12+ tokenizer; [] on 3.11, where compile() tells)."""
    if sys.version_info < (3, 12):
        return []
    out = []
    stack = []                                             # per open f-string: [quote, brace depth]
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError):
        return []
    for t in tokens:
        inside = bool(stack) and stack[-1][1] > 0         # in a replacement field of the innermost f-string
        if t.type == tokenize.FSTRING_START:
            if inside and _quote(t.string) == stack[-1][0]:
                out.append((t.start[0], "an f-string inside an f-string with the same quotes"))
            stack.append([_quote(t.string), 0])
        elif t.type == tokenize.FSTRING_END:
            if stack:
                stack.pop()
        elif stack and t.type == tokenize.OP and t.string in "{}":
            if t.string == "{":
                stack[-1][1] += 1
            elif stack[-1][1] > 0:
                stack[-1][1] -= 1
        elif inside and t.type == tokenize.STRING:
            if _quote(t.string) == stack[-1][0]:
                out.append((t.start[0], f"the string {t.string} uses the f-string's own quotes"))
            if "\\" in t.string:
                out.append((t.start[0], f"a backslash in {t.string} inside an f-string's braces"))
        elif inside and t.type == tokenize.COMMENT:
            out.append((t.start[0], "a comment inside an f-string's braces"))
    return out


def problems(path: str, source: str) -> list:
    if sys.version_info < (3, 12):                         # 3.11 (the oldest supported): its own grammar
        try:
            compile(source, path, "exec")
        except SyntaxError as e:
            return [(e.lineno, e.msg)]
        return []
    out = pep701_problems(source)
    try:
        ast.parse(source, path, feature_version=OLDEST)
    except SyntaxError as e:
        out.append((e.lineno, e.msg))
    return out


def test_the_checker_sees_3_12_only_forms():
    if sys.version_info < (3, 12):
        bad = 'x = {"a": 1}\nprint(f"{x["a"]}")\n'
        assert problems("t.py", bad)
        return
    for src in ('d = {}\ns = f"results/{d["seed"]}_model.json"\n',      # the CI failure
                "s = f'{\"\\n\".join([])}'\n",                            # backslash in the braces
                's = f"{1 + 1  # two\n}"\n',                              # comment in the braces
                'type Alias = int\n'):                                    # a 3.12 statement
        assert problems("t.py", src), src
    for ok in ('d = {}\ns = f"results/{d[\'seed\']}_model.json"\n', 's = f"{\'a\'!r:>10}"\n',
               's = f"{{literal}} {1}"\n', "s = f'''{\"x\"}'''\n", 's = rf"\\d{1}"\n'):
        assert problems("t.py", ok) == [], ok


def test_every_file_is_python_3_11():
    bad = []
    for f in tracked_python_files():
        try:
            src = open(os.path.join(ROOT, f), encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        bad += [f"{f}:{line}: {what}" for line, what in problems(f, src)]
    assert not bad, "Python 3.12+ syntax (the server images run 3.11):\n" + "\n".join(bad)


@pytest.mark.skipif(sys.version_info[:2] == OLDEST, reason="already on Python 3.11")
def test_with_a_python_3_11_if_there_is_one():
    """If a python3.11 is on PATH (CI's matrix, a dev box), compile with it too: the exact grammar."""
    import shutil
    py = shutil.which("python3.11")
    if not py:
        pytest.skip("no python3.11 on PATH")
    code = ("import sys\nbad=[]\nfor f in sys.argv[1:]:\n    try:\n        compile(open(f, encoding='utf-8').read(), f, "
            "'exec')\n    except SyntaxError as e:\n        bad.append(f'{f}:{e.lineno}: {e.msg}')\n"
            "print('\\n'.join(bad))")
    files = [os.path.join(ROOT, f) for f in tracked_python_files()]
    out = subprocess.run([py, "-c", code, *files], capture_output=True, text=True).stdout.strip()
    assert not out, out
