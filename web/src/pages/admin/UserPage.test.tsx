// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> Users -> a user (/admin/users/<id>): the header and its account actions, and the four tabs.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { vi } from "vitest";
import { UserPage } from "./UserPage";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

const spec = (key: string, product: string, label: string, fallback: number) =>
  ({ key, label, kind: "int", unit: "", help: "", choices: [], product, fallback, plans: {} });
const REG = {
  products: [], job_kinds: [{ key: "dft.scf", product: "dft", label: "DFT: SCF" }],
  limits: [spec("dft.max_atoms", "dft", "DFT: atoms", 20), spec("skfitter.max_bands", "skfitter", "SKFitter: bands", 30),
    spec("wannier.max_wf", "wannier", "Wannier: functions", 40), spec("negf.max_sites", "negf", "NEGF: sites", 500),
    spec("storage.max_mb", "storage", "Storage", 1000), spec("platform.max_jobs", "platform", "Jobs at once", 2)],
};
const PLANS = [{ key: "base", name: "Base", description: "", limits: { "dft.max_atoms": 20 } },
  { key: "research", name: "Research", description: "", limits: { "dft.max_atoms": 100 } }];
const USAGE = { projects: 2, projects_owned: 4, files: 9, storage_mb: 12.5, jobs_active: 1, jobs_today: 3, cpu_hours_month: 1.25 };

function setup(status = "active", overrides: Record<string, unknown> = { "dft.max_atoms": 50 }, extra: Record<string, unknown> = {}) {
  const calls: Call[] = [];
  let user = { id: 7, email: "alice@example.org", name: "Alice", role: "user", status, plan: "base", plan_name: "Base",
    overrides, organization: "IIT Bombay", country: "India", created_at: "2026-11-01T10:00:00Z",
    last_login: "2026-12-10T09:00:00Z", usage: USAGE, examples_closed: false, student_signup: false, ...extra };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    if (c.path === "/me") return json({ id: 1, role: "admin", name: "Admin", usage: USAGE, limits: {}, overrides: {} });
    if (c.path === "/registry") return json(REG);
    if (c.path === "/admin/plans") return json(PLANS);
    if (c.path === "/admin/users/7" && c.method === "GET") return json(user);
    if (c.path === "/admin/users/7" && c.method === "PATCH") {
      user = { ...user, ...c.body, plan_name: c.body.plan === "research" ? "Research" : user.plan_name };
      return json(user);
    }
    if (c.path === "/admin/users/7/projects") return json([{ id: "p1", name: "Thin films", product: "dft",
      updated_at: "2026-12-01T10:00:00Z", files: 2, bytes: 2048, others: 1, relation: "owner", owner_name: "Alice" }]);
    if (c.path.startsWith("/admin/users/7/jobs")) return json([
      { id: "j1", kind: "dft.scf", product: "dft", project_id: "p1", project_name: "Thin films", status: "running", progress: 0.3,
        message: "", metric: null, error: "", queue: "qe", time_limit_s: 3600, cpu_seconds: 120, created_at: "2026-12-12T08:00:00Z",
        started_at: "2026-12-12T08:01:00Z", finished_at: null, owner_id: 7 }]);
    if (c.path.startsWith("/admin/users/7/activity")) return json([
      { id: 3, at: "2026-12-12T09:00:00Z", actor_id: 1, actor: "Admin", action: "admin.view", target: "project:p1", detail: {} },
      { id: 2, at: "2026-12-11T09:00:00Z", actor_id: 7, actor: "Alice", action: "job.submitted", target: "j1", detail: { kind: "dft.scf" } }]);
    if (c.path === "/admin/jobs/j1/cancel") return json({ ok: true });
    if (c.path === "/examples") return json([{ id: "dft-si", name: "Si (DFT)", product: "dft" }]);
    if (c.path === "/admin/users/7/grants" && c.method === "POST") return json({ id: 10 });
    if (c.path === "/admin/users/7/grants-made") return json([
      { id: 11, user_id: 3, user: "Sam", example_id: "negf-zigzag-ribbon", example: "Zigzag-Ribbon", reason: "thesis",
        class_id: "k1", class_title: "Nanoelectronics", granted_by: "Alice", granted_by_id: 7, granted_at: "2026-12-12T10:20:00Z",
        withdrawn_by: null, withdrawn_at: null, in_force: true },
      { id: 10, user_id: 3, user: "Sam", example_id: "negf-zigzag-ribbon", example: "Zigzag-Ribbon", reason: "thesis",
        class_id: "k1", class_title: "Nanoelectronics", granted_by: "Alice", granted_by_id: 7, granted_at: "2026-12-12T10:00:00Z",
        withdrawn_by: "Alice", withdrawn_at: "2026-12-12T10:10:00Z", in_force: false }]);
    if (c.path === "/grants/11" && c.method === "DELETE") return json({});
    if (c.path === "/admin/users/7/grants") return json([
      { id: 9, user_id: 7, user: "Alice", example_id: "dft-hbn", example: "hBN (DFT)", reason: "her thesis", class_id: "k1",
        class_title: "Nanoelectronics", granted_by: "Tina", granted_by_id: 2, granted_at: "2026-12-07T10:00:00Z",
        withdrawn_by: null, withdrawn_at: null, in_force: true }]);
    if (c.path === "/grants/9" && c.method === "DELETE") return json({});
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname}{loc.search}</div>;
}

function show(path = "/admin/users/7") {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><Routes><Route path="/admin/users/:id" element={<><UserPage /><Where /></>} /></Routes></MemoryRouter>
  </QueryClientProvider></MantineProvider>);
}

it("shows who the user is and what they use in the header, with the personal-limits badge explained", async () => {
  setup();
  show();
  const header = await screen.findByTestId("user-header");
  for (const t of ["alice@example.org", "IIT Bombay · India", "Base", "active", "12.5 MB · 9 files", "1.25 CPU-h"])
    expect(within(header).getByText(t, { exact: false })).toBeInTheDocument();
  expect(within(header).getByTestId("overrides-badge")).toHaveTextContent("+1");
  // every project the user owns, and how many count against the plan (illustrative copies and snapshots do not)
  expect(within(header).getByTestId("user-projects-count")).toHaveTextContent(/Projects 4 \(2 count against the plan\)/);
  await userEvent.hover(within(header).getByTestId("overrides-badge"));
  expect(await screen.findByText(/1 personal limit set for this user, different from the plan's/)).toBeInTheDocument();
});

it("Plan & limits: groups by module, shows how an override differs from the plan, and one Save sends plan, role and limits", async () => {
  const calls = setup();
  show();
  const groups = await screen.findByTestId("limit-groups");
  await within(groups).findByText("NEGF Transport");
  for (const g of ["DFT", "Tight Binding: SKFitter", "Tight Binding: Wannier functions", "NEGF Transport", "General: storage and jobs"])
    expect(within(groups).getByText(g)).toBeInTheDocument();
  expect(within(groups).getByText("1 personal")).toBeInTheDocument();
  expect(await screen.findByTestId("differs-dft.max_atoms")).toHaveTextContent(/plan: 20 → this user: 50/);
  expect(screen.getByTestId("user-save")).toBeDisabled();
  await userEvent.click(within(groups).getByText("Tight Binding: SKFitter"));
  const bands = await screen.findByRole("textbox", { name: "SKFitter: bands" });
  await userEvent.type(bands, "64");
  expect(await screen.findByTestId("differs-skfitter.max_bands")).toHaveTextContent(/plan: 30 → this user: 64/);
  await userEvent.click(screen.getByTestId("user-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual(
    { plan: "base", role: "user", overrides: { "dft.max_atoms": 50, "skfitter.max_bands": 64 } }));
});

it("account actions: Approve a pending account, Suspend an active one", async () => {
  let calls = setup("pending", {});
  show();
  await userEvent.click(await screen.findByTestId("user-approve"));
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.body?.status === "active")).toBe(true));
  expect(screen.queryByTestId("overrides-badge")).toBeNull();
  document.body.innerHTML = "";
  calls = setup("active", {});
  show();
  await userEvent.click(await screen.findByTestId("user-suspend"));
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.body?.status === "disabled")).toBe(true));
});

it("the tabs: Projects, Jobs (with Cancel) and Activity, each linkable with ?tab=", async () => {
  const calls = setup();
  show("/admin/users/7?tab=jobs");
  const jobs = await screen.findByTestId("admin-user-jobs");
  expect(within(jobs).getByText("Thin films")).toBeInTheDocument();
  await userEvent.click(within(jobs).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/admin/jobs/j1/cancel")).toBe(true));

  await userEvent.click(screen.getByRole("tab", { name: "Activity" }));
  expect(screen.getByTestId("where")).toHaveTextContent("/admin/users/7?tab=activity");
  const act = await screen.findByTestId("admin-user-activity");
  expect(within(act).getByText("admin.view")).toBeInTheDocument();
  expect(within(act).getByText("project:p1")).toBeInTheDocument();
  expect(within(act).getByText("kind: dft.scf")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("tab", { name: "Projects" }));
  expect(await screen.findByText("Thin films")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute("href", "/projects/p1");

  await userEvent.click(screen.getByRole("tab", { name: "Plan & limits" }));
  expect(screen.getByTestId("where")).toHaveTextContent(/^\/admin\/users\/7$/);
});

it("the Teacher switch (audited on the server) and the Grants tab with Withdraw", async () => {
  const calls = setup();
  show("/admin/users/7?tab=grants");
  const grants = await screen.findByTestId("admin-user-grants");
  expect(grants).toHaveTextContent("hBN (DFT)");
  expect(grants).toHaveTextContent("her thesis");
  expect(within(grants).getByRole("link", { name: "Nanoelectronics" })).toHaveAttribute("href", "/classes/k1");
  await userEvent.click(within(grants).getByTestId("admin-withdraw-9"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/grants/9")).toBe(true));
  await userEvent.click(screen.getByTestId("user-teacher"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ teacher: true }));
});

it("Illustrative projects: open / closed (pre-set by the registration tick box), and an administrator's grant", async () => {
  const calls = setup("active", { "dft.max_atoms": 50 }, { examples_closed: true, student_signup: true });
  show("/admin/users/7?tab=grants");
  const sw = await screen.findByTestId("user-examples");
  expect(screen.getByText("Illustrative projects: closed")).toBeInTheDocument();
  expect(screen.getByTestId("user-student-signup")).toHaveTextContent("as a student in a course");
  await userEvent.click(sw);
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ examples_closed: false }));
  expect(await screen.findByText("Illustrative projects: open")).toBeInTheDocument();
  await userEvent.click(screen.getByTestId("admin-grant-example"));
  await userEvent.click(await screen.findByRole("option", { name: "Si (DFT)", hidden: true }));
  await userEvent.type(screen.getByTestId("admin-grant-reason"), "project work");
  await userEvent.click(screen.getByTestId("admin-grant-send"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.path === "/admin/users/7/grants")?.body)
    .toEqual({ example_id: "dft-si", reason: "project work" }));
});

it("Grants made: recipient, status, in force first, Withdraw for admins", async () => {
  const calls = setup();
  show("/admin/users/7?tab=grants-made");
  const t = await screen.findByTestId("admin-user-grants-made");
  expect(within(t).getAllByRole("link", { name: "Sam" })[0]).toHaveAttribute("href", "/admin/users/3?tab=grants");
  expect(within(t).getByText("in force")).toBeInTheDocument();
  expect(within(t).getByText("withdrawn")).toBeInTheDocument();
  expect(within(t).queryByTestId("admin-withdraw-10")).toBeNull();
  await userEvent.click(within(t).getByTestId("admin-withdraw-11"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/grants/11")).toBe(true));
});

it("the Study coordinator switch", async () => {
  const calls = setup();
  show("/admin/users/7");
  await userEvent.click(await screen.findByTestId("user-coordinator"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ study_coordinator: true }));
});
// NumberField (21 Dec 2026): a number typed keystroke by keystroke reaches the request as typed (1e-12 stayed 0.12)
it("a limit typed as 1e2 is saved as 100", async () => {
  const calls = setup();
  show();
  const groups = await screen.findByTestId("limit-groups");
  await userEvent.click(await within(groups).findByText("Tight Binding: SKFitter"));
  const bands = await screen.findByRole("textbox", { name: "SKFitter: bands" });
  await userEvent.type(bands, "1e2");
  expect((bands as HTMLInputElement).value).toBe("1e2");
  await userEvent.click(screen.getByTestId("user-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body.overrides["skfitter.max_bands"]).toBe(100));
});
