// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// My plan & usage (G8): which group's values apply, and that group's pool when it has caps.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { AuthProvider } from "../lib/auth";
import { Account } from "./Account";

const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());
const USAGE = { projects: 0, files: 0, storage_mb: 0, jobs_active: 0, jobs_today: 0, cpu_hours_month: 0 };
const ME = { id: 1, role: "user", name: "Rita", email: "rita@example.org", plan: "base", plan_name: "Base", usage: USAGE,
  limits: {}, overrides: {}, groups: [] };

function show(me: object) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("/auth/config")) return json({ mode: "dev" });
    if (url.endsWith("/me")) return json(me);
    if (url.endsWith("/registry")) return json({ products: [], job_kinds: [], limits: [] });
    if (url.endsWith("/site")) return json({ type: "both", label: "Research and education", classes: true, student_signup: true,
      teacher_request: true, students_by_default: false });
    return json([]);
  }));
  render(<MantineProvider><QueryClientProvider client={new QueryClient()}><MemoryRouter><AuthProvider><Account /></AuthProvider></MemoryRouter>
    </QueryClientProvider></MantineProvider>);
}

it("names the group whose values apply, and its pool", async () => {
  show({ ...ME, plan_group: { id: "gA", name: "Group A", own_values: true,
    pool: { caps: { jobs_per_day: 50 }, usage: { jobs_per_day: 3 } } } });
  expect(await screen.findByTestId("plan-source")).toHaveTextContent("Your limits: Group A's values of the Base plan; your usage counts against Group A's pool.");
  expect(screen.getByTestId("plan-pool")).toHaveTextContent("Group A's pool: jobs today 3 of 50");
});

it("without a group: the site's plan", async () => {
  show({ ...ME, plan_group: null });
  expect(await screen.findByTestId("plan-source")).toHaveTextContent("Your limits: the site's Base plan.");
  expect(screen.queryByTestId("plan-pool")).toBeNull();
});
