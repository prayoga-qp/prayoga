const { chromium } = require("playwright");
// Browser test of the DFT module's protocols, libraries and the project's own pseudopotentials (G-2): a CIF becomes a
// recipe with the Balanced protocol and SSSP; Precise switches to SSSP precision; PseudoDojo SR is chosen and the page
// says which element it lacks; the user adds a UPF file of their own, it is listed as usable, chosen for B in the
// ready-made hBN recipe, passes the checks and is used by a run; a broken file is listed with the reason.
// Needs the stack of dft-qe.cjs with a library that has SSSP and PseudoDojo installed: tools/qe_pseudo/
// install_libraries.py (stand-in archives: tests/test_qe_libraries.py make_archives, "--from"). Run:
//   node e2e/dft-protocols.cjs
const B = process.env.PRAYOGA_WEB ?? "http://127.0.0.1:4173";
const SHOTS = process.env.PRAYOGA_SHOTS ?? "e2e/screenshots";
const shot = (p, n) => p.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true });
const fs = require("fs");
const path = require("path");
const os = require("os");

async function api(method, p, token, body) {
  const res = await fetch(B + "/api" + p, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) throw new Error(`${method} ${p}: ${res.status} ${await res.text()}`);
  return res.json();
}
const token = async (email, admin = false) => (await api("POST", "/auth/dev-login", null, { email, name: email.split("@")[0], admin })).access_token;

async function waitValue(locator, want, what) {               // a Select's shown value, once it says ``want``
  for (let i = 0; i < 60; i++) {
    const v = await locator.inputValue().catch(() => "");
    if (v.includes(want)) return v;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`${what}: ${await locator.inputValue()} (expected ${want})`);
}

async function login(page, email, name) {
  await page.goto(B + "/login");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByText(`Welcome, ${name.split(" ")[0]}`).waitFor();
}

function upf(element, z) {                                   // a stand-in UPF header (tests/_qe_fixtures.py upf_text)
  return `<UPF version="2.0.1">\n<PP_INFO>\n mine\n</PP_INFO>\n<PP_HEADER generated="test"\n element="${element}" pseudo_type="PAW" `
    + `relativistic="scalar" has_so="F"\n functional="SLA  PW   PBX  PBC" z_valence="${z}.0E+00" wfc_cutoff="4.5E+01" `
    + `rho_cutoff="3.6E+02"\n number_of_wfc="2"/>\n<PP_PSWFC>\n<PP_CHI.1 type="real" size="10" label="2S" l="0" occupation="2.0">\n0.0\n`
    + `</PP_CHI.1>\n<PP_CHI.2 type="real" size="10" label="2P" l="1" occupation="4.0">\n0.0\n</PP_CHI.2>\n</PP_PSWFC>\n</UPF>\n`;
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const admin = await token("admin@example.org", true);
  await api("GET", "/me", admin);
  const erin = await token("erin@example.org");
  const me = await api("GET", "/me", erin);
  await api("PATCH", `/admin/users/${me.id}`, admin, { plan: "advanced" });
  const pe = await api("POST", "/projects", erin, { product: "dft", name: "Ceria protocols" });
  const st = await api("GET", "/dft", erin);
  if (!(st.libraries ?? []).some((l) => l.name.startsWith("SSSP"))) throw new Error("the server has no SSSP library (see the header)");

  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dftprot-"));
  const cifPath = path.join(dir, "CeO2.cif");
  fs.writeFileSync(cifPath, ["data_CeO2", "_symmetry_space_group_name_H-M 'P 1'", "_cell_length_a 3.8256", "_cell_length_b 3.8256",
    "_cell_length_c 3.8256", "_cell_angle_alpha 60", "_cell_angle_beta 60", "_cell_angle_gamma 60",
    "loop_", "_symmetry_equiv_pos_as_xyz", "'x, y, z'",
    "loop_", "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_fract_y", "_atom_site_fract_z",
    "_atom_site_occupancy", "Ce1 Ce 0 0 0 1", "O1 O 0.25 0.25 0.25 1", "O2 O 0.75 0.75 0.75 1", ""].join("\n"));
  const minePath = path.join(dir, "B.mine.UPF");
  fs.writeFileSync(minePath, upf("B", 3));
  const junkPath = path.join(dir, "Junk.upf");
  fs.writeFileSync(junkPath, "not a pseudopotential\n");

  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const errors = [];
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 1000 }, colorScheme: "light" })).newPage();
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push("console: " + m.text()));
  await login(page, "erin@example.org", "Erin Das");
  await page.goto(`${B}/projects/${pe.id}`);
  await page.getByText("1. The recipe").waitFor();
  await page.getByText("Structure file", { exact: true }).click();
  await page.getByTestId("structure-import").locator("input[type=file]").setInputFiles(cifPath);
  const summary = page.getByTestId("structure-summary");
  await summary.getByText("Fm-3m (225)").waitFor({ timeout: 30_000 });
  const prot = page.getByTestId("qe-protocol");
  await prot.getByText(/band structures for fitting/).waitFor();          // Balanced, the default
  const ce = page.getByRole("textbox", { name: "Pseudopotential of Ce" });
  const o = page.getByRole("textbox", { name: "Pseudopotential of O" });
  const library = prot.getByRole("textbox", { name: "Library" });
  await waitValue(ce, "★ Ce.pbe-eff-test.UPF", "Ce");             // the library's file, recommended in the table
  await waitValue(library, "SSSP 1.3.0 PBE efficiency", "library");

  // Precise: SSSP precision; then PseudoDojo SR, which has no Ce
  await prot.getByText("Precise", { exact: true }).click();
  await waitValue(library, "SSSP 1.3.0 PBE precision", "library");
  await waitValue(ce, "Ce.pbe-pre-test.UPF", "Ce");
  await library.click();
  await page.getByRole("option", { name: "PseudoDojo 0.4 PBE SR standard", exact: true }).click();
  await page.getByTestId("qe-protocol-notes").getByText(/Ce: not in PseudoDojo 0\.4 PBE SR standard/).waitFor();
  await waitValue(o, "O.dojo04-pbe-sr.upf", "O");
  await shot(page, "dftprot_01_protocol");

  // the user's own files: one usable, one not
  const own = page.getByTestId("user-pseudos");
  await own.locator("input[type=file]").setInputFiles(minePath);
  await own.getByText(/B · PAW · scalar-relativistic/).waitFor({ timeout: 30_000 });
  await own.locator("input[type=file]").setInputFiles(junkPath);
  await own.getByText(/not a readable UPF file|not a UPF file/).waitFor({ timeout: 30_000 });
  // a run with it (the stand-in programs give hBN's bands, so the ready-made hBN recipe with the user's B file)
  await page.getByText("Ready-made", { exact: true }).click();
  await page.getByRole("textbox", { name: "Ready-made recipe" }).click();
  await page.getByRole("option", { name: "Monolayer hBN" }).click();
  const b = page.getByRole("textbox", { name: "Pseudopotential of B" });
  await waitValue(b, "B.pbe-n-kjpaw_psl.1.0.0.UPF", "B");
  await b.click();
  await page.getByRole("option", { name: "B.mine.UPF", exact: true }).click();
  await page.getByTestId("qe-pseudos").getByText(/your file · PAW/).waitFor();
  const checks = page.getByTestId("qe-checks");
  await checks.getByText(/plane waves/).waitFor({ timeout: 30_000 });
  if (await checks.getByText("Errors - the recipe cannot run").count()) throw new Error("the recipe with the user's file has errors");
  await shot(page, "dftprot_02_own_file");
  await page.getByTestId("qe-run").click();
  await page.getByText(/Run Quantum ESPRESSO again|Fermi energy/).first().waitFor({ timeout: 120_000 });
  const proj = await api("GET", `/projects/${pe.id}`, erin);
  const job = await api("GET", `/jobs/${proj.settings.dft.job}`, erin);
  if (job.status !== "succeeded") throw new Error(`run: ${job.status} ${job.error}`);
  if (!job.params.pseudo_files || !job.params.pseudo_files["B.mine.UPF"]) throw new Error("the run did not use the user's file");
  await shot(page, "dftprot_03_run");
  await browser.close();
  if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
  console.log("dft-protocols e2e OK");
})().catch((e) => { console.error(e); process.exit(1); });
