# Installing PRAYOGA

There are three ways to use PRAYOGA:

| | What you get | What you need |
| --- | --- | --- |
| **1. In the browser** | the hosted site, <https://prayoga-qp.in>: every module, nothing to install | an account (sign up on the site) |
| **2. On your own computer, with Docker** | the whole site - web pages, calculations, database - for you alone, or for a class on one machine | Docker Desktop, 4 CPUs and 8 GB of memory for Docker |
| **3. As Python packages** | the computing core in your own scripts and notebooks: tight-binding models, Wannier, properties, NEGF Transport | Python 3.11 to 3.13 |

Quantum ESPRESSO (the DFT module) comes with way 2, in its own worker. Way 3 has no DFT runs: it reads the output of
your own Quantum ESPRESSO runs.

To run PRAYOGA as a server for a group or an institute, with sign-in, e-mail and backups, see
`docs/PILOT_GUIDE.md`.

## 2. On your own computer, with Docker

### From the source code

**Once per computer:**

1. Install **Docker Desktop** (<https://www.docker.com/products/docker-desktop/>).
   - On Windows it uses WSL 2; the installer sets that up (a restart may be needed).
   - Docker Desktop is free for personal use, education and small organisations; larger companies need a paid
     subscription. Check its licence terms for your case.
2. Docker Desktop → *Settings* → *Resources*: give it at least **4 CPUs and 8 GB of memory**. Calculations run
   inside it, so more is better for larger fits and DFT.
3. Install **git** and get the code:

   ```bash
   git clone https://github.com/prayoga-qp/prayoga.git
   cd prayoga
   ```

**Start** (in a terminal in the `prayoga` folder; on Windows PowerShell or Windows Terminal):

```bash
docker compose -f deploy/docker-compose.local.yml up -d --build
```

The first start builds the images from the source: 10-20 minutes, with internet access. Later starts take seconds.

Open **<http://localhost:8080>**:

- Sign in with any e-mail and name; there is no password on your own computer, and new accounts are active at once
  (a server makes them wait for an administrator's approval: `PRAYOGA_REQUIRE_APPROVAL`, true by default). The login
  page has the registration form's tick boxes too ("I'm joining PRAYOGA as a student in a course", "I want to
  teach"), so classes can be tried with a few accounts ([Classes](CLASSES.md)). On a server with Keycloak,
  `deploy/keycloak-profile.sh` adds them to an existing realm (PILOT_GUIDE, C1).
- Sign in as `admin@example.org` (or tick *Log in as administrator*) for the Admin page (plans, users, illustrative
  projects; docs/guide/ADMIN.md).

The illustrative projects of every module are there from the start.

### Choosing a site type

One PRAYOGA serves research, teaching or both. `PRAYOGA_SITE` in `deploy/.env` says which (default `both`). Both
compose files pass it to the server; the local one, `docker-compose.local.yml`, reads `deploy/.env` too when it is
there (its own development settings win):

| | `research` | `edu` | `both` |
|---|---|---|---|
| Sign-up | no student or teacher tick boxes, no teacher request | every new account is a student; teacher on request | the tick boxes, as described above |
| Classes, Study, marking | not there: no menus, and their addresses answer "not found" | on | on |

- The database is the same for every type: a research site simply has no classes.
- A research site can become `edu` or `both` at any time.
- `edu` or `both` can become `research` only while there are no classes and no research studies. Otherwise the
  server refuses to start and says why, and `live_check` reports it.
- The Admin page shows the type at the top.
- On a research site, leave the registration form's tick boxes out of Keycloak (don't run
  `deploy/keycloak-profile.sh`). If they are there, PRAYOGA ignores them.

### DFT: Quantum ESPRESSO

The command above starts everything except the Quantum ESPRESSO worker. For DFT:

1. Put pseudopotentials into `deploy/pseudo/`:
   - **the libraries** (SSSP efficiency and precision, PseudoDojo; ~150 MB, needs internet and Python 3):
     `python tools/qe_pseudo/install_libraries.py`;
   - or **only the files the ready-made recipes need**: `python tools/qe_pseudo/collect_pseudos.py --download`
     (it lists any it could not download: the Ce and O files come from the SSSP library).

   docs/QE_SERVER.md, "Pseudopotentials", has the details and the licences.
2. Choose a memory profile (*Memory profiles* below) and write it into a file `deploy/.env`, with
   `QE_AVAILABLE=true`, e.g. for a 16 GB laptop:

   ```
   QE_AVAILABLE=true
   QE_MEMORY=4g
   QE_SMALL_MEMORY=1g
   QE_SMALL_MINUTES=0
   WORKER_MEMORY=6g
   ```

3. Start the site with the workers:

   ```bash
   docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build
   ```

   - The first build of the worker compiles Quantum ESPRESSO: up to an hour.
   - `--profile qe` starts **two** QE workers next to the job worker: `worker-qe` (long runs) and `worker-qe-small`
     (short runs, so they need not wait behind a long one). Each has its own memory limit, and together with the
     job worker's they must fit in Docker's memory: see *Memory profiles* below. On a 16 GB computer, use the small
     profile (no small queue).
   - `QE_MEMORY` caps a long DFT run's memory. A run that needs more fails ("killed - probably out of memory")
     instead of stopping all of Docker.

   After a change to `deploy/.env`, run the `up -d` command again (with no calculation running).

### Memory profiles

Docker runs in a virtual machine with a fixed amount of memory - on Windows WSL 2's (`memory=` in
`%UserProfile%\.wslconfig`, then `wsl --shutdown`), on macOS Docker Desktop's *Resources* setting; on Linux the
computer's own. `docker info` shows it ("Total Memory"). Three containers run calculations, each with a limit:

| Setting (deploy/.env) | Container | What runs there | Default |
| --- | --- | --- | --- |
| `WORKER_MEMORY` | `worker` | Tight Binding fits, Wannier and Properties jobs (WannierBerri), NEGF | 8g |
| `QE_MEMORY` | `worker-qe` | Quantum ESPRESSO: long runs, phonons; postw90 (Properties: Boltzmann transport, optical conductivity) | 36g |
| `QE_SMALL_MEMORY` | `worker-qe-small` | Quantum ESPRESSO: short runs (below) | 6g |

**Keep the three together at least 5 GB below Docker's memory**, so the website, the database and Keycloak keep
some. Too much and a big QE run and a big WannierBerri job at the same time fill the VM, which can restart every
container. Three profiles:

| Profile | Docker's memory | `QE_MEMORY` | `QE_SMALL_MEMORY` | `WORKER_MEMORY` | Also |
| --- | --- | --- | --- | --- | --- |
| **small** (a 16 GB laptop) | ~14 GB | 4g | 1g (unused) | 6g | `QE_SMALL_MINUTES=0`: no small queue |
| **everyday** | ~55 GB | 24g | 6g | 20g | |
| **big-QE** (a session of large DFT runs) | ~55 GB | 41g | 1g (unused) | 8g | `QE_SMALL_MINUTES=0` |

**postw90 runs in `worker-qe` too**, so `QE_MEMORY` also limits Properties' Boltzmann transport (BoltzWann) and
optical conductivity on a Wannier run. Its memory grows with the number of Wannier functions squared times the
k-points: EuMn₂Bi₂ (128 spinor functions, a 48 × 48 × 12 mesh) peaked at **27.6 GiB** - more than the everyday
profile's 24g. Run such calculations in the big-QE profile.

With 8 GB, leave DFT off (no `--profile qe`) and set `WORKER_MEMORY=3g`. Switch between everyday and big-QE with
no calculation running: edit `deploy/.env`, then the `up -d` command
again. The DFT checks warn when a run needs more than its worker's memory, and say which setting to raise.

**CPUs and processes:**

| Setting | Meaning | Default |
| --- | --- | --- |
| `QE_NPROCS` | MPI processes of one QE run on `worker-qe` | 2 |
| `QE_CPUS` | the CPU cores `worker-qe` may use (set it to `QE_NPROCS` x `QE_CONCURRENCY`) | 2 |
| `QE_CONCURRENCY` | QE runs at the same time on `worker-qe` | 1 |
| `QE_SPARE_CPUS` | cores a QE run leaves free (it uses fewer processes than `QE_NPROCS` if needed) | 2 |
| `QE_SMALL_NPROCS` | processes (and cores) of `worker-qe-small` | 4 |
| `QE_SMALL_MINUTES` | runs estimated at most this long on the small worker go there; `0`: none (all on `worker-qe`) | 90 |
| `QE_QUEUE_CHOICE` | `false`: nobody chooses the queue (the Run section's Queue; plan limit `dft.queue_choice`) | true |
| `WORKER_CONCURRENCY` | jobs at the same time on `worker` | 2 |
| `WB_THREADS` | BLAS threads per WannierBerri job; keep `WB_THREADS` x `WORKER_CONCURRENCY` at most the cores | 2 |

**natx** (`QE_NATX`, a build setting, default 256): the most atoms Quantum ESPRESSO accepts with a Hubbard card
(DFT+U, U+V) - QE's own value is 50, too few for phonon supercells. It is compiled into the QE worker image, so
changing it (or an update that changes it, as v1.0.0 does) recompiles Quantum ESPRESSO: up to an hour. Check what the
image has: `docker compose -f deploy/docker-compose.local.yml --profile qe exec worker-qe cat
/opt/qe/share/doc/prayoga/qe-limits.json`. With `QE_LIBXC=0` (conda-forge's QE, no compile) natx is 50: set
`QE_NATX=50` too.

`python tools/stack_check.py` reports all of this for the running stack - the limits against Docker's memory, the
threads against the cores, natx, the QE programs - with OK / WARN / FAIL per line.

### Everyday use

| To | Run |
| --- | --- |
| stop (your projects and files are kept) | `docker compose -f deploy/docker-compose.local.yml down` |
| start again | the `up -d` command you started with (with `--profile qe` for DFT) |
| update to a newer version | `git pull`, then the `up -d --build` command (with `--profile qe` for DFT), then reload the page with Ctrl+Shift+R. An update that changes the QE worker image (v1.0.0 does: natx) recompiles Quantum ESPRESSO - up to an hour |
| see what runs | `docker compose -f deploy/docker-compose.local.yml ps` |
| start again from nothing (**deletes** all projects and files) | `docker compose -f deploy/docker-compose.local.yml down -v` |

After an update, `python tools/stack_versions.py --fix` checks that every container runs the new version;
`python tools/stack_check.py` checks the versions, the memory and CPU settings and the QE workers in one report.

### When something goes wrong

- **Port 8080 is in use:** choose another port, run the `up` command again, and open http://localhost:8090.
  - PowerShell: `$env:PRAYOGA_LOCAL_PORT=8090`
  - macOS / Linux: `export PRAYOGA_LOCAL_PORT=8090`
- **The page is old after an update:** reload it with Ctrl+Shift+R. If that does not help, run
  `python tools/stack_versions.py --fix`.
- **A calculation never starts:** `docker compose -f deploy/docker-compose.local.yml logs -f worker` (or
  `worker-qe` for DFT) shows what the worker does; Ctrl+C stops following.
- **DFT runs are refused:**
  - the site was started without `--profile qe` and `QE_AVAILABLE=true`; or
  - `deploy/pseudo/` has no pseudopotential for an element of the structure (see *DFT: Quantum ESPRESSO*, step 1).

### Removing it

`docker compose -f deploy/docker-compose.local.yml --profile qe down -v --rmi all` removes the containers, the data
and the images. Then delete the `prayoga` folder.

### Published images

From v1.0.0 the images are published on ghcr.io/prayoga-qp (`prayoga-server`, `prayoga-web`,
`prayoga-qe-worker`), so a computer does not need to build them: no 10-60 minutes of building, and Quantum ESPRESSO
comes ready (compiled with libxc, natx 256). You still need the `deploy/` folder for the compose files and the
pseudopotentials: `git clone https://github.com/prayoga-qp/prayoga.git`, or the source archive of the release
(github.com/prayoga-qp/prayoga/releases, `Source code (zip)`), unpacked.

With `deploy/.env` as in *DFT: Quantum ESPRESSO* above (`QE_AVAILABLE=true`), from the `prayoga` folder:

```bash
docker compose -f deploy/docker-compose.local.yml -f deploy/docker-compose.images.yml --profile qe pull
docker compose -f deploy/docker-compose.local.yml -f deploy/docker-compose.images.yml --profile qe up -d --no-build
```

Then open http://localhost:8080 as above. `deploy/docker-compose.images.yml` only swaps the image names: the
services, settings and data are the same as with images built here, so you can switch between the two (with no
calculation running). The tag is `1.0` (the newest 1.0.x); set `PRAYOGA_IMAGE_TAG=1.0.0` (or `latest`) in
`deploy/.env` for another. To update: the `pull` command again, then the `up -d --no-build` command. The QE worker
image's build settings (`QE_LIBXC`, `QE_NATX`, `QE_BUILD_JOBS`) do not apply to a pulled image; its other settings
(`QE_MEMORY`, `QE_NPROCS`, ...) do.

## 3. As Python packages

### From PyPI

`prayoga-core`, `prayoga` and `prayoga-wb` are on PyPI from v1.0.0, for Python 3.11, 3.12 and 3.13 on Windows,
macOS and Linux:

```bash
python -m venv prayoga-env
# Windows:        prayoga-env\Scripts\activate
# macOS / Linux:  source prayoga-env/bin/activate
pip install prayoga            # the computing core (prayoga-core), with SKFitter
pip install prayoga-wb         # + WannierBerri for Properties, as a separate program
```

### From the source code

```bash
git clone https://github.com/prayoga-qp/prayoga.git
cd prayoga
python -m venv .venv
# Windows:        .venv\Scripts\activate
# macOS / Linux:  source .venv/bin/activate
pip install . ./wbdriver       # the core, with SKFitter, and WannierBerri for Properties
```

**NEGF Transport** needs Kwant 1.5 with MUMPS. PyPI has only Kwant's source, which needs a compiler and does not build
against NumPy 2. Install the ready-made wheels instead (negf/README.md, "Installing Kwant 1.5.0"):

```bash
pip install --no-index --find-links <folder with the wheels> kwant tinyarray
```

What is in the packages, and how to use them from Python: docs/CORE_PACKAGE.md.

### Licences

- PRAYOGA and SKFitter are AGPL-3.0-or-later.
- prayoga-wb (WannierBerri) is a separate program under GPL-2.0-or-later (docs/LICENSES.md).
- The example data is CC BY 4.0 (DATA_LICENSE.md).
- Running a changed PRAYOGA for other people over a network means offering them its source (README.md, "License").

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
