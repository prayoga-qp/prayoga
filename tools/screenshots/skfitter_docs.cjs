// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
//
// The screenshots of docs/SKFITTER_WEB.md (docs/images/skfitter-web/*.jpg), taken from the illustrative project
// Graphene-on-hBN (examples/skfitter/graphene-on-hbn) on a running PRAYOGA, step by step as a user goes:
//
//   1-dft.jpg          step 1: the DFT bands read from the Quantum ESPRESSO files, coloured by orbital family
//   2-setup.jpg        step 2: orbitals per element and the bands to fit
//   3-suggest.jpg      step 2: "Suggest orbitals from the DFT projections"
//   4-start.jpg        step 2: the model built, starting values and bounds
//   5-result.jpg       step 3: the fit against the DFT bands, the fit report, the model on the lattice
//   6-confidence.jpg   step 3: the confidence card
//   7-export.jpg       step 4: Wannier90 export with its band check
//
// Same set-up as home_screens.cjs (a development-login PRAYOGA: the Docker stack, or the API with
// PRAYOGA_CELERY_EAGER=true plus `npm run dev`); a new "Demo user" on the Advanced plan; crops without run dates,
// user names or e-mail addresses; no password or token written anywhere.
//
//   cd web && node ../tools/screenshots/skfitter_docs.cjs
//
// Settings: PRAYOGA_WEB (http://localhost:8080), PRAYOGA_API (PRAYOGA_WEB/api), PRAYOGA_SHOTS (docs/images/skfitter-web),
// PRAYOGA_ADMIN (admin@example.org).
const path = require("path");
const fs = require("fs");
const { chromium } = require(require.resolve("playwright", { paths: [process.cwd(), path.join(__dirname, "..", "..", "web")] }));

const WEB = (process.env.PRAYOGA_WEB ?? "http://localhost:8080").replace(/\/$/, "");
const API = (process.env.PRAYOGA_API ?? WEB + "/api").replace(/\/$/, "");
const OUT = process.env.PRAYOGA_SHOTS ?? path.join(__dirname, "..", "..", "docs", "images", "skfitter-web");
const ADMIN = process.env.PRAYOGA_ADMIN ?? "admin@example.org";
const LONG = 600_000;

async function api(method, p, token, body) {
  const r = await fetch(API + p, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text.slice(0, 300)}`);
  return text ? JSON.parse(text) : null;
}

/** Save from the top of ``top`` to the bottom of ``bottom`` (locators), as wide as both, with a margin. */
async function save(page, name, top, bottom = top) {
  await top.first().waitFor({ timeout: 60_000 });
  await bottom.first().waitFor({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  const a = await top.first().boundingBox(), b = await bottom.first().boundingBox();
  const sy = await page.evaluate(() => window.scrollY);
  const left = Math.min(a.x, b.x), right = Math.max(a.x + a.width, b.x + b.width);
  const clip = { x: left - 8, y: a.y + sy - 8, width: right - left + 16, height: b.y + b.height - a.y + 16 };
  const file = path.join(OUT, `${name}.jpg`);
  await page.screenshot({ path: file, type: "jpeg", quality: 80, fullPage: true, clip });
  console.log(`${file}  ${Math.round(clip.width)}×${Math.round(clip.height)} css px, ${Math.round(fs.statSync(file).size / 1024)} kB`);
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const admin = (await api("POST", "/auth/dev-login", null, { email: ADMIN, name: "Admin", admin: true })).access_token;
  const token = (await api("POST", "/auth/dev-login", null, { email: `demo-${Date.now()}@example.org`, name: "Demo user" })).access_token;
  const me = await api("GET", "/me", token);
  await api("PATCH", `/admin/users/${me.id}`, admin, { plan: "advanced" });
  const browser = await chromium.launch({ args: ["--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2, colorScheme: "light" });
  await ctx.addInitScript((t) => window.sessionStorage.setItem("prayoga.devToken", t), token);
  const page = await ctx.newPage();
  globalThis.__page = page;
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));

  const p = await api("POST", "/examples/graphene-on-hbn/open", token);
  await page.goto(`${WEB}/projects/${p.id}`);
  await page.getByTestId("example-banner").waitFor({ timeout: 60_000 });
  await page.addStyleTag({ content: ".mantine-AppShell-header{display:none!important}" });

  // step 1: read the DFT data
  await page.getByRole("button", { name: "Read the DFT data" }).click({ timeout: 60_000 });
  const plot = page.locator(".js-plotly-plot").first();
  await plot.waitFor({ timeout: LONG });
  await save(page, "1-dft", page.getByText(/Quantum ESPRESSO\s+·\s+E_F/), plot);

  // step 2: the set-up the example fills in
  await page.getByRole("button", { name: "Next: fit set-up →" }).click({ timeout: LONG });
  await page.getByText(/free parameters · Hamiltonian/).first().waitFor({ timeout: LONG });
  await save(page, "2-setup", page.getByText("Orbitals per element", { exact: true }),
    page.locator("label", { hasText: "Fit only DFT states of the model" }));

  // suggest orbitals
  await page.getByText("Suggest orbitals from the DFT projections").click();
  await page.getByRole("button", { name: "Suggest orbitals" }).click();
  const suggest = page.getByTestId("suggest-panel");
  await suggest.getByText(/missing|suggested|No orbital family/i).first().waitFor({ timeout: LONG }).catch(() => {});
  await page.waitForFunction(() => !document.querySelector("[data-testid=suggest-panel] .mantine-Progress-root"), null, { timeout: LONG }).catch(() => {});
  await save(page, "3-suggest", page.getByTestId("suggest-box"));

  // the model and its starting values
  await save(page, "4-start", page.getByText(/free parameters · Hamiltonian/), page.getByRole("button", { name: "Run fit ▶" }));

  // step 3: fit
  await page.locator('button:has-text("Run fit"):not([disabled])').click({ timeout: LONG });
  await page.getByText(/RMSE [0-9.]+ meV over/).first().waitFor({ timeout: LONG });
  await page.getByRole("button", { name: /Download fit files/ }).first().evaluate((b) => { b.style.visibility = "hidden"; });
  await save(page, "5-result", page.getByText("Tight-binding vs DFT"), page.getByText(/^Hover an atom for its on-site parameters/));

  // confidence
  await page.getByRole("button", { name: "Check confidence" }).click();
  const table = page.getByTestId("confidence-table");
  await table.waitFor({ timeout: LONG });
  await save(page, "6-confidence", page.getByTestId("confidence-card"));

  // step 4: export with its band check
  await page.getByRole("button", { name: "Next: export & properties →" }).click({ timeout: 60_000 });
  await page.getByTestId("export-button").click({ timeout: 60_000 });
  await page.getByTestId("band-check-verdict").waitFor({ timeout: LONG });
  const png = page.getByTestId("band-check-plot");
  await png.waitFor({ timeout: 120_000 });
  await page.waitForFunction(() => { const i = document.querySelector("[data-testid=band-check-plot]"); return i && i.complete && i.naturalWidth > 0; },
    null, { timeout: 120_000 });
  await save(page, "7-export", page.getByTestId("export-view"));

  await browser.close();
  if (errors.length) { console.error("page errors:\n" + errors.join("\n")); process.exit(1); }
})().catch(async (e) => {
  console.error(e);
  if (process.env.PRAYOGA_DEBUG_SHOT && globalThis.__page) await globalThis.__page.screenshot({ path: process.env.PRAYOGA_DEBUG_SHOT, fullPage: true });
  process.exit(1);
});
