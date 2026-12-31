// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// G5: Admin -> Groups (a site admin makes and edits groups; a group admin sees theirs), a group's page (pending joins,
// members and their roles, add, remove; the group's classes and studies), the Admin page of a group admin (their
// tabs only), and the admin user page's Groups line, role-group choice, Classes and Studies tabs (linkable).
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import { Admin } from "./Admin";
import { GroupPage } from "./GroupPage";
import { UserPage } from "./UserPage";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());
const USAGE = { projects: 0, files: 0, storage_mb: 0, jobs_active: 0, jobs_today: 0, cpu_hours_month: 0 };
const SITE_ADMIN = { id: 1, role: "admin", name: "Admin", usage: USAGE, limits: {}, overrides: {}, groups: [] };
const membership = (over = {}) => ({ id: "gA", name: "Group A", kind: "institute", status: "active", student_only: false,
  group_admin: false, teacher: false, study_coordinator: false, ...over });
const ANN = { ...SITE_ADMIN, id: 2, role: "user", name: "Ann", groups: [membership({ group_admin: true })] };
const GA = { id: "gA", name: "Group A", kind: "institute", email_domains: ["a.example.org"], approval_required: true,
  created_at: "", members: 3, pending: 1, students: 1, admins: ["Ann"] };
const member = (user_id: number, name: string, over = {}) => ({ user_id, name, email: `${name.toLowerCase()}@example.org`,
  status: "active", student_only: false, group_admin: false, teacher: false, study_coordinator: false, joined_by: "admin",
  approved_at: null, created_at: "2026-12-16T10:00:00Z", ...over });

function serve(me: object, routes: Record<string, (c: Call) => unknown> = {}) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    const h = routes[`${c.method} ${c.path}`] ?? routes[c.path];
    if (h) return json(h(c));
    if (c.path === "/me") return json(me);
    if (c.path === "/site") return json({ type: "both", label: "Research and education", classes: true, student_signup: true,
      teacher_request: true, students_by_default: false });
    return json([]);
  }));
  return calls;
}
function show(path: string) {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><Routes>
      <Route path="/admin" element={<Admin />} />
      <Route path="/admin/groups/:id" element={<GroupPage />} />
      <Route path="/admin/users/:id" element={<UserPage />} />
    </Routes></MemoryRouter></QueryClientProvider></MantineProvider>);
}

it("a site admin: Admin -> Groups lists the groups and makes a new one (the tab is linkable)", async () => {
  const calls = serve(SITE_ADMIN, { "/admin/groups": () => [GA], "POST /admin/groups": (c) => ({ ...GA, id: "gB", ...c.body }) });
  show("/admin?tab=groups");
  const row = await screen.findByTestId("group-row-gA");
  expect(row).toHaveTextContent("Group A");
  expect(row).toHaveTextContent("a.example.org");
  expect(row).toHaveTextContent("1 waiting");
  expect(row).toHaveTextContent("Ann");
  await userEvent.click(screen.getByTestId("group-new"));
  await userEvent.type(await screen.findByTestId("group-name"), "Kapila lab");
  await userEvent.click(screen.getByTestId("group-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ name: "Kapila lab", kind: "institute",
    email_domains: [], approval_required: true }));
});

it("a group admin: the Admin page of their groups only", async () => {
  serve(ANN, { "/admin/users?q=&status=": () => [{ id: 7, email: "sue@example.org", name: "Sue", role: "user", status: "active",
    plan: "base", plan_name: "Base", overrides: {}, usage: USAGE }], "/groups": () => [{ ...GA, membership: member(2, "Ann", { group_admin: true }), manage: true },
    { ...GA, id: "gB", name: "Group B", membership: null, manage: false }] });
  show("/admin?tab=groups");
  expect(await screen.findByTestId("group-admin-of")).toHaveTextContent("Group admin: Group A");
  const tabs = screen.getAllByRole("tab").map((t) => t.textContent?.trim());
  expect(tabs).toEqual(["Users", "Teacher requests", "Classes", "Studies", "Groups", "Reports"]);
  expect(await screen.findByTestId("group-row-gA")).toBeInTheDocument();
  expect(screen.queryByTestId("group-row-gB")).toBeNull();
  expect(screen.queryByTestId("group-new")).toBeNull();
  await userEvent.click(screen.getByRole("tab", { name: "Users" }));
  expect(await screen.findByText("Sue")).toBeInTheDocument();
  expect(screen.queryByRole("columnheader", { name: "Site role" })).toBeNull();      // not the site role (17 Dec)
});

it("a group's page: approve a join, give Teacher, add someone; group admins are a site admin's to appoint", async () => {
  const calls = serve(ANN, {
    "/groups": () => [{ ...GA, membership: member(2, "Ann", { group_admin: true }), manage: true }],
    "/groups/gA/members": () => [member(5, "Ravi", { status: "pending", joined_by: "domain", account_pending: true }), member(2, "Ann", { group_admin: true }),
      member(3, "Tina"), member(4, "Sam", { student_only: true, joined_by: "class" })],
    "POST /groups/gA/members/5/approve": () => ({}), "PATCH /groups/gA/members/3": () => ({}), "POST /groups/gA/members": () => ({}),
    "/admin/classes?group_id=gA": () => [{ id: "k1", title: "Nano", term: "", teacher: "Tina", status: "open", students: 1,
      assignments: 2, last_activity: "2026-12-16T10:00:00Z", group: "Group A" }],
    "/study/studies": () => [{ id: "s1", title: "Study A", group_id: "gA", group: "Group A", status: "valid", classes: [],
      consents: { given: 1, withdrawn: 0 }, approval: null }, { id: "s2", title: "Study B", group_id: "gB", status: "valid",
      classes: [], consents: { given: 0, withdrawn: 0 }, approval: null }] });
  show("/admin/groups/gA");
  expect(await screen.findByTestId("group-pending")).toHaveTextContent("Ravi");
  expect(screen.getByTestId("group-account-pending-5")).toHaveTextContent("approving lets them in (no site admin needed)");
  await userEvent.click(screen.getByTestId("group-approve-5"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/groups/gA/members/5/approve")).toBe(true));
  const sam = screen.getByTestId("group-member-4");
  expect(sam).toHaveTextContent("student-only");
  expect(screen.getByTestId("group_admin-3")).toBeDisabled();                    // a site admin appoints group admins
  await userEvent.click(screen.getByTestId("teacher-3"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")).toMatchObject({ path: "/groups/gA/members/3", body: { teacher: true } }));
  expect(screen.queryByTestId("group-remove-2")).toBeNull();                     // not oneself
  await userEvent.type(screen.getByTestId("group-add-who"), "lara@example.org");
  await userEvent.click(screen.getByText("as a student-only member"));
  await userEvent.click(screen.getByTestId("group-add"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.path === "/groups/gA/members")?.body)
    .toEqual({ who: "lara@example.org", student_only: true }));
  await waitFor(() => expect(screen.getByTestId("group-add-who")).toHaveValue(""));      // cleared after the add (17 Dec)
  expect(screen.getByRole("checkbox", { name: "as a student-only member" })).not.toBeChecked();
  await userEvent.click(screen.getByRole("tab", { name: "Classes" }));
  expect(await screen.findByTestId("group-classes-k1")).toHaveTextContent("Nano");
  await userEvent.click(screen.getByRole("tab", { name: "Studies" }));
  expect(await screen.findByTestId("group-studies-s1")).toHaveTextContent("Study A");
  expect(screen.queryByTestId("group-studies-s2")).toBeNull();
});

const ALICE = { id: 7, email: "alice@example.org", name: "Alice", role: "user", status: "active", plan: "base", plan_name: "Base",
  overrides: {}, organization: "", country: "", created_at: "", last_login: null, usage: USAGE, is_teacher: true,
  is_study_coordinator: true, groups: [membership({ teacher: true }), membership({ id: "gB", name: "Group B", study_coordinator: true }),
    membership({ id: "gC", name: "Group C", student_only: true })] };

it("the admin user page: groups with roles, the group the switches act in, Classes and Studies tabs", async () => {
  const calls = serve(SITE_ADMIN, {
    "/admin/users/7": () => ALICE, "/admin/groups": () => [GA, { ...GA, id: "gB", name: "Group B" }, { ...GA, id: "gC", name: "Group C" },
      { ...GA, id: "gD", name: "Group D" }],
    "PATCH /admin/users/7": () => ALICE, "DELETE /groups/gC/members/7": () => ({ ok: true }), "POST /groups/gD/members": () => ({}),
    "/admin/users/7/classes": () => [{ id: "k1", title: "Nano", term: "", teacher: "Alice", status: "open", students: 3,
      assignments: 2, last_activity: "2026-12-16T10:00:00Z", group: "Group A", role: "teacher" }],
    "/admin/users/7/studies": () => [{ id: "s1", title: "Study B", group: "Group B", status: "valid", classes: [],
      consents: { given: 2, withdrawn: 1 }, approval: null }] });
  show("/admin/users/7?tab=classes");
  expect(await screen.findByTestId("user-classes-k1")).toHaveTextContent("Teacher");
  expect(screen.getByTestId("user-classes-k1")).toHaveTextContent("Group A");
  expect(screen.getByTestId("user-group-gA")).toHaveTextContent("Group A: Teacher");
  expect(screen.getByTestId("user-group-gB")).toHaveTextContent("Group B: Study coordinator");
  expect(screen.getByTestId("user-group-gC")).toHaveTextContent("Group C: student-only member");
  // in two groups: preselected (the first; a group admin: theirs), the switches act in the group chosen
  expect(screen.getByLabelText("Teacher (makes classes) in Group A")).toBeChecked();
  expect(screen.getByTestId("user-teacher")).not.toBeDisabled();
  expect(screen.getByTestId("user-role")).toHaveValue("User");                   // the site role: User / Site admin
  await userEvent.click(screen.getByTestId("user-role-group"));
  await userEvent.click(await screen.findByRole("option", { name: "Group B", hidden: true }));
  expect(screen.getByLabelText("Teacher (makes classes) in Group B")).not.toBeChecked();
  expect(screen.getByLabelText("Study coordinator in Group B")).toBeChecked();
  await userEvent.click(screen.getByTestId("user-teacher"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ teacher: true, group_id: "gB" }));
  // remove from one group; add to another
  await userEvent.click(screen.getByTestId("user-group-remove-gC"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/groups/gC/members/7")).toBe(true));
  await userEvent.click(screen.getByTestId("user-group-add"));
  await userEvent.click(await screen.findByRole("option", { name: "Group D", hidden: true }));
  await userEvent.click(screen.getByTestId("user-group-add-go"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.path === "/groups/gD/members")?.body).toEqual({ who: "alice@example.org" }));
  await userEvent.click(screen.getByRole("tab", { name: "Studies" }));
  const st = await screen.findByTestId("user-studies-s1");
  expect(within(st).getByText("2 given, 1 withdrawn")).toBeInTheDocument();
});

it("a group admin on a member's page: no plan, limits, projects or jobs; the roles in their group", async () => {
  serve(ANN, { "/admin/users/7": () => ({ ...ALICE, groups: [membership({ teacher: true })] }),
    "/admin/users/7/classes": () => [], "/admin/users/7/studies": () => [] });
  show("/admin/users/7");
  expect(await screen.findByTestId("user-group-gA")).toHaveTextContent("Group A: Teacher");
  expect(screen.getByLabelText("Teacher (makes classes) in Group A")).toBeChecked();
  expect(screen.queryByTestId("user-save")).toBeNull();
  expect(screen.queryByTestId("user-plan")).toBeNull();
  const tabs = screen.getAllByRole("tab").map((t) => t.textContent?.trim());
  expect(tabs).toEqual(["Activity", "Grants", "Grants made", "Classes", "Studies"]);
  expect(screen.queryByTestId("user-group-remove-gA")).not.toBeNull();
});

it("an education site: the group page chooses the group's illustrative projects (G7)", async () => {
  const calls = serve(ANN, {
    "/site": () => ({ type: "edu", label: "Education", classes: true, student_signup: true, teacher_request: true, students_by_default: true }),
    "/groups": () => [{ ...GA, membership: member(2, "Ann", { group_admin: true }), manage: true }],
    "/groups/gA/examples": () => [{ id: "dft-hbn", name: "hBN", product: "dft", allowed: false },
      { id: "dft-si", name: "Si", product: "dft", allowed: true }],
    "PUT /groups/gA/examples": (c) => [{ id: "dft-hbn", name: "hBN", product: "dft", allowed: c.body.allowed.includes("dft-hbn") },
      { id: "dft-si", name: "Si", product: "dft", allowed: c.body.allowed.includes("dft-si") }] });
  show("/admin/groups/gA?tab=examples");
  expect(await screen.findByTestId("group-example-dft-si")).toBeChecked();
  expect(screen.getByTestId("group-examples-save")).toBeDisabled();
  await userEvent.click(screen.getByTestId("group-example-dft-hbn"));
  await userEvent.click(screen.getByTestId("group-examples-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ allowed: ["dft-hbn", "dft-si"] }));
});

const PLANS_VIEW = { plans: { base: { name: "Base", limits: [
  { key: "platform.cpu_hours_per_month", label: "CPU-hours per month", unit: "CPU-h", site: 10, group: null, cap: 40 },
  { key: "storage.max_total_mb", label: "Total storage", unit: "MB", site: 2048, group: 1024, cap: 2048 }] },
  advanced: { name: "Advanced", limits: [
  { key: "platform.cpu_hours_per_month", label: "CPU-hours per month", unit: "CPU-h", site: 200, group: null, cap: 200 },
  { key: "storage.max_total_mb", label: "Total storage", unit: "MB", site: 51200, group: null, cap: 51200 }] } },
  ceiling: { limits: { "platform.cpu_hours_per_month": 40 }, pool: { jobs_per_day: 50 }, advanced_classes: false },
  pool: { caps: { jobs_per_day: 50 }, usage: { cpu_hours_month: 1.5, storage_mb: 12, jobs_per_day: 3 } } };

it("plans per group (G8): the group's values within the cap, the pool; a site admin sets the ceiling", async () => {
  const calls = serve(SITE_ADMIN, {
    "/groups": () => [{ ...GA, membership: null, manage: true }], "/groups/gA/plans": () => PLANS_VIEW,
    "PUT /groups/gA/plans": () => PLANS_VIEW, "PATCH /admin/groups/gA": () => GA });
  show("/admin/groups/gA?tab=plans");
  expect(await screen.findByTestId("plan-base-storage.max_total_mb")).toHaveValue("1024");
  expect(screen.getByTestId("pool-jobs_per_day")).toHaveTextContent("Jobs today: 3 of 50");
  expect(screen.getByTestId("pool-cpu_hours_month")).toHaveTextContent("(no cap)");
  await userEvent.type(screen.getByTestId("plan-base-platform.cpu_hours_per_month"), "30");
  await userEvent.click(screen.getByTestId("group-plans-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ plans: {
    base: { "platform.cpu_hours_per_month": 30, "storage.max_total_mb": 1024 },
    advanced: { "platform.cpu_hours_per_month": null, "storage.max_total_mb": null } } }));
  await userEvent.click(screen.getByTestId("ceiling-advanced"));
  await userEvent.type(screen.getByTestId("ceiling-pool-cpu_hours_month"), "500");
  await userEvent.click(screen.getByTestId("ceiling-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ plan_ceiling: {
    limits: { "platform.cpu_hours_per_month": 40 }, pool: { jobs_per_day: 50, cpu_hours_month: 500 }, advanced_classes: true } }));
});

it("plans: a site admin edits the Cap column, and a value above the cap offers to raise it in the same save", async () => {
  const calls = serve(SITE_ADMIN, {
    "/groups": () => [{ ...GA, membership: null, manage: true }], "/groups/gA/plans": () => PLANS_VIEW,
    "PUT /groups/gA/plans": () => PLANS_VIEW });
  show("/admin/groups/gA?tab=plans");
  expect(await screen.findByTestId("cap-platform.cpu_hours_per_month")).toHaveValue("40");
  expect(screen.getByTestId("cap-storage.max_total_mb")).toHaveValue("");
  await userEvent.type(screen.getByTestId("plan-base-storage.max_total_mb"), "0");        // 10240 > 2048
  await userEvent.click(screen.getByTestId("group-plans-save"));
  const ask = await screen.findByTestId("raise-cap");
  expect(ask).toHaveTextContent("Total storage: 10240 is above the cap");
  expect(calls.find((c) => c.method === "PUT")).toBeUndefined();
  await userEvent.click(within(ask).getByRole("button", { name: "Raise the cap to 10240 too" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ plans: {
    base: { "platform.cpu_hours_per_month": null, "storage.max_total_mb": 10240 },
    advanced: { "platform.cpu_hours_per_month": null, "storage.max_total_mb": null } },
    caps: { "platform.cpu_hours_per_month": 40, "storage.max_total_mb": 10240 } }));
});

it("a group admin sees no ceiling to set", async () => {
  serve(ANN, { "/groups": () => [{ ...GA, membership: member(2, "Ann", { group_admin: true }), manage: true }],
    "/groups/gA/plans": () => PLANS_VIEW });
  show("/admin/groups/gA?tab=plans");
  expect(await screen.findByTestId("group-plans")).toBeInTheDocument();
  expect(screen.queryByTestId("group-ceiling")).toBeNull();
  expect(screen.getByTestId("cap-platform.cpu_hours_per_month")).toHaveTextContent("40");      // read-only
  expect(screen.getByTestId("cap-storage.max_total_mb")).toHaveTextContent("site's");
});
