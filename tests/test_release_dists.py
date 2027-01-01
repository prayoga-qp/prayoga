# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The release's distribution check (tools/release/check_dists.py) on made-up wheels and source releases: what it
lets through and what it refuses - above all a dependency given as a git URL, which PyPI refuses."""
import importlib.util
import io
import os
import tarfile
import zipfile

import _paths

ROOT = _paths.ROOT


def _load(name):
    spec = importlib.util.spec_from_file_location(f"prayoga_release_{name}", os.path.join(ROOT, "tools", "release",
                                                                                          f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _load("check_dists")
LIC = {"prayoga-core": "AGPL-3.0-or-later", "prayoga": "AGPL-3.0-or-later", "prayoga-wb": "GPL-2.0-or-later"}
DEPS = {"prayoga-core": ["numpy>=1.21", "skfitter==1.1.5", 'pytest; extra == "test"'],
        "prayoga": ["prayoga-core==1.0.0"], "prayoga-wb": ["numpy>=2.0", "wannierberri==26.11"]}


def _meta(name, version, deps, urls=True):
    head = [f"Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}", f"License-Expression: {LIC[name]}",
            "Description-Content-Type: text/markdown"] + [f"Requires-Dist: {d}" for d in deps]
    if urls:
        head += ["Project-URL: Homepage, https://prayoga-qp.in", "Project-URL: Repository, " + C.REPOSITORY]
    return "\n".join(head) + "\n\n# " + name + "\n"


def make(folder, version="1.0.0", deps=None, extra=(), drop=(), no_urls=()):
    """The six files of a release; extra: "<project>|wheel|<file>" / "<project>|sdist|<file>" added, drop: files of
    MUST left out of the wheels."""
    deps = {**DEPS, **(deps or {})}
    for name, must in C.MUST.items():
        mod = name.replace("-", "_")
        more = {kind: [x.split("|", 2)[2] for x in extra if x.startswith(f"{name}|{kind}|")] for kind in ("wheel", "sdist")}
        with zipfile.ZipFile(os.path.join(folder, f"{mod}-{version}-py3-none-any.whl"), "w") as z:
            for f in [m for m in must if m not in drop] + more["wheel"]:
                z.writestr(f, b"x")
            z.writestr(f"{mod}-{version}.dist-info/METADATA", _meta(name, version, deps[name], name not in no_urls))
            z.writestr(f"{mod}-{version}.dist-info/licenses/LICENSE", "licence")
        with tarfile.open(os.path.join(folder, f"{mod}-{version}.tar.gz"), "w:gz") as t:
            sd = {"PKG-INFO": _meta(name, version, deps[name], name not in no_urls).encode(), "LICENSE": b"licence",
                  "pyproject.toml": b""}
            sd.update({f: b"x" for f in more["sdist"]})
            for n, data in sd.items():
                info = tarfile.TarInfo(f"{mod}-{version}/{n}")
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))


def test_a_good_release_passes(tmp_path):
    make(tmp_path)
    summary, problems = C.check(str(tmp_path), "1.0.0")
    assert problems == [] and len(summary) == 6


def test_every_distribution_links_to_the_repository(tmp_path):
    """prayoga-wb 1.0.0 went to PyPI without "Project links" (no [project.urls]): each file must name the repository."""
    make(tmp_path, no_urls=("prayoga-wb",))
    _, problems = C.check(str(tmp_path), "1.0.0")
    assert len(problems) == 2 and all("prayoga_wb-1.0.0" in p and "no project link" in p for p in problems), problems


def test_the_pyprojects_have_the_links():
    import tomllib
    for rel in ("pyproject.toml", os.path.join("packaging", "meta-prayoga", "pyproject.toml"),
                os.path.join("wbdriver", "pyproject.toml")):
        with open(os.path.join(ROOT, rel), "rb") as fh:
            urls = tomllib.load(fh)["project"].get("urls") or {}
        assert C.REPOSITORY in urls.values() and urls.get("Homepage") == "https://prayoga-qp.in", rel


def test_git_dependency_is_refused(tmp_path):
    make(tmp_path, deps={"prayoga-core": ["numpy", "skfitter @ git+https://github.com/x/skfitter@v1.1.4"]})
    _, problems = C.check(str(tmp_path), "1.0.0")
    assert len(problems) == 2 and all("direct reference" in p and "PyPI refuses" in p for p in problems)


def test_version_meta_pin_data_and_stray_files(tmp_path):
    make(tmp_path, deps={"prayoga": ["prayoga-core>=1.0"], "prayoga-wb": ["wannierberri", "irrep>=2"]},
         extra=("prayoga-core|wheel|tests/test_x.py", "prayoga-core|sdist|tests/test_x.py",
                "prayoga-wb|sdist|tests/test_wb.py"),
         drop=("prayoga_dft/qe_recipes/graphene_quick.yaml",))
    _, problems = C.check(str(tmp_path), "1.0.1")
    text = "\n".join(problems)
    assert text.count("not the release's 1.0.1") == 6
    assert "must pin prayoga-core==1.0.1" in text and "must not depend on 'irrep>=2'" in text
    assert "graphene_quick.yaml is missing" in text
    assert "tests/test_x.py does not belong in the wheel" in text
    assert "tests/test_x.py does not belong in the source release" in text
    assert "test_wb.py" not in text                                     # prayoga-wb's own tests may travel


def test_missing_distribution(tmp_path):
    make(tmp_path)
    os.remove(tmp_path / "prayoga_wb-1.0.0.tar.gz")
    _, problems = C.check(str(tmp_path), "1.0.0")
    assert problems == ["prayoga-wb: want a wheel and a source release, found ['wheel']"]


def test_smoke_test_refuses_the_checkout_on_sys_path():
    S = _load("smoke_test")
    assert S.under(os.path.join(ROOT, "tb", "prayoga_tb", "__init__.py"), ROOT)
    assert not S.under(os.path.dirname(ROOT), ROOT)
