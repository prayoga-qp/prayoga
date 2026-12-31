const { chromium } = require("playwright");
// Browser test of the SKFitter lattice views on all twelve illustrative projects (Base plan; EuMn2Bi2 then again on
// Advanced): step 1 "Lattice structure", step 2 "Neighbours included", step 3 the model on the lattice (hover an atom
// for its on-site values, click near a bond for its hoppings, the table rows light up). Screenshots of every view.
// Needs the API in dev auth mode (PRAYOGA_CELERY_EAGER=true is fine) and the built web app served (vite preview).
//   node e2e/lattice-examples.cjs            PRAYOGA_WEB (default http://127.0.0.1:4173), PRAYOGA_API (http://127.0.0.1:8000)
const fs = require("fs");
const B = process.env.PRAYOGA_WEB ?? "http://127.0.0.1:4173";
const A = (process.env.PRAYOGA_API ?? "http://127.0.0.1:8000") + "/api";
const SHOTS = process.env.PRAYOGA_SHOTS ?? "e2e/screenshots/lattice";
const ONLY = process.env.PRAYOGA_ONLY ? process.env.PRAYOGA_ONLY.split(",") : null;

const IDS = ["graphene-basic", "graphene-soc", "graphene-rashba", "hbn-valley", "graphene-on-hbn", "platinum-soc", "iron-magnetic", "cerium-f",
  "ceria-f", "mos2-TMDC-2D", "MnTe-altermagnet", "EuMnBi"];
const ATOMS = { "graphene-basic": 2, "graphene-soc": 2, "graphene-rashba": 2, "hbn-valley": 2, "graphene-on-hbn": 4, "platinum-soc": 1, "iron-magnetic": 1,
  "cerium-f": 1, "ceria-f": 3, "mos2-TMDC-2D": 6, "MnTe-altermagnet": 4, EuMnBi: 10 };
const BASE_OK = new Set(IDS.slice(0, 11));

async function api(method, path, token, body) {
  const t0 = Date.now();
  const r = await fetch(A + path, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${text.slice(0, 300)}`);
  const out = text ? JSON.parse(text) : null;
  if (out && typeof out === "object") Object.defineProperty(out, "_ms", { value: Date.now() - t0 });
  return out;
}
const login = async (email, admin = false) => (await api("POST", "/auth/dev-login", null, { email, name: email.split("@")[0], admin })).access_token;

/** Share of canvas pixels that differ from the corner colour (a blank canvas gives ~0). */
async function inked(page, scope) {
  const canvas = page.locator(`${scope} [data-testid=lattice-canvas] canvas`).first();
  await canvas.waitFor({ timeout: 30000 });
  await page.waitForTimeout(1200);
  return canvas.evaluate((c) => {
    const tmp = document.createElement("canvas");
    tmp.width = 160; tmp.height = 120;
    const g = tmp.getContext("2d");
    g.drawImage(c, 0, 0, 160, 120);
    const d = g.getImageData(0, 0, 160, 120).data;
    const [r0, g0, b0] = [d[0], d[1], d[2]];
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if (Math.abs(d[i] - r0) + Math.abs(d[i + 1] - g0) + Math.abs(d[i + 2] - b0) > 40) n++;
    return n / (160 * 120);
  });
}

/** A screenshot of one element from a full-page shot (the app's sticky header would cover an element shot). */
async function shotEl(page, locator, file) {
  const box = await locator.boundingBox();
  const sy = await page.evaluate(() => window.scrollY);
  await page.screenshot({ path: file, fullPage: true, clip: { x: box.x, y: box.y + sy, width: box.width, height: box.height } });
}

/** Move / click over a grid of points on the canvas until ``testid`` shows up. */
async function scan(page, scope, testid, click) {
  const box = await page.locator(`${scope} [data-testid=lattice-canvas] canvas`).first().boundingBox();
  const target = page.getByTestId(testid);
  for (const f of [0.5, 0.25, 0.125]) {
    for (let y = box.y + box.height * f / 2; y < box.y + box.height; y += box.height * f)
      for (let x = box.x + box.width * f / 2; x < box.x + box.width; x += box.width * f) {
        if (click) await page.mouse.click(x, y); else await page.mouse.move(x, y);
        await page.waitForTimeout(click ? 120 : 60);
        if (await target.isVisible()) { const t = await target.innerText({ timeout: 500 }).catch(() => null); if (t) return t; }
      }
  }
  for (let y = box.y + 6; y < box.y + box.height; y += 9)
    for (let x = box.x + 6; x < box.x + box.width; x += 9) {
      if (click) await page.mouse.click(x, y); else await page.mouse.move(x, y);
      if (await target.isVisible()) { const t = await target.innerText({ timeout: 500 }).catch(() => null); if (t) return t; }
    }
  return null;
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const email = `lattice-${Date.now()}@example.org`;
  const token = await login(email);
  const admin = await login("admin@example.org", true);
  const me = await api("GET", "/me", token);
  // the Base plan's SKFitter limits as they are; only its job and storage allowances raised for a run through all twelve
  await api("PATCH", `/admin/users/${me.id}`, admin, { set_overrides: { "storage.max_files": 1000, "storage.max_total_mb": 20000,
    "platform.max_jobs_per_day": 500, "platform.cpu_hours_per_month": 100 } });
  const browser = await chromium.launch({ args: ["--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const ctx = await browser.newContext({ viewport: { width: 1500, height: 950 }, colorScheme: "light" });
  await ctx.addInitScript((t) => window.sessionStorage.setItem("prayoga.devToken", t), token);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message + "\n" + (e.stack || "").slice(0, 1500)));
  page.on("console", (m) => m.type() === "error" && !/403|Forbidden|Failed to load resource/.test(m.text()) && errors.push("console: " + m.text()));
  const report = [];

  async function run(id, plan) {
    const tag = `${String(IDS.indexOf(id) + 1).padStart(2, "0")}_${id}${plan === "advanced" ? "_advanced" : ""}`;
    const row = { id, plan, atoms: ATOMS[id] };
    const ok = plan === "advanced" || BASE_OK.has(id);
    let p = await api("POST", `/examples/${id}/open`, token);
    await page.goto(`${B}/projects/${p.id}`);
    // step 1
    const readBtn = page.getByRole("button", { name: /Read the DFT data/ });
    await page.getByTestId("example-banner").waitFor({ timeout: 30000 });
    if (!(await readBtn.isVisible())) await page.locator(".mantine-Stepper-step").first().click();   // reopened at a later step
    await readBtn.waitFor({ timeout: 30000 });
    if (!(await page.getByRole("tab", { name: "Lattice structure" }).isVisible())) await readBtn.click();
    await page.getByRole("tab", { name: "Lattice structure" }).click({ timeout: 120000 });
    await page.getByTestId("structure-info").waitFor({ timeout: 30000 });
    const sites = await page.getByTestId("sites-table").locator("tbody tr").count();
    if (sites !== ATOMS[id]) throw new Error(`${id}: ${sites} rows in the sites table, expected ${ATOMS[id]}`);
    if (ok) {
      row.structure_ink = await inked(page, "[data-testid=structure-tab]");
      if (row.structure_ink < 0.01) throw new Error(`${id}: the lattice canvas looks blank (${row.structure_ink})`);
      row.counts = await page.getByTestId("structure-counts").innerText();
      await page.getByTestId("structure-tab").locator("[data-testid=lattice-canvas]").hover();
      await page.mouse.move(5, 5);
    } else {
      await page.getByText(/atoms in the unit cell: 10 atoms requested, your plan allows 8/).first().waitFor();
      row.structure = "limit shown";
    }
    await shotEl(page, page.getByTestId("structure-tab"), `${SHOTS}/${tag}_1_lattice.png`);
    // step 2
    await page.getByRole("button", { name: "Next: fit set-up →" }).click();
    // an illustrative project builds its model on arrival (and shows the parameter table): wait for that first
    if (ok) await page.getByText(/free parameters ·/).waitFor({ state: "attached", timeout: 120000 });
    else await page.getByText(/atoms in the unit cell/).first().waitFor({ timeout: 60000 });
    await page.getByRole("tab", { name: "Neighbours included" }).click();
    if (ok) {
      await page.getByTestId("neighbour-lines").waitFor({ timeout: 30000 });
      row.neighbour_ink = await inked(page, "[data-testid=neighbours-tab]");
      if (row.neighbour_ink < 0.005) throw new Error(`${id}: the neighbours canvas looks blank`);
      row.lines = (await page.getByTestId("neighbour-text").textContent()).split("\n");
      if (!/shell \d+: \d+ × /.test(row.lines[0])) throw new Error(`${id}: neighbour text: ${row.lines[0]}`);
      await shotEl(page, page.getByTestId("neighbours-tab"), `${SHOTS}/${tag}_2_neighbours.png`);
    } else {
      await page.getByText(/atoms in the unit cell/).first().waitFor();
      await page.screenshot({ path: `${SHOTS}/${tag}_2_neighbours.png` });
      row.neighbours = "limit shown";
      report.push(row);
      return;
    }
    // timings of the three calls (server side, cached DFT data)
    p = await api("GET", `/projects/${p.id}`, token);
    const mem = p.settings.skfitter;
    row.ms_structure = (await api("POST", "/skfitter/structure", token, { job_id: mem.dft_job }))._ms;
    row.ms_neighbours = (await api("POST", "/skfitter/neighbours", token, { job_id: mem.dft_job, cfg: mem.cfg }))._ms;
    // step 3: a short fit, then the model on the lattice
    const dftJob = await api("GET", `/jobs/${mem.dft_job}`, token);
    const fit = await api("POST", "/jobs", token, { kind: "skfitter.fit", project_id: p.id, params: {
      dft: dftJob.result.dft, elements: dftJob.result.meta.elements, cfg: mem.cfg, initial: {}, bounds: {}, seed: mem.seed,
      opts: { method: "ls", n_starts: 1, refine_max_nfev: 5, seed: 0, refine: true } } });
    if (fit.status !== "succeeded") throw new Error(`${id}: fit ${fit.status} ${fit.error}`);
    await api("PATCH", `/projects/${p.id}`, token, { settings: { ...p.settings, skfitter: { ...mem, fit_job: fit.id } } });
    row.ms_parammap = (await api("POST", "/skfitter/parammap", token, { job_id: mem.dft_job, fit_job_id: fit.id }))._ms;
    await page.reload();
    await page.getByTestId("param-lattice").waitFor({ timeout: 60000 });
    row.param_ink = await inked(page, "[data-testid=param-lattice]");
    const hover = await scan(page, "[data-testid=param-lattice]", "onsite-tip", false);
    if (!hover) throw new Error(`${id}: no on-site tooltip found by hovering`);
    row.tooltip = hover.replace(/\s+/g, " ");
    await page.locator("main").first().screenshot({ path: `${SHOTS}/${tag}_3a_onsite_hover.png` }).catch(() => page.screenshot({ path: `${SHOTS}/${tag}_3a_onsite_hover.png` }));
    await page.mouse.move(5, 5);
    const hit = await scan(page, "[data-testid=param-lattice]", "bond-card", true);
    if (!hit) throw new Error(`${id}: no bond card found by clicking`);
    row.bond = hit.split("\n")[0];
    row.marked_rows = await page.locator("tr[data-marked]").count();
    if (!row.marked_rows) throw new Error(`${id}: no parameter rows marked for the bond`);
    await page.mouse.move(5, 5);
    await page.screenshot({ path: `${SHOTS}/${tag}_3b_bond_click.png`, fullPage: true });
    report.push(row);
  }

  try {
    for (const id of IDS) if (!ONLY || ONLY.includes(id)) { await run(id, "base"); console.log("ok", id); }
    if (!ONLY || ONLY.includes("EuMnBi")) {
      await api("PATCH", `/admin/users/${me.id}`, admin, { plan: "advanced" });
      await run("EuMnBi", "advanced");
      console.log("ok EuMnBi advanced");
    }
  } finally {
    fs.writeFileSync(`${SHOTS}/report.json`, JSON.stringify({ report, errors }, null, 1));
    await browser.close();
  }
  if (errors.length) { console.error(errors); process.exit(1); }
  console.log(JSON.stringify(report, null, 1));
})().catch((e) => { console.error(e); process.exit(1); });
