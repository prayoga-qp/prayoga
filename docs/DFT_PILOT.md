# G-6: pilot of the DFT module

Before the DFT module is opened to more users, three things are checked:

- **A. Ten materials on the local site** (Docker Desktop on the laptop). They run through the server the way a
  user's run goes, and each result is compared with published PBE values.
- **B. Three of them on the Azure pilot server.** This checks the speed there, the run-time estimate and the hours
  budget.
- **C. A few test users.** They get the Advanced plan and the test-user guide (docs/DFT_TEST_USER_GUIDE.md). They
  send what they find with **Send feedback** on the DFT page. Admins read it in **Admin → Feedback**.

The tool is `tools/dft_pilot/run_pilot.py`. It runs inside the API container, as a user of the site, and puts its
runs in that user's DFT project **"G-6 pilot"**. There they can be looked at, compared and downloaded like any other
run. Each material goes through these steps:

1. The structure: a POSCAR in the script (experimental lattice), or with `--databases` the first COD entry with the
   right space group.
2. `structure/read` with the **balanced** protocol (the default library's files, cutoffs and k-mesh).
3. Magnetism, DFT+U and the density of states, as the material needs them.
4. The server's checks.
5. A `dft.qe` job on the QE queue.
6. The result against the reference: the gap along the band path (and whether it is direct), metal or not, and the
   magnetic moment. The real time is set against the estimate shown on the page.

| id | Material | What it tests | Reference (PBE, experimental structure) |
| --- | --- | --- | --- |
| `si` | Si | indirect gap, DOS | 0.61 ± 0.15 eV, indirect |
| `c` | diamond | wide indirect gap | 4.15 ± 0.2 eV, indirect |
| `gaas` | GaAs | Ga 3d semicore, direct gap | 0.5 ± 0.3 eV, direct (no spin-orbit) |
| `mgo` | MgO | ionic oxide | 4.6 ± 0.35 eV, direct (4.45 eV at the larger PBE lattice) |
| `zno` | ZnO (wurtzite) | hexagonal, Zn 3d | 0.75 ± 0.3 eV, direct |
| `cu` | Cu | metal, DOS | a metal |
| `fe` | bcc Fe | ferromagnet, DOS | 2.2 ± 0.15 μB per atom, metal |
| `nio` | NiO, AFM-II, DFT+U (6.2 eV) | antiferromagnet, DFT+U | gap 3.0 ± 0.8 eV, 1.7 ± 0.25 μB per Ni, net 0 |
| `mos2` | MoS2 monolayer | 2D layer, vacuum | 1.67 ± 0.15 eV, direct at K |
| `bi2se3` | Bi2Se3 | spin-orbit (fully relativistic files); protocol fast, path Z - Γ - L | 0.3 ± 0.15 eV |

The references are typical values from the literature and the Materials Project. Pseudopotentials and codes differ,
which is why the tolerances are wide. They check the whole chain; they are not a benchmark.

To get a result, the run now also reads pw.x's magnetisation (total, absolute, per site). It also finds the gap at
E_F for spin-polarised runs, and whether the gap is direct. The page's run summary shows these too.

---

## A. The local site (PowerShell, in the repository folder)

**A1. The version with G-4 and G-6.**

```powershell
git checkout main; git pull                 # after the G-4 and G-6 PRs are merged (or: git checkout dft/g6-pilot)
```

The libraries installed for G-2 (SSSP efficiency and precision, PseudoDojo SR and FR in `deploy/pseudo`) are what
the pilot uses. The dry run (A4) says if a file is missing.

**A2. Start the site with the QE worker** (no `.env`; QE settings for this window):

```powershell
$env:QE_AVAILABLE="true"; $env:QE_NPROCS="4"; $env:QE_CPUS="4"
docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build
docker compose -f deploy/docker-compose.local.yml --profile qe ps
```

Expect `api`, `worker`, `worker-qe`, `beat` and `web` to be Up. The update adds the `feedback` table
(migration 0005) by itself.

**A3. The pilot user.** Open http://localhost:8080 and log in once as the user who will run the pilot (for example
`pilot@example.org`). Then log in as `admin@example.org` and, in **Admin → Users**, give that user the **Advanced**
plan. Its 20 Quantum ESPRESSO hours a month are enough for the pilot.

**A4. A dry run.** This only reads and checks: the ten recipes, their sizes and estimated times.

```powershell
docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_pilot.py api:/tmp/run_pilot.py
docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_pilot.py --user pilot@example.org --dry-run
```

Every material should say `checked`. Note the estimated times. Bi2Se3 with spin-orbit is the longest.

**A5. The pilot.** Leave the window open; the output says what runs.

```powershell
mkdir build\g6-results -Force
docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_pilot.py api:/tmp/run_pilot.py
docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_pilot.py --user pilot@example.org | Out-File -Encoding utf8 build\g6-results\local.md
```

If it stops (window closed, laptop asleep), start it again: finished materials are not run again. One material
alone: `--only nio`. Runs that failed are run again only with `--rerun`.

**A6. Look at it on the page.** Log in as the pilot user and open the project **G-6 pilot**:

- The runs table lists the ten runs.
- **Show** Fe: the summary shows the magnetisation, and the **Density of states** tab shows a spin-split d band.
- **Compare** Si and diamond.
- The report is also in the project's files (`g6_pilot_report_<time>.md`).

**Send me `build\g6-results\local.md`** (or the report from the project) and tell me "A done".

## B. The Azure pilot server (three materials)

On the server (`ssh azureuser@<server>`, `cd /opt/prayoga`):

```bash
git pull && deploy/update.sh            # after the PRs are merged; adds the feedback table
ls deploy/pseudo/sources                # the libraries: SSSP and PseudoDojo as on the laptop (else install_libraries.py)
```

Give your own account the Advanced plan in **Admin → Users** (if it does not have it yet), then:

```bash
docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/dft_pilot/run_pilot.py api:/tmp/run_pilot.py
docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/run_pilot.py --user <your e-mail> --only si,nio,bi2se3 > /tmp/g6-azure.md
docker stats --no-stream                # during a run: worker-qe near QE_NPROCS x 100 % CPU, memory below QE_MEMORY
```

Then check that the page shows the hours used under **Run** (**Admin → Users** can give more:
`dft.qe_hours_month`). Copy `/tmp/g6-azure.md` to `build/g6-results/azure.md`, send it, and tell me "B done".

## C. Test users

1. **Choose 3–6 people** who would use the DFT module: a student, someone who knows Quantum ESPRESSO, and someone
   who does not.
2. **Admin checklist** for each of them:
   - They log in once.
   - **Admin → Users**: plan **Advanced**. The default of 20 h a month is enough; lower `dft.qe_hours_month` there
     for a smaller trial.
   - Optional: a Materials Project key in **Admin → Structure databases**, so they can search the Materials
     Project too.
   - Send them docs/DFT_TEST_USER_GUIDE.md and a date by which to try it (a week is plenty).
3. **During the trial**:
   - Look at **Admin → Feedback** (new / read / done, with the page and the run each message came from) and
     **Admin → Running jobs**.
   - Mark each message read or done, and add a note on what was changed.
4. **At the end**: send me the feedback (Admin → Feedback, "All"; or the list copied from there). I sort it into
   fixes before the module is opened, and into Stage 3.

## What Claude does with the results

- **References.** Each material outside its tolerance is looked into: the structure read, the pseudopotentials and
  cutoffs, the k-mesh, the path, the moments and U. A real problem of the module is fixed. A value that is right but
  differs from the reference (pseudopotential, U projector) gets a note in the docs.
- **Run time.** Real against estimated time on the laptop and on Azure. If it is off for the new kinds of runs
  (DOS, DFT+U, spin-orbit, magnetism), the estimate is adjusted.
- **Limits and hours.** The pilot's sizes and hours are checked against the Advanced plan: 20 h a month, the 4 h job
  limit, k-points and bands.
- **Feedback.** The test users' messages are sorted into fixes for now and plans for Stage 3 (G-5: convergence
  scans, relaxation; VASP).

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
