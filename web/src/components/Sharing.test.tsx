// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Collaboration C4 on the web: saving the set-up with its version (and stopping after a conflict), the share dialog,
// invitations, the projects page's "Shared with me", and controls a viewer does not get.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Job, ProjectDetail } from "../lib/api";
import { accessOf, ProjectAccessContext, useSettingsSaver } from "../lib/projectAccess";
import { Projects } from "../pages/Projects";
import { CancelButton } from "./Jobs";
import { InvitationsCard, ShareDialog } from "./Sharing";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
function stub(calls: Call[], handle: (c: Call) => Response | null) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, "").split("?")[0], body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    return handle(c) ?? json({ detail: "not found" }, 404);
  }));
}
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const Wrap = ({ children, qc = client() }: { children: ReactNode; qc?: QueryClient }) => (
  <MantineProvider><Notifications /><QueryClientProvider client={qc}><MemoryRouter>{children}</MemoryRouter></QueryClientProvider></MantineProvider>);
const ALL = { view: true, download: true, export: true, upload: true, edit_settings: true, run: true, cancel: true,
  delete_input: true, delete_result: true, rename: true, delete_project: true, manage_members: true, read_secrets: true };
const VIEWER = { ...ALL, upload: false, edit_settings: false, run: false, cancel: false, delete_input: false, delete_result: false,
  rename: false, delete_project: false, manage_members: false, read_secrets: false };
const project = (over: Partial<ProjectDetail> = {}) => ({ id: "p1", product: "properties", name: "MoS2", settings: {},
  settings_version: 3, created_at: "2026-12-12T10:00:00Z", updated_at: "2026-12-12T10:00:00Z", files: [], jobs: [],
  my_role: "owner", can: ALL, ...over }) as ProjectDetail;
afterEach(() => vi.unstubAllGlobals());

describe("saving the set-up", () => {
  it("sends the version, takes the next one from each answer, one save at a time", async () => {
    const calls: Call[] = [];
    let v = 3;
    stub(calls, (c) => (c.method === "PATCH" ? json({ ...project(), settings_version: ++v }) : null));
    const onConflict = vi.fn();
    const { result } = renderHook(() => useSettingsSaver(project(), onConflict), { wrapper: ({ children }) => <Wrap>{children}</Wrap> });
    act(() => { result.current({ properties: { a: 1 } }); result.current({ properties: { a: 2 } }); });
    await waitFor(() => expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(2));
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body.settings_version)).toEqual([3, 4]);
    expect(onConflict).not.toHaveBeenCalled();
  });
  it("stops after someone else saved, and tells once", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => (c.method === "PATCH" ? json({ detail: { message: "The set-up was changed by Alice since you loaded it", settings_version: 5 } }, 409) : null));
    const onConflict = vi.fn();
    const { result } = renderHook(() => useSettingsSaver(project(), onConflict), { wrapper: ({ children }) => <Wrap>{children}</Wrap> });
    act(() => result.current({ properties: { a: 1 } }));
    await waitFor(() => expect(onConflict).toHaveBeenCalledWith({ message: "The set-up was changed by Alice since you loaded it" }));
    act(() => result.current({ properties: { a: 2 } }));
    await new Promise((r) => setTimeout(r, 20));
    expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(1);
    expect(onConflict).toHaveBeenCalledTimes(1);
  });
  it("does not save for a viewer", async () => {
    const calls: Call[] = [];
    stub(calls, () => null);
    const { result } = renderHook(() => useSettingsSaver(project({ my_role: "viewer", can: VIEWER }), vi.fn()),
      { wrapper: ({ children }) => <Wrap>{children}</Wrap> });
    act(() => result.current({ properties: { a: 1 } }));
    await new Promise((r) => setTimeout(r, 20));
    expect(calls).toHaveLength(0);
  });
});

describe("the share dialog", () => {
  it("lets the owner invite and change roles", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/projects/p1/members" && c.method === "GET") return json([
        { user_id: 1, name: "Alice", email: "alice@example.org", role: "owner", status: "active", created_at: "", accepted_at: null },
        { user_id: 2, name: "Bob", email: "bob@example.org", role: "editor", status: "active", created_at: "", accepted_at: null }]);
      if (c.path === "/projects/p1/members" && c.method === "POST") return json({ user_id: 3, name: "Carol", role: "viewer", status: "invited" }, 201);
      if (c.path === "/me") return json({ id: 1, limits: {} });
      return null;
    });
    render(<Wrap><ShareDialog project={project()} opened onClose={() => undefined} /></Wrap>);
    expect(await screen.findByText("Bob")).toBeInTheDocument();
    await userEvent.type(screen.getByTestId("invite-who"), "carol@example.org");
    await userEvent.click(screen.getByTestId("invite-send"));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.body?.who === "carol@example.org" && c.body?.role === "viewer")).toBe(true));
  });
  it("lets a member see the members and leave, not invite", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/projects/p1/members" && c.method === "GET") return json([
        { user_id: 1, name: "Alice", role: "owner", status: "active", created_at: "", accepted_at: null },
        { user_id: 2, name: "Bob", role: "editor", status: "active", created_at: "", accepted_at: null }]);
      if (c.path === "/me") return json({ id: 2, limits: {} });
      if (c.method === "DELETE") return json({ ok: true });
      return null;
    });
    render(<Wrap><ShareDialog project={project({ my_role: "editor", can: { ...ALL, manage_members: false } })} opened onClose={() => undefined} /></Wrap>);
    expect(await screen.findByText("Alice")).toBeInTheDocument();
    expect(screen.queryByTestId("invite-who")).toBeNull();
    await userEvent.click(await screen.findByTestId("leave-project"));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/projects/p1/members/2")).toBe(true));
  });
});

it("accepts an invitation", async () => {
  const calls: Call[] = [];
  stub(calls, (c) => {
    if (c.path === "/me/invitations") return json([{ project_id: "p9", project: "Graphene", product: "skfitter", role: "editor",
      invited_by: "Alice", created_at: "2026-12-12T10:00:00Z" }]);
    if (c.path === "/me/invitations/p9/accept") return json({ id: "p9" });
    return null;
  });
  render(<Wrap><InvitationsCard /></Wrap>);
  expect(await screen.findByText(/Alice invited you to/)).toBeInTheDocument();
  await userEvent.click(screen.getByTestId("accept-p9"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/me/invitations/p9/accept")).toBe(true));
});

it("lists projects shared with me apart, with the owner and my role", async () => {
  stub([], (c) => {
    if (c.path === "/projects") return json([
      { id: "a", product: "dft", name: "Mine", settings: {}, created_at: "", updated_at: "", my_role: "owner" },
      { id: "b", product: "dft", name: "Theirs", settings: {}, created_at: "", updated_at: "", my_role: "viewer", owner_name: "Alice" }]);
    if (c.path === "/me") return json({ id: 2, limits: { "storage.max_projects": 10 }, usage: { projects: 1 } });
    if (c.path === "/me/invitations") return json([]);
    if (c.path === "/registry") return json({ products: [], job_kinds: [] });
    return null;
  });
  render(<Wrap><Projects /></Wrap>);
  const shared = await screen.findByTestId("shared-with-me");
  expect(shared).toHaveTextContent("Theirs");
  expect(shared).toHaveTextContent("Alice");
  expect(shared).toHaveTextContent("viewer");
  expect(screen.queryByLabelText("Delete project Theirs")).toBeNull();
  expect(screen.getByLabelText("Delete project Mine")).toBeInTheDocument();
});

it("shows Cancel to the owner and to the editor who started the job, not to a viewer", async () => {
  stub([], (c) => (c.path === "/me" ? json({ id: 2, limits: {} }) : null));
  const job = { id: "j1", status: "running", owner_id: 2 } as Job;
  const show = (role: "owner" | "editor" | "viewer", owner_id = 2) => render(<Wrap>
    <ProjectAccessContext.Provider value={accessOf(project({ my_role: role,
      can: role === "owner" ? ALL : role === "editor" ? { ...ALL, cancel: false } : VIEWER }))}>
      <CancelButton job={{ ...job, owner_id }} />
    </ProjectAccessContext.Provider></Wrap>);
  const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 20)); });   // useMe answers inside act()
  const a = show("editor");
  await settle();
  expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  a.unmount();
  const b = show("editor", 1);
  await settle();
  expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
  b.unmount();
  show("viewer");
  await settle();
  expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
});

it("a viewer's project page: the view-only note and Members, no upload, rename or delete", async () => {
  const { ProjectDetail } = await import("../pages/ProjectDetail");
  const { Route, Routes } = await import("react-router");
  stub([], (c) => {
    if (c.path === "/projects/p1") return json(project({ product: "demo", my_role: "viewer", can: VIEWER,
      files: [{ id: "f1", project_id: "p1", job_id: null, owner_id: 1, kind: "input", name: "a.json", size: 2, content_type: "", status: "ready", created_at: "" }] }));
    if (c.path === "/me") return json({ id: 2, limits: { "storage.max_upload_mb": 10 } });
    if (c.path === "/registry") return json({ products: [], job_kinds: [] });
    return null;
  });
  render(<MantineProvider><Notifications /><QueryClientProvider client={client()}>
    <MemoryRouter initialEntries={["/projects/p1"]}><Routes><Route path="/projects/:id" element={<ProjectDetail />} /></Routes></MemoryRouter>
  </QueryClientProvider></MantineProvider>);
  expect(await screen.findByTestId("view-only-note")).toBeInTheDocument();
  expect(screen.getByTestId("share-button")).toHaveTextContent("Members");
  expect(screen.getByTestId("role-badge")).toHaveTextContent("viewer");
  expect(screen.queryByText("Drop files here, or click to choose")).toBeNull();
  expect(screen.queryByRole("button", { name: "More" })).toBeNull();
  expect(screen.queryByLabelText("Delete a.json")).toBeNull();
  expect(screen.getByText("a.json")).toBeInTheDocument();
});
