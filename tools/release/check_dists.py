# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Check the built distributions of a release before they are published (docs/RELEASING.md).

    python tools/release/check_dists.py dist/ --version 1.0.0

dist/ must hold exactly the source release (.tar.gz) and the wheel of prayoga-core, prayoga and prayoga-wb, all at the
release's version, and:

* no dependency is a direct reference (``name @ git+https://...`` or a URL): PyPI refuses such an upload, and a
  user's ``pip install`` would need git. SKFitter must come from the index, pinned by version;
* the meta package prayoga pins prayoga-core to exactly this version;
* each carries its licence expression and file (AGPL-3.0-or-later; prayoga-wb GPL-2.0-or-later), and prayoga-wb
  depends on no GPL-3.0 package and not on ray (docs/LICENSES.md, "WannierBerri boundary");
* the wheels hold the packages and data files pyproject.toml lists, and nothing of the server, web app, tests or
  examples; no file is larger than 5 MB.
Prints a short summary of each file; exits 1 with the problems found."""
import argparse
import email.parser
import os
import re
import sys
import tarfile
import zipfile

PROJECTS = {"prayoga-core": "AGPL-3.0-or-later", "prayoga": "AGPL-3.0-or-later", "prayoga-wb": "GPL-2.0-or-later"}
# what the wheels must hold (a few files of each package and its data: a forgotten package-data entry shows here)
MUST = {
    "prayoga-core": ("prayoga_core/__init__.py", "prayoga_tb/__init__.py", "prayoga_negf/__init__.py",
                     "prayoga_wannier/__init__.py", "prayoga_wannier/references/wannier.bib",
                     "prayoga_properties/__init__.py", "prayoga_properties/engines/__init__.py",
                     "prayoga_dft/__init__.py", "prayoga_dft/qe_density.py", "prayoga_dft/qe_recipes/graphene_quick.yaml",
                     "prayoga_sk/__init__.py", "prayoga_sk/setup.py",
                     "skfitter_references/__init__.py", "prayoga_branding/__init__.py"),
    "prayoga": (),
    "prayoga-wb": ("prayoga_wb/__init__.py", "prayoga_wb/server.py", "prayoga_wb/__main__.py"),
}
NEVER = re.compile(r"(^|/)(tests?|examples|server|web|deploy|node_modules|Claude outputs)/|\.env$|\.pyc$")
NOT_IN_WB = re.compile(r"^(irrep|ray)\b", re.IGNORECASE)
BIG = 5 * 1024 * 1024
REPOSITORY = "https://github.com/prayoga-qp/prayoga"      # every distribution links to it (PyPI's Project links)
DIRECT = re.compile(r"^\s*[A-Za-z0-9._-]+(\[[^\]]*\])?\s*@")          # PEP 508 direct reference: name @ url


def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _metadata(path):
    """(METADATA / PKG-INFO as a Message, [(member name, size)])."""
    if path.endswith(".whl"):
        with zipfile.ZipFile(path) as z:
            names = [(i.filename, i.file_size) for i in z.infolist()]
            meta = next(n for n, _ in names if n.endswith(".dist-info/METADATA"))
            text = z.read(meta).decode("utf-8")
    else:
        with tarfile.open(path) as t:
            members = [m for m in t.getmembers() if m.isfile()]
            names = [(m.name.split("/", 1)[1] if "/" in m.name else m.name, m.size) for m in members]
            info = next(m for m in members if m.name.count("/") == 1 and m.name.endswith("/PKG-INFO"))
            text = t.extractfile(info).read().decode("utf-8")
    return email.parser.Parser().parsestr(text), names


def check(folder, version):
    problems, summary = [], []
    files = sorted(f for f in os.listdir(folder) if f.endswith((".whl", ".tar.gz")))
    seen = {}
    for f in files:
        path = os.path.join(folder, f)
        try:
            meta, names = _metadata(path)
        except (StopIteration, zipfile.BadZipFile, tarfile.TarError, OSError) as exc:
            problems.append(f"{f}: cannot read its metadata ({exc})")
            continue
        name, ver = _norm(meta["Name"]), meta["Version"]
        kind = "wheel" if f.endswith(".whl") else "sdist"
        seen.setdefault(name, set()).add(kind)
        reqs = meta.get_all("Requires-Dist") or []
        summary.append(f"{f}: {name} {ver}, {len(names)} files, {os.path.getsize(path) / 1024:.0f} kB, "
                       f"licence {meta.get('License-Expression')}, requires {', '.join(reqs) or '-'}")
        if name not in PROJECTS:
            problems.append(f"{f}: {name} is not one of PRAYOGA's distributions ({', '.join(PROJECTS)})")
            continue
        if ver != version:
            problems.append(f"{f}: version {ver}, not the release's {version}")
        if meta.get("License-Expression") != PROJECTS[name]:
            problems.append(f"{f}: licence {meta.get('License-Expression')!r}, want {PROJECTS[name]!r}")
        if not any(re.search(r"(^|/)LICEN[CS]E", n) for n, _ in names):
            problems.append(f"{f}: no LICENSE file")
        for r in reqs:
            if DIRECT.match(r):
                problems.append(f"{f}: dependency {r!r} is a direct reference: PyPI refuses the upload and pip "
                                f"would need git - publish it to PyPI and pin it by version (name==X.Y.Z)")
        if name == "prayoga" and f"prayoga-core=={version}" not in [r.replace(" ", "") for r in reqs]:
            problems.append(f"{f}: the meta package must pin prayoga-core=={version} (has: {reqs})")
        if name == "prayoga-wb":
            problems += [f"{f}: prayoga-wb must not depend on {r!r} (WannierBerri boundary)"
                         for r in reqs if NOT_IN_WB.match(r) and "extra ==" not in r]
        urls = [u.split(",", 1)[-1].strip() for u in meta.get_all("Project-URL") or []]
        if REPOSITORY not in urls:
            problems.append(f"{f}: no project link to {REPOSITORY} (pyproject.toml [project.urls]; PyPI's "
                            f"\"Project links\")")
        if not meta.get("Description") and not meta.get_payload():
            problems.append(f"{f}: no description (README) for its PyPI page")
        problems += [f"{f}: {n} is {s / 1024 / 1024:.1f} MB (more than 5 MB)" for n, s in names if s > BIG]
        if kind == "wheel":
            have = {n for n, _ in names}
            problems += [f"{f}: {m} is missing" for m in MUST[name] if m not in have]
            problems += [f"{f}: {n} does not belong in the wheel" for n in sorted(have) if NEVER.search(n)]
        else:
            # prayoga-wb's own tests (wbdriver/tests: they import only prayoga_wb) may travel with its source
            problems += [f"{f}: {n} does not belong in the source release" for n, _ in names
                         if NEVER.search(n) and not (name == "prayoga-wb" and n.startswith("tests/"))]
    for name in PROJECTS:
        got = seen.get(name, set())
        if got != {"wheel", "sdist"}:
            problems.append(f"{name}: want a wheel and a source release, found {sorted(got) or 'nothing'}")
    return summary, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check the built distributions of a PRAYOGA release.")
    ap.add_argument("folder")
    ap.add_argument("--version", required=True)
    a = ap.parse_args(argv)
    summary, problems = check(a.folder, a.version)
    print("\n".join(summary))
    if problems:
        print(f"\n{len(problems)} problem(s):\n" + "\n".join("  " + p for p in problems), file=sys.stderr)
        return 1
    print(f"\nOK: {len(summary)} files, version {a.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
