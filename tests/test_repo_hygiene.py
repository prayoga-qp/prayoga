# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Nothing large or private is tracked: the local research data folders and private tests are ignored and stay
untracked (examples/dft/dft-nio-* but the illustrative examples, by pattern), no tracked
file is larger than GitHub's 50 MB warning size (release checklist: "no large local data tracked"), and no course
package or answer key (groups G9: courses are their authors' content, kept outside the repository)."""
import os
import shutil
import subprocess

import pytest

import _paths

R = _paths.ROOT
LOCAL_DATA = ("examples/dft/dft-nio-local-runs/", "examples/wannier/wannier-nio-pbe/", "examples/wannier/wannier-nio-u/",
              "tests/data/nio_vac/", "server/tests/private/")
ILLUSTRATIVE = ("examples/dft/dft-nio/", "examples/dft/dft-nio-uv/", "examples/dft/dft-nio-uv-fd/")
MAX_BYTES = 50 * 1024 * 1024


def git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", R, *args], capture_output=True, text=True, timeout=120)


pytestmark = pytest.mark.skipif(not shutil.which("git") or git("rev-parse", "--git-dir").returncode != 0,
                                reason="needs a git checkout")


@pytest.mark.parametrize("folder", LOCAL_DATA)
def test_local_data_folders_are_ignored_and_untracked(folder):
    assert git("check-ignore", "-q", folder + "some_file.zip").returncode == 0, f"{folder} is not in .gitignore"
    assert not git("ls-files", folder).stdout.strip(), f"files under {folder} are tracked"


def test_the_illustrative_nio_project_is_not_ignored():
    """The illustrative NiO examples are not ignored, and no other examples/dft/dft-nio-* folder is tracked."""
    for folder in ILLUSTRATIVE:
        assert git("check-ignore", "-q", folder + "example.json").returncode == 1, f"{folder} is ignored"
    tracked = {"/".join(p.split("/")[:3]) + "/" for p in git("ls-files", "examples/dft/").stdout.split()
               if p.startswith("examples/dft/dft-nio")}
    assert tracked <= set(ILLUSTRATIVE), f"local data tracked: {sorted(tracked - set(ILLUSTRATIVE))}"


def test_no_large_tracked_file():
    big = []
    for rel in git("ls-files", "-z").stdout.split("\0"):
        p = os.path.join(R, rel)
        if rel and os.path.isfile(p) and os.path.getsize(p) > MAX_BYTES:
            big.append(f"{rel}: {os.path.getsize(p) / 2**20:.0f} MB")
    assert not big, "tracked files over 50 MB:\n" + "\n".join(big)


PACKAGE_MANIFEST = "prayoga-package.yaml"


def test_course_packages_are_ignored_and_none_is_tracked():
    """courses/ and *.prayoga-course are ignored; no tracked file is a package (by name, a manifest, or a zip holding
    one) - the tests make their tiny synthetic packages as they run."""
    import zipfile
    for probe in ("courses/nano/manifest.yaml", "nano-v3.prayoga-course", "server/x/nano-v1.prayoga-course"):
        assert git("check-ignore", "-q", probe).returncode == 0, f"{probe} is not ignored"
    found = []
    for rel in git("ls-files", "-z").stdout.split("\0"):
        if not rel:
            continue
        name = os.path.basename(rel)
        if rel.startswith("courses/") or name.endswith(".prayoga-course") or name == PACKAGE_MANIFEST:
            found.append(rel)
            continue
        p = os.path.join(R, rel)
        if name.lower().endswith(".zip") and os.path.isfile(p):
            try:
                with zipfile.ZipFile(p) as z:
                    if any(os.path.basename(n) == PACKAGE_MANIFEST for n in z.namelist()):
                        found.append(rel)
            except zipfile.BadZipFile:
                pass
    assert not found, "course packages tracked (keep them outside the repository):\n" + "\n".join(found)
