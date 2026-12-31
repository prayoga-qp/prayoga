# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""server/constraints.txt as a full lock of the server image's Python packages (docs/RELEASING.md).

Every pip step of server/Dockerfile installs with ``-c server/constraints.txt``; when the file pins every package the
image holds, an image built today and one built at the release install the same versions. CI builds the image and
compares its ``pip freeze`` with the lock (``check``): a package that is installed but not pinned, or pinned to
another version, fails - update the lock from the image (``write``) on purpose, never by accident.

    docker run --rm prayoga-server:ci pip freeze --all > freeze.txt
    python tools/release/lock.py check freeze.txt
    python tools/release/lock.py write freeze.txt          # rewrite the lock section from that freeze

Not locked: PRAYOGA's own distributions, SKFitter (pinned by prayoga-core itself), Kwant and tinyarray (built in the
image's kwant stage and installed from those wheels, without constraints), and pip / setuptools / wheel (the base
image's). The section "not in the image" keeps pins for packages nothing installs now (tzdata, which an older image
had): check lists them but does not fail on them."""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOCK = os.path.join(ROOT, "server", "constraints.txt")
BEGIN = "# --- lock: the server image's packages (tools/release/lock.py write; do not edit by hand) ---"
EXTRA = "# --- not in the image: pins kept for packages nothing installs now ---"
EXEMPT = {"prayoga-core", "prayoga-wb", "prayoga", "skfitter", "kwant", "tinyarray", "pip", "setuptools", "wheel"}
LINE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(==|@)\s*([^\s;#]+)")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def parse(lines):
    """{normalized name: (name as written, version or None for a direct reference)} of freeze / constraint lines."""
    out = {}
    for ln in lines:
        m = LINE.match(ln)
        if m and not ln.lstrip().startswith("#"):
            out[norm(m.group(1))] = (m.group(1), m.group(3) if m.group(2) == "==" else None)
    return out


def sections(text):
    """(header lines, lock lines, extra lines) of constraints.txt."""
    lines = text.splitlines()
    if BEGIN not in lines or EXTRA not in lines:
        raise SystemExit(f"{os.path.relpath(LOCK, ROOT)} lacks the section lines:\n{BEGIN}\n{EXTRA}")
    b, e = lines.index(BEGIN), lines.index(EXTRA)
    return lines[:b], lines[b + 1:e], lines[e + 1:]


def compare(freeze, lock_text):
    """(problems, notes): installed packages missing from the lock or pinned to another version; lock entries not
    installed (problems if in the lock section, notes if in the 'not in the image' section)."""
    _, lock_lines, extra_lines = sections(lock_text)
    lock, extra = parse(lock_lines), parse(extra_lines)
    problems, notes = [], []
    for key, (name, ver) in sorted(freeze.items()):
        if key in EXEMPT:
            continue
        pinned = lock.get(key) or extra.get(key)
        if ver is None:
            problems.append(f"{name} is installed from a URL or a folder, not from the index")
        elif pinned is None:
            problems.append(f"{name}=={ver} is installed but not pinned")
        elif pinned[1] != ver:
            problems.append(f"{name} is {ver} in the image, the lock pins {pinned[1]}")
        elif key in extra:
            problems.append(f"{name} is installed: move it from 'not in the image' into the lock")
    problems += [f"{n}=={v} is pinned in the lock but not installed" for k, (n, v) in sorted(lock.items())
                 if k not in freeze]
    notes += [f"{n}=={v} (not in the image)" for k, (n, v) in sorted(extra.items()) if k not in freeze]
    return problems, notes


def write(freeze, lock_text):
    head, _, extra_lines = sections(lock_text)
    extra = parse(extra_lines)
    body = [f"{name}=={ver}" for key, (name, ver) in sorted(freeze.items(), key=lambda kv: kv[0])
            if key not in EXEMPT and key not in extra and ver is not None]
    return "\n".join(head + [BEGIN] + body + [EXTRA] + extra_lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="server/constraints.txt as a full lock of the server image.")
    ap.add_argument("action", choices=["check", "write"])
    ap.add_argument("freeze", help="pip freeze --all of the server image (a file)")
    ap.add_argument("--lock", default=LOCK)
    a = ap.parse_args(argv)
    with open(a.freeze, encoding="utf-8-sig") as fh:            # PowerShell's > writes UTF-16 / a BOM: see the docs
        freeze = parse(fh.read().splitlines())
    if not freeze:
        raise SystemExit(f"{a.freeze}: no packages (is it pip freeze output, UTF-8?)")
    with open(a.lock, encoding="utf-8") as fh:
        text = fh.read()
    if a.action == "write":
        with open(a.lock, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(write(freeze, text))
        print(f"wrote {a.lock}")
        with open(a.lock, encoding="utf-8") as fh:
            text = fh.read()
    problems, notes = compare(freeze, text)
    for n in notes:
        print("note:", n)
    if problems:
        print(f"{len(problems)} problem(s): the image and server/constraints.txt differ\n  " + "\n  ".join(problems),
              file=sys.stderr)
        return 1
    print(f"OK: the {sum(1 for k in freeze if k not in EXEMPT)} packages of the image match the lock")
    return 0


if __name__ == "__main__":
    sys.exit(main())
