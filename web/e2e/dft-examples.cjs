const { chromium } = require("playwright");
// Browser test of "DFT - Illustrative Projects": the menu item and the list of the ten pilot materials; one project's
// result, guide and "Try this"; "Open as my project" gives a DFT project with the finished run (no QE needed: a
// dft.example job copies it in) - its summary with the magnetisation, the bands, the run in the runs list; "Make this
// project" gives a new DFT project with the recipe changed and says where it came from. A Base-plan user throughout.
// Needs the stack of dft-qe.cjs (a normal worker). Run:  node e2e/dft-examples.cjs
const B = process.env.PRAYOGA_WEB ?? "http://127.0.0.1:4173";
const SHOTS = process.env.PRAYOGA_SHOTS ?? "e2e/screenshots";
const shot = (p, n) => p.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true });

async function login(page, email, name) {
  await page.goto(B + "/login");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByText(`Welcome, ${name.split(" ")[0]}`).waitFor();
}

(async () => {
  require("fs").mkdirSync(SHOTS, { recursive: true });
  const browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const errors = [];
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 1000 }, colorScheme: "light" })).newPage();
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push("console: " + m.text()));
  await login(page, "hana@example.org", "Hana Lee");

  await page.getByRole("link", { name: "DFT", exact: true }).click();          // the module's page, then its gallery
  await page.getByRole("link", { name: /^Illustrative projects/ }).click();
  const table = page.getByTestId("dft-examples-table");
  await table.waitFor();
  const rows = await table.locator("tbody tr").count();
  if (rows !== 10) throw new Error(`10 DFT illustrative projects expected, ${rows} shown`);
  await table.getByText(/gap 3\.124 eV/).waitFor();
  await shot(page, "dftex_01_list");
  await table.getByText("NiO - antiferromagnet with DFT+U").click();
  await page.getByTestId("dft-example-result").getByText(/Reference: PBE\+U/).waitFor();
  await page.getByTestId("example-guide").getByText(/AFM-II/).first().waitFor();
  await page.getByTestId("try-list").getByText("Without U").waitFor();
  await page.getByText(/running needs the Advanced plan/).waitFor();
  await shot(page, "dftex_02_nio");

  // open: the finished run in a DFT project of her own
  await page.getByTestId("open-dft-example").click();
  await page.getByTestId("example-banner").waitFor({ timeout: 30_000 });
  const summary = page.getByTestId("qe-summary");
  await summary.waitFor({ timeout: 120_000 });
  await page.getByTestId("qe-magnetization").getByText(/per site 1\.68, -1\.68/).waitFor();
  await summary.getByText(/indirect gap along the path 3\.12/).waitFor();
  await page.locator(".js-plotly-plot").first().waitFor({ timeout: 60_000 });
  await page.getByTestId("run-history").getByText("g6_nio").waitFor();
  await shot(page, "dftex_03_opened");
  const url = page.url();

  // try this: a new project without U
  await page.getByText(/Try this \(2\)/).click();
  await page.getByRole("button", { name: "try no-u" }).click();
  await page.waitForURL((u) => u.href !== url, { timeout: 15_000 });
  await page.getByTestId("from-example").getByText(/Without U/).waitFor({ timeout: 30_000 });
  await page.getByTestId("qe-checks").waitFor({ timeout: 60_000 });
  await page.getByRole("tab", { name: "Recipe (YAML)" }).click();
  const yaml = page.getByRole("textbox", { name: "Recipe (YAML)" });
  await page.waitForFunction(() => (document.querySelector('textarea[aria-label="Recipe (YAML)"]')?.value ?? "").includes("species"),
    null, { timeout: 30_000 });
  const text = await yaml.inputValue();
  if (/hubbard/i.test(text) || !/Ni1/.test(text)) throw new Error("the 'without U' recipe: " + text.slice(0, 300));
  await shot(page, "dftex_04_try");

  // the Tight Binding list does not show them
  await page.goto(page.url().replace(/\/m\/.*$/, "/m/tight-binding/examples"));
  await page.getByTestId("examples-table").waitFor();
  if (await page.getByTestId("examples-table").getByText("NiO - antiferromagnet with DFT+U").count())
    throw new Error("a DFT illustrative project in the Tight Binding list");
  await browser.close();
  if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
  console.log("dft-examples e2e OK");
})().catch((e) => { console.error(e); process.exit(1); });
