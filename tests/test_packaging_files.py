# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The server image (server/Dockerfile) copies the core's files one by one before `pip install .`: every module
and data package that pyproject.toml lists must be among them, or the image build fails (as it did once when the
Quantum ESPRESSO modules were added). Also: .dockerignore must not hide them."""
import fnmatch
import os
import re
import unittest

import _paths

try:
    import tomllib
except ImportError:                                   # Python 3.10
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None


def _dockerfile_sources(path):
    """Source paths / patterns of the COPY instructions (continuation lines joined; the last word is the target)."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read().replace("\\\r\n", " ").replace("\\\n", " ")
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*COPY\s+(?:--\S+\s+)*(.+)$", line)
        if m:
            words = m.group(1).split()
            out += words[:-1]
    return out


def _covered(path, sources):
    """True if a COPY source (file, glob or folder) brings `path` (repository-relative, / separators)."""
    for s in sources:
        s = s.rstrip("/")
        if fnmatch.fnmatch(path, s) or path.startswith(s + "/"):
            return True
    return False


@unittest.skipIf(tomllib is None, "needs tomllib (Python 3.11+) or tomli")
class ServerImageHasTheCore(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(_paths.ROOT, "pyproject.toml"), "rb") as fh:
            self.cfg = tomllib.load(fh)["tool"]["setuptools"]
        self.sources = _dockerfile_sources(os.path.join(_paths.ROOT, "server", "Dockerfile"))

    def needed(self):
        dirs = self.cfg["package-dir"]
        root = dirs.get("", "")
        paths = [f"{root}/{m}.py".lstrip("/") for m in self.cfg.get("py-modules", [])]
        for pkg in self.cfg["packages"]:
            top = pkg.split(".")[0]
            base = dirs.get(top, f"{root}/{top}".lstrip("/"))
            paths.append(base + "/" + "/".join(pkg.split(".")[1:]) if "." in pkg else base)
        return paths

    def test_every_module_and_package_is_copied(self):
        missing = [p for p in self.needed() if not _covered(p, self.sources)]
        self.assertEqual(missing, [], "add these to the COPY lines before `RUN pip install .` in server/Dockerfile")

    def test_the_files_exist_and_are_not_dockerignored(self):
        ignore = []
        path = os.path.join(_paths.ROOT, ".dockerignore")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as fh:
                ignore = [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
        for p in self.needed():
            with self.subTest(path=p):
                self.assertTrue(os.path.exists(os.path.join(_paths.ROOT, p)))
                self.assertFalse([pat for pat in ignore if fnmatch.fnmatch(p, pat) or p.startswith(pat.rstrip("/") + "/")])

    def test_every_subpackage_is_listed(self):
        # a folder with an __init__.py under a listed package is installed only if it is listed too: the tests import
        # from the source folders and pass, but the installed server lacked prayoga_properties.boltzmann / .optical
        # ("cannot import name 'boltzmann' from 'prayoga_properties'", every Properties page failed)
        dirs, listed = self.cfg["package-dir"], set(self.cfg["packages"])
        missing = []
        for top in sorted({p.split(".")[0] for p in listed}):
            base = os.path.join(_paths.ROOT, dirs.get(top, os.path.join(dirs.get("", ""), top)))
            for d, subdirs, files in os.walk(base):
                subdirs[:] = [s for s in subdirs if s != "__pycache__"]
                if "__init__.py" in files and d != base:
                    name = top + "." + os.path.relpath(d, base).replace(os.sep, ".")
                    if name not in listed:
                        missing.append(name)
        self.assertEqual(missing, [], "add these to packages in pyproject.toml")


if __name__ == "__main__":
    unittest.main()


def test_the_qe_image_checks_the_programs_it_ships():
    """The QE build stage tests each program it relies on (present, executable, no missing library): pw.x, projwfc.x,
    pp.x, bands.x, pw2wannier90.x, and ph.x / q2r.x / matdyn.x for the planned phonon step (roadmap, later versions)
    - so a real image build shows they ship."""
    with open(os.path.join(_paths.ROOT, "server", "Dockerfile"), encoding="utf-8") as fh:
        m = re.search(r"for x in ([^;]+); do\s*\\\s*test -x \"/opt/qe/bin/\$\{x\}\"", fh.read())
    assert m, "the QE binary check loop in server/Dockerfile"
    assert set(m.group(1).split()) >= {"pw.x", "projwfc.x", "pp.x", "bands.x", "pw2wannier90.x", "ph.x", "q2r.x",
                                       "matdyn.x"}
