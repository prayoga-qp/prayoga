const { chromium } = require("playwright");
// Browser test of the DFT module's structure databases (G-1b): the admin stores the site's Materials Project key in the
// Admin console (a wrong key is refused); a user takes CeO2 from the COD, a MoS2 layer from an OPTIMADE provider and
// CeO2 from the Materials Project - each read like a structure file - and the project remembers where its structure came
// from; without a site key, a user saves their own key for one project.
// Needs the API in dev auth mode pointed at stand-in databases (tests/fake_structure_dbs.py: PRAYOGA_COD_URL,
// PRAYOGA_MP_API_URL, PRAYOGA_OPTIMADE_PROVIDERS - see that file) and the built web app (vite preview).
// Run:  node e2e/dft-databases.cjs
const B = process.env.PRAYOGA_WEB ?? "http://127.0.0.1:4173";
const SHOTS = process.env.PRAYOGA_SHOTS ?? "e2e/screenshots";
const GOOD_KEY = "e2e-good-key-0123456789";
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
  await page.getByRole("option", { name: option, exact: true }).click();
}

async function searchAndUse(page, kind, text, id) {
  const box = page.getByTestId("database-search");
  await box.getByText(kind, { exact: true }).click();
  await box.getByRole("textbox", { name: "Search for" }).fill(text);
  await box.getByRole("button", { name: "Search" }).click();
  await page.getByRole("button", { name: `use ${id}` }).click();
}

(async () => {
  require("fs").mkdirSync(SHOTS, { recursive: true });
  const admin = await token("admin@example.org", true);
  await api("GET", "/me", admin);
  await api("DELETE", "/admin/services/materials_project", admin);                    // start without a site key
  const carol = await token("carol@example.org");
  await api("GET", "/me", carol);
  const pc = await api("POST", "/projects", carol, { product: "dft", name: "Ceria (database)" });
  const dave = await token("dave@example.org");
  await api("GET", "/me", dave);
  const pd = await api("POST", "/projects", dave, { product: "dft", name: "Own key" });
  const other = await api("POST", "/projects", dave, { product: "dft", name: "Other" });

  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const errors = [];
  const newPage = async (who) => {                                    // one browser context per user
    const p = await (await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "light" })).newPage();
    p.on("pageerror", (e) => errors.push(`pageerror (${who}): ${e.message}`));
    p.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(`console (${who}): ${m.text()}`));
    return p;
  };
  let page = await newPage("admin");

  // the admin's key: a wrong one is refused by the Materials Project, the right one is kept and shown by its end
  await login(page, "admin@example.org", "Admin Istrator");
  await page.goto(B + "/admin");
  await page.getByRole("tab", { name: "Structure databases" }).click();
  const svc = page.getByTestId("admin-services");
  await svc.getByText(/No site key/).waitFor();
  await svc.getByLabel("API key").fill("wrong-key-0000000000");
  await svc.getByRole("button", { name: "Check and save" }).click();
  await svc.getByText(/refused the request/).waitFor();
  await svc.getByLabel("API key").fill(GOOD_KEY);
  await svc.getByRole("button", { name: "Check and save" }).click();
  await svc.getByText("…6789").waitFor();
  if (await page.getByText(GOOD_KEY).count()) throw new Error("the key must not be shown");
  await shot(page, "dftdb_01_admin");

  // Carol: the COD, an OPTIMADE provider, the Materials Project
  page = await newPage("carol");
  await login(page, "carol@example.org", "Carol Iyer");
  await page.goto(`${B}/projects/${pc.id}`);
  await page.getByText("1. The recipe").waitFor();
  await page.getByText("Database", { exact: true }).click();
  await page.getByTestId("database-search").waitFor();
  await searchAndUse(page, "Formula", "CeO2", "9009008");
  const summary = page.getByTestId("structure-summary");
  await summary.getByText("Fm-3m (225)").waitFor();
  await page.getByTestId("structure-source").getByText("COD 9009008").waitFor();
  await page.getByTestId("qe-checks").waitFor();                                  // the checks of the new recipe
  await shot(page, "dftdb_02_cod");

  await chooseOption(page, "Database", "OPTIMADE");
  await searchAndUse(page, "Elements", "Mo, S", "opt-mos2");
  await summary.getByText("2D").waitFor();
  await page.getByText(/sets the vacuum/).waitFor();
  await page.getByTestId("structure-source").getByText("Stand-in OPTIMADE opt-mos2").waitFor();

  await chooseOption(page, "Database", "Materials Project");
  await searchAndUse(page, "Formula", "CeO2", "mp-20194");
  await page.getByTestId("structure-source").getByText("Materials Project mp-20194").waitFor();
  await summary.getByText("Fm-3m (225)").waitFor();
  await shot(page, "dftdb_03_mp");
  // the project remembers the structure and where it came from
  await page.waitForTimeout(800);
  await page.reload();
  await page.getByTestId("structure-source").getByText("Materials Project mp-20194").waitFor();
  const desc = (await api("GET", `/projects/${pc.id}`, carol)).settings.dft.qe.recipe.description;
  if (!desc.startsWith("From Materials Project mp-20194: CeO2")) throw new Error("recipe description: " + desc);

  // no site key: Dave uses his own, for his project only
  await api("DELETE", "/admin/services/materials_project", admin);
  page = await newPage("dave");
  await login(page, "dave@example.org", "Dave Sen");
  await page.goto(`${B}/projects/${pd.id}`);
  await page.getByText("Database", { exact: true }).click();
  await page.getByText(/Search the Materials Project with your own API key/).click();
  await page.getByLabel("Materials Project API key").fill(GOOD_KEY);
  await page.getByRole("button", { name: "Save the key" }).click();
  await page.getByText(/your own API key \(…6789\) for this project/).waitFor();
  await chooseOption(page, "Database", "Materials Project");
  await searchAndUse(page, "ID", "mp-20194", "mp-20194");
  await page.getByTestId("structure-source").getByText("Materials Project mp-20194").waitFor();
  await shot(page, "dftdb_04_own_key");
  const dbs = await api("GET", `/dft/databases?project_id=${other.id}`, dave);
  if (dbs.databases.find((d) => d.id === "mp").available) throw new Error("the key belongs to one project only");

  await browser.close();
  if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
  console.log("dft-databases e2e OK");
})().catch((e) => { console.error(e); process.exit(1); });
