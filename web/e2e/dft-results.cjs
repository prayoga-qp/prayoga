const { chromium } = require("playwright");
// Browser test of the DFT module's results and runs (G-4) with hBN: the hours left this month under Run; a run with
// "Density of states" switched on gets a DOS tab (total, per element, per orbital); a second run with other cutoffs;
// the project's runs list both, "Compare" overlays their bands and marks the settings that differ; "Duplicate" starts
// a new recipe from a run; "Show" puts an older run back on screen; "Send feedback" reaches the admins; an admin's
// override of the hours shows at once.
// Needs the stack of dft-qe.cjs. Run:  node e2e/dft-results.cjs
const B = process.env.PRAYOGA_WEB ?? "http://127.0.0.1:4173";
const SHOTS = process.env.PRAYOGA_SHOTS ?? "e2e/screenshots";
const shot = (p, n) => p.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true });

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
  require("fs").mkdirSync(SHOTS, { recursive: true });
  const admin = await token("admin@example.org", true);
  await api("GET", "/me", admin);
  const gus = await token("gus@example.org");
  const me = await api("GET", "/me", gus);
  await api("PATCH", `/admin/users/${me.id}`, admin, { plan: "advanced" });
  const pr = await api("POST", "/projects", gus, { product: "dft", name: "hBN results" });

  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const errors = [];
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 1000 }, colorScheme: "light" })).newPage();
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push("console: " + m.text()));
  await login(page, "gus@example.org", "Gus Iyer");
  await page.goto(`${B}/projects/${pr.id}`);
  await page.getByText("1. The recipe").waitFor();
  await page.getByRole("textbox", { name: "Ready-made recipe" }).click();
  await page.getByRole("option", { name: "Monolayer hBN" }).click();
  await page.getByTestId("qe-settings").waitFor();
  const checks = page.getByTestId("qe-checks");
  await checks.getByText(/plane waves/).waitFor({ timeout: 30_000 });
  await page.getByTestId("qe-budget").getByText(/of 20 h used/).waitFor();

  // run 1: with the density of states
  await page.getByTestId("dos-switch").check();
  await page.getByRole("textbox", { name: "DOS k-spacing (1/Å)" }).waitFor();
  await page.getByRole("tab", { name: "Inputs" }).click();
  await page.getByText("dos_nscf.in", { exact: true }).waitFor({ timeout: 30_000 });
  await page.getByRole("tab", { name: "Checks" }).click();
  await checks.getByText(/plane waves/).waitFor({ timeout: 30_000 });
  await page.getByRole("textbox", { name: "Seedname" }).fill("with_dos");
  await page.getByTestId("qe-run").click();
  await page.getByTestId("qe-summary").getByText(/density of states/).waitFor({ timeout: 300_000 });
  await page.getByRole("tab", { name: "Density of states" }).click();
  const dos = page.getByTestId("dos-view");
  await dos.getByText(/k-mesh · broadening 0.01 Ry/).waitFor({ timeout: 30_000 });
  await dos.locator(".js-plotly-plot").waitFor({ timeout: 60_000 });
  await dos.getByText("Per element and orbital").click();
  await page.waitForTimeout(500);
  await shot(page, "dftres_01_dos");

  // run 2: other cutoffs, no DOS
  await page.getByTestId("dos-switch").uncheck();
  await page.getByRole("textbox", { name: "ecutwfc (Ry)" }).fill("70");
  await page.getByRole("textbox", { name: "ecutrho (Ry)" }).fill("560");
  await checks.getByText(/plane waves/).waitFor({ timeout: 30_000 });
  await page.getByRole("textbox", { name: "Seedname" }).fill("high_cut");
  await page.waitForTimeout(800);
  await page.getByTestId("qe-run").click();
  const history = page.getByTestId("run-history");
  await history.getByText("high_cut").waitFor({ timeout: 60_000 });
  await page.getByTestId("qe-summary").waitFor({ timeout: 300_000 });
  await history.getByText("70 / 560 Ry", { exact: false }).waitFor({ timeout: 30_000 });
  if (await page.getByRole("tab", { name: "Density of states" }).count()) throw new Error("run 2 has no DOS: no DOS tab expected");

  // compare the two runs
  await history.getByRole("checkbox", { name: "compare with_dos" }).check();
  await history.getByRole("checkbox", { name: "compare high_cut" }).check();
  await page.getByTestId("compare-runs").click();
  const table = page.getByTestId("compare-table");
  await table.waitFor({ timeout: 60_000 });
  const cut = table.locator("tr", { hasText: "Cutoffs" });
  if ((await cut.getAttribute("data-differs")) !== "true") throw new Error("the cutoffs should be marked as different");
  if (await table.locator("tr", { hasText: "Spin" }).getAttribute("data-differs")) throw new Error("spin is the same");
  await page.getByTestId("compare-view").locator(".js-plotly-plot").waitFor({ timeout: 60_000 });
  await page.getByLabel("Only the settings that differ").check();
  if (await table.getByText("Spin", { exact: true }).count()) throw new Error("'only the differences' still shows Spin");
  await shot(page, "dftres_02_compare");

  // show the first run again; duplicate it into a new recipe (its DOS setting and cutoffs come back)
  await history.getByRole("button", { name: "show with_dos" }).click();
  await page.getByRole("tab", { name: "Density of states" }).waitFor({ timeout: 30_000 });
  await history.getByRole("button", { name: "duplicate with_dos" }).click();
  await page.getByTestId("dos-switch").and(page.locator(":checked")).waitFor({ timeout: 30_000 });
  const ecut = await page.getByRole("textbox", { name: "ecutwfc (Ry)" }).inputValue();
  if (ecut !== "60") throw new Error(`duplicate: ecutwfc ${ecut}, 60 expected`);

  // the provenance record of a run
  const runs = await api("GET", `/dft/projects/${pr.id}/runs`, gus);
  if (runs.length !== 2 || !runs.every((r) => r.provenance_file)) throw new Error("runs: " + JSON.stringify(runs));
  const res = await fetch(`${B}/api/files/${runs[1].provenance_file}/download`, { headers: { Authorization: `Bearer ${gus}` } });
  const prov = await res.json();
  if (prov.format !== "prayog-qe-provenance" || prov.pseudopotentials.length !== 2) throw new Error("provenance: " + JSON.stringify(prov).slice(0, 300));

  // Send feedback from the page; an admin sees it in Admin -> Feedback
  await page.getByTestId("feedback-open").click();
  const form = page.getByTestId("feedback-form");
  await form.getByText("Hard to use").click();
  await form.getByRole("textbox", { name: "Message" }).fill("The compare plot hides one run when the bands are the same");
  await page.getByTestId("feedback-send").click();
  await page.getByText(/your feedback has been sent/).waitFor();
  const fb = await api("GET", "/admin/feedback?status=new", admin);
  const item = fb.items.find((f) => f.message.startsWith("The compare plot"));
  if (!item || item.kind !== "usability" || item.context.project_id !== pr.id || item.user.email !== "gus@example.org")
    throw new Error("feedback: " + JSON.stringify(fb).slice(0, 400));

  // an administrator gives more hours: the page shows them
  await api("PATCH", `/admin/users/${me.id}`, admin, { overrides: { "dft.qe_hours_month": 30 } });
  await page.reload();
  await page.getByTestId("qe-budget").getByText(/of 30 h used/).waitFor({ timeout: 30_000 });
  await browser.close();
  if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
  console.log("dft-results e2e OK");
})().catch((e) => { console.error(e); process.exit(1); });
