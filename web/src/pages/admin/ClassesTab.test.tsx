// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A6: Admin -> Classes - the list (sortable, searchable, "closed more than N months ago"), Advanced resources
// per class, and "Download all, then delete" for selected closed classes (storage freed shown, the total number of
// submissions typed; a class is deleted only after its zip downloaded).
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { ClassesTab, type AdminClassRow } from "./ClassesTab";

const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const row = (over: Partial<AdminClassRow>): AdminClassRow => ({ id: "k1", title: "Nano", term: "Spring 2026", status: "closed",
  teacher: "Tina", teacher_id: 1, advanced: false, students: 30, assignments: 4, submissions: 90, storage_bytes: 5_000_000,
  created_at: "2026-01-05T10:00:00Z", closed_at: "2026-05-20T10:00:00Z", last_activity: "2026-05-20T10:00:00Z", ...over });
const ROWS = [row({}), row({ id: "k2", title: "Quantum", submissions: 10, storage_bytes: 1_000_000 }),
  row({ id: "k3", title: "Devices", status: "open", closed_at: null, submissions: 0, study_on: true, study_arm: "PRAYOGA" })];

function serve(failZip = "") {
  const calls: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);   // the download link
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    if (c.path.startsWith("/admin/classes?")) return json(ROWS);
    if (c.path.startsWith("/admin/classes/") && c.method === "PATCH") return json({ ...ROWS[0], advanced: true });
    if (c.path.endsWith("/submissions.zip")) return c.path.includes(failZip || "-none-") ? json({ detail: "boom" }, 500) : new Response("zip");
    if (c.method === "DELETE") return json({ ok: true });
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function show() {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ClassesTab /></MemoryRouter></QueryClientProvider></MantineProvider>);
}

it("lists every class, sorts by a column, filters by months closed, switches Advanced resources", async () => {
  const calls = serve();
  show();
  const table = await screen.findByTestId("admin-classes");
  expect(await within(table).findByRole("link", { name: "Nano" })).toHaveAttribute("href", "/classes/k1");
  expect(within(table).getByTestId("class-row-k1")).toHaveTextContent("4.8 MB");
  // polish-0021: words, not cut-off badges; the counts and dates share a cell each
  expect(within(table).getByTestId("status-k1")).toHaveTextContent(/^Closed$/);
  expect(within(table).getByTestId("status-k3")).toHaveTextContent(/^Open$/);
  expect(within(table).getByTestId("study-k1")).toHaveTextContent(/^Off$/);
  expect(within(table).getByTestId("study-k3")).toHaveTextContent("On, arm PRAYOGA");
  expect(within(table).getByTestId("class-row-k1")).toHaveTextContent("30 students4 assignments90 submissions");
  await userEvent.click(screen.getByTestId("sort-submissions"));                 // ascending
  const order = within(table).getAllByRole("row").slice(1).map((r) => r.getAttribute("data-testid"));
  expect(order).toEqual(["class-row-k3", "class-row-k2", "class-row-k1"]);
  await userEvent.type(screen.getByTestId("classes-months"), "6");
  await waitFor(() => expect(calls.some((c) => c.path.includes("closed_months=6"))).toBe(true));
  await userEvent.click(within(table).getByTestId("advanced-k1"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")).toEqual({ method: "PATCH", path: "/admin/classes/k1", body: { advanced: true } }));
  expect(within(table).getByTestId("pick-k3")).toBeDisabled();                   // open: not selectable
});

it("Download all, then delete: storage freed shown, count typed, a failed download keeps its class", async () => {
  const calls = serve("/classes/k2/");
  show();
  await userEvent.click(await screen.findByTestId("pick-k1"));
  await userEvent.click(screen.getByTestId("pick-k2"));
  await userEvent.click(screen.getByTestId("bulk-delete"));
  expect(await screen.findByTestId("bulk-summary")).toHaveTextContent("2 closed classes, 100 submissions, 5.7 MB freed");
  expect(screen.getByTestId("bulk-confirm")).toBeDisabled();
  await userEvent.type(screen.getByTestId("bulk-count"), "100");
  await userEvent.click(screen.getByTestId("bulk-confirm"));
  await waitFor(() => expect(screen.getByTestId("bulk-state-k1")).toHaveTextContent("deleted"));
  await waitFor(() => expect(screen.getByTestId("bulk-state-k2")).toHaveTextContent("download failed"));
  const dels = calls.filter((c) => c.method === "DELETE");
  expect(dels).toEqual([{ method: "DELETE", path: "/classes/k1", body: { submissions: 90 } }]);
  const zipAt = calls.findIndex((c) => c.path === "/classes/k1/submissions.zip");
  expect(zipAt).toBeGreaterThan(-1);
  expect(zipAt).toBeLessThan(calls.findIndex((c) => c.method === "DELETE"));
});
