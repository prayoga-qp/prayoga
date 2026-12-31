const { chromium } = require("playwright");
// Browser test of the DFT module's physics tabs (G-3) with ceria: one Ce in the primitive cell has only the
// ferromagnetic order (the page says to make a supercell); the 2x1x1 supercell has an antiferromagnetic one, which
// splits Ce into Ce1 / Ce2 and switches the spin on; the Structure tab shows the moments; DFT+U takes the suggested
// U for both species (HUBBARD card in the inputs); the band path editor resets the standard path and shares the
// points by length; the checks stay clean.
// Needs the stack of dft-qe.cjs (any library with Ce and O). Run:  node e2e/dft-physics.cjs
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

async function login(page, email, name) {
  await page.goto(B + "/login");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByText(`Welcome, ${name.split(" ")[0]}`).waitFor();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const admin = await token("admin@example.org", true);
  await api("GET", "/me", admin);
  const fay = await token("fay@example.org");
  const me = await api("GET", "/me", fay);
  await api("PATCH", `/admin/users/${me.id}`, admin, { plan: "advanced" });
  const pf = await api("POST", "/projects", fay, { product: "dft", name: "Ceria magnetism" });
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dftphys-"));
  const cifPath = path.join(dir, "CeO2.cif");
  fs.writeFileSync(cifPath, ["data_CeO2", "_symmetry_space_group_name_H-M 'P 1'", "_cell_length_a 3.8256", "_cell_length_b 3.8256",
    "_cell_length_c 3.8256", "_cell_angle_alpha 60", "_cell_angle_beta 60", "_cell_angle_gamma 60",
    "loop_", "_symmetry_equiv_pos_as_xyz", "'x, y, z'",
    "loop_", "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_fract_y", "_atom_site_fract_z",
    "_atom_site_occupancy", "Ce1 Ce 0 0 0 1", "O1 O 0.25 0.25 0.25 1", "O2 O 0.75 0.75 0.75 1", ""].join("\n"));

  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const errors = [];
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 1000 }, colorScheme: "light" })).newPage();
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push("console: " + m.text()));
  await login(page, "fay@example.org", "Fay Roy");
  await page.goto(`${B}/projects/${pf.id}`);
  await page.getByText("1. The recipe").waitFor();
  await page.getByText("Structure file", { exact: true }).click();
  await page.getByTestId("structure-import").locator("input[type=file]").setInputFiles(cifPath);
  await page.getByTestId("structure-summary").getByText("Fm-3m (225)").waitFor({ timeout: 30_000 });
  const checks = page.getByTestId("qe-checks");
  await checks.getByText(/plane waves/).waitFor({ timeout: 30_000 });

  // Magnetism: one Ce - ferromagnetic only; the 2x1x1 supercell has an antiferromagnetic order
  await page.getByRole("tab", { name: "Magnetism" }).click();
  const mag = page.getByTestId("magnetism");
  await mag.getByRole("button", { name: "Find the magnetic orders" }).click();
  const orders = page.getByTestId("magnetic-orders");
  await orders.getByText(/make a supercell first/).waitFor({ timeout: 30_000 });
  await mag.getByRole("button", { name: "Make a supercell" }).click();
  await mag.getByText(/2x1x1 supercell: 6 atoms/).waitFor({ timeout: 30_000 });
  await mag.getByRole("button", { name: "Find the magnetic orders" }).click();
  await orders.getByText("Antiferromagnetic 1").waitFor({ timeout: 30_000 });
  await orders.getByRole("button", { name: "use Antiferromagnetic 1" }).click();
  await mag.getByText(/spin set to collinear/).waitFor({ timeout: 30_000 });
  const pr = page.getByTestId("qe-pseudos");
  await pr.getByText("Ce1", { exact: true }).waitFor();
  await pr.getByText("Ce2", { exact: true }).waitFor();
  await shot(page, "dftphys_01_magnetism");

  // the moments in the 3D view's table
  await page.getByRole("tab", { name: "Structure" }).click();
  const sites = page.getByTestId("sites-table");
  await sites.getByText("Starting magnetisation").waitFor({ timeout: 30_000 });
  await sites.getByText("-0.50").first().waitFor();

  // DFT+U: the suggestion for both Ce species
  await page.getByRole("tab", { name: "DFT+U" }).click();
  const hub = page.getByTestId("hubbard");
  await hub.getByText(/usual for ceria/).first().waitFor({ timeout: 30_000 });
  await hub.getByRole("button", { name: "Use" }).first().click();
  await hub.getByRole("button", { name: "Use" }).first().click();
  await page.waitForTimeout(600);
  await page.getByRole("tab", { name: "Inputs" }).click();
  await page.getByText(/U Ce1-4f 4\.5/).first().waitFor({ timeout: 30_000 });
  await page.getByText(/U Ce2-4f 4\.5/).first().waitFor();
  await page.getByText(/nspin = 2/).first().waitFor();

  // the band path: the standard path of the supercell, 200 points shared by length
  await page.getByRole("tab", { name: "Band path" }).click();
  const pe = page.getByTestId("path-editor");
  await pe.getByRole("button", { name: "Standard path" }).click();
  await pe.getByRole("textbox", { name: "Points in all" }).fill("200");
  await pe.getByRole("button", { name: "Share them by length" }).click();
  await pe.getByText(/k-points on the path/).waitFor();
  const n = Number((await pe.getByText(/k-points on the path/).textContent()).match(/(\d+) k-points/)[1]);
  if (Math.abs(n - 200) > 15) throw new Error(`path points ${n}, about 200 expected`);
  await shot(page, "dftphys_02_path");
  await page.getByRole("tab", { name: "Checks" }).click();
  await checks.getByText(/plane waves/).waitFor({ timeout: 30_000 });
  if (await checks.getByText("Errors - the recipe cannot run").count()) throw new Error("the magnetic DFT+U recipe has errors");
  await browser.close();
  if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
  console.log("dft-physics e2e OK");
})().catch((e) => { console.error(e); process.exit(1); });
