// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> Studies: every study with institution, approval, validity, PI, classes with arms, coordinators, consents and
// documents; Pause / Resume.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { StudiesTab } from "./StudiesTab";

const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

const ST = { id: "s1", title: "Learning with PRAYOGA", text: "x", created_at: "", status: "expired", paused_at: null, legacy: false,
  approval: { id: "d1", kind: "approval", name: "a.pdf", size: 1, sha256: "", uploaded_at: "", url: "", committee: "IIT Bombay IEC",
    approval_number: "IITB-IEC-2026-117", valid_from: "2026-01-01", valid_until: "2026-12-01", pi: "B. Muralidharan", institution: "IIT Bombay" },
  documents: [{ id: "d1", kind: "approval" }, { id: "d0", kind: "info_sheet", withdrawn_at: "2026-12-14T08:00:00Z" }],
  coordinators: [{ id: 9, name: "Cora" }], consents: { given: 5, withdrawn: 2 },
  classes: [{ id: "k1", title: "Nano", term: "", teacher: "Tina", arm: "PRAYOGA", on: true, requested_at: null, coordinators: [{ id: 8, name: "Ravi" }] },
    { id: "k2", title: "Devices", term: "", teacher: "Uma", arm: "comparison", on: false, requested_at: null, coordinators: [] }] };

it("every study in one table, and Pause", async () => {
  const calls: { path: string; body: any }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    calls.push({ path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    return json(path === "/study/studies" ? [ST] : ST);
  }));
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient()}><MemoryRouter><StudiesTab /></MemoryRouter>
  </QueryClientProvider></MantineProvider>);
  const row = await screen.findByTestId("admin-study-s1");
  for (const t of ["IIT Bombay", "IITB-IEC-2026-117 (IIT Bombay IEC)", "Approval expired", "2026-01-01 to 2026-12-01", "B. Muralidharan",
    "Nano (PRAYOGA, on); Devices (comparison)", "Cora, Ravi", "5 given, 2 withdrawn", "1 (+1 withdrawn)"]) {
    expect(row).toHaveTextContent(t);
  }
  expect(within(row).getByRole("button", { name: "Export" })).toBeDisabled();       // not while expired
  await userEvent.click(screen.getByTestId("admin-study-pause-s1"));
  await waitFor(() => expect(calls.find((c) => c.path === "/study/studies/s1/pause")?.body).toEqual({ paused: true }));
});
