# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The release workflow (.github/workflows/release.yml) and docs/RELEASING.md agree: the names PyPI's trusted
publishers are registered with (workflow file, environments, repository), what may upload, and the tools it runs."""
import os
import re

import pytest
import yaml

import _paths
import prayoga_branding as B

ROOT = _paths.ROOT
WF = os.path.join(ROOT, ".github", "workflows", "release.yml")


def _wf():
    with open(WF, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _doc():
    with open(os.path.join(ROOT, "docs", "RELEASING.md"), encoding="utf-8") as fh:
        return fh.read()


def test_trusted_publishing_names_match_the_guide():
    wf, doc = _wf(), _doc()
    jobs = wf["jobs"]
    envs = {j: (job.get("environment") or {}).get("name") for j, job in jobs.items()}
    assert envs["publish-pypi"] == "pypi" and envs["publish-testpypi"] == "${{ matrix.environment }}"
    test_envs = {m["project"]: m["environment"] for m in jobs["publish-testpypi"]["strategy"]["matrix"]["include"]}
    assert test_envs == {"prayoga-core": "testpypi-core", "prayoga": "testpypi-meta", "prayoga-wb": "testpypi-wb"}
    for project, env in test_envs.items():                       # TestPyPI: one environment per project
        assert re.search(rf"\| `{project}` \| `release.yml` \| `{env}` \|", doc), project
    owner, repo = B.SOURCE_URL.removeprefix("https://github.com/").split("/")
    assert wf["env"]["RELEASE_REPOSITORY"] == f"{owner}/{repo}"
    for project in ("prayoga-core", "prayoga", "prayoga-wb"):
        assert re.search(rf"\| `{project}`[^|]*\| `{owner}` \| `{repo}` \| `release.yml` \| `pypi` \|", doc), project


def test_only_the_publish_jobs_get_an_identity_token():
    jobs = _wf()["jobs"]
    with_token = sorted(j for j, job in jobs.items() if (job.get("permissions") or {}).get("id-token") == "write")
    assert with_token == ["publish-pypi", "publish-testpypi"]
    assert _wf()["permissions"] == {"contents": "read"}
    cond = jobs["publish-pypi"]["if"]
    assert all(c in cond for c in ("real == 'true'", "github.event_name == 'push'", "refs/tags/v",
                                   f"github.repository == '{_wf()['env']['RELEASE_REPOSITORY']}'"))
    assert "real != 'true'" in jobs["publish-testpypi"]["if"]
    assert jobs["publish-pypi"]["needs"] == ["verify", "smoke"]


def test_the_workflow_runs_the_release_tools():
    with open(WF, encoding="utf-8") as fh:
        text = fh.read()
    for tool in re.findall(r"tools/release/[a-z_]+\.py", text):
        assert os.path.isfile(os.path.join(ROOT, tool)), tool
    for tool in ("version.py", "notes.py", "check_dists.py", "smoke_test.py", "lock.py"):
        assert f"tools/release/{tool}" in text, tool
    trig = _wf()[True]                                   # YAML 1.1 reads the key "on" as True
    assert trig["push"]["tags"] == ["v[0-9]+.[0-9]+.[0-9]+*"] and "workflow_dispatch" in trig
    images = {m["image"] for m in _wf()["jobs"]["images"]["strategy"]["matrix"]["include"]}
    with open(os.path.join(ROOT, "deploy", "docker-compose.yml"), encoding="utf-8") as fh:
        compose = fh.read()
    assert images == set(re.findall(r"ghcr\.io/prayoga-qp/([a-z-]+):latest", compose))


def test_a_release_needs_code_that_passed_the_tests():
    """The release runs only smoke tests: verify refuses a tag whose code the Tests workflow has not passed (a
    successful run for the commit, or a pull request's tests-passed-<tree> record); a dry run warns. RELEASING.md
    says so."""
    wf = _wf()
    verify = wf["jobs"]["verify"]
    assert verify["permissions"] == {"contents": "read", "actions": "read"}
    step = next(s for s in verify["steps"] if s.get("name") == "The code passed the Tests workflow")
    run = step["run"]
    assert "actions/workflows/tests.yml/runs?head_sha=$GITHUB_SHA&status=success" in run
    assert "artifacts?name=tests-passed-$tree" in run and "exit 1" in run and "::warning::" in run
    assert step["env"]["REAL"] == "${{ steps.v.outputs.real }}"
    with open(os.path.join(ROOT, ".github", "workflows", "tests.yml"), encoding="utf-8") as fh:
        tests = fh.read()
    assert "tests-passed-${{ needs.plan.outputs.tree }}" in tests or "tests-passed-$tree" in tests
    doc = _doc()
    assert "The release does not run the full tests; it checks that they passed." in doc
    assert "the tagged code passed the Tests workflow" in doc


def test_release_notes():
    import importlib.util
    import pytest
    spec = importlib.util.spec_from_file_location("prayoga_release_notes", os.path.join(ROOT, "tools", "release",
                                                                                        "notes.py"))
    N = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(N)
    text = "# notes\n\n## v1.1.0 (not yet released)\n\nnew\n\n## v1.0.0 (5 Jan 2027)\n\n- first\n\n---\nfooter\n"
    out = N.notes("1.0.0", strict=True, text=text)
    assert out.startswith("v1.0.0 (5 Jan 2027)\n\n- first\n") and "footer" not in out
    assert "blob/v1.0.0/deploy/notices/qe-worker.md" in out and "written offer" in out
    assert N.notes("1.1.0rc1", text=text).startswith("v1.1.0 (not yet released)\n\nnew\n")   # a dry run
    with pytest.raises(SystemExit, match="not yet released"):
        N.notes("1.1.0", strict=True, text=text)
    with pytest.raises(SystemExit, match="no section"):
        N.notes("1.1.0rc1", strict=True, text=text)
    assert N.notes("1.0.0").startswith("v1.0.0")                       # docs/RELEASE_NOTES.md itself
    assert os.path.isfile(os.path.join(ROOT, "deploy", "notices", "qe-worker.md"))


def test_the_github_release_survives_a_partial_re_run():
    """1.0.0: after "Re-run failed jobs" of an image job the release job was skipped. It reads no output of another
    job, checks the results of the jobs before it itself (so a re-run job that succeeds counts), and takes its
    version from the tag."""
    job = _wf()["jobs"]["github-release"]
    text = yaml.safe_dump(job)
    assert "outputs" not in text, "the release job must not read other jobs' outputs"
    cond = job["if"]
    assert "!cancelled()" in cond and "refs/tags/v" in cond and "github.repository == 'prayoga-qp/prayoga'" in cond
    for need in ("verify", "publish-pypi", "from-index", "images"):
        assert need in job["needs"] and f"needs.{need}.result == 'success'" in cond, need
    run = "\n".join(s.get("run", "") for s in job["steps"])
    assert 'version.py --tag "$GITHUB_REF_NAME"' in run and "gh release create" in run


def test_an_image_push_is_tried_again():
    """GHCR's "manifest blob unknown" on the first push of a new package (prayoga-web, 1.0.0): two more tries."""
    step = next(s for s in _wf()["jobs"]["images"]["steps"] if s.get("name", "").startswith("Push"))
    run = step["run"]
    assert re.search(r"for wait in 30 90 0; do\s+docker push \"\$1\" && return 0", run), run
    assert '&& push "$REF:$t"' in run and 'docker push "$REF:$t"' not in run


def test_the_guide_has_the_fallbacks():
    doc = _doc()
    assert "tools/release/github_release.py" in doc and "Re-run failed jobs" in doc
    assert "public packages" in doc.lower() and "Connect repository" in doc


def test_the_github_release_by_hand(tmp_path):
    """tools/release/github_release.py: the six files checked against PyPI's SHA-256, SHA256SUMS, the notes, and the
    gh command printed (nothing is created)."""
    import hashlib
    import importlib.util
    spec = importlib.util.spec_from_file_location("prayoga_release_github_release",
                                                  os.path.join(ROOT, "tools", "release", "github_release.py"))
    G = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(G)
    dist = tmp_path / "dist"
    dist.mkdir()
    files = {}
    for p in G.PROJECTS:
        mod = p.replace("-", "_")
        for f in (f"{mod}-1.0.0-py3-none-any.whl", f"{mod}-1.0.0.tar.gz"):
            (dist / f).write_bytes(f.encode())
            files.setdefault(p, []).append(f)

    def fetch(url, bad=None):
        p = url.split("/pypi/")[1].split("/")[0]
        return {"urls": [{"filename": f, "url": "https://x/" + f,
                          "digests": {"sha256": "0" * 64 if f == bad else hashlib.sha256(f.encode()).hexdigest()}}
                         for f in files[p]]}

    def download(url, path):
        with open(path, "wb") as fh:
            fh.write(url.rsplit("/", 1)[1].encode())

    cmd = G.prepare("1.0.0", str(tmp_path / "out"), fetch=fetch, download=download)
    sums = (tmp_path / "out" / "SHA256SUMS").read_text().splitlines()
    assert len(sums) == 6 and all(len(line.split("  ")[0]) == 64 for line in sums)
    assert (tmp_path / "out" / "notes.md").read_text(encoding="utf-8").startswith("v1.0.0 (")
    assert cmd[:6] == ["gh", "release", "create", "v1.0.0", "--repo", "prayoga-qp/prayoga"] and "--verify-tag" in cmd
    assert "--prerelease" not in cmd and len([c for c in cmd if c.endswith((".whl", ".tar.gz"))]) == 6
    G.prepare("1.0.0", str(tmp_path / "out2"), dist=str(dist), fetch=fetch)          # a run's artifact, checked
    with pytest.raises(SystemExit, match="not PyPI's"):
        G.prepare("1.0.0", str(tmp_path / "out3"), dist=str(dist),
                  fetch=lambda u: fetch(u, bad="prayoga_wb-1.0.0.tar.gz"))
