# PRAYOGA release notes

## v1.0.1 (not yet released)

The first release developed in the public repository: quicker and better-placed Quantum ESPRESSO runs (k-point pools,
a queue you can choose on the DFT and Wannier pages, times calibrated on the server's own runs), two QE recipe
features for hard SCFs and mixed cells, a work-folder clean-up, similar answers for course staff, and a release
workflow that survives a re-run. The papers are out: cite PRAYOGA as arXiv:2612.51106 (README, CITATION.cff).

### Quantum ESPRESSO: runs and queues

- **k-point pools:** pw.x / ph.x get `-nk` pools by step (the largest divisor of the processes within the step's
  k-points and the worker's memory), also for the Wannier nscf; the Check shows them. A small cell with many k-points
  on 4 processes now shares out k-points instead of splitting a small FFT four ways.
- **Calibrated times:** each QE and Wannier route-A run records its rough time, and the Check scales later estimates
  by this server's own runs on that queue ("calibrated on N runs here"). The rough time now includes projwfc.x. See
  QE_SERVER.md.
- **Choose the queue (DFT page):** the Run section's Queue - Automatic (as before: a short run to the small worker),
  Main or Small - with each queue's load. Small is refused when the run's memory is over `QE_SMALL_MEMORY`, with the
  reason. The run card says the queue and whether it was chosen. Plan limit `dft.queue_choice` (on for Advanced; site
  admins always); `QE_QUEUE_CHOICE=false` switches it off for everyone.
- **Wannier page: the same Queue**, with a real Automatic rule on the whole route-A run and the time of each step (DFT,
  nscf, pw2wannier90.x, wannier90.x) in the Run step. Phonons by finite displacements follow the DFT page's Queue.
- **Wannier page: one time zone.** Times the server sends without a zone are read as UTC (the queued time and the
  runs list showed the same moment in IST and UTC).

### QE recipes

- **SCF convergence ladder:** a recipe's `convergence: {max_iterations, accept: [levels], stall}` runs pw.x with
  `scf_must_converge = .false.`, stops an SCF that has stalled on a noise floor above `conv_thr` (spin-orbit runs of
  magnetic materials) and accepts the tightest level its tail meets; the record keeps the level and the energy's
  spread over the tail. The web form gets an SCF tab (conv_thr, mixing, diagonalization, the ladder) with presets. A
  run started "from this SCF" keeps that link through every edit.
- **Starting charge per species:** with `starting_charge: auto` (the default) an SCF or relaxation that starts from
  atomic charges sets each species' `starting_charge` from its pseudopotential's atomic density, so a cell that mixes
  materials no longer starts several electrons off. A species' own value, or `off`, overrides; the Check names the
  species.

### Classes

- **Similar answers for course staff:** on an assignment page the teacher and TAs can list pairs of students whose
  free-text answers to a question share phrases (word 3-grams after normalising Markdown / LaTeX, without numbers, the
  question's text or phrases in 70 % or more of the answers). A pair is flagged at Jaccard >= T or "of the shorter"
  (containment) >= T_c (class settings, defaults 0.3 and 0.7); every pair from 0.1 is listed, flagged ones first. The
  card reports the common phrases left out per question and warns when they were a lot. Side by side with links to
  both snapshots, and a CSV. A flag for review only; students don't see it; each run is audited. New routes
  `GET /assignments/{id}/similarity` and `GET /assignments/{id}/similarity.csv`; migration 0028 adds the class settings
  `similarity_threshold` and `similarity_containment`; new server setting `PRAYOGA_SIMILARITY_COMMON_SHARE` (0.7).
  See the classes guide.

### Platform and release

- **Work folder clean-up:** job folders left in `/data/work` by a killed worker (out of memory, the hard time limit,
  a restart) are removed at each worker's start, every 10 minutes and nightly (younger than 10 minutes: kept). Kept
  folders (`kept/<name>` with KEPT.json) go only when expired and unused. `WORK_MAX_GB` caps the folder: new QE jobs
  are refused above it, administrators get a notice at 90 %. `python -m prayoga_server.workdirs --dry-run` shows what
  would go.
- **Live check on PostgreSQL:** the live check no longer fails its later checks after an unreadable migration version.
- **Release workflow:** the GitHub release job checks the other jobs' results itself, so "Re-run failed jobs" no
  longer skips it (as at 1.0.0); GHCR pushes are retried; `tools/release/github_release.py` makes the release by hand
  if needed. prayoga-wb's PyPI page gets its project links.
- **Citing:** README and CITATION.cff cite the PRAYOGA paper (arXiv:2612.51106) and the EuMn₂Bi₂ paper
  (arXiv:2612.51151), besides the software's Zenodo DOI.

### Changes to know about

- **Starting charges are on by default.** A new SCF of a cell whose pseudopotentials' atomic densities hold fewer (or
  more) electrons than their valence starts from different charges than in 1.0.0: the converged result is the same,
  the first iterations are not. Set `starting_charge: off` to start as before.
- **Pools are on by default** where a run has more than one process (MPI); set `pools` in
  `prayoga_dft.qe_run.run_recipe` to choose them, or 1 for none.

### Upgrading from v1.0.0

- One database migration, 0028 (the class settings `similarity_threshold` and `similarity_containment`), run by the
  api at its start as usual.
- New settings, all optional: `PRAYOGA_WORK_MAX_GB` (0: no cap), `PRAYOGA_QE_QUEUE_CHOICE` (true),
  `PRAYOGA_SIMILARITY_COMMON_SHARE` (0.7).
- The workers' first sweep, when they start, removes the job folders in `/data/work` whose jobs are no longer queued
  or running (leftovers of killed workers; folders under `kept/` stay until they expire). Copy out anything you want
  from a leftover folder before upgrading.

## v1.0.0 (31 Dec 2026)

The first public release of PRAYOGA: the source code under AGPL-3.0-or-later and the example and test data under
CC BY 4.0, copyright Indian Institute of Technology Bombay, published with the institute's approval (IIT Bombay IP
Cell, 31 Dec 2026) at github.com/prayoga-qp/prayoga, on PyPI (`prayoga`, `prayoga-core`, `prayoga-wb`), as container
images on ghcr.io/prayoga-qp and on Zenodo. The copyright application was filed with the Copyright Office,
Government of India, on 30 Dec 2026 (Diary No. SW-62720/2026-CO). v1.0.0 is rc3 with the release's own changes:
the version, the repository links, the DOI and the install commands for the published images and packages filled in
(the about page, CITATION.cff, guide/INSTALL.md), and the copyright filing recorded in docs/LICENSES.md. Everything
it contains, by area: number fields, the DFT module end to end, groups, site types and course packages, classes and
assignments, then the platform (sharing, the users' pages) and the upgrade from an installation made before v1.0.0.

Web dependencies (`npm audit`, 31 Dec 2026): nothing in the web image (`npm audit --omit=dev`: 0). In the test tools,
ws 8.23.4 (was 8.23.2: two denial-of-service advisories, jsdom's) and two high advisories left in parse5 7.3.0 under
jsdom 26 (vitest's test DOM; the fix needs jsdom 31, which vitest cannot read yet): the tests parse only their own
fixtures (docs/RELEASING.md).

### Number fields

- **Every number field keeps what is typed** (21 Dec 2026): numbers such as `1e-12`, `1E-12`, `1.0e-12`, `-3.5`, `.5`
  and `0.000000000001` can be typed in one go (before, a field rewrote its value on each keystroke: `1e-12` became
  `0.12`). One shared field (NumberField) for all 117 numeric inputs of the app: it never rounds or clamps; a value it
  cannot accept stays in the field with the reason, and the page's Run / Save buttons wait until it is corrected; an
  empty field means "auto" where the field allows it. No arrows, no scroll-wheel changes.

### DFT end to end

Built for v1.0 one part at a time. Plan: claude/dft-phonons-plan.md (P1 relax form, P2 continued SCF, P3 phonons by
DFPT, P4 phonons by finite displacements).

- **P1 - the DFT form's Relaxation tab**: relax the atoms (pw.x `relax`) or the atoms and the cell (`vc-relax`) from the
  form - force and energy thresholds, steps, atoms held fixed, the cell block (`cell_dofree`, target pressure, its
  tolerance, `cell_factor`), the SCF's forces and stress (`tprnfor`, `tstress`) - with *Standard* and *Phonon-grade*
  presets. A run's relaxed structure: **Continue from the relaxed structure**, **Relax again from here** and
  **Download the relaxed recipe** (the relaxed structure with the run's relaxation settings, as Relax again from here).
  No change to the recipe format.
- **P2 - continue an SCF from a kept density**: **Continue this SCF** in a project's runs (and `scf: "continue"` with
  `from_run` in the API) runs that run's SCF again from its charge density (`startingpot = 'file'`, the density
  converted to the local pw.x's format as before): a tighter conv_thr, another SCF k-mesh, more bands, tstress /
  tprnfor, or finishing an SCF that stopped unconverged. The structure, pseudopotentials, cutoffs, spin, U,
  occupations, expert system settings and electric fields must match (the server checks). The run keeps its own
  density. Job parameters only: no recipe field. A relaxed run continues with its relaxed structure (no relaxation;
  the Relaxation tab's presets then set only conv_thr), and a run without a kept SCF shows the greyed buttons with the
  reason. The run records whether pw.x read the density and in how many iterations it converged, and warns when pw.x
  did not say it read it.
- **P3 - phonons by DFPT** (merged 21 Dec 2026, PR #217): the recipe's `phonons` block (q-mesh or spacing, tr2_ph, acoustic sum rule,
  ε∞ / Born charges, path, DOS), checked against what Quantum ESPRESSO 7.5's ph.x can do; a run runs ph.x after the
  SCF, then q2r.x and matdyn.x, and keeps `qe_phonons.json` and `qe_ph_dyn.zip`. Long q-meshes run as parts of whole
  q-points. On the server (Advanced plan, `dft.phonons`): Check shows the q-points, ph.x's rough time and the parts;
  a run in parts is a chain of jobs, each queued when the one before finishes; `GET /api/dft/runs/{job}/phonons`.
  The DFT form's **Phonons** tab (the block, with the q-points, perturbations, ph.x's time and the parts from the
  Check) and the **Phonons** result tab (dispersion and DOS in cm⁻¹ / THz / meV; Γ with the acoustic sum rule, ph.x's
  own on request; ε∞, Born charges; imaginary-mode warning); the run's figures include the dispersion and the DOS.
  Check: times on the processes the run will get (`PRAYOGA_QE_CPUS`), the size line with the phonons, "checking…" /
  the time it last ran, notes under "Notes on this recipe" by section.
  A run's data zip holds every file it made (with ph.x's matrices, the charge density, matdyn.x's `<seed>.freq` /
  `.freq.gp`, kept in the project too); the run card lists every file and every step; a project's zip with older files
  of the same name has `index.csv` (file → run, date, status). The Check names the lane the run takes (small or
  main queue, its processes) and that lane's time, as the dispatcher picks it; all parts of a phonon run go to one
  lane. The phonon DOS is on by default; a path jump (K|U) is one label and breaks the curves. ph.x's time is
  estimated per q-point from its k-points (the SCF mesh reduced by the small group of q, as ph.x counts them) times
  its modes, fitted to two Si runs; a run in parts is split by those per-q times. The run's zip also holds SKFitter's
  read (`_dft_cache.npz`). A magnet takes longer in ph.x's time
  (bcc Fe: the stack's run took 80 min, the estimate before was 46). The Born charges are reported with the charge-neutrality sum rule (ph.x's own kept as `born_raw`).
  Illustrative projects **dft-ph-si** (dispersion, DOS, ε∞), **dft-ph-mgo** (LO-TO splitting, Born charges) and
  **dft-ph-fe** (a magnetic metal; the soft modes at N and P against experiment as a reference), from the stack's
  runs (21 Dec 2026), with `tools/dft_pilot/run_phonon_examples.py` and `make_phonon_examples.py`.
- **P4 - phonons by finite displacements** (merged 22 Dec 2026, PR #218). ph.x's time (22 Dec 2026): ph.out's timers show that the
  moment, not a metal, slows the linear response (CG steps per k-point, mode and iteration: Si 8.4, Cu 8.4, Ni 12.4, Co
  13.7, Fe 17.1), but the estimate already runs long for metals: a moment of 2 Bohr magnetons per magnetic atom or more
  counts ×1.75 (bcc Fe), taken from an earlier SCF of the same structure in the project; without one a magnet gets the
  factor as an upper bound. Every run records its gap on the SCF mesh (`scf_edges`). Part 1, the recipe:
  `phonons.method: finite_displacement` with `supercell` (or `supercell_min_length`, 10 Å to the nearest image),
  `displacement` and `nac` (auto / off / given); phonopy's displacements with the magnetic moments, the displaced
  supercells' recipes, the checks (Check shows the supercell and the displacements). Part 2, the runner
  (`prayoga_dft.qe_phonopy_run`): the displaced supercells' SCFs with forces (`run_recipe(scf_only=True)`), in parts
  with `qe_fd_forces.zip`; the last part runs the cell (with ph.x at Γ for ε∞ and the Born charges when the LO-TO term
  comes from DFPT) and phonopy's force constants (symfc), dispersion, DOS and Γ into the same `qe_phonons.json`, with
  `qe_phonopy.yaml`. A layer gets no bulk LO-TO term by default. Part 3, the server: Check with the supercell, the
  displaced supercells and the parts of whole supercells (the cell's run the last), the chain of jobs, the files kept;
  plan limits `dft.phonon_max_supercell_atoms` (128) and `dft.phonon_max_displacements` (24) on Advanced; phonopy 4.13.0,
  phonors 0.9.1 and symfc 1.9.0 (BSD-3-Clause) in prayoga-core's dependencies and the lock. The first stack run
  (Si, 3 × 3 × 3): X and L off the supercell's q-grid gave the TA modes 12 % and 5 % low; the default supercell now
  prefers one with the path's labelled points on its grid (Si: 2 × 2 × 2 of the cubic cell), and the Check says which
  points are computed and which interpolated. A supercell's SCF time refitted (×0.456 on the model's SCF work). The
  second run (2 × 2 × 2 cubic, 64 atoms): X and L TA within 1.5 and 2 cm⁻¹ of DFPT; its SCF (4.18 GB) did not fit a
  4 GB small worker - the Check now estimates a supercell's memory, sends it to the main queue or refuses with the
  smaller supercell offered, and the guard names QE_SMALL_MEMORY on the small queue. Part 4, the web: the Phonons tab's
  Method switch (each method's own fields; for finite displacements the supercell - auto, n1 × n2 × n3, or a matrix
  from the YAML -, the displacement and the LO-TO term), the Check's plan (supercell, displaced supercells, time,
  memory, parts, the smaller supercell), and the result view's line on how the phonons were made; the DFT guide's
  section on finite displacements (layers get no bulk LO-TO term). The example runs `fd_mgo` (PAW), `fd_nio_uv` (U+V,
  a magnet) and `fd_fe` (expensive) report the Check's memory beside pw.x's own. From the stack's fd_si and fd_mgo
  runs (both within 2 cm⁻¹ of DFPT; MgO's LO-TO from ph.x at Γ within 0.2 cm⁻¹): the supercell's memory and SCF time
  by pseudopotential type - ultrasoft memory × 3.15 (the old × 2.4 had been fitted on the cloud's stand-in files and
  came out 20 % under pw.x for Si), PAW × 1.5 and SCF × 0.30 (MgO had been 1.68 and 1.65 times over). New illustrative
  projects dft-ph-si-fd and dft-ph-mgo-fd; the export script takes the fd seeds and keeps phonopy's file and the
  forces. NiO (U+V): the supercell on the crystal's cubic cell (64 atoms, 8.4 Å; the AFM cell's 2 × 2 × 2 reached
  5.9 Å), and an insulator smeared for its SCF is no longer taken for a metal when an earlier SCF shows a gap - the
  LO-TO term is then missing because of the method (ph.x has no electric field with smearing or U+V); fd_nio_uv
  gives published DFT+U+V values (ε∞ 5.41, Z* 2.16; Yang et al., J. Phys.: Condens. Matter 34, 295601 (2022)).
  phonopy's supercell matrix is now passed transposed (it takes the cell's vectors as columns; the matrices used so
  far were symmetric, so earlier runs are unchanged). **natx:** the 64-atom NiO U+V supercell stopped pw.x
  ("card_hubbard: Too many atoms", QE's natx 50 for a HUBBARD card): the QE worker image now compiles QE with natx 256
  (build argument QE_NATX, recorded in /opt/qe/share/doc/prayoga/qe-limits.json), the runner refuses a recipe over
  the compiled natx before pw.x starts, and the Check refuses a Hubbard cell (`hubbard.natx`) or phonon supercell
  (`phonons.natx`, with the largest that fits) over `PRAYOGA_QE_NATX` (default 256).
  **NiO U+V by finite displacements is not in this release** (follows in 1.0.x as dft-nio-uv-fd): on the stack its
  first 64-atom supercell's SCF took 8 h 20 min on 24 processes (the Check: 102 min), then pw.x stopped after the SCF
  had converged, in the force step, and the runner's cg retry (45-80 min an iteration) overwrote the first attempt's
  output. Since then: a retried step keeps the first attempt's files as `*.1` and says why in the job's messages; no
  cg retry after a converged SCF (the failure is not the diagonaliser's) or when cg (about 4 × the first attempt)
  could not finish in the time left; a cancelled run keeps its outputs too, the finite-displacement supercells'
  included; a Hubbard supercell's SCF estimate × 4.9 (that one run - it mixes the Hubbard projections with 24
  processes in one pool); the supercells' SCFs run in k-point pools (`pw.x -nk`: the largest divisor of the
  processes up to the k-points, at least 4 processes a pool, within the worker's memory - each pool holds its own
  grids and work arrays, which the memory estimate counts). To do for 1.0.x: reproduce the force-step failure (a
  32-atom U+V supercell with forces, fewer processes), separate the Hubbard and parallel-efficiency parts of the ×4.9,
  measure the pools' gain. After the merge (follow-up): the finite-displacement run card names the supercell (atoms,
  displaced supercells) instead of "q-points", and lists the displaced supercells' SCFs as their own step with ph.x
  at Γ (the LO-TO term) apart; the example report's columns name ph.x or the supercell SCFs. References: Si's ε∞ is
  checked by regression only, with experiment 11.9 as a reference (PBE overestimates it; the unsourced "13.6 ± 1.0"
  is gone); MgO's TO 396 cm⁻¹ from He et al., Phys. Rev. B 89, 064305 (2014), Table VII; the LO against Sangster et
  al. (1970)'s neutron Table 1 where it was measured - 724.8 ± 8.3 cm⁻¹ at q = (0.1, 0.1, 0.1) 2π/a (ours 696.0, -4 %)
  and 554.0 ± 6.7 at X (550.2) - instead of "725 next to Γ" (Sangster has no point at Γ, and no TO: its infrared
  frequency is Peckham's 1967); ε∞ 2.96 from Sangster's Table 4; Z* 1.96 labelled as derived (from 396 / 710 / 3.0).

### Groups, site types and course packages

Built on the branch `groups` for v1.0. Plan: claude/groups-plan.md.

- **`deploy/restore.sh` restores onto empty targets** (found in the live-upgrade rehearsal, 20 Dec): with every
  service but postgres and redis stopped, it drops and creates Keycloak's database and then PRAYOGA's, restores each
  (`--exit-on-error`), empties the files volume and unpacks the backup's files, prints the migration, row counts and
  file count, and only then starts the site; the first error stops it. A backup now restores onto a newer schema too
  (`pg_restore --clean` into the existing database could not drop tables newer ones reference).
- **`deploy/restore.sh` checks before it starts the site** (second rehearsal, 20 Dec): it unpacks a files archive in
  either layout into the volume - backup.sh's (`files/...`) or a copy of the volume itself (`./...`, which it used to
  unpack beside the volume: 0 files restored) - and exits with an error, the site still stopped, when the number of
  files on the volume differs from the archive's, the migration is missing, the row counts cannot be read or Keycloak
  has no accounts. It starts the QE worker again when `QE_AVAILABLE=true`.
- **`deploy/restore.sh` reads its checks' values from a mark** (third rehearsal, 20 Dec): `docker compose run` wrote
  its progress lines into the captured file count, so 2816 files against 2816 failed the check. Each value is now
  printed after `RESULT:` and read from there alone, and the numbers are compared as integers.

#### New: site types
- `PRAYOGA_SITE` sets the site type:
  - `research`: no classes, studies or marking (their pages are gone and their addresses answer "not found"); no
    student or teacher tick boxes at sign-up;
  - `edu`: new accounts are students; teacher on request;
  - `both`: the default, as before.
- The type shows on the Admin page, at GET /api/site and in `live_check`.
- A site with classes or research studies cannot become `research`: the server refuses to start.

#### New: groups
- Migration 0022 adds:
  - the tables `groups` and `group_members` (status, student-only, group admin, and per-group Teacher and Study
    coordinator);
  - `group_id` on classes, studies, access requests and audit entries.
- The upgrade puts every user in "IIT Bombay" as an active member, with the site admins as its group admins and the
  Teacher and Study coordinator permissions as roles in it. Every class, study, access request and old audit entry
  belongs to it.
- `users.group`, a free-text field that was never used, is dropped. `upgrade_check` lists its values, and they stay in
  the audit log (`upgrade.users_group_dropped`).
- `upgrade_check compare` also checks:
  - everyone is in a group;
  - the group admins are the site admins;
  - no Teacher or Study coordinator role was gained or lost;
  - every class and study has a group.
- Migration 0023 makes the upgraded members **student-only** when they hold no role and either signed up as students
  or are students in a class with no projects of their own outside classes. `upgrade_check compare` lists them with
  the reason, and reports a student-only member who holds a role.
- **Joining a group:**
  - people ask to join, and a group admin approves them;
  - accounts whose e-mail domain belongs to a group join it at their first login, pending approval unless the group
    needs none;
  - a student approved into a class becomes a student-only member of the class's group;
  - group admins and site admins add people directly.
- **Roles live in a group** (`/api/groups/...`):
  - group admins give Teacher and Study coordinator;
  - site admins appoint group admins;
  - classes and studies are made in a group, and a teacher in several groups chooses the group;
  - Teacher requests and the admin's Teacher and Study coordinator switches act in a group (the user's own, or the
    one named).
- **Group admins work only within their groups** (docs/guide/ADMIN.md, "What a group admin can do"):
  - their members;
  - Teacher requests made in their groups;
  - a read-only look at their groups' classes;
  - their studies, without changing the wording or documents and without exports;
  - the usage report and audit log of their groups.
  Everything else stays with the site admins. Audit entries about a class, assignment or study are tagged with its
  group.
- **TAs from another group:** class-only access, marked "outside the group" on the People tab, removable by the class
  group's admins, and logged in both groups.
- **Admin pages for groups:**
  - **Admin → Groups:** site admins make and edit groups;
  - **a group page:** pending joins (approve / decline), members with their roles (Teacher, Study coordinator; group
    admin by site admins), student-only, add, remove, and the group's classes and studies;
  - **the user page:** a Groups line (roles per group; add / remove), "Roles in" for users in several groups, and
    Classes and Studies tabs;
  - group admins get the Admin page of their groups;
  - the Admin page's tabs are linkable (`?tab=`).
- **The site role "group lead" is retired** (migration 0024). It was a label that gave no rights anywhere.
  - The site role is now User or Site admin; "Group admin" is the role in a group.
  - Accounts with group_lead become users, and the group admins of their group if they are in exactly one.
  - `upgrade_check` lists them and the audit log keeps them (`upgrade.group_lead_retired`).
  - A group admin's Users list no longer shows site roles.
- **Illustrative projects on an education site:**
  - closed to everyone but site admins;
  - group admins choose the subset open to their group's members (group page → Illustrative projects; logged);
  - students in an open class still have them hidden;
  - teachers grant only from the class's group's subset; the Grant dialog lists only that subset, and says so when
    the group has opened none;
  - the note on hidden illustrative projects gives every reason that applies (closed for the account, an open
    class, what the group allows);
  - a "both" or research site is unchanged.
- **Compose:** both compose files pass `PRAYOGA_SITE` (default `both`) to the api, worker and beat containers; the
  local stack also reads `deploy/.env` when there is one (its own development settings win; it sends no e-mail).
  A deploy test checks that every setting the server reads reaches the server containers.
  A `deploy/.env` from before the rename still works: its old `PRAYOG_*` names are read as `PRAYOGA_*`.
- **Plans per group** (migration 0025: `groups.plan_limits`, `groups.plan_ceiling`; empty, so nothing changes until
  they are set):
  - group admins set the Base and Advanced values of the platform's limits for their members, within a cap a site
    admin sets per limit and group (the Cap column of the group's Plans tab; a value above it offers "Raise the cap
    to … too" in the same save);
  - a member of several groups gets the most generous; a site admin's per-user overrides win; people in no group
    keep the site's values;
  - usage counts against the pool of the group whose values apply (assignment copies against the class's group),
    and a site admin can cap the pool's CPU-hours, storage and jobs per day;
  - Advanced resources for a class can be given by the group's admins when the ceiling allows;
  - My plan & usage names the group;
  - every change is logged.
- **One approval for a group's new accounts:** where new accounts wait for approval, a group admin approving a
  pending account's join (by e-mail domain or asked) approves the account too, logged "approved by <group admin> for
  <group>"; the same for a class: a teacher's or TA's approval of a pending account's join request approves the
  account (a student-only member of the class's group, the Base plan, illustrative projects closed; "approved by
  <teacher/TA> for <class>"). Accounts that join nothing still wait for a site admin.
- **Classes:** a due date entered without a time is due at 23:59 (a time without a date is refused) in New assignment
  and Edit the assignment - a date alone was dropped before; the class's pages, a student's copy and a submission show
  the way back: Classes › <class> › <assignment> (› submission n); an assignment from a package names its library.
- **Upgrade and dry run:** docs/RELEASING.md "Upgrade to groups, plans and course packages (0021 -> 0027)" (snapshot,
  compare, settings, going back) and docs/GROUPS_DRY_RUN.md (the script for a dry run with a site admin, group
  admins, a teacher, a TA from another group and students).
- Admin → Classes: the research study action is now **Change study…** (was "Set…").
- **Manual in the app** (G10): **Manual** in the menu (Help), on the public pages and in the public frame's header
  opens /manual, the user guides of docs/guide rendered in the app (also without signing in): links between guide
  pages stay in the app with their anchors, the repository's other documents are named as text until the repository
  is public. The web image now copies docs/guide for its build. A test renders every page and checks every link
  between them.
  - New pages: **Getting started** (first in the manual) and **Slater-Koster fits (SKFitter)** - the Tight Binding fit
    from the DFT data to the export, the SKFitter recipe box and the hand-off to Properties and NEGF; Recipes has a
    MnTe example of the SKFitter recipe and its rules for `source`, `checks` and `model_sha256`. The index follows the
    workflow (Getting started; DFT; Tight Binding: SKFitter, Wannier functions; Properties; NEGF; Recipes; Sharing;
    Classes; Course packages; Administration; Installing); the Recipes card links each recipe's section.
- **The menu** gets the window's full height; the text under it is one line, **About PRAYOGA · Support**: About
  opens the full text (credit line, contact, release note or licence and source code, copyright) on a click or on
  hover. The About page and the public pages keep the full text.
- **Course packages** (format and command line; docs/guide/PACKAGES.md): a class's assignments, questions and
  starting projects (set-up and input files, at most `PRAYOGA_PACKAGE_MAX_MB`, default 10 MB, per assignment) in one
  `.prayoga-course` file; `python -m prayoga_server.packages validate | export | import` (into a class as drafts,
  logged). Ids in a package can only point at its own files. Packages are kept out of the repository (`.gitignore`,
  a repository test).
  - Migration 0026: libraries (`course_packages`: the site's, a group's, a teacher's own), `assignments.package_*`
    and `assignment_questions.marking_guide`.
  - "Use in my class" and "Import and use in class" make draft assignments; "vN available" when a library has a
    later version (the assignments never change by themselves).
  - Marking guides per question, for the teacher and TAs only; packages carry them. A test walks every route as a
    student and checks every export: no guide anywhere.
  - **Export as course package…** on a class (the command line's export, downloaded and / or added to libraries).
  - Migration 0027: `assignments.guides_to_students` - **Show marking guides to students**: never (default), after
    the marks are released, or always (on the student's own submission and its print only); packages carry it. The
    guides also show, folded, on submissions and in the marking panel for the staff.
  - Web: a **Course packages** page (the libraries: add, download, delete), **From a course package…** on a class
    (use some or all assignments, or import a file and use it), "vN available" on assignments, and the marking guide
    in the question editor.
- **The route walk of group admins** (server/tests/test_group_route_walk.py): every admin and object route, called by
  group A's admin with group B's ids, answers 403 or 404. The lists they may read carry nothing of B's, and B's admin
  reaches nothing of A's.

### Classes and assignments

Built on the branch `assignments`. Plan and design: claude/assignments-plan.md; guide: [Classes and
assignments](guide/CLASSES.md).

#### New: classes and assignments

- **Teachers** (a permission an administrator gives: on the user page, or by approving a request - "I want to teach"
  under Classes or in My plan & usage, or the tick box of the registration form) make **classes**. Students ask to
  join with the class's code; the teacher or a TA approves. TAs see the roster and every student's work read-only.
- **Assignments** of a class hand out one of the teacher's projects: **Start** gives each student their own copy of
  its files and set-up (without its results); **Submit** freezes a read-only snapshot with the results (late after the
  due date; again allowed, the latest counts). Teacher and TAs see every copy and submission; CSV and zip downloads.
- Submissions are course records: removing a student keeps them (marked); only "Delete this student's submissions"
  (with their number) deletes them; a class or assignment with submissions is closed, or deleted by an administrator.
- **Illustrative projects** are hidden from a student while their class is open, with their copies of them, and come
  back when it closes; the teacher or an administrator can open one to a TA or student (a grant, with a reason).
- **"I'm joining PRAYOGA as a student in a course"** (a tick box at registration, and the switch "Illustrative
  projects: open / closed" on the user page and in the approval dialog) closes illustrative projects for the account,
  with or without a class, until an administrator opens them. Grants still apply on top.
- **Due dates**: each class card shows the next one ("Overdue" in red); a student's class page says "due in N days",
  "due today" or "overdue", and "submitted ..." (late marked); teachers see "N of M submitted"; Home lists what is due
  in the next 7 days. Moving a due date is recorded on the assignment page, and a submission judged against the old
  date says so ("on time (due date then: ...)").
- **Grants** from the row: "Grant example…" on each TA's and student's row (People, the assignment's table). A grant
  opens the person's own copies of the example and copies shared with them; withdrawing hides them again. "Grants made
  in this class" (class page) and "Grants made" (an admin's user page), with in force / withdrawn.
- **Sharing a copy of an illustrative project** with someone the block hides it from is refused with what to do (grant
  the example first); an older invitation shows why it is hidden instead of Accept.
- **Notices lead to the next step**: Accept / Decline of an invitation in the notice; a button to the class, the
  assignment, the illustrative project, Classes or Home. A grant's notice says where to find the example and the copy.
- **Submitted snapshots** are titled "<assignment> — <student> — submission n" (page, browser tab, zip) and show who
  submitted, when, which of how many, on time or late against the due date then, the note, and links to the
  assignment, the working copy and the other submissions; no Share / Members there.
- **Admin → Classes**: every class with its counts, the storage its deletion frees, created / closed, last activity;
  Open, CSV / zip, Delete; "closed more than N months ago" and "Download all, then delete" for closed classes;
  **Advanced resources** per class (the students' copies run with the Advanced plan's per-job resources).
- **Questions and answers**: the teacher writes questions (Markdown + LaTeX, the kinds of answer, marks; versioned,
  students told of changes); students answer beside their work (autosaved, the last few versions kept, a checklist of
  unanswered questions at Submit). A submission keeps the answers, the question text and version, and the runs of the
  copy until then (snapshot page, CSV columns questions / answered / runs, answers.json and runs.json in the zip).
- **Freeze & Attach**: a figure or table of a finished run of the student's copy, or a number of its result, frozen
  to an answer as an unchangeable copy with its provenance (run id, parameters, times, SHA-256); shown with "where
  from" on the answers, the snapshot page and to the teacher and TAs; kept by the submissions that hold it.
- **Roll numbers** (given at join, corrected by the teacher or a TA), a **marks sheet** per assignment (CSV: roll
  number, latest submission, late and "late by" in hours, a column per question, subtotal, penalty / bonus, total) for
  grading outside PRAYOGA, and **a record of staff looks** at a student's copy, submissions, answers and frozen
  outputs, which the student sees ("Who has looked at my work").
- **The research study, per class (off by default)**: a Study coordinator permission (admin), coordinators per
  class; studies with the ethics approval (PDF with committee, number, validity, PI, institution; renewals), the
  participant information sheet and the approved wording; a class is switched on (admin or its coordinator; the
  teacher can ask) only with these, an arm label and an independent coordinator. Students then choose on their class
  page (unticked, withdrawable, no effect on grades); after "valid until" the study pauses (no new consent, no export)
  until a renewal. The teacher and TAs see the choices only after the coordinator releases them (after final grades);
  the coordinator exports the agreeing students' data pseudonymised with study and arm (per class, or the study by
  arm) and the key separately. Admin → Studies lists every study (institution, approval, validity, PI, classes and
  arms, coordinators, consents, documents) with Open, Add document, Export and Pause; an admin adds coordinators of a
  whole study from the study (the permission comes with it; never a teacher or TA of its classes); a wrong document
  is withdrawn or replaced (kept, marked, hidden from students); the class's switch lists what is missing.
- **References**: DFT (Quantum ESPRESSO), Properties and NEGF Transport sections next to the tight-binding ones, and
  the software PRAYOGA uses with its licences. Surnames of several words ("van Setten", "Lopez Sancho") are cited
  whole. The same page is public at /references ("Acknowledgements & references" on the about page), no sign-in
  needed.
- **After an update**: the web server makes browsers check the app's page every time (its files, named by content,
  stay cached), and a page still running an older app says "PRAYOGA was updated on the server" with **Reload**.
- **Marking in the app**: the teacher and TAs give marks per question (out of its maximum; a question without one
  takes a comment only) and comments on a submission's page - the latest one, or an older one on purpose, labelled -
  with who and when; **Save all** saves every changed line at once, "Unsaved changes" shows until then, and
  leaving the page asks first; totals over the questions with a maximum. The teacher or a TA releases an assignment's marks
  (recorded and logged): students see them on their submission and get a notice and an e-mail; changes afterwards tell
  them. The marks sheet is filled from them; the research export carries marks (not comments) of consenting students.
- **Printing a submission**: a cover with the student's name and roll number, class, assignment, submission n of m,
  times and on time / late; the answers start on the first page.
- **Before the public release**: `PRAYOGA_PUBLIC_RELEASE` (default `false`) - the about page and the app's footer say
  "PRAYOGA v1.0 - public release coming soon (source under AGPL-3.0 after institutional approval)" and carry no links
  to the repository, PyPI, the images or the DOI; release day sets it to `true` (docs/RELEASING.md).
- **Before the TAs' dry run**: a re-freeze warning when the set-up or a newer run changes after a freeze; Print /
  save as PDF for submissions; a notice when an assignment opens and reminders 24 h and 1 h before the due date to
  those who have not submitted, also by e-mail when the server sends mail (each user can turn e-mails off); an
  answers and frozen-values CSV with question versions and freeze counts; "Preview as student".
- **Freeze & Attach from where the student looks**: "Freeze & attach ▾" on each plot of a Properties result and a
  freeze icon on each value and table cell (the server redraws the plot from the stored result as shown - zoom,
  series - PNG + SVG; no image from the browser; Undo). The dialog shows the run's figures (drawn on the server when
  missing) with previews, named values with units (bookkeeping apart), and a value picked from a table with its place.
  Number answers have a value and a unit; a question can require frozen answers. The same on the result pages of
  SKFitter, NEGF Transport and DFT; frozen band structures keep their Weights / ⟨σz⟩ colouring and the bands shown.
- Guide: [Classes and assignments](guide/CLASSES.md).

#### Upgrading (classes and assignments)

- **Twelve database migrations** (0010: classes, their members, assignments, students' copies, submissions, grants of
  illustrative projects; `users.is_teacher`; `projects.assignment_id`, `frozen_at` and `example_id`; 0011:
  `users.examples_closed`, `users.student_signup`, `submissions.due_at`; 0012: `notifications.link`,
  `ref`; 0013: `classes.closed_at`, from the audit log; 0014: questions, answers, answer revisions, frozen
  attachments, `submissions.answers` and `runs`; 0015: `class_members.roll_number`; 0016: the study - `users.is_study_coordinator`,
  `class_coordinators`, `study_consents`, `classes.consent_text` and `consent_released_at`; 0017:
  `users.email_notices`; 0018: `assignment_questions.require_frozen`, `answers.value` and `unit`; 0019: `studies`,
  `study_documents`, and on classes `study_id`, `study_arm`, `study_on`, `study_requested_at` / `_by` - every class
  off; 0020: `study_coordinators`, `studies.paused_at` / `_by`, `study_documents.withdrawn_at` / `_by` / `_reason`, and
  a study "<class> study (from before 0019)" for a class whose students chose under the earlier per-class consent;
  0021: `marks`, `assignments.marks_released_at` / `_by`)
  run when the api starts. They only add:
  nobody's access changes on the upgrade. 0010 fills `projects.example_id` - the illustrative project each existing
  copy came from - from the projects' settings and the audit log.
- **Keycloak**: the registration form gets two tick boxes: "I'm joining PRAYOGA as a student in a course"
  (illustrative projects closed for the account until an administrator opens them) and "I want to teach with PRAYOGA
  (needs admin approval)" (a request for the Teacher permission). An existing server needs
  `deploy/keycloak-profile.sh` once after the update (it adds the fields and their token claims `student`, `teach`);
  a new installation has them from `deploy/keycloak/prayoga-realm.json`.
- **Check the settings classes need**: `python -m prayoga_server.live_check` in the api container (the migration,
  `PRAYOGA_REQUIRE_APPROVAL`, mail - `--send-test <address>` sends one test mail -, beat, Keycloak and the sign-up tick
  boxes, research studies switched on); the live server's rehearsal and upgrade: docs/RELEASING.md, "The live server:
  rehearsal and upgrade". The TAs' dry run: docs/CLASSES_DRY_RUN.md.
- To go back: `docker compose -f deploy/docker-compose.yml run --rm --no-deps api alembic downgrade 0009` with the
  new images, before switching the code back (classes, assignments, submissions and grants go; students' copies and
  snapshots stay as ordinary projects of their students).

### New: sharing a project

- A project's owner can invite other users with an active account (by e-mail address or exact name) as **editor**
  (changes the set-up, uploads, runs) or **viewer** (sees and downloads); invitations are accepted or declined on the
  Projects page, which lists projects **Shared with me**. The owner changes roles, removes members and can hand the
  project over; members can leave. User guide: docs/guide/SHARING.md; reference: docs/ACCESS.md.
- Every page offers only what the user's role allows; the server checks every request against one access layer
  (`server/prayoga_server/access.py`; someone who is not a member gets "not found", a member whose role does not
  allow an action gets 403 naming the role).
- Two editors: the set-up is saved with a version; a save made on an older version is refused, the page says who
  changed it and offers Reload.
- In-app notices for invitations, joins, role changes, removals and hand-overs; every change is in the audit log.

### New: a page for each user (Admin)

- **Admin → Users → a user** opens a page of its own (`/admin/users/<id>`, linkable) instead of the popup: the user,
  their usage and the account actions (approve, suspend, plan, role) on top, and four tabs - **Plan & limits**
  (personal limits by module, each showing the plan's value and the user's), **Projects** (owned and shared with
  them: open read-only, files, delete with a reason; sortable, with a search), **Jobs** (running first, with Cancel)
  and **Activity** (the audit log about the user, including administrators' views of their projects). Guide:
  docs/guide/ADMIN.md.

### Changes to know about

- **Storage counts against the project's owner**: files in a shared project (members' uploads and the results of
  their calculations) use the owner's storage, number of files and retention. Calculations still count against
  whoever starts them. For projects with only their owner nothing changes.
- **Administrators** see other users' projects read-only (view, download, export), and each such view is written to
  the audit log (`admin.view`); `PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=false` turns it off (admins then see users, plans,
  quotas and job status only). They no longer rename, change, delete, upload to or cancel jobs in another user's
  project through the project pages: deleting a user's project or file is under **Admin → Users → a user →
  Projects**, with a reason the owner is told (`admin.project_deleted`, `admin.file_deleted`); cancelling a job stays
  in the admin pages (Running jobs, or the user's Jobs tab).
- A project id in a request that is not the user's (for example `GET /api/properties/registry?project_id=...`) is now
  refused with 404 instead of being ignored.
- The Materials Project key of a DFT project is used for its owner's searches only.
- **Fixed after rc1 (rc2):** a Properties or NEGF project opened from a Wannier run (*Continue in Properties*, *Use
  in NEGF Transport*) showed the first run of the list in the Model step's *Wannier run* picker instead of its own, and
  *Use this model* would have replaced the model with that run's. The picker now shows the project's own run (or
  fit), whose button says **In use** while its model is built or being built; a failed build can be started again.

### Upgrading an installation made before v1.0.0

- **`tools/stack_check.py`** (new, on the host): one report of the running stack - versions, memory and CPU limits
  against `deploy/.env` and Docker's memory, the worker's threads, the QE workers' settings, natx against the image's
  `qe-limits.json`, the QE programs, phonopy and symfc, then the api's `live_check` - each line OK / WARN / FAIL, with
  `--json` for a file. Run it before the backup and after `up -d` ([Administering PRAYOGA](guide/ADMIN.md#checking-the-stack-on-the-server)).
- **Three database migrations for sharing** (0007 project members, with an owner row for every existing project; 0008
  invitations; 0009 who saved a project's set-up last) run when the api starts, as every migration does
  (`deploy/update.sh`). They only add tables and columns: nobody's access changes on the upgrade.
- **Back up first** (`deploy/update.sh` does; or `deploy/backup.sh`). To go back to the version before: restore that
  backup (`deploy/restore.sh`), or - with the v1.0.0 images still in place - `docker compose -f
  deploy/docker-compose.yml run --rm --no-deps api alembic downgrade 0006` before switching the code back (pending
  invitations are dropped; members, roles and set-up versions go; projects, files and jobs stay).
- **Check the upgrade**: `python -m prayoga_server.upgrade_check snapshot` before and `... compare` after (in the api
  container) show that nobody reaches more or less than before (docs/RELEASING.md, "The live server: rehearsal and upgrade").
- New optional setting: `PRAYOGA_ADMIN_CAN_VIEW_PROJECTS` (default `true`; see deploy/.env.example).
- Only accounts an administrator has activated can be invited, so keep `PRAYOGA_REQUIRE_APPROVAL=true` on a public
  server (an e-mail address alone is not verified).

**WannierBerri caches are rebuilt once.** Properties keeps, per worker, the WannierBerri system it builds from a
Wannier run's postw90 files (the w90 route; `<work volume>/wb_cache/<id>/`). A cache made before the k-grid was saved
with it (commit eba989c, 21 Nov 2026; such a cache has no `prayoga_nkfft_recommended.json`) cannot be read by v1.0.0:
on its first use after the upgrade it is renamed `<id>.stale-<UTC time>` (kept, not deleted) and built again from the
run's postw90 files. That first job takes longer - reading the `.mmn` file alone takes several minutes for a large
model (e.g. 128 Wannier functions) - and the result says so (`engine_info.cache.rebuilt`: reason, old copy, time;
a note in the job). Later jobs read the new cache as before. Nothing needs doing before the upgrade.

- Disk: the stale copy stays next to the rebuilt cache and takes as much space as the old cache (gigabytes for large
  models) until it is removed together with that cache (the worker keeps `WB_CACHE_KEEP` caches). An administrator may
  delete the `wb_cache/*.stale-*` folders by hand once the rebuilt caches have been used.
- Results: a refined AHC or SHC run depends on WannierBerri's FFT batch, and a rebuilt cache can lead WannierBerri to
  choose another batch than before (docs/PROPERTIES.md, "Refined results depend on the FFT batch"). To reproduce an
  earlier refined result, run it with its batch pinned (`wb_fft_batch`, written by the recipe export since v1.0.0).
- WannierBerri is 26.11 (in the separate program prayoga-wb) instead of 1.8. Verified on EuMn2Bi2 (25 Nov 2026):
  the O0 recipe's AHC and SHC checks pass, and the O2 V4 anomalous Hall conductivity is identical to WannierBerri 1.8
  at the same FFT batch, max difference 7×10⁻⁸ S/cm. Compare refined results only at the same FFT batch. It does not
  symmetrise results in v1.0.0 (docs/LICENSES.md, "WannierBerri boundary").
- WannierBerri jobs run at 1.8's speed again: 26.x's basis rotations are put back on numpy's einsum path inside
  prayoga-wb (results equal to rounding; recorded as `engine_info.einsum`; `PRAYOGA_WB_EINSUM=wannierberri` turns it
  off). Each job uses `PRAYOGA_WB_THREADS` BLAS threads (default 1; both Docker stacks pass `WB_THREADS`, default 2, the image's setting; keep `WB_THREADS` × `WORKER_CONCURRENCY`
  ≤ the worker's cores).

## v1.0.0rc3 (25 Dec 2026)

The third release candidate of v1.0.0, tagged in the development repository only, like rc1 and rc2 (nothing
published until IIT Bombay's copyright filing is approved). It is rc2 with the two fixes below, both found in
research runs of hexagonal magnetic cells; everything else is as in rc2 and in the v1.0.0 section.

- **Fix - the Recipe Check warns about a nearly-Bravais lattice (#228):** lattice vectors (ibrav 0) that are nearly,
  but not exactly, cubic, hexagonal, tetragonal or orthorhombic (within 1e-3 relative / 0.05 deg, not 1e-8; rounded
  hexagonal vectors, for instance) now give the warning `lattice.nearly_ibrav`, naming the ibrav and lattice
  parameters to write instead. Such a cell makes pw.x miss symmetries or find near-symmetries that can stop
  projwfc.x ("d_matrix: D_S not orthogonal").
- **Fix - a failed DOS projection no longer fails the run (#227):** when projwfc.x stops on the DOS k-mesh after the
  SCF, the bands and the band projections have finished, the run is kept as succeeded with those results and a
  warning that it has no DOS (with the ibrav hint when the error is d_matrix's). Before, the whole run was marked
  failed. A retry of the DOS step without symmetry is planned for 1.0.x.

## v1.0.0rc2 (23 Dec 2026)

The second release candidate of v1.0.0, tagged in the development repository only, like rc1 (nothing published until
IIT Bombay's copyright filing is approved). It is rc1 with the fixes and documents below; everything else is as in
rc1 and in the v1.0.0 section.

- **Fix - the Model step of Properties and NEGF Transport:** a project opened from a Wannier run (*Continue in
  Properties*, *Use in NEGF Transport*) showed the first run of the list in the *Wannier run* picker instead of its
  own, and *Use this model* would have replaced the model with that run's. The picker now shows the project's own
  run or fit, whose button says **In use** while its model is built or being built (web tests for both sources).
- **Test - the recipe chain QE -> SKFitter -> Properties on Graphene-on-hBN:** the strict checks (C = 0, valley
  Chern C_K = −0.718) are made on the stored model; on a refit only what the fit determines (C = 0, C_K = −C_K′),
  because an energy-only fit does not fix which of the two carbons is lower. rc1's refit had them swapped (C_K
  +0.28); the refit's ordering is printed by the test. Both Graphene-on-hBN guides say so.
- **New tool - `tools/stack_check.py`:** one OK / WARN / FAIL report of a running stack from the host (versions,
  memory and CPU limits against `deploy/.env` and Docker's memory, the worker's threads, the QE workers' settings and
  natx, the QE programs, phonopy and symfc, then the api's `live_check`), with `--json`; run it before and after an
  upgrade (guide/ADMIN.md).
- **Docs and guides:** the DFT guide's phonon section (the order of a phonon run, DFPT, finite displacements, the
  Check, parts, LO-TO, results, plan limits, pitfalls, the five phonon examples with their references); INSTALL's
  memory profiles (small / everyday / big-QE) and the QE worker settings, `QE_NATX` and the QE recompile on an
  update; **postw90 runs in the QE worker** and its memory grows with Wannier functions² × k-points (BoltzWann on 128
  functions at 48 × 48 × 12 peaked at 27.6 GiB, more than the everyday 24g: use the big-QE profile; INSTALL and
  QE_SERVER.md); the classes, packages and admin guides brought up to date; these release notes as one v1.0.0
  section.

## v1.0.0rc1 (23 Dec 2026)

The first release candidate of v1.0.0, tagged in the development repository only (a dry run of the release
workflow; nothing published - no PyPI, no images, no public repository - until IIT Bombay's copyright filing is
approved). It holds everything in the v1.0.0 section below: the DFT module end to end
(relaxation form, continued SCF, phonons by DFPT and by finite displacements), groups, site types and course
packages, classes and assignments, and the v1.0.0 platform. Not in it yet (v1.0.0 final): the public repository
under prayoga-qp, the Zenodo DOI and the published images and packages (so the public pages and INSTALL.md keep
their release placeholders), the release-day screenshots, and NiO U+V phonons by finite displacements (1.0.x).
The copyright holder is written "Indian Institute of Technology Bombay" (no comma) everywhere - every source file's
header, the licence and notice files, the about page, the docs and guides, the image labels - as in the attorney's No
Objection Letter for the copyright application.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
