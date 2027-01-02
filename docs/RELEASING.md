# Releasing PRAYOGA

A release publishes, from one tag `vX.Y.Z` in **prayoga-qp/prayoga**, by `.github/workflows/release.yml`:

| What | Where | Licence |
|---|---|---|
| `prayoga-core` (the computing core), `prayoga` (meta package: installs prayoga-core) | PyPI | AGPL-3.0-or-later |
| `prayoga-wb` (WannierBerri's separate program, `wbdriver/`) | PyPI | GPL-2.0-or-later |
| `prayoga-server`, `prayoga-qe-worker`, `prayoga-web` images, tagged `X.Y.Z`, `X.Y`, `latest` | ghcr.io/prayoga-qp | AGPL-3.0-or-later (+ notices) |
| GitHub release: notes, the six distribution files, `SHA256SUMS` (Zenodo archives it and mints the DOI) | GitHub | |

Nothing is uploaded with a stored password or token: PyPI and TestPyPI accept the workflow by *trusted publishing*
(OpenID Connect), and the images are pushed with the workflow's own `GITHUB_TOKEN`.

What stands between a push and an upload to PyPI: (1) PyPI accepts only a run of `release.yml` in prayoga-qp/prayoga
in environment `pypi` (the trusted publisher); (2) the `pypi` environment's reviewers and its tags-only rule;
(3) the workflow itself publishes to PyPI only from a tag push in prayoga-qp/prayoga whose version is the files', on
main, after the smoke tests (`verify`, and again in the publish job's own condition). A manual run ("Run workflow")
can reach TestPyPI only. Without a reviewer on `pypi`, a tag push would publish without a further stop.

## One-time set-up

### PyPI (pypi.org) - trusted publishers

For each of the three projects, add a GitHub trusted publisher with exactly these fields (project page -> Manage ->
Publishing; for a project that does not exist yet: your account -> Publishing -> "Add a new pending publisher", with
the project name):

| PyPI project | Owner | Repository | Workflow name | Environment |
|---|---|---|---|---|
| `prayoga-core` (exists: 0.0.1 placeholder) | `prayoga-qp` | `prayoga` | `release.yml` | `pypi` |
| `prayoga` (exists: 0.0.1 placeholder) | `prayoga-qp` | `prayoga` | `release.yml` | `pypi` |
| `prayoga-wb` (new: pending publisher) | `prayoga-qp` | `prayoga` | `release.yml` | `pypi` |

A pending publisher reserves the name only when the first upload creates the project; register it early.

### TestPyPI (test.pypi.org) - for the dry runs

The same three projects on test.pypi.org (a separate account and site), each with a (pending) trusted publisher whose
owner / repository is the repository the dry runs run in (the private development repository until the public one
exists; add a second publisher for prayoga-qp / prayoga once it does). TestPyPI accepts only one pending publisher per
owner, repository, workflow and environment, so each project has an environment of its own:

| TestPyPI project | Workflow name | Environment |
|---|---|---|
| `prayoga-core` | `release.yml` | `testpypi-core` |
| `prayoga` | `release.yml` | `testpypi-meta` |
| `prayoga-wb` | `release.yml` | `testpypi-wb` |

### GitHub repository settings

- **Environments** (Settings -> Environments): `pypi` with *required reviewers* (the release manager), "Allow
  administrators to bypass" off, and deployment branches and tags: tags `v*` only. The workflow then stops before
  the upload until approved, after the smoke tests passed. `testpypi-core`, `testpypi-meta`,
  `testpypi-wb`: no reviewers; deployment branches must allow the branch the dry run runs from (`main`, and any other
  branch you dry-run) - with a branch rule that leaves it out, the upload job is refused (dry run of 1.0.0rc1, Dec
  2026).
- **Tags**: a ruleset protecting `v*` tags (only the release manager may create them; no update or deletion): a tag
  push is what starts a release.
- **Packages**: the organisation must allow public packages first (prayoga-qp -> Settings -> Packages -> package
  creation: public allowed; at 1.0.0 it did not, and the packages stayed private until the setting was changed).
  After the first push, make the three ghcr.io packages public (each package's settings -> Change visibility ->
  Public) and link each to the repository (Connect repository -> prayoga-qp/prayoga). Later versions keep both.
- **Zenodo** (v1.0.0, decided 31 Dec 2026): a draft upload made by hand, with its DOI reserved first, so the DOI is
  in the tagged files (`tools/release/set_doi.py`); after the GitHub release, its source archive of the tag
  (`prayoga-1.0.0.zip`, "Source code (zip)") goes into that draft and it is published. Leave Zenodo's GitHub
  integration **off** for prayoga-qp/prayoga while releases are uploaded by hand: with it on, each GitHub release mints
  a second record with another DOI. Later versions: "New version" of the same record (the concept DOI stays).

## SKFitter comes from PyPI

prayoga-core depends on SKFitter. PyPI refuses a distribution whose dependency is a git URL
(`skfitter @ git+https://...`), and users must not need git, so prayoga-core pins SKFitter from PyPI:
`"skfitter==1.1.5"` in `pyproject.toml` (SKFitter 1.1.5 on PyPI since 10 Dec 2026; 1.1.4 since 4 Dec). `tools/release/check_dists.py` refuses a direct reference, and the smoke
test fails when SKFitter was installed from git or a URL (its `direct_url.json`). A new SKFitter version is published to
PyPI from its own repository first, then pinned here.

## A dry run

Actions -> Release -> Run workflow, on the branch to try:

- `version`: a pre-release that has not been used on TestPyPI, e.g. `1.0.0rc1`, `1.0.0rc2` (TestPyPI, like PyPI,
  never accepts the same file twice). It is written into the files on the runner only.
- `publish`: `none` (build, check, smoke-test only) or `testpypi`.
- `images`: `build` (build and check) or `push` (also push to ghcr.io/<owner>/..., tagged with the version only).

The run's summary shows the version, the release notes and what was pushed. Placeholders left in the public pages
are a warning in a dry run and an error in a release.

## The checks

| Job | Checks |
|---|---|
| verify | the tag's version is the files' (`tools/release/version.py --tag`), the tag is on main, the repository is prayoga-qp/prayoga; the notes section of the version is dated (`tools/release/notes.py --strict`); no placeholder in the public pages (`PRAYOGA_RELEASE=1`); the tagged code passed the Tests workflow (below) |
| build | `twine check --strict`; `tools/release/check_dists.py`: six files at the version, no git / URL dependency, the meta package pins prayoga-core exactly, licence expressions and files, no irrep / ray in prayoga-wb, packages and data files present, no tests / server / web / examples, nothing over 5 MB |
| smoke | Linux and Windows, Python 3.11, 3.12 and 3.13: a fresh venv with the release's wheels and every dependency from PyPI; `tools/release/smoke_test.py`: versions, packages imported from site-packages, SKFitter from the index at the pinned version, package data, prayoga-wb with WannierBerri, two checked recipes (props-mos2-layer SHC, wannier-iron-soc WannierBerri AHC) |
| from-index | after the upload: the same smoke test with prayoga and prayoga-wb installed from PyPI (TestPyPI in a dry run) |
| images | each image built from the tagged source, then: the server and QE worker images' packages equal the lock (`tools/release/lock.py check`), prayoga-core / prayoga-wb / the server at the version, Kwant solves with MUMPS, `prayoga_wb status`; QE's programs in the QE worker; the web image's files |

**The release does not run the full tests; it checks that they passed.** The suites (root, server, web) run in
the Tests workflow (`tests.yml`) on every push (by the paths changed; main: all three), in parallel (pytest-xdist).
The slow checks - Windows, the web platform's long tests (`server/tests` marked `slow`: whole examples), the server
and web images - are in `slow.yml` (pull requests to main, nightly, by hand), the QE worker image in
`qe-image.yml` (pull requests that change it, nightly, by hand). The release workflow runs only the smoke tests of the
built packages, so its verify job refuses a tag unless the tagged code was tested:
- a successful Tests run for the tagged commit, or
- the `tests-passed-<tree>` record of a Tests run in which all three jobs ran and passed on the same git tree
  (`.github/scripts/ci_plan.py` decides what runs).

A Tests run of main that found its tree already tested on a branch skips its jobs and still counts as successful: the
tree was tested. A dry run only warns. If the tag was pushed before the Tests run of main finished,
the release stops at verify: let Tests finish, then "Re-run all jobs" of the release run.

**Contact and privacy** (every test run, not only the release): the only e-mail address on a real domain in the
tracked files is support@prayoga-qp.in - package metadata, README, about page, docs, image labels
(`org.opencontainers.image.authors`) - with placeholders on the reserved example domains, SSH log-ins and licence /
third-party texts left alone (`tests/test_public_contact.py`); run records keep names only, no e-mail: the server's
provenance.json and the example / test data (`tests/test_no_personal_emails.py`, `tools/privacy/scrub_emails.py`).
CITATION.cff (version 1.0.0, Sundeep Kapila and Bhaskaran Muralidharan, IIT Bombay) carries the DOI placeholder until
the release: set `doi` and add `date-released` with the about page's DOI (`PRAYOGA_RELEASE=1` fails while a
PLACEHOLDER or `XXXXXXX` is left). CONTRIBUTING.md (with the Contributor Licence Agreement) and SECURITY.md are in the
repository root.

## Release day

1. SKFitter pinned from PyPI in `pyproject.toml` (above): the version the release was tested with.
   `npm audit` in `web/`: fix what reaches the web image's bundle (`npm audit fix --package-lock-only`, then
   typecheck, vitest and build); for what does not (development tools, packages the bundle never imports) record why
   in the release notes. 11 Dec 2026: react-router (in the bundle; the two advisories concern server rendering, which
   PRAYOGA does not use) 7.18.4 -> 7.18.7, cross-spawn (a dependency of drei's cross-env, never imported by the app)
   7.0.6 -> 7.1.2, ws (jsdom, tests only) 8.21.3 -> 8.23.2: 0 left. 17 Dec 2026: semver 6.3.1 -> 6.3.2
   (GHSA-rfgr-cjwv-66j6, ReDoS in range parsing; a build tool's - @babel/core under @vitejs/plugin-react - not in the
   bundle: `npm audit --omit=dev` found 0), lock only: 0 left. 23 Dec 2026: 2 high, both tests only - parse5 7.3.0
   (GHSA-wp8c-jm64-5g84, denial of service on crafted HTML) under jsdom 26.1.0, vitest's test DOM (`npm audit
   --omit=dev`: 0). No fix within jsdom 26: parse5's fix is 8.1.1, which only jsdom 31 takes; jsdom 31.3.0 with
   vitest 5.1.2 fails 5 of 552 tests ("Vitest cannot read the bytes of a jsdom Blob"), so the update waits for a
   vitest that reads jsdom 31's Blobs. Not in the web image; the tests parse only their own fixtures. 31 Dec 2026 (v1.0.0):
   ws 8.23.2 -> 8.23.4 (GHSA-8862-65x6-997w, GHSA-25qv-j4h4-x525, denial of service; jsdom's, tests only), lock
   only; parse5's two as on 23 Dec: 2 high left, tests only (`npm audit --omit=dev`: 0).
2. `python tools/release/version.py set X.Y.Z`; date the heading of `docs/RELEASE_NOTES.md` (`## vX.Y.Z (<date>)`);
   replace the public pages' placeholders and those of the install guide, docs/guide/INSTALL.md (the published
   images and PyPI: write and check the commands); in CITATION.cff the software's `version: X.Y.Z` and
   `date-released` (the papers in `preferred-citation` / `references` stay); the DOI last, with `python
   tools/release/set_doi.py 10.5281/zenodo.<number>` (CITATION.cff and the about page's citation; the version DOI of
   the Zenodo draft reserved by hand - from 1.0.1 a "New version" of the 1.0.0 record) -
   `PRAYOGA_RELEASE=1 python -m pytest tests/test_public_pages.py`.
3. A pull request with these changes; merge it to main when the tests pass (or push to main and wait for its Tests
   run: the release refuses code the Tests workflow has not passed).
4. Tag main and push the tag: `git tag -a vX.Y.Z -m "PRAYOGA X.Y.Z" && git push origin vX.Y.Z`.
5. Approve the `pypi` environment in the run when the smoke tests have passed; watch the images (the QE worker takes
   about two and a half hours) and the GitHub release.
6. Afterwards: `python tools/release/version.py set X.Y.(Z+1).dev0` (or the next minor) on main.
7. **The live server (v1.0.0 only):** it already runs this version as a closed service (no database work today).
   Update it to the tag (`deploy/update.sh`), then set `PRAYOGA_PUBLIC_RELEASE=true` in `deploy/.env` and
   `docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d web`: the about page and the app's footer
   show the repository, PyPI, the Docker commands and the DOI instead of "public release coming soon". Check
   https://prayoga-qp.in/site/public-release answers `true` and the about page's links open.

A job that failed after the upload (images, GitHub release) can be re-run from the run's page ("Re-run failed jobs"):
the upload is not repeated, and the GitHub release job runs after the re-run jobs succeed (since 1.0.1 it reads its
version from the tag and checks the earlier jobs' results itself; at 1.0.0 it was skipped after the re-run of
prayoga-web). An image push that GHCR refuses ("manifest blob unknown: blob unknown to registry", usually the first
push to a new package) is tried twice more by the job, after 30 s and 90 s. A wrong distribution on PyPI cannot be
replaced, only yanked: fix it in a new version.

### The GitHub release by hand

If the GitHub release job does not run (skipped, or failing after PyPI and the images are done), make the release
from the files on PyPI - as for 1.0.0:

```
python tools/release/github_release.py X.Y.Z --out release-X.Y.Z
```

It downloads the six files (wheel and sdist of prayoga-core, prayoga and prayoga-wb), checks each against PyPI's
SHA-256, writes `SHA256SUMS` and `notes.md` (`tools/release/notes.py X.Y.Z --strict`) and prints the `gh release
create vX.Y.Z --verify-tag ...` command; it creates nothing itself. Run that command (GitHub CLI, logged in with
write access), then check the release page: title "PRAYOGA X.Y.Z", the notes, 6 files + SHA256SUMS (9 assets with
GitHub's source archives), "Latest" for a release that is not a pre-release. `--dist <folder>` takes the files from a
run's `dists` artifact instead (still checked against PyPI). Zenodo takes the release's "Source code (zip)" as
before.

## NEGF wheels (Kwant + MUMPS) for pip installs

The images do not use them. The server and QE worker images build Kwant 1.5.0 and tinyarray 1.2.5 themselves (stage
`kwant` of `server/Dockerfile`): from the PyPI source releases, pinned by version and SHA-256 in
`packaging/negf_wheels/prepare_sources.py`, linked against Debian's MUMPS. A repository without the NEGF wheels'
GitHub release builds the same images.

The wheels are for `pip install ".[negf]"` on a computer (Windows, macOS, Linux), where PyPI has only Kwant's source:
`.github/workflows/negf-wheels.yml` builds them with cibuildwheel and MUMPS from conda-forge bundled, and with a
`release_tag` publishes them as a GitHub release (negf/README.md, "Installing Kwant 1.5.0"). The development
repository's release does not move with the snapshot; in prayoga-qp/prayoga, after the first push:

1. Actions -> "Build NEGF wheels (Kwant + MUMPS)" -> Run workflow on main, all systems, `release_tag`
   `negf-wheels-kwant1.5.0-1` (each wheel is installed and checked with `smoke_test.py --require-mumps`);
2. add the licence texts of what the wheels bundle to the release's assets - CeCILL-C (MUMPS, SCOTCH), Apache-2.0
   (METIS), BSD-3-Clause (OpenBLAS), the GCC runtime exception - and the source locations (conda-forge's `mumps-seq`
   feedstock), as docs/LICENSES.md "MUMPS (CeCILL-C) in Kwant" requires before the wheels are published;
3. link the release from negf/README.md if the tag differs.

This is independent of a PRAYOGA release (its own tag, not `v*`), so it can be done before or after v1.0.0.

## The lock (server/constraints.txt)

Every pip step of `server/Dockerfile` installs with `-c server/constraints.txt`, which pins every Python package of
the server image (`tools/release/lock.py`). CI (slow.yml, release.yml) compares the built image's `pip freeze` with
it. To upgrade on purpose, build and test an image with new versions, then write its freeze into the lock. From a
running stack (PowerShell: `Out-File -Encoding utf8`, not `>`, which writes UTF-16 in Windows PowerShell 5):

    docker compose -f deploy/docker-compose.local.yml exec -T api pip freeze --all | Out-File -Encoding utf8 freeze.txt
    python tools/release/lock.py write freeze.txt

## After an upgrade: one version everywhere

An installation is upgraded with `deploy/update.sh` (server; with `--profile qe` when `QE_AVAILABLE=true`) or, on a
local stack, `docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build` (the QE workers carry the
server code and SKFitter: a command without `--profile qe` leaves them on their old image). Then
`python tools/stack_versions.py --fix` (update.sh runs it): every running container on the image its tag names now,
the same PRAYOGA and SKFitter versions in every Python service; a container left on an old image is recreated
(`up -d --force-recreate --no-deps <service>`). Exit 1 otherwise. The PRAYOGA version is the same string between
releases, so the image check is what catches an old container during development.
`python tools/stack_check.py` (before the backup and after `up -d`) adds the memory and CPU limits against
`deploy/.env` and Docker's memory, the worker's threads, the QE workers' settings and natx, the QE programs, phonopy
and symfc, and the api's live_check, in one OK / WARN / FAIL report (docs/guide/ADMIN.md, "Checking the stack").


## The live server: rehearsal and upgrade to v1.0 with classes (0006 -> 0021)

The live server (prayoga-qp.in) runs the full current version as a closed service before the public release: the
upgrade from its migration 0006 to 0021 (sharing 0007-0009, classes and assignments 0010-0018, the research study
0019-0020, marking 0021)
happens once, on the live database, well before release day - release day itself has no database work. It is
rehearsed first on a copy of the live data, so that the migrations meet the real database on a copy: projects whose
owner was deleted, files or jobs of projects that are gone, jobs without a project, large set-ups.
`prayoga_server.upgrade_check` proves that **nobody reaches more or less than before**; the timing tells the
downtime; `prayoga_server.live_check` checks the settings classes need.

Below, `DC` stands for `docker compose -f deploy/docker-compose.yml --env-file deploy/.env` (run from the repository
folder on the server or the rehearsal machine).

### What you need

- the newest live backup (`deploy/backup.sh` output) and a rehearsal machine: a VM like the live one, or a local stack;
- a host name for the copy (e.g. `rehearsal.prayoga-qp.in`, DNS pointing at the VM) - never `prayoga-qp.in`;
- one e-mail address of your own for the mail test (nothing else receives mail from the copy);
- two or three real accounts to check (an admin, a user with many projects, a new user), and test accounts for the
  class hand-out (a teacher, a TA, a student).

### The rehearsal (on the copy)

1. **Restore** (`deploy/restore.sh <backup folder>`; the code the live server runs checked out) with the copy's own
   `deploy/.env`: `PRAYOGA_DOMAIN` = the copy's host name (then `deploy/keycloak-domains.sh`, so that sign-ins work
   there) and **no `PRAYOGA_SMTP_*`** - the restored users are real people. Start the stack and check the site opens.
   In Keycloak (realm → Realm settings → **Email**) check that no SMTP host is set on the copy; if the backup has one,
   clear the host field before anyone signs in.
2. **The three stored-data audits, report only** (tools/wb_audit/README.md; the old api container, nothing written):
   ```
   DC cp tools/wb_audit/kt0_uneven_grids.py api:/tmp/kt0_uneven_grids.py
   DC exec -T api python -u /tmp/kt0_uneven_grids.py --all > kt0_audit.csv
   DC cp tools/wb_audit/qe_density_formats.py api:/tmp/qe_density_formats.py
   DC exec -T api python -u /tmp/qe_density_formats.py > densities.csv
   DC --profile qe exec worker-qe sh -c 'ldd "$(command -v pw.x)" | grep -c libhdf5'
   DC cp tools/wb_audit/wannier_recipe_fields.py api:/tmp/wannier_recipe_fields.py
   DC exec -T api python -u /tmp/wannier_recipe_fields.py --server --all > wannier_recipes.csv
   ```
   Keep the three tables and the summaries (they name users by id only). We review the findings and decide each
   fix before the live upgrade; on upgrade day the same commands run again as a check.
3. **Get the new code and build its images** without starting them: `git fetch && git switch main` (the merged
   assignments), `DC build` (and `DC --profile qe build` if the QE workers run). Stop the old api, worker and beat
   (`DC stop api worker beat`; the queue must be empty, as for every upgrade).
4. **Snapshot** (the database is still at 0006; `run` does not start the api, so nothing migrates yet):
   `DC run --rm --no-deps api python -m prayoga_server.upgrade_check snapshot`. It prints the users, projects, files and
   jobs, and notes such as files of a project that is gone.
5. **Upgrade**: `time DC up -d` (the api applies 0007-0021 when it starts; `DC exec api alembic current` says
   `0021 (head)`). The time is the live downtime, plus the build.
6. **Compare straight after the upgrade**, before anyone signs in: `DC exec api python -m prayoga_server.upgrade_check
   compare`. It must end with "OK: everyone reaches what they reached before." Warnings: users whose storage is over
   their plan under the new rule (files in the projects they own) - tell them or raise their plan before the live
   upgrade. Any PROBLEM line: stop; do not upgrade the live server.
7. **Settings for classes**: `PRAYOGA_REQUIRE_APPROVAL=true` and `PRAYOGA_PUBLIC_RELEASE=false` (the default) in
   `deploy/.env`; `deploy/keycloak-profile.sh` (the registration form's tick boxes and their token claims); then
   `DC up -d` and `DC exec api python -m prayoga_server.live_check`. Expected on the copy: the migration, approval,
   beat (within 10 minutes of the start), Keycloak and people OK; mail WARN (not set yet); the sign-up tick boxes WARN
   until the test sign-up in step 9; "off in every class". `https://<copy>/site/public-release` answers `false` and the
   about page says "public release coming soon".
8. **Mail test, to your address only**: set the Titan settings on the copy (`PRAYOGA_SMTP_HOST=smtp.titan.email`,
   `PRAYOGA_SMTP_PORT=587`, `PRAYOGA_SMTP_USER=support@prayoga-qp.in`, `PRAYOGA_SMTP_PASSWORD=<the mailbox password>`,
   `PRAYOGA_SMTP_FROM=PRAYOGA <support@prayoga-qp.in>`), `DC up -d api worker beat`, then
   `DC exec api python -m prayoga_server.live_check --send-test <your address>` - the mail arrives and is not in spam.
   Keycloak's realm **Email** settings on the copy: the same server, **Test connection** (it mails the signed-in
   admin's own address). Leave **Verify email** off on the copy. Then remove the `PRAYOGA_SMTP_*` lines again and
   `DC up -d api worker beat`.
9. **Spot checks in the browser** with the real accounts: their project lists, a project's files and calculations,
   a download; another user's project link gives "not found"; an admin's view of a user's project is read-only and
   appears in the audit log. Share a project between two test accounts and run a small calculation as the editor.
   **A class on the restored data:** sign up a test student with the "student in a course" tick box (Access requests:
   approve it), give a test teacher the Teacher permission, make a class and an assignment from an illustrative
   project's copy, add a TA, let the student join, start, answer, freeze a plot, submit; the marks sheet and the
   answers CSV and submissions zip download. The student sees nothing about a research study (off by default).
   `live_check` now shows the sign-up tick boxes OK.
10. **Going back - try both and time them:** (a) with the new images, `DC run --rm --no-deps api alembic downgrade
    0006`, then the old code and `deploy/update.sh --rebuild`: the site opens as before (projects, files and jobs
    kept, also the class's copies and snapshots as ordinary projects; members, invitations, classes and the study
    gone); (b) `deploy/restore.sh` of the backup. (server/tests/test_upgrade_check.py tests (a) with a class and a
    study in place, on SQLite and PostgreSQL.)
11. **Write down** (in your records): the backup used; the times of the build,
    the upgrade, the compare and both ways back; the compare output (warnings); the three audits' summaries;
    `live_check`'s output; the mail test; the spot checks and the class hand-out; anything that surprised you.

### Upgrade day (the live server)

1. A day ahead: the mail DNS records for prayoga-qp.in from Titan's panel (SPF include and DKIM as the panel shows
   them; DMARC `_dmarc` TXT `v=DMARC1; p=none; rua=mailto:support@prayoga-qp.in`), as for the other Titan domains;
   tell users about the downtime and that they will be asked once to verify their e-mail address.
2. A fresh backup (`deploy/backup.sh`); the three audits again (rehearsal step 2) - compare with the rehearsal's.
3. The rehearsal's steps 3-6 on the live server: build, stop, snapshot, `time DC up -d`, compare (must be OK).
4. Settings: `PRAYOGA_REQUIRE_APPROVAL=true`, `PRAYOGA_PUBLIC_RELEASE=false`, the Titan `PRAYOGA_SMTP_*` (rehearsal
   step 8); `deploy/keycloak-profile.sh`; Keycloak's realm **Email** (Titan, port 587 with StartTLS, Test connection),
   then Realm settings → **Login**: **Forgot password** and **Verify email** on (docs/PILOT_GUIDE_AZURE.md, "Mail");
   `DC up -d`.
5. `DC exec api python -m prayoga_server.live_check --send-test <your address>`: no FAIL; then a test sign-up with
   the student tick box (the verification mail arrives) and a password reset.
6. The rehearsal's browser spot checks (step 9) with the same accounts; the decided audit fixes.
7. For the TAs' dry run: the Teacher permission for the teacher's account, the TAs' and test students' accounts
   approved; a study coordinator only if the dry run tries the research study (with test documents, switched off
   afterwards). docs/CLASSES_DRY_RUN.md is the script.

The check is also tested in the server suite (`server/tests/test_upgrade_check.py`: SQLite, and PostgreSQL when
`PRAYOGA_TEST_MIGRATION_URL` names an empty scratch database - it is emptied).

## Upgrade to groups, plans and course packages (0021 -> 0027)

The `groups` branch adds groups and group admins (0022), student-only members (0023), retires the "group lead" site
role (0024), plans per group (0025), course packages and marking guides (0026) and the marking-guide setting (0027).
The same way as above: rehearse on a copy, then the live server; nobody may reach more or less than before.

1. **Snapshot** before the upgrade: `DC run --rm --no-deps api python -m prayoga_server.upgrade_check snapshot`. It
   lists the non-empty values of the old `users.group` field (0022 drops it; the audit log keeps them).
2. **Upgrade**: `time DC up -d` (the api applies 0022-0027; `alembic current` says `0027 (head)`).
3. **Compare**: `DC exec api python -m prayoga_server.upgrade_check compare` must end with "OK". It lists:
   everyone in "IIT Bombay" with the site admins as its group admins and the Teacher / Study coordinator roles there;
   the members made student-only by 0023 and why; the accounts whose "group lead" role 0024 retired (made group
   admins of their only group).
4. **Settings**: `PRAYOGA_SITE` (default `both`; both compose files pass it - `live_check` shows the site type) and,
   if wanted, `PRAYOGA_PACKAGE_MAX_MB` (default 10, the starting files of one assignment in a course package).
   A `deploy/.env` from before the rename still works (its `PRAYOG_*` names are read). `DC up -d`; `live_check`: no
   FAIL.
5. **Spot checks**: the rehearsal's (step 9) plus a group admin's Admin page (their group only), a group's Plans tab,
   a course package exported from a class and used in another (docs/GROUPS_DRY_RUN.md is the full script).
6. **Going back**: `DC run --rm --no-deps api alembic downgrade 0021` with the new images, then the old code
   (`users.group` and the retired "group lead" roles come back from the audit log), or `deploy/restore.sh`.
   Going back to an OLDER version by restore: use the restore.sh of this release (or later), not the old
   version's: it drops and creates both databases before restoring them, so the older schema comes back whole;
   an old restore.sh (`pg_restore --clean` into the existing database) fails on a newer schema - the 20 Dec
   rehearsal of 0006 -> 0027.
7. **Write down** the times, the compare output and anything that surprised you, as above.

Course packages are content, not code: keep them outside the repository (`.gitignore` covers `courses/` and
`*.prayoga-course`; `tests/test_repo_hygiene.py` fails on a tracked one). Tell the IIT Bombay IP office that the
PRAYOGA / IIT Bombay courses are held separately as "All rights reserved" content.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
