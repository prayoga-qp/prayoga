const { chromium } = require("playwright");
// Browser smoke test of the whole platform (dev login, project, upload, limit, job + plots, access request,
// admin approval, phone layout). Needs the API + worker running in dev auth mode and the built web app served
// (vite preview) - see docs/WEB_PLATFORM.md.  Run:  node e2e/ui-smoke.cjs   (Playwright + Chromium installed)
const B = process.env.PRAYOGA_WEB ?? "http://127.0.0.1:4173";
const SHOTS = process.env.PRAYOGA_SHOTS ?? "e2e/screenshots";
const shot = (p, n) => p.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true });
(async () => {
  require("fs").mkdirSync(SHOTS, { recursive: true });
  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const errors = [];
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 860 }, colorScheme: "light" });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => m.type() === "error" && errors.push("console: " + m.text()));

  // not logged in: "/" is the home / about page (about.html) with its "Sign in" button
  await page.goto(B + "/");
  await page.waitForURL(/\/about\.html$/);
  await page.getByRole("heading", { name: "One path from the crystal to the device" }).waitFor();
  await shot(page, "00_landing");
  const broken = await page.evaluate(() => [...document.images].filter((i) => !i.complete || !i.naturalWidth).map((i) => i.src));
  if (broken.length) throw new Error("landing page: images not loaded: " + broken.join(", "));
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await page.waitForURL(/\/login$/);

  // login as Alice
  await page.getByLabel("E-mail").fill("alice@example.org");
  await page.getByLabel("Name").fill("Alice Rao");
  await shot(page, "01_login");
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByText("Welcome, Alice").waitFor();
  // the About text under the menu, with its links
  const about = page.getByTestId("about-text");
  await about.getByRole("link", { name: "Quantum Materials and Devices Hub" }).waitFor();
  if ((await about.getByRole("link", { name: "National Quantum Mission" }).getAttribute("href")) !== "https://dst.gov.in/")
    throw new Error("About text: National Quantum Mission link");
  await about.getByRole("link", { name: "support@prayoga-qp.in" }).waitFor();
  if (new URL(page.url()).pathname !== "/") throw new Error("after the login: not on the home page: " + page.url());
  await shot(page, "02_home");
  // the About link opens the landing page, whose buttons lead back into the app
  await about.getByRole("link", { name: "About PRAYOGA" }).click();
  await page.waitForURL(/\/about\.html\?from=app$/);
  await page.getByRole("link", { name: "Open PRAYOGA" }).first().click();
  await page.getByText("Welcome, Alice").waitFor();

  // Home: the modules (each card opens the module's home page); a new project from the module's page
  for (const slug of ["dft", "tight-binding", "properties", "negf"]) await page.getByTestId(`module-card-${slug}`).waitFor();
  for (const gone of ["spin-valley-qubits", "qtetris"])                // left PRAYOGA (own repositories, 23 Nov 2026)
    if (await page.getByTestId(`module-card-${gone}`).count()) throw new Error(`module card ${gone} still shown`);
  await page.getByTestId("module-card-tight-binding").click();
  await page.getByTestId("module-home-tight-binding").waitFor();
  await page.getByRole("button", { name: "+ New Tight Binding project" }).click();
  await page.getByLabel("Name").fill("Notes and uploads");
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("heading", { name: "Notes and uploads" }).waitFor();

  // upload a file
  const fs = require("fs");
  const os = require("os"), path = require("path");
  fs.writeFileSync(path.join(os.tmpdir(), "device_notes.txt"), "gate lever arm 0.1\n".repeat(2000));
  await page.locator('input[type="file"]').first().setInputFiles(path.join(os.tmpdir(), "device_notes.txt"));
  await page.getByText("device_notes.txt uploaded.").waitFor();
  await shot(page, "03_project_upload");

  // SKFitter (Quantum Materials): graphene sample (examples/skfitter/graphene-basic), p_z model - DFT data, set-up, fit result
  const SKDATA = process.env.PRAYOGA_SKDATA ?? path.join(__dirname, "..", "..", "examples", "skfitter", "graphene-basic");
  // a project can be deleted from the Projects list (with a confirmation)
  await page.goto(B + "/projects");
  await page.getByRole("button", { name: "New project" }).first().click();
  await page.getByLabel("Name").fill("Scratch to delete");
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("heading", { name: "Scratch to delete" }).waitFor();
  await page.goto(B + "/projects");
  await page.getByRole("button", { name: "Delete project Scratch to delete" }).click();
  await page.getByText('Delete "Scratch to delete"?').waitFor();
  await shot(page, "03c_project_delete");
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("link", { name: "Scratch to delete" }).waitFor({ state: "detached" });
  await page.goto(B + "/projects");
  await page.getByRole("button", { name: "New project" }).first().click();
  await page.getByLabel("Name").fill("Graphene pz");
  await page.getByRole("textbox", { name: "Module" }).click();
  await page.getByRole("option", { name: "Tight Binding" }).click();
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("heading", { name: "Graphene pz" }).waitFor();
  const [skChooser] = await Promise.all([page.waitForEvent("filechooser"), page.getByRole("button", { name: "Upload DFT files…" }).click()]);
  await skChooser.setFiles([path.join(SKDATA, "vasprun.xml"), path.join(SKDATA, "KPOINTS")]);
  await page.locator('button:has-text("Read the DFT data"):not([disabled])').waitFor({ timeout: 30000 });   // both files found
  await page.getByRole("button", { name: "Read the DFT data" }).click();
  await page.getByText(/C {2}·  P6\/mmm {2}·  VASP/).waitFor({ timeout: 60000 });
  await page.locator(".main-svg").first().waitFor({ timeout: 30000 });
  await page.waitForTimeout(1500);
  await shot(page, "12_skfitter_dft");
  await page.getByRole("button", { name: "Next: fit set-up →" }).click();
  await page.getByText("Orbitals per element").waitFor();
  await page.getByLabel("C p", { exact: true }).uncheck();
  await page.getByLabel("C pz", { exact: true }).check();
  await page.getByRole("textbox", { name: "Bands below E_F" }).fill("1");
  await page.getByRole("textbox", { name: "Bands above E_F" }).fill("1");
  await page.getByLabel(/Fit the distance-decay exponent/).uncheck();
  await page.getByText(/DFT bands 3–4 \(2 bands/).waitFor({ timeout: 30000 });
  // Base plan: at most 8 least-squares starts, no differential evolution
  await page.getByRole("textbox", { name: "Starts (least squares)" }).fill("20");
  await page.getByText("Not included in your plan").waitFor();
  await page.getByRole("textbox", { name: "Starts (least squares)" }).fill("2");
  await page.getByRole("textbox", { name: "Polish: max evaluations" }).fill("100");
  await shot(page, "13a_skfitter_window");
  await page.getByRole("tab", { name: "Starting values and bounds" }).click();
  await page.getByRole("button", { name: "Build model" }).click();
  await page.getByText(/3 free parameters · Hamiltonian 2×2/).waitFor({ timeout: 60000 });
  await page.getByRole("textbox", { name: "v_pzpzp_0 start" }).waitFor();
  await shot(page, "13_skfitter_setup");
  // starting values from a published parameter set: DFTB.org 3ob (graphene's pp-pi about -3 eV)
  await page.getByRole("textbox", { name: "Starting values from" }).click();
  await page.getByRole("option", { name: /DFTB\.org 3ob/ }).click();
  await page.getByText(/1 of 1 on-site energies, 2 of 2 integrals taken from the set/).waitFor({ timeout: 30000 });
  const ppp = Number(await page.getByRole("textbox", { name: "v_pzpzp_0 start" }).inputValue());
  if (!(ppp < -2 && ppp > -4.5)) throw new Error(`v_pzpzp_0 from 3ob: ${ppp}`);
  await shot(page, "13b_skfitter_start_set");
  await page.getByRole("button", { name: "Run fit ▶" }).click();
  await page.getByText(/RMSE [0-9.]+ meV over 300 k-points × 2 bands/).waitFor({ timeout: 120000 });
  await page.getByText("Fitted parameters").waitFor();
  await page.waitForTimeout(1500);
  await shot(page, "14_skfitter_result");
  // reload the page: the project remembers the fit
  await page.reload();
  await page.getByText(/RMSE [0-9.]+ meV over 300 k-points/).waitFor({ timeout: 30000 });
  // step 4 is an Advanced-plan feature: shown with "Request access" on Base
  await page.getByRole("button", { name: "Next: properties →" }).click();
  await page.getByText(/Property calculations .* are not included in your plan/).waitFor();

  // References: the desktop's list, numbered, with DOI links
  await page.getByRole("link", { name: "References" }).click();
  await page.getByTestId("reference").first().getByText("[1]").waitFor();
  await page.getByTestId("reference").first().getByRole("link", { name: /^https:\/\/doi\.org\// }).waitFor();
  // one section per module (SKFitter: skfitter/skfitter_references, Wannier: prayoga_wannier/references)
  for (const key of ["skfitter", "wannier"]) await page.getByTestId(`references-${key}`).waitFor();
  await shot(page, "15b_references");

  // request access for differential evolution
  await page.goto(B + "/account");
  await page.getByText("What my plan includes").waitFor();
  const row = page.getByRole("row", { name: /Differential evolution fits/ });
  await row.getByRole("button", { name: "Request access" }).click();
  await page.getByLabel("What is it for?").fill("Global search for the MoS2 fit; least squares gets stuck.");
  await page.getByRole("button", { name: "Send request" }).click();
  await page.getByText("Request sent").waitFor();
  await shot(page, "05_account");

  // admin
  await page.evaluate(() => sessionStorage.clear());
  await page.goto(B + "/login");
  await page.getByLabel("E-mail").fill("admin@example.org");
  await page.getByLabel("Name").fill("Sundeep (admin)");
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByText("Welcome").waitFor();
  await page.goto(B + "/admin");
  await page.getByRole("tab", { name: /Users/ }).waitFor();
  await page.getByText("alice@example.org").waitFor();
  await shot(page, "06_admin_users");
  await page.getByText("alice@example.org").click();
  await page.getByText("Personal limits").waitFor();
  await page.waitForTimeout(500);
  await shot(page, "07_admin_user_drawer");
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: /Access requests/ }).click();
  await page.getByRole("button", { name: "Decide" }).click();
  await page.getByLabel("Note to the user (optional)").fill("Approved for the MoS2 study.");
  await shot(page, "08_admin_decide");
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByText("No requests.").waitFor();
  await page.getByRole("tab", { name: "Plans" }).click();
  await page.getByText("Differential evolution fits").first().waitFor();
  await shot(page, "09_admin_plans");
  await page.getByRole("tab", { name: /Clean-up/ }).click();
  await page.getByRole("button", { name: "Check" }).click();
  await page.getByText('"dry_run": true').waitFor();
  await shot(page, "10_admin_cleanup");
  await page.getByRole("tab", { name: "Parameter sets" }).click();
  await page.getByText("DFTB.org matsci-0-3").click();
  await page.getByRole("textbox", { name: "Ti d" }).waitFor();
  await page.getByRole("tab", { name: "Pair check" }).click();
  await page.getByText(/Two-centre integrals at/).waitFor();
  await shot(page, "10b_admin_paramsets");
  await page.keyboard.press("Escape");
  // illustrative projects: hBN-Valley only for Alice, with the Advanced plan's resources
  await page.getByRole("tab", { name: "Illustrative Projects" }).click();
  const card = page.getByTestId("example-access-hbn-valley");
  await card.getByText("Selected users").click();
  await card.getByText("Nobody yet").waitFor();
  await card.getByRole("switch", { name: "Allow Advanced plan for hBN-Valley" }).click({ force: true });
  await card.getByRole("textbox", { name: "Add a user to hBN-Valley" }).fill("alice");
  await page.getByRole("option", { name: /alice@example.org/ }).click();
  await card.getByText(/alice@example.org/).waitFor();
  await card.getByRole("button", { name: "Save" }).click();
  await page.getByText("hBN-Valley: access saved.").waitFor();
  await shot(page, "10c_admin_examples");
  // move Alice to the Advanced plan (for the SKFitter properties below)
  await page.evaluate(async () => {
    const h = { Authorization: `Bearer ${sessionStorage.getItem("prayoga.devToken")}`, "Content-Type": "application/json" };
    const users = await (await fetch("/api/admin/users", { headers: h })).json();
    const alice = users.find((u) => u.email === "alice@example.org");
    await fetch(`/api/admin/users/${alice.id}`, { method: "PATCH", headers: h, body: JSON.stringify({ plan: "advanced" }) });
  });

  // back as Alice: override visible + notice
  await page.evaluate(() => sessionStorage.clear());
  await page.goto(B + "/login");
  await page.getByLabel("E-mail").fill("alice@example.org");
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByText("Welcome").waitFor();
  await page.goto(B + "/account");
  const deRow = page.getByRole("row", { name: /Differential evolution fits/ });
  await deRow.getByText("Included").waitFor();
  console.log("override visible:", await deRow.getByText("personal").count());

  // SKFitter step 4 on the Advanced plan: Wannier export, Berry curvature (SK) and AHC (Kubo on H(R))
  await page.goto(B + "/projects");
  await page.getByRole("link", { name: "Graphene pz" }).click();
  await page.getByRole("button", { name: "Next: properties →" }).click();
  await page.getByRole("button", { name: "Export Wannier files" }).click();
  await page.getByText(/Exported \(k-mesh 12×12×1\)/).waitFor({ timeout: 60000 });
  // the band check sits in the export box and is ticked as soon as the Wannier files exist
  const bandCheck = page.getByRole("checkbox", { name: "Bands: DFT vs tight-binding vs Wannier" });
  for (let i = 0; i < 20 && !(await bandCheck.isChecked()); i++) await page.waitForTimeout(250);
  if (!(await bandCheck.isChecked())) throw new Error("band check not ticked after the export");
  await page.getByLabel(/Anomalous Hall conductivity/).check();
  await page.getByLabel("Wannier export · Kubo on H(R), fitted bands").check();
  for (const [i, v] of ["12", "12", "1"].entries()) await page.getByRole("textbox", { name: `k-mesh ${"abc"[i]}`, exact: true }).first().fill(v);
  await page.getByRole("button", { name: "Compute selected properties" }).click();
  await page.getByRole("tab", { name: /AHC σxy - Wannier export \(Kubo on H\(R\)\)/ }).waitFor({ timeout: 120000 });
  await page.getByRole("tab", { name: /Band comparison - Wannier export \(WannierBerri\)/ }).waitFor({ timeout: 120000 });
  await page.getByRole("tab", { name: /Berry curvature Ωz - path - SK Hamiltonian/ }).click();
  await page.locator("img[alt^='Berry curvature']").waitFor({ timeout: 30000 });
  await page.waitForTimeout(1000);
  await shot(page, "15_skfitter_properties");

  // Tight Binding - Illustrative Projects: the list, one guide, open it as a project; its set-up and fixed λ are filled in
  await page.goto(B + "/m/tight-binding/examples");
  await page.getByTestId("examples-table").getByText("Iron-Magnetic").waitFor();
  if ((await page.getByTestId("examples-table").locator("tbody tr").count()) !== 12) throw new Error("examples: not 12 rows");
  await page.getByTestId("examples-table").getByRole("row", { name: /hBN-Valley/ }).getByText("Advanced resources").waitFor();
  await shot(page, "17_examples");
  await page.getByTestId("examples-table").getByText("Graphene-Spin-Orbit").click();
  await page.getByTestId("example-guide").getByText(/What makes the fit work/).waitFor();
  await shot(page, "17b_example_guide");
  await page.getByRole("button", { name: "Open as my project" }).click();
  await page.getByTestId("example-banner").waitFor({ timeout: 30000 });
  await page.getByTestId("example-hint").getByText(/Read the DFT data/).waitFor();
  await page.getByRole("button", { name: "Read the DFT data" }).click();
  await page.getByRole("button", { name: "Next: fit set-up →" }).click({ timeout: 90000 });
  const lam = page.getByRole("textbox", { name: "lambda_C_p start" });
  await lam.waitFor({ timeout: 90000 });                      // the model is built by itself, the table filled in
  for (let i = 0; i < 40 && (await lam.inputValue()) !== "0.0077"; i++) await page.waitForTimeout(250);
  if ((await lam.inputValue()) !== "0.0077") throw new Error("example: λ(C, p) not fixed at 0.0077: " + (await lam.inputValue()));
  if ((await page.getByRole("textbox", { name: "lambda_C_p hi" }).inputValue()) !== "0.00771") throw new Error("example: λ bound");
  await page.getByTestId("example-hint").getByText(/Run fit/).waitFor();
  await shot(page, "17c_example_setup");
  // the altermagnet: the moments of the two Mn from MAGMOM appear in the model line
  await page.goto(B + "/m/tight-binding/examples");
  await page.getByTestId("examples-table").getByText("MnTe-Altermagnet").click();
  await page.getByRole("button", { name: "Open as my project" }).click();
  await page.getByTestId("example-banner").waitFor({ timeout: 30000 });
  await page.getByRole("button", { name: "Read the DFT data" }).click();
  await page.getByRole("button", { name: "Next: fit set-up →" }).click({ timeout: 90000 });
  await page.getByText(/TB electrons [0-9.]+ · moments Mn1 ↑, Mn2 ↓/).waitFor({ timeout: 90000 });
  await shot(page, "17d_example_altermagnet");

  // phone width
  const m = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const mp = await m.newPage();
  await mp.goto(B + "/login");
  await mp.getByLabel("E-mail").fill("alice@example.org");
  await mp.getByRole("button", { name: "Log in" }).click();
  await mp.getByText("Welcome").waitFor();
  await mp.screenshot({ path: `${SHOTS}/11_phone.png` });
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  console.log("phone horizontal overflow:", overflow);

  console.log("errors:", errors.length ? errors : "none");
  await browser.close();
})().catch((e) => { console.error("FAILED:", e.message); process.exit(1); });
