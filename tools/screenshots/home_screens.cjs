// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
//
// The screenshots of the public home / about page (web/public/about.html, section "The workflow"), taken from the
// illustrative projects on a running PRAYOGA, so they can be taken again for every release:
//
//   about/screen-dft.jpg         DFT: MoS2 monolayer (dft-mos2), the finished Quantum ESPRESSO run and its bands
//   about/screen-skfitter.jpg    Tight binding: Graphene-on-hBN (graphene-on-hbn), a Slater-Koster fit against the DFT
//                                bands, its report and the model on the lattice (no parameter at a bound)
//   about/screen-wannier.jpg     Tight binding: Bilayer graphene (wannier-bilayer-graphene), Wannier90 model vs DFT
//   about/screen-properties.jpg  Properties: hBN valley Berry curvature (props-hbn-valley), map over the zone
//   about/screen-negf.jpg        NEGF transport: zigzag graphene ribbon (negf-zigzag-ribbon), T(E)
//
// Needs a PRAYOGA in the development login mode (PRAYOGA_AUTH_MODE=dev) with its workers, e.g. the local Docker
// stack (docs/LOCAL_TESTING.md, A) or the API with PRAYOGA_CELERY_EAGER=true plus `npm run dev` (B; each job then gets
// one maths-library thread, PRAYOGA_EAGER_JOB_THREADS). It logs in as a new "Demo user" (demo-<time>@example.org), puts
// it on the Advanced plan with the bootstrap admin (admin@example.org, PRAYOGA_BOOTSTRAP_ADMINS), opens the five
// projects, runs what they need (a SKFitter fit of one to two minutes, a Berry-curvature map, a T(E)) and saves the
// pictures, cropped to the plots and tables: no run dates, status badges, user names or e-mail addresses. No password
// or token is written anywhere (the development login needs none).
//
//   cd web && npm install --no-save playwright && npx playwright install chromium     # once
//   node ../tools/screenshots/home_screens.cjs
//
// Settings (environment): PRAYOGA_WEB (default http://localhost:8080), PRAYOGA_API (default PRAYOGA_WEB/api),
// PRAYOGA_SHOTS (default web/public/about), PRAYOGA_ONLY (e.g. "dft,negf"), PRAYOGA_ADMIN (admin@example.org).
const path = require("path");
const fs = require("fs");
const { chromium } = require(require.resolve("playwright", { paths: [process.cwd(), path.join(__dirname, "..", "..", "web")] }));

const WEB = (process.env.PRAYOGA_WEB ?? "http://localhost:8080").replace(/\/$/, "");
const API = (process.env.PRAYOGA_API ?? WEB + "/api").replace(/\/$/, "");
const OUT = process.env.PRAYOGA_SHOTS ?? path.join(__dirname, "..", "..", "web", "public", "about");
const ONLY = process.env.PRAYOGA_ONLY ? process.env.PRAYOGA_ONLY.split(",") : null;
const ADMIN = process.env.PRAYOGA_ADMIN ?? "admin@example.org";
const LONG = 600_000;                              // a job on a slow laptop

async function api(method, p, token, body) {
  const r = await fetch(API + p, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text.slice(0, 300)}`);
  return text ? JSON.parse(text) : null;
}

/** The smallest card (Mantine Paper) around ``anchor`` that is at least ``minWidth`` px wide. */
async function card(anchor, minWidth = 700) {
  await anchor.waitFor({ timeout: LONG });
  const handle = await anchor.evaluateHandle((el, w) => {
    for (let e = el; e; e = e.parentElement)
      if (e.classList && e.classList.contains("mantine-Paper-root") && e.getBoundingClientRect().width >= w) return e;
    return el;
  }, minWidth);
  return handle.asElement();
}

/** Save the area from the top of ``top`` to the bottom of ``bottom`` (element handles), as wide as ``wide``, with a
 *  margin. */
async function save(page, name, top, bottom = top, wide = null) {
  await page.waitForTimeout(1500);                 // plots finish drawing
  const a = await top.boundingBox(), b = await bottom.boundingBox(), c = wide ? await wide.boundingBox() : null;
  const sy = await page.evaluate(() => window.scrollY);
  const left = Math.min(a.x, b.x, c ? c.x : Infinity), right = Math.max(a.x + a.width, b.x + b.width, c ? c.x + c.width : 0);
  const x = left - 8, y = a.y + sy - 8, w = right - left + 16, h = b.y + sy + b.height - y + 8;
  const file = path.join(OUT, `screen-${name}.jpg`);
  await page.screenshot({ path: file, type: "jpeg", quality: 80, fullPage: true, clip: { x, y, width: w, height: h } });
  console.log(`${file}  ${Math.round(w)}×${Math.round(h)} css px, ${Math.round(fs.statSync(file).size / 1024)} kB`);
}

const SHOTS = {
  async dft(page, open) {
    await open("dft-mos2");
    const plot = page.locator(".js-plotly-plot").first();
    await plot.waitFor({ timeout: LONG });
    const top = await page.getByRole("tab", { name: "Band structure" }).first().elementHandle();
    await save(page, "dft", top, await plot.elementHandle());
  },
  async skfitter(page, open) {
    await open("graphene-on-hbn");
    await page.getByRole("button", { name: "Read the DFT data" }).click({ timeout: 60_000 });
    await page.getByRole("button", { name: "Next: fit set-up →" }).click({ timeout: LONG });
    await page.getByText(/free parameters · Hamiltonian/).first().waitFor({ timeout: LONG });
    await page.waitForTimeout(2000);
    await page.locator('button:has-text("Run fit"):not([disabled])').click({ timeout: LONG });
    await page.getByText(/RMSE [0-9.]+ meV over/).first().waitFor({ timeout: LONG });
    // the bands with the fit report, and the model on the lattice; not the parameter table (it scrolls)
    await page.getByRole("button", { name: /^Download data \(\.zip\)/ }).first().evaluate((b) => {   // the download row
      (b.closest(".mantine-Group-root") ?? b).style.visibility = "hidden"; });
    const top = await page.getByText("Tight-binding vs DFT").first().elementHandle();
    const bottom = await page.getByText(/^Hover an atom for its on-site parameters/).first().elementHandle();
    await save(page, "skfitter", top, bottom);
  },
  async wannier(page, open) {
    await open("wannier-bilayer-graphene");
    await page.getByText("Wannier model vs DFT").first().waitFor({ timeout: LONG });
    const top = await page.getByText(/^Total spread/).first().elementHandle();
    const bottom = await page.getByText(/^Inside the frozen window/).first().elementHandle();
    await save(page, "wannier", top, bottom, await card(page.locator(".js-plotly-plot").first(), 900));
  },
  async properties(page, open) {
    await open("props-hbn-valley");
    await page.locator("[data-testid^=preset-]").first().click({ timeout: 60_000 });
    await page.getByRole("button", { name: "Run", exact: true }).click({ timeout: 60_000 });
    await page.getByText(/max \|Ω\| \(occupied/).first().waitFor({ timeout: LONG });
    const plot = await page.locator(".js-plotly-plot").first().elementHandle();   // the map only
    await save(page, "properties", plot);
  },
  async negf(page, open) {
    await open("negf-zigzag-ribbon");
    for (const n of ["Next: gates", "Next: contacts & fields", "Next: calculation"])
      await page.getByRole("button", { name: n }).click({ timeout: 60_000 });
    await page.getByRole("button", { name: "Run", exact: true }).click({ timeout: 60_000 });
    const device = page.getByText(/Device: .* Kwant/).first();
    await device.waitFor({ timeout: LONG });
    const plot = await page.locator(".js-plotly-plot").first().elementHandle();   // T(E) and the device line
    await save(page, "negf", plot, await device.elementHandle());
  },
};

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const admin = (await api("POST", "/auth/dev-login", null, { email: ADMIN, name: "Admin", admin: true })).access_token;
  const token = (await api("POST", "/auth/dev-login", null, { email: `demo-${Date.now()}@example.org`, name: "Demo user" })).access_token;
  const me = await api("GET", "/me", token);
  await api("PATCH", `/admin/users/${me.id}`, admin, { plan: "advanced" });
  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const ctx = await browser.newContext({ viewport: { width: 1680, height: 1000 }, deviceScaleFactor: 2, colorScheme: "light" });
  await ctx.addInitScript((t) => window.sessionStorage.setItem("prayoga.devToken", t), token);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const open = async (id) => {
    const p = await api("POST", `/examples/${id}/open`, token);
    await page.goto(`${WEB}/projects/${p.id}`);
    await page.getByTestId("example-banner").or(page.getByText("Illustrative project:").first()).first().waitFor({ timeout: 60_000 });
    // the app's fixed header would cover the top of a clipped full-page shot
    await page.addStyleTag({ content: ".mantine-AppShell-header{display:none!important}" });
  };
  for (const [name, take] of Object.entries(SHOTS)) {
    if (ONLY && !ONLY.includes(name)) continue;
    await take(page, open);
  }
  await browser.close();
  if (errors.length) { console.error("page errors:\n" + errors.join("\n")); process.exit(1); }
})().catch((e) => { console.error(e); process.exit(1); });
