# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The licences of the Python packages installed in this environment, as a Markdown table, and whether each can be
combined with PRAYOGA (AGPL-3.0-or-later). The server and QE-worker images run it at build time
(/usr/share/doc/prayoga/python-packages.md); docs/LICENSES.md has the review. A GPL-2.0-only package that only
prayoga-wb needs (WannierBerri, fortio) is marked "separate program (prayoga-wb)" (separated()). Standard library only.

    python tools/licensing/inventory.py                 # the table
    python tools/licensing/inventory.py --problems      # only what is not plainly compatible (exit 1 if any)
    python tools/licensing/inventory.py --conda /opt/qe # a conda environment's packages (the QE worker's)
"""
from __future__ import annotations

import re
import sys
from importlib import metadata

# Licences that can be combined with AGPL-3.0 in one program (permissive, weak copyleft, GPL-3.0 / AGPL-3.0).
COMPATIBLE = re.compile(
    r"\b(MIT|BSD|Apache|ISC|0BSD|PSF|Python Software Foundation|MPL|Mozilla|Unlicense|CC0|Zope|HPND|Zlib|Public Domain"
    r"|LGPL|Lesser General Public|GPL-3\.0|GPLv3|AGPL-3\.0|Affero|CeCILL-C|BSL-1\.0|Boost|PostgreSQL"
    r"|Public-Domain)", re.I)


UNDECLARED = {"setuptools": "MIT"}       # packages whose metadata names no licence (read from their LICENSE file)


# Licence texts recognised in a package's licence files (Metadata 2.1 wheels may list License-File but no licence:
# llvmlite 0.50.0's cp311 wheels). First match per file; the GPL-2.0 text alone counts as GPL-2.0-only. Licence titles
# match in capitals only (the GPL-3.0 text names the "GNU Affero General Public License" in its section 13).
TEXTS = (
    ("AGPL-3.0", (r"GNU AFFERO GENERAL PUBLIC LICENSE",)),
    ("LGPL-3.0", (r"GNU LESSER GENERAL PUBLIC LICENSE", r"Version 3")),
    ("LGPL-2.1", (r"GNU LESSER GENERAL PUBLIC LICENSE", r"Version 2\.1")),
    ("GPL-3.0", (r"GNU GENERAL PUBLIC LICENSE", r"Version 3")),
    ("GPL-2.0", (r"GNU GENERAL PUBLIC LICENSE", r"Version 2")),
    ("Apache-2.0", (r"Apache License", r"Version 2\.0")),
    ("MPL-2.0", (r"Mozilla Public License", r"2\.0")),
    ("MIT", (r"Permission is hereby granted, free of charge",)),
    ("BSD-3-Clause", (r"Redistribution and use in source and binary forms", r"Neither the name|names of (its|the)\s+"
                      r"contributors")),
    ("BSD-2-Clause", (r"Redistribution and use in source and binary forms",)),
    ("ISC", (r"Permission to use, copy, modify, and(/or)? distribute this software for any purpose",)),
)


def text_licence(text: str):
    """The licence a licence text is (SPDX id), or None."""
    head = text[:20000]
    for spdx, needles in TEXTS:
        if all(re.search(n, head, 0 if n.isupper() else re.I) for n in needles):     # titles: exact case
            return spdx
    return None


def file_licence(dist):
    """The licences of the files a package lists as License-File (in the .dist-info folder or its licenses/), joined
    with AND; None when there are none or none is recognised."""
    found = []
    for name in dist.metadata.get_all("License-File") or []:
        text = None
        for path in (name, f"licenses/{name}"):
            try:
                text = dist.read_text(path)
            except (OSError, UnicodeDecodeError):
                text = None
            if text:
                break
        spdx = text_licence(text) if text else None
        if spdx and spdx not in found:
            found.append(spdx)
    return " AND ".join(found) if found else None


def licence(dist) -> str:
    """The licence a package declares: License-Expression (PEP 639), else a short License field, else the
    classifiers, else the licence files it lists (License-File), else UNDECLARED."""
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr.strip()
    lic = (md.get("License") or "").strip()
    classifiers = [c.split(" :: ")[-1] for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    named = lic and len(lic) <= 80 and "\n" not in lic and lic.upper() != "UNKNOWN"
    if named and (verdict(lic) != "check" or not classifiers):
        return lic
    if classifiers:
        return "; ".join(classifiers)
    from_files = file_licence(dist)
    if from_files:
        return from_files + " (its licence files; no licence in its metadata)"
    if (md.get("Name") or "").lower() in UNDECLARED:
        return UNDECLARED[md.get("Name").lower()] + " (its LICENSE file; no licence in its metadata)"
    return lic.splitlines()[0][:80] if lic else "not declared"


def verdict(lic: str) -> str:
    """ok (combinable with AGPL-3.0), gpl2-only (not combinable in one program), or check (read the licence)."""
    if "Affero" in lic or "AGPL" in lic or re.search(r"GPL-3\.0|GPLv3|\(GPLv3\)", lic):
        return "ok"
    if re.search(r"GPL-2\.0-or-later|GPLv2\+|v2 or later", lic, re.I):
        return "ok"
    if re.search(r"\bGPL-2\.0(-only)?\b|\(GPLv2\)|General Public License v2\b", lic) and "Lesser" not in lic \
            and "LGPL" not in lic:
        return "gpl2-only"
    if COMPATIBLE.search(lic):
        return "ok"
    return "check"


def url(dist) -> str:
    md = dist.metadata
    home = md.get("Home-page")
    if home and home.upper() != "UNKNOWN":
        return home
    for u in md.get_all("Project-URL") or []:
        name, _, link = u.partition(",")
        if name.strip().lower() in ("source", "repository", "homepage", "home", "source code", "code"):
            return link.strip()
    return ""


OWN = {"prayoga-core", "prayoga", "prayoga-wb"}    # PRAYOGA itself: not a third-party package (prayoga-wb: its
                                                   # separate program for WannierBerri, GPL-2.0-or-later, wbdriver/)
STALE = {"prayog-core": "prayoga-core"}            # names from before the rename: an old install to remove
CORE, SEPARATE = "prayoga-core", "prayoga-wb"      # PRAYOGA (AGPL-3.0) and the separate program its packages run in
SEPARATED = "separate program (prayoga-wb)"        # the verdict of a GPL-2.0-only package that only prayoga-wb needs
FINE = ("ok", SEPARATED)                           # verdicts that need nothing done


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requires(dist) -> list:
    """The packages a distribution needs (Requires-Dist), normalised, without the ones of its extras."""
    out = []
    for req in dist.metadata.get_all("Requires-Dist") or []:
        spec, _, marker = req.partition(";")
        if "extra" in marker:
            continue
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
        if m:
            out.append(_norm(m.group(1)))
    return out


def closure(graph: dict, root: str) -> set:
    """``root`` and everything it needs, through ``graph`` ({name: [needed names]}), as far as it is installed."""
    seen, todo = set(), [root]
    while todo:
        n = todo.pop()
        if n in seen or n not in graph:
            continue
        seen.add(n)
        todo += graph[n]
    return seen


def separated(dists=None) -> set:
    """The packages only the separate program needs: in prayoga-wb's closure and not in prayoga-core's. A GPL-2.0-only
    package there runs in prayoga-wb's process only, never combined with PRAYOGA (docs/LICENSES.md, "WannierBerri
    boundary"); the same package needed by prayoga-core would be combined with it."""
    graph = {}
    for d in metadata.distributions() if dists is None else dists:
        graph.setdefault(_norm(d.metadata.get("Name") or "?"), requires(d))
    return (closure(graph, SEPARATE) - closure(graph, CORE)) - {SEPARATE}


def hint(name: str) -> str:
    """What to do about a GPL-2.0-only package that is not inside the separate program."""
    if _norm(name) in ("wannierberri", "fortio"):
        return (f"{name} is installed but not as a part of prayoga-wb: install prayoga-wb (pip install ./wbdriver, "
                f"which runs WannierBerri as a separate program) - or, if prayoga-core still requires it, reinstall "
                f"prayoga-core (pip install .): its metadata is from before WannierBerri left its dependencies")
    return f"{name}: GPL-2.0-only, cannot be combined with PRAYOGA (AGPL-3.0) in one program - see docs/LICENSES.md"


def _inside(path: str, root: str) -> bool:
    """Whether ``path`` lies in ``root`` (or is it). Paths on different drives (Windows: the repository on D:, the
    site-packages on C:, as on GitHub's Windows runners) are not inside one another - os.path.commonpath raises
    ValueError for them, which also counts as not inside. Both paths are compared normalised (abspath, normcase)."""
    import os
    p, r = (os.path.normcase(os.path.abspath(str(x))) for x in (path, root))
    if os.path.splitdrive(p)[0] != os.path.splitdrive(r)[0]:
        return False
    try:
        return os.path.commonpath([p, r]) == r
    except ValueError:
        return False


def stale() -> list:
    """Old installs of PRAYOGA under its pre-rename name in this environment, as messages: what to uninstall, or -
    when the metadata is a leftover folder in the source tree (an *.egg-info of an old editable install; pip then says
    "not installed") - which folder to delete."""
    import os
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out = []
    for d in metadata.distributions():
        name = d.metadata.get("Name") or ""
        if _norm(name) not in STALE:
            continue
        what = f"{name} {d.version} is an old install of PRAYOGA from before the rename (now {STALE[_norm(name)]})"
        where = getattr(d, "_path", None)            # the metadata folder (PathDistribution)
        where = os.path.abspath(str(where)) if where is not None else ""
        if where and _inside(where, root):
            out.append(f"{what}: delete the folder {os.path.relpath(where, root)} (a leftover in the source tree, "
                       "not an installed package)")
        else:
            out.append(f"{what}: pip uninstall -y {name}")
    return out


def rows() -> list:
    """The third-party packages: PRAYOGA's own distributions and stale pre-rename installs (stale()) left out."""
    seen, out = set(), []
    dists = list(metadata.distributions())
    apart = separated(dists)
    for d in dists:
        name = d.metadata.get("Name") or "?"
        if _norm(name) in seen or _norm(name) in OWN or _norm(name) in STALE:
            continue
        seen.add(_norm(name))
        lic = licence(d)
        v = verdict(lic)
        if v == "gpl2-only" and _norm(name) in apart:
            v = SEPARATED
        out.append((name, d.version, lic, v, url(d)))
    return sorted(out, key=lambda r: r[0].lower())


def table(items) -> str:
    lines = ["| Package | Version | Licence | With AGPL-3.0 | Source |", "|---|---|---|---|---|"]
    lines += [f"| {n} | {v} | {lic.replace('|', '/')} | {ver} | {u} |" for n, v, lic, ver, u in items]
    return "\n".join(lines) + "\n"


def conda_rows(prefix: str) -> list:
    """The packages of a conda environment (``prefix``/conda-meta/*.json): name, version, licence, verdict, the
    package's download URL (its feedstock and source: https://github.com/conda-forge/<name>-feedstock)."""
    import glob
    import json
    import os
    out = []
    for f in sorted(glob.glob(os.path.join(prefix, "conda-meta", "*.json"))):
        with open(f, encoding="utf-8") as fh:
            m = json.load(fh)
        lic = m.get("license") or "not declared"
        out.append((m.get("name", "?"), m.get("version", ""), lic, verdict(lic),
                    f"https://github.com/conda-forge/{m.get('name', '')}-feedstock"))
    return sorted(out, key=lambda r: r[0].lower())


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--conda" in argv:                            # the QE worker's /opt/qe (separate programs; see the notices)
        prefix = argv[argv.index("--conda") + 1]
        sys.stdout.write(f"# conda-forge packages in {prefix}\n\nQuantum ESPRESSO's and Wannier90's libraries and "
                         "tools "
                         "(separate programs, not combined with PRAYOGA). Source: each package's conda-forge "
                         "feedstock (its recipe names the source archive and the patches). Generated by "
                         "tools/licensing/inventory.py at build time.\n\n")
        sys.stdout.write(table(conda_rows(prefix)))
        return 0
    items = rows()
    for msg in stale():                              # not a licence matter: say what to remove
        sys.stderr.write(f"note: {msg}\n")
    if "--problems" in argv:
        bad = [r for r in items if r[3] not in FINE]
        sys.stdout.write(table(bad))
        for r in bad:
            if r[3] == "gpl2-only":
                sys.stderr.write(f"note: {hint(r[0])}\n")
        return 1 if bad else 0
    sys.stdout.write("# Python packages in this image\n\nEach package's licence text is in its folder in "
                     "site-packages (*.dist-info). \"" + SEPARATED + "\": needed only by prayoga-wb, the separate "
                     "program WannierBerri runs in (THIRD_PARTY_NOTICES.md). Generated by tools/licensing/inventory.py "
                     "at build time.\n\n")
    sys.stdout.write(table(items))
    return 0


if __name__ == "__main__":
    sys.exit(main())
