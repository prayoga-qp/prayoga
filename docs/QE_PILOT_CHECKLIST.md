# QE-5: pilot checklist for "Generate with Quantum ESPRESSO"

This is a run-through of the real system: first on the local Docker site in WSL (part A), then on the Azure pilot server (part B).
Every step gives the command and what you should see. Send back the results folder (step A9 / B6) and the
`NOT READY` / `FAILED` output of any step that does not match.

Two tools help (both in `tools/qe_pilot/`):

- `check_server.py` reports whether a server is ready to run QE. It checks the settings, the pseudopotential library, every ready-made recipe, and the MPI start-up in the QE worker.
- `report.py` looks at finished runs: the seconds per step, the rough time against the real time, and the bands against the illustrative projects. It also fits the rough-time coefficient.

The ready-made recipes and what they should give (the illustrative projects were made with the same settings):

| Recipe (id) | Illustrative project | k-points x bands | Gap along the path | Model time at 1 / 2 / 4 processes | Measured (laptop, Docker; A7, A8) |
| --- | --- | --- | --- | --- |
| Graphene (quick test) (`graphene_quick`) | - | 57 x 12 | < 0.1 eV (Dirac point) | 22 s / 17 s / 14 s | 13 s at 2 |
| Monolayer hBN (`hbn`) | hbn-valley | 129 x 12 | 4.67 eV | 1.8 min / 79 s / 57 s | 118 / 76 / 63 s at 1 / 2 / 4 |
| Graphene on hBN (`graphene_hbn`) | graphene-on-hbn | 129 x 16 | 0.032 eV | 3.0 min / 2.1 min / 1.5 min | 124 s at 2 |
| Graphene with SOC (`graphene_soc`) | graphene-soc | 113 x 24 | ~0 (tiny SOC gap) | 6.1 min / 4.3 min / 3.1 min | 260 s at 2 |
| Ceria CeO2 (`ceo2`) | ceria-f | 181 x 34 | 1.95 eV | 2.2 min / 1.6 min / 69 s | 106 s at 2 |
| Cerium, fcc (`ce`) | cerium-f | 181 x 24 | metal (0) | 1.9 min / 84 s / 61 s | 70 s at 2 |

"Bands vs project" in the report should say **OK** (largest difference of E - E_F within E_F ± 5 eV below 0.01 eV).

---

## A. Local Docker site in WSL

With Docker Desktop on Windows, the `docker compose` commands can run in PowerShell instead (in the repository
folder): set variables with `$env:QE_AVAILABLE="true"` (they last for that window), run a script with the same
`docker compose ... cp` and `exec -T ... python -u /tmp/<script>` lines as below (not piped into `python -` with
`Get-Content`, which can hang: tools/wb_audit/README.md), and use the Admin page for A5. `collect_pseudos.py` and `report.py` stay in WSL (they need numpy and pyyaml:
`sudo apt-get install -y python3-numpy python3-yaml`, or a conda environment that has them).

All commands below run in a WSL terminal, in the repository folder:

```bash
cd "/mnt/c/Users/sunde/OneDrive - Harvard University/Research/NQM/PRAYOG-Code"
git checkout main && git pull            # or pull in GitHub Desktop first
mkdir -p build/qe5-results/wsl
```

**A1. Docker resources.**

```bash
nproc; docker info --format 'CPUs: {{.NCPU}}  memory: {{.MemTotal}}'
```

Expect at least 4 CPUs and 8 GB. If there are fewer, raise them in Docker Desktop → Settings → Resources (or in `%UserProfile%\.wslconfig`) and restart Docker Desktop.

**A2. The pseudopotential library.**

```bash
python3 tools/qe_pseudo/collect_pseudos.py --from ~/qe/pseudo ~/qe_2d/pseudo
```

Add the folder that holds the Ce and O files of your f-material runs (`PSEUDO_DIR` of tools/qe_f_material/run_qe_f.sh). Add `--download` to fetch what the Quantum ESPRESSO site hosts.

Expect the last line to read `6 of 6 files of the ready-made recipes are in the library.` A `MISSING` line says where that file comes from: the Ce and O files are from SSSP, so download them into `deploy/pseudo/`. Then run:

```bash
ls deploy/pseudo
```

Expect these six files plus README.md:

- B.pbe-n-kjpaw_psl.1.0.0.UPF
- C.pbe-n-kjpaw_psl.1.0.0.UPF
- C.rel-pbe-n-kjpaw_psl.1.0.0.UPF
- N.pbe-n-kjpaw_psl.1.0.0.UPF
- Ce.paw.pbe.z_12.atompaw.wentzcovitch.v1.0.legacy.upf
- O.paw.pbe.z_6.ld1.psl.v0.1.upf

**A3. Start the site with the QE worker** (the first build of the QE worker image downloads QE from conda-forge, about 5–10 min):

```bash
export QE_AVAILABLE=true QE_NPROCS=2 QE_CPUS=2
docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build
docker compose -f deploy/docker-compose.local.yml --profile qe ps
```

Expect `api`, `worker`, `worker-qe`, `beat`, `web` to be Up, and `postgres` and `redis` to be healthy.

**A4. Is the server ready?**

```bash
docker compose -f deploy/docker-compose.local.yml cp tools/qe_pilot/check_server.py api:/tmp/check_server.py
docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/check_server.py
docker compose -f deploy/docker-compose.local.yml --profile qe cp tools/qe_pilot/check_server.py worker-qe:/tmp/check_server.py
docker compose -f deploy/docker-compose.local.yml --profile qe exec -T worker-qe python -u /tmp/check_server.py
```

Expect `QE_AVAILABLE=True QE_NPROCS=2`, `pseudopotential library: 6 file(s)`, all six recipes `READY`, and at the end `READY`.

In the worker the output also shows `Quantum ESPRESSO: /opt/qe/bin/pw.x`, the `mpirun` version line, and `mpirun -np 2 hostname: ok`. **If this says FAILED, send me the output.** QE still runs, but on one process.

**A5. An Advanced test user.**

Open http://localhost:8080 and log in as `admin@example.org`. Go to Admin → Users and set your test user's plan to **Advanced**. Log in once with that user first so it exists. Alternatively, from WSL:

```bash
B=http://localhost:8080/api
tok() { curl -s -X POST $B/auth/dev-login -H 'Content-Type: application/json' \
  -d "{\"email\":\"$1\",\"name\":\"$2\",\"admin\":$3}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])'; }
ADMIN=$(tok admin@example.org Admin true); curl -s $B/me -H "Authorization: Bearer $ADMIN" >/dev/null
ME=$(tok qe@example.org "QE Tester" false)
ID=$(curl -s $B/me -H "Authorization: Bearer $ME" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
curl -s -X PATCH $B/admin/users/$ID -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"plan":"advanced"}'; echo
curl -s $B/dft -H "Authorization: Bearer $ME" | python3 -c 'import sys,json;d=json.load(sys.stdin);print({k:d[k] for k in ("available","allowed","nprocs")}, d["library"]["files"], "files")'
```

Expect `{'available': True, 'allowed': True, 'nprocs': 2} 6 files`.

**A6. The quick test from the web page.** Log in as the Advanced user (`qe@example.org`) and create a project of the kind **DFT (Quantum ESPRESSO)** (until October 2026: a SKFitter project, Step 1, "Generate with Quantum ESPRESSO"). Pick the ready-made recipe **Graphene (quick test)**, then check:

- The pseudopotential table shows `C.pbe-n-kjpaw_psl.1.0.0.UPF` ★, with no error.
- The Checks tab has no errors, and the size and rough time are shown.
- **Run**: the queue position, then progress (SCF iterations, then k-points of the bands run), then done in about a minute.
- The band plot appears (Dirac point at K), the summary shows the Fermi energy, a gap below 0.1 eV and the time per step, and there is no "MPI could not start" warning.
- **Use in SKFitter** opens a new SKFitter project that reads the run by itself; **Next: fit set-up** opens as for uploaded files.
- **Download the run** saves `<name>_qe_run.zip`.

**A7. The illustrative recipes** (one project each; at QE_NPROCS=2 the whole set takes about 30–40 min). Run hBN, Graphene on hBN, Ceria, Cerium and Graphene with SOC in the same way, and download each run's zip.

While one runs, check from a second browser (or a private window, with another Advanced user) that a second QE job waits with **position 1**. Also check that a Base-plan user sees **Request access** and that Run is off.

**A8. Scaling** (for the rough-time fit and the choice of `QE_NPROCS`). Run hBN again at 1 and at 4 processes:

```bash
export QE_NPROCS=1 QE_CPUS=1; docker compose -f deploy/docker-compose.local.yml --profile qe up -d
#   run hBN, download the zip
export QE_NPROCS=4 QE_CPUS=4; docker compose -f deploy/docker-compose.local.yml --profile qe up -d
#   run hBN again, download the zip
```

`up -d` recreates the QE worker and the API with the new values. Check with `check_server.py` (A4) that `QE_NPROCS` changed.

**A9. Collect the results and make the report.**

```bash
mv /mnt/c/Users/sunde/Downloads/*_qe_run*.zip build/qe5-results/wsl/
docker compose -f deploy/docker-compose.local.yml --profile qe logs --no-color worker-qe > build/qe5-results/wsl/worker-qe.log
python3 tools/qe_pilot/report.py build/qe5-results/wsl --out build/qe5-results/wsl
```

Expect a table with one row per run and "Bands vs project" **OK** for the five illustrative recipes. Exit code 0 means every comparison is within 0.01 eV.

Then tell me "A done": I read `build/qe5-results/wsl/` (the report, the zips and the log) directly from your folder.

**A10 (optional). The browser test against the real QE:**

```bash
cd web && npm install --no-save playwright && npx playwright install chromium
PRAYOGA_WEB=http://localhost:8080 node e2e/dft-qe.cjs
```

Expect it to end without errors after a few minutes. It runs hBN as alice@example.org.

**Stop:** `docker compose -f deploy/docker-compose.local.yml --profile qe down` (the data is kept).

---

## B. The Azure pilot server

On the server (`ssh azureuser@<server>`, then `cd /opt/prayoga`):

**B1. The new version.** Run `deploy/update.sh` after the QE-5 changes are merged. Once `QE_AVAILABLE=true` is in `deploy/.env`, `update.sh` also rebuilds and restarts the QE worker.

**B2. The library.** From WSL, copy the six files:

```bash
scp deploy/pseudo/*.UPF deploy/pseudo/*.upf azureuser@<server>:/opt/prayoga/deploy/pseudo/
```

**B3. Settings.** In `deploy/.env` on the server, set:

```bash
QE_AVAILABLE=true
QE_NPROCS=4      # D8s (8 vCPU): 4; D4s (4 vCPU): 2
QE_CPUS=4        # the same as QE_NPROCS
QE_MEMORY=6g
```

On a D8s, keep `WORKER_CONCURRENCY=3`. QE then uses 4 vCPUs, and SKFitter/Transport jobs share the rest.

```bash
docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe up -d --build
docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe ps
```

Expect `worker-qe` to be Up and healthy after about a minute.

**B4. Ready?** Run the check in the api and in the QE worker:

```bash
docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/qe_pilot/check_server.py api:/tmp/check_server.py
docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/check_server.py
docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe cp tools/qe_pilot/check_server.py worker-qe:/tmp/check_server.py
docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe exec -T worker-qe python -u /tmp/check_server.py
```

Expect `READY` in both, as in A4, and `mpirun -np 4 hostname: ok`.

**B5. Runs.** In the Admin page, give your own account (or a test account) the Advanced plan. Run the quick test, then hBN, Ceria and Graphene with SOC, and download the zips. Then:

```bash
docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe logs --no-color --since 24h worker-qe > /tmp/worker-qe.log
docker stats --no-stream            # during a run: worker-qe near 400 % CPU, memory below QE_MEMORY
```

**B6. Back to WSL and the report:**

```bash
mkdir -p build/qe5-results/azure && scp azureuser@<server>:/tmp/worker-qe.log build/qe5-results/azure/
mv /mnt/c/Users/sunde/Downloads/*_qe_run*.zip build/qe5-results/azure/
python3 tools/qe_pilot/report.py build/qe5-results/azure --out build/qe5-results/azure
```

Then tell me "B done".

---

## What Claude does with the results

- **Rough time.** The run-time model (`prayoga_dft.qe.estimate_size` / `rough_seconds`: SCF k-points after symmetry as pw.x counts them, pw.x's smooth FFT grid, bands) was calibrated on the A7 and A8 runs (real / model 0.74-1.11; time ~ 1 / processes^0.5 on the laptop). The B5 runs check it on the Azure machine, where more physical cores should scale better.
- **Processes.** The hBN runs at 1, 2 and 4 processes show the speed-up. That decides the recommended `QE_NPROCS` / `QE_CPUS` for the pilot server (docs/QE_SERVER.md).
- **Limits.** The memory and times of the largest recipes are checked against the Advanced plan's QE limits and the 4 h job limit.
- **Problems.** A band difference, an MPI fall-back or an error in a run is looked into before QE is opened to users.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
