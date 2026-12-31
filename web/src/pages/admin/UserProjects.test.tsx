// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> a user -> Projects: own and shared projects, sorting and search, delete a project with a reason.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { UserProjects } from "./UserProjects";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

it("lists a user's projects and deletes one with the reason", async () => {
  const calls: Call[] = [];
  let gone = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    if (c.path === "/admin/users/7/projects") return json(gone ? [] : [{ id: "p1", name: "Old", product: "dft",
      updated_at: "2026-12-01T10:00:00Z", files: 2, bytes: 2048, others: 1, members: 1, relation: "owner", owner_name: "Alice" }]);
    if (c.method === "DELETE" && c.path === "/admin/projects/p1") { gone = true; return json({ ok: true, deleted_files: 2 }); }
    return json({ detail: "not found" }, 404);
  }));
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><UserProjects userId={7} /></MemoryRouter></QueryClientProvider></MantineProvider>);
  expect(await screen.findByText("Old")).toBeInTheDocument();
  await userEvent.click(screen.getByTestId("admin-delete-project-p1"));
  await userEvent.type(await screen.findByTestId("admin-delete-reason"), "account closed");
  await userEvent.click(screen.getByTestId("admin-delete-confirm"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/admin/projects/p1"
    && c.body?.reason === "account closed")).toBe(true));
  expect(await screen.findByText("No projects.")).toBeInTheDocument();
});

it("shows own and shared projects, sorts by a column, searches, and offers Delete only for the user's own", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = url.replace(/^\/api/, "");
    if (path === "/admin/users/7/projects") return json([
      { id: "p1", name: "Alpha", product: "dft", updated_at: "2026-12-01T10:00:00Z", files: 5, bytes: 4096, others: 0,
        relation: "owner", owner_name: "Alice" },
      { id: "p2", name: "Beta shared", product: "negf", updated_at: "2026-12-05T10:00:00Z", files: 1, bytes: 10, others: 3,
        relation: "editor", owner_name: "Bob" }]);
    return json({ detail: "not found" }, 404);
  }));
  render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><UserProjects userId={7} /></MemoryRouter></QueryClientProvider></MantineProvider>);
  await screen.findByText("Alpha");
  const names = () => screen.getAllByTestId("admin-project-row").map((r) => within(r).getAllByRole("cell")[0].textContent);
  expect(names()[0]).toContain("Beta shared");              // newest first
  expect(screen.getByText(/editor in Bob/)).toBeInTheDocument();
  expect(screen.getByText("Shared with").closest("[title]")?.getAttribute("title")).toMatch(/besides the owner/);
  expect(screen.getByTestId("admin-delete-project-p1")).toBeInTheDocument();
  expect(screen.queryByTestId("admin-delete-project-p2")).toBeNull();
  for (const a of screen.getAllByRole("link", { name: "Open" })) expect(a.getAttribute("href")).toMatch(/^\/projects\/p[12]$/);
  await userEvent.click(screen.getByTestId("sort-files"));
  const first = names()[0];
  await userEvent.click(screen.getByTestId("sort-files"));
  expect(names()[0]).not.toBe(first);                        // the same column again: the other direction
  expect([first, names()[0]].sort()).toEqual(["Alpha", "Beta shared"]);
  await userEvent.type(screen.getByTestId("admin-projects-search"), "beta");
  await waitFor(() => expect(screen.getAllByTestId("admin-project-row")).toHaveLength(1));
  expect(screen.queryByText("Alpha")).toBeNull();
});
