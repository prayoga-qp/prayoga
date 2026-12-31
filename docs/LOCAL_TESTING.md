# Run the PRAYOGA website on your own computer

For testing and development: the whole site - web pages, API, calculation workers, database - on one
Windows, macOS or Linux computer. Two ways:

| | A. Docker (the whole site, one command) | B. Without Docker (for changing the code) |
| --- | --- | --- |
| For | trying a version before it goes to the server; testers | developers editing Python or web code (changes show up at once) |
| Needs | Docker Desktop | Python 3.11+, Node.js 22 LTS, 22.12 or newer (web/.nvmrc; vitest 5 needs 22.12; newer Node warns) |
| Same as the server | yes: the same images, PostgreSQL, Redis, workers | close: SQLite, jobs run inside the API process |

Both use the **development login** instead of Keycloak: any e-mail, no password. The server refuses this login in
production (`PRAYOGA_ENV=prod`), so it cannot be switched on there by mistake.

---

## A. Docker: the whole site

### Once per computer

1. Install **Docker Desktop** (https://www.docker.com/products/docker-desktop/). On Windows it uses WSL 2; the
   installer sets that up (a restart may be needed). Docker Desktop is free for personal use, education and small
   organisations; larger companies need a paid subscription - check its licence terms for your case.
2. Docker Desktop → Settings → Resources: give it at least **4 CPUs and 8 GB memory** (calculations run in it).
3. Get the code: `git clone https://github.com/prayoga-qp/prayoga.git` (or use your existing folder).

### Start

In a terminal (Windows: PowerShell or Windows Terminal) in the repository folder:

```bash
docker compose -f deploy/docker-compose.local.yml up -d --build
```

The first start builds the images: 10-20 minutes, with internet access (Python and web packages). Later
starts take seconds, and a rebuild after a code change takes a minute or two.

Open **http://localhost:8080**:
- log in with any e-mail and name - a normal user on the Base plan;
- log in as **`admin@example.org`** (or tick *Log in as administrator*) for the Admin page (plans, users, approvals).
  Use two browsers (or a private window) to be a user and the admin at the same time.

New accounts do not wait for approval here (`PRAYOGA_REQUIRE_APPROVAL=false`); to test approvals, set it to
`"true"` in `deploy/docker-compose.local.yml` and run the `up` command again.

### With Quantum ESPRESSO

DFT runs need the Quantum ESPRESSO worker, which the command above leaves out. Start the site with it:

```bash
QE_AVAILABLE=true docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build
```

and put the pseudopotentials it should offer in `deploy/pseudo/` (see docs/QE_SERVER.md, "Pseudopotentials").

### Everyday commands

```bash
docker compose -f deploy/docker-compose.local.yml ps                 # what runs ("Up"; postgres/redis "healthy")
docker compose -f deploy/docker-compose.local.yml logs -f api worker  # follow the logs (Ctrl+C to stop following)
docker compose -f deploy/docker-compose.local.yml up -d --build      # after git pull / a code change: rebuild what changed
#   with the QE workers (started with --profile qe): rebuild them too - they carry the server code and SKFitter
QE_AVAILABLE=true docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build
python tools/stack_versions.py --fix                                 # then: every container on its new image, one version
docker compose -f deploy/docker-compose.local.yml down               # stop; the data (users, projects, files) is kept
docker compose -f deploy/docker-compose.local.yml down -v            # stop and DELETE all local data: a fresh start
```

After a rebuild, reload the page with Ctrl+Shift+R. `tools/stack_versions.py` lists the running containers (the
`qe` profile's too) with the image each runs against the one just built and the PRAYOGA / SKFitter versions inside;
with `--fix` it recreates a container left on an old image (`up -d --force-recreate --no-deps <service>`) and checks
again. A command without `--profile qe` neither rebuilds nor recreates `worker-qe` / `worker-qe-small`: they keep
running the old code (on the Windows stack, 10 Dec 2026, an 11-day-old image with SKFitter 1.1.4). PowerShell:
`$env:QE_AVAILABLE="true"; docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build`.

**Port 8080 already used** by something else: pick another one, e.g. 8090 (PowerShell: `$env:PRAYOGA_LOCAL_PORT=8090`,
macOS/Linux: `export PRAYOGA_LOCAL_PORT=8090`), run the `up` command, and open http://localhost:8090.

**On a computer that also runs the production set-up** (e.g. a test on the server itself): the local site is a
separate project (`prayog-local`) with its own data, but port 80/443 vs 8080 must not clash - leave it at 8080.

### What is different from the server

| | Server (`deploy/docker-compose.yml`) | Local (`deploy/docker-compose.local.yml`) |
| --- | --- | --- |
| Login | Keycloak (passwords, Google/ORCID, e-mails) | development login (e-mail only) |
| Address | https://www.prayoga-qp.in (certificates) | http://localhost:8080 |
| Settings | `deploy/.env` (secrets) | none - fixed test values in the compose file |
| Backups, log rotation, memory limits | yes | no |

Everything else - web pages, API, limits and plans, calculations, uploads - is the same code and image.

### Two users (sharing)

The development login keeps the signed-in user in the browser, so two users need two browser sessions: sign in as
one user (e.g. `alice@example.org`, name Alice) in a normal window and as the other (`bob@example.org`, Bob) in a
private / InPrivate window or another browser. Each must sign in once before the other can invite them (local
accounts are active at once). `admin@example.org` is the administrator. "Log out" and sign in again to switch user in
one window.

### Trying another branch and coming back

The api applies new database migrations when it starts. Before trying a branch with migrations, back up the database;
to come back, restore it (PowerShell):

```powershell
$DC = "docker compose -f deploy/docker-compose.local.yml"
$DB = "prayog"     # the local database and its owner (the name from before the PRAYOGA rename; or PRAYOGA_DB_NAME)
iex "$DC exec postgres pg_dump -U $DB -Fc -f /tmp/before.dump $DB"; iex "$DC cp postgres:/tmp/before.dump .\before.dump"
# ... git switch <branch>; iex "$DC up -d --build"; test; then back:
iex "$DC stop api worker beat"
iex "$DC exec postgres dropdb -U $DB --force $DB"; iex "$DC exec postgres createdb -U $DB $DB"
iex "$DC cp .\before.dump postgres:/tmp/before.dump"; iex "$DC exec postgres pg_restore -U $DB -d $DB --no-owner /tmp/before.dump"
git switch main; iex "$DC up -d --build"
```

(Add `--profile qe` and `worker-qe worker-qe-small` when the QE workers run. `pg_dump -f` inside the container and
`docker compose cp` keep the dump binary-safe; PowerShell's `>` would not.)

---

## B. Without Docker: for changing the code

Two terminals in the repository folder.

**1. API** (Python):

```bash
python -m venv .venv
# Windows:        .venv\Scripts\activate
# macOS / Linux:  source .venv/bin/activate
pip install . ./wbdriver -r server/requirements-dev.txt
cd server
```

An environment made before a new package was added to prayoga-core (prayoga_sk, Dec 2026) with an editable install
(`pip install -e .`) does not see it ("No module named prayoga_sk"): run `pip install -e . --no-deps` again in the
repository folder (or `pip install . ./wbdriver` for a normal install).

then start it - Windows PowerShell:

```powershell
$env:PRAYOGA_AUTH_MODE="dev"; $env:PRAYOGA_CELERY_EAGER="true"; $env:PRAYOGA_BOOTSTRAP_ADMINS='["admin@example.org"]'
$env:PRAYOGA_REQUIRE_APPROVAL="false"     # new accounts active at once (a server makes them wait: the default)
uvicorn prayoga_server.main:app --reload
```

macOS / Linux:

```bash
PRAYOGA_AUTH_MODE=dev PRAYOGA_CELERY_EAGER=true PRAYOGA_BOOTSTRAP_ADMINS='["admin@example.org"]' \
  PRAYOGA_REQUIRE_APPROVAL=false uvicorn prayoga_server.main:app --reload
```

The API runs on http://localhost:8000 (documentation: http://localhost:8000/api/docs) with SQLite and a `data/`
folder under `server/`; jobs run inside the API process, so no Redis or worker is needed. `--reload` restarts it when
a Python file changes.

In this mode each job gets **one maths-library thread** (OpenMP, OpenBLAS, MKL), set by the API itself: jobs run in
the API's own threads, and more BLAS threads there slow a fit down badly (an hBN fit: over 30 minutes with
`OMP_NUM_THREADS=2`, about 40 s with 1). `PRAYOGA_EAGER_JOB_THREADS=2` (or more) changes it; an `OMP_NUM_THREADS` /
`OPENBLAS_NUM_THREADS` / `MKL_NUM_THREADS` you set yourself is kept. With Docker (A) the workers set their own.

**2. Web pages**:

```bash
cd web
npm install
npm run dev
```

Open **http://localhost:5173** (it forwards `/api` to the API on :8000). Changes to the web code show up at once.

**Tests** before a pull request (as on GitHub):

```bash
python -m pytest server/tests                     # server
python -m pytest tests                            # the computing core
cd web && npm test && npx tsc --noEmit            # web
```

The browser test (`web/e2e/ui-smoke.cjs`) clicks through the whole site like a user and saves screenshots in
`web/e2e/screenshots/`. It needs Playwright once (`cd web && npm install --no-save playwright && npx playwright
install chromium`) and a fresh local site (A: `down -v`, then `up -d`), because it expects an empty database:
`cd web`, then `PRAYOGA_WEB=http://localhost:8080 node e2e/ui-smoke.cjs` (PowerShell:
`$env:PRAYOGA_WEB="http://localhost:8080"; node e2e/ui-smoke.cjs`). `node e2e/lattice-examples.cjs` (same set-up,
plus `PRAYOGA_API=http://localhost:8080`) opens all twelve illustrative projects and checks the SKFitter lattice
views; screenshots in `web/e2e/screenshots/lattice/`. `node e2e/dft-qe.cjs` (same set-up, started with the
Quantum ESPRESSO worker: `QE_AVAILABLE=true docker compose -f deploy/docker-compose.local.yml --profile qe up -d
--build`, and `B.pbe-n-kjpaw_psl.1.0.0.UPF`, `N.pbe-n-kjpaw_psl.1.0.0.UPF` in `deploy/pseudo/`) runs the hBN recipe
in a DFT project for real (a few minutes), takes it to SKFitter with "Use in SKFitter" and with "Import from a DFT
project" - see docs/QE_SERVER.md.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
