const { chromium } = require("playwright");
// Browser test of the DFT module (Quantum ESPRESSO): an Advanced user picks the ready-made hBN recipe in a DFT project,
// sees the pseudopotential table, the checks, the YAML and the inputs, runs it on the QE queue and gets the band plot and
// the run's summary; "Use in SKFitter" opens a new SKFitter project that reads the run by itself and goes on to the fit
// set-up; another SKFitter project takes the run with "Import from a DFT project"; a CIF file becomes a complete recipe
// (summary, 3D view, atoms, another cell); a Base user sees why Run is off.
// Needs the API, a normal worker and a QE worker (worker -Q qe; stand-in pw.x / projwfc.x are fine: tests/fake_qe.py
// with PRAYOGA_QE_BIN_DIR) in dev auth mode, and the built web app (vite preview). Run:  node e2e/dft-qe.cjs
const B = process.env.PRAYOGA_WEB ?? "http://127.0.0.1:4173";
const SHOTS = process.env.PRAYOGA_SHOTS ?? "e2e/screenshots";
const shot = (p, n) => p.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true });

async function api(method, path, token, body) {
  const res = await fetch(B + "/api" + path, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) throw new Error(`${method} ${path}: ${res.status} ${await res.text()}`);
  return res.json();
}
const token = async (email, admin = false) => (await api("POST", "/auth/dev-login", null, { email, name: email.split("@")[0], admin })).access_token;

async function login(page, email, name) {
  await page.goto(B + "/login");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByText(`Welcome, ${name.split(" ")[0]}`).waitFor();
}

async function chooseOption(page, label, option) {
  await page.getByRole("textbox", { name: label }).click();
  await page.getByRole("option", { name: option }).click();
}

(async () => {
  require("fs").mkdirSync(SHOTS, { recursive: true });
  // Alice on the Advanced plan, Bob on Base; a DFT project each, and an SKFitter project of Alice's for the import
  const alice = await token("alice@example.org");
  const me = await api("GET", "/me", alice);
  const admin = await token("admin@example.org", true);
  await api("GET", "/me", admin);
  await api("PATCH", `/admin/users/${me.id}`, admin, { plan: "advanced" });
  const pa = await api("POST", "/projects", alice, { product: "dft", name: "hBN (DFT)" });
  const ps = await api("POST", "/projects", alice, { product: "skfitter", name: "hBN fit (import)" });
  const bob = await token("bob@example.org");
  await api("GET", "/me", bob);
  const pb = await api("POST", "/projects", bob, { product: "dft", name: "Graphene" });

  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const errors = [];
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push("console: " + m.text()));

  await login(page, "alice@example.org", "Alice Rao");
  await page.getByText("DFT (Quantum ESPRESSO)").first().waitFor();                  // the module's card on Home
  await page.goto(`${B}/projects/${pa.id}`);
  await page.getByText("1. The recipe").waitFor();
  await chooseOption(page, "Ready-made recipe", "Monolayer hBN");
  await page.getByTestId("qe-settings").waitFor();
  // the pseudopotential table: one row per species, the library's description of the chosen file
  const pseudos = page.getByTestId("qe-pseudos");
  await pseudos.getByText("B.pbe-n-kjpaw_psl.1.0.0.UPF").first().waitFor().catch(() => undefined);
  await pseudos.getByText(/PAW · scalar-relativistic/).first().waitFor();
  if ((await pseudos.getByText(/PAW · scalar-relativistic/).count()) !== 2) throw new Error("pseudopotential table: two rows expected");
  // the checks: no errors, the size and the files SKFitter gets
  const checks = page.getByTestId("qe-checks");
  await checks.getByText(/plane waves/).waitFor();
  await checks.getByText(/SKFitter gets qe_bands.xml, qe_bands.in, qe_scf.out, qe_projwfc_up/).waitFor();
  await shot(page, "dft_01_recipe");
  // a change in the form is checked again: an ecutrho below 4 x ecutwfc is an error, and Run is off
  const rho = page.getByRole("textbox", { name: "ecutrho (Ry)" });
  await rho.fill("100");
  await checks.getByText(/ecutrho must be at least 4 x ecutwfc/).waitFor();
  if (await page.getByTestId("qe-run").isEnabled()) throw new Error("Run should be off while the recipe has errors");
  await rho.fill("480");
  await checks.getByText(/plane waves/).waitFor();
  // the recipe as YAML, and the three inputs
  await page.getByRole("tab", { name: "Recipe (YAML)" }).click();
  const yaml = await page.getByRole("textbox", { name: "Recipe (YAML)" }).inputValue();
  if (!yaml.includes("format: prayog-qe-recipe") || !yaml.includes("ecutrho: 480")) throw new Error("YAML tab: " + yaml.slice(0, 200));
  await page.getByRole("tab", { name: "Inputs" }).click();
  await page.getByText("calculation = 'bands'", { exact: false }).first().waitFor();

  // run it: the QE queue, progress, then the band plot and the summary - and stop there, or go on to SKFitter
  await page.getByTestId("qe-run").click();
  await page.getByTestId("qe-summary").waitFor({ timeout: 900_000 });      // real Quantum ESPRESSO: a few minutes
  await page.getByText("129 k-points × 12 bands", { exact: false }).waitFor();
  await page.locator(".js-plotly-plot").first().waitFor({ timeout: 60_000 });
  await page.getByText(/highest occupied level: -4\.04/).waitFor();
  await page.getByTestId("use-in-skfitter").waitFor();
  await shot(page, "dft_02_done");
  const proj = await api("GET", `/projects/${pa.id}`, alice);
  const names = proj.files.map((f) => f.name);
  for (const n of ["hbn_qe_bands.xml", "hbn_qe_projwfc_up", "hbn_qe_run.zip"].map((x) => x.replace("hbn", proj.settings.dft.seed)))
    if (!names.includes(n)) throw new Error(`project files: no ${n} in ${names.join(", ")}`);
  const job = (await api("GET", `/jobs?limit=5`, alice)).find((j) => j.kind === "dft.qe");
  if (!job || job.queue !== "qe" || job.status !== "succeeded" || job.product !== "dft") throw new Error("QE job: " + JSON.stringify(job));

  // the page remembers the run: reloading shows it again
  await page.goto(`${B}/projects/${pa.id}`);
  await page.getByTestId("qe-summary").waitFor({ timeout: 15_000 }).catch(async (e) => { await shot(page, "dft_err_reload"); throw e; });

  // "Use in SKFitter": a new SKFitter project, which reads the run's files by itself; then the fit set-up
  await page.getByTestId("use-in-skfitter").click();
  await page.waitForURL((u) => !u.pathname.endsWith(pa.id), { timeout: 15_000 });
  await page.getByTestId("imported-from").waitFor({ timeout: 15_000 });
  await page.locator(".js-plotly-plot").first().waitFor({ timeout: 120_000 });
  await shot(page, "dft_03_use_in_skfitter");
  await page.getByRole("button", { name: "Next: fit set-up →" }).click();
  await page.getByText("Orbitals", { exact: false }).first().waitFor();
  const made = (await api("GET", "/projects", alice)).find((p) => p.name === "hBN (DFT) (from DFT)");
  if (!made || made.product !== "skfitter") throw new Error("Use in SKFitter: no new SKFitter project");

  // "Import from a DFT project" in an SKFitter project of its own
  await page.goto(`${B}/projects/${ps.id}`);
  await page.getByText("Import from a DFT project").click();
  const panel = page.getByTestId("dft-import");
  const row = panel.locator("tr", { hasText: "hBN (DFT)" }).first();          // the newest run (several on a reused stack)
  await row.getByRole("button", { name: "Import" }).click();
  await page.locator(".js-plotly-plot").first().waitFor({ timeout: 120_000 });
  await page.getByTestId("imported-from").waitFor();
  await shot(page, "dft_04_import");
  const sp = await api("GET", `/projects/${ps.id}`, alice);
  const copies = sp.files.filter((f) => f.kind === "copy").map((f) => f.name).sort();           // + the DFT cache it read
  if (JSON.stringify(copies) !== JSON.stringify(["qe_bands.in", "qe_bands.xml", "qe_projwfc_up", "qe_scf.out"].map((n) => `${proj.settings.dft.seed}_${n}`).sort()))
    throw new Error("import: copied files " + JSON.stringify(copies));

  // a structure file (CIF): read into a complete recipe; the summary, the 3D view and the atoms; another cell
  const pc = await api("POST", "/projects", alice, { product: "dft", name: "CeO2 from CIF" });
  const cifPath = require("path").join(require("os").tmpdir(), "CeO2.cif");
  require("fs").writeFileSync(cifPath, [                         // the fcc primitive cell of ceria, written as P1
    "data_CeO2", "_symmetry_space_group_name_H-M 'P 1'", "_cell_length_a 3.8256", "_cell_length_b 3.8256",
    "_cell_length_c 3.8256", "_cell_angle_alpha 60", "_cell_angle_beta 60", "_cell_angle_gamma 60",
    "loop_", "_symmetry_equiv_pos_as_xyz", "'x, y, z'",
    "loop_", "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_fract_y", "_atom_site_fract_z",
    "_atom_site_occupancy", "Ce1 Ce 0 0 0 1", "O1 O 0.25 0.25 0.25 1", "O2 O 0.75 0.75 0.75 1", ""].join("\n"));
  await page.goto(`${B}/projects/${pc.id}`);
  await page.getByText("1. The recipe").waitFor();
  await page.getByText("Structure file", { exact: true }).click();
  await page.getByTestId("structure-import").locator("input[type=file]").setInputFiles(cifPath);
  const summary = page.getByTestId("structure-summary");
  await summary.getByText("Fm-3m (225)").waitFor({ timeout: 30_000 });
  await summary.getByText(/3 atoms in the standard primitive cell/).waitFor();
  await summary.getByText(/Band path G – X – W – K – G – L – U – W – L – K – U – X/).waitFor();
  await page.getByTestId("qe-pseudos").getByText(/PAW · scalar-relativistic/).first().waitFor();   // the library's files
  const checks2 = page.getByTestId("qe-checks");
  await checks2.getByText(/plane waves/).waitFor({ timeout: 30_000 });
  if (await checks2.getByText("Errors - the recipe cannot run").count()) throw new Error("CIF recipe has errors");
  await page.getByRole("tab", { name: "Structure" }).click();
  await page.getByTestId("structure-tab").waitFor({ timeout: 30_000 });
  await page.getByTestId("atoms-table").getByLabel("atom 3 x").waitFor();
  await shot(page, "dft_07_structure_file");
  await page.getByText(/Conventional \(12\)/).click();
  await summary.getByText(/12 atoms in the standard conventional cell/).waitFor({ timeout: 30_000 });
  if ((await page.getByTestId("atoms-table").locator("tbody tr").count()) !== 12) throw new Error("conventional cell: 12 atoms expected");
  await shot(page, "dft_08_conventional");
  // the recipe and the file are remembered with a run; reloading without one starts afresh - fine for a draft

  // Bob (Base plan): the module explains the Advanced plan; he can check a recipe but not run it
  await ctx.clearCookies();
  const page2 = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  page2.on("pageerror", (e) => errors.push("pageerror (bob): " + e.message));
  await login(page2, "bob@example.org", "Bob Sen");
  await page2.goto(`${B}/projects/${pb.id}`);
  await page2.getByText("Running Quantum ESPRESSO is part of the Advanced plan", { exact: false }).waitFor();
  await chooseOption(page2, "Ready-made recipe", "Graphene (quick test)");
  await page2.getByTestId("qe-checks").waitFor();
  await page2.getByText(/over the limit of your plan/).first().waitFor();
  if (await page2.getByTestId("qe-run").isEnabled()) throw new Error("Bob (Base) must not be able to run QE");
  await shot(page2, "dft_05_base_plan");

  // phone width: the panel stacks
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${B}/projects/${pa.id}`);
  await page.getByTestId("qe-summary").waitFor();
  await shot(page, "dft_06_phone");

  await browser.close();
  if (errors.length) throw new Error("browser errors:\n" + errors.join("\n"));
  console.log("DFT module (Quantum ESPRESSO): OK");
})().catch((e) => { console.error(e); process.exit(1); });
