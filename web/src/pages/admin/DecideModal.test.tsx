// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A5b: the access-request dialog shows the account's "Illustrative projects: open / closed" (pre-set from the
// registration tick box) and saves a change with the decision.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { DecideModal } from "./Admin";

const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

it("the approval dialog: the switch pre-set closed, changed and saved with the decision", async () => {
  const calls: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    if (c.path === "/admin/users/7" && c.method === "GET")
      return json({ id: 7, email: "sam@example.org", name: "Sam", examples_closed: true, student_signup: true });
    return json({ ok: true });
  }));
  const onClose = vi.fn();
  render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
    <DecideModal req={{ id: 4, user_id: 7, user_email: "sam@example.org", limit_key: "role.teacher", requested_value: null,
      message: "", status: "open", created_at: "", decided_at: null, decision_note: "" }} onClose={onClose} />
  </QueryClientProvider></MantineProvider>);
  expect(await screen.findByText("Illustrative projects: closed")).toBeInTheDocument();
  expect(screen.getByTestId("user-student-signup")).toBeInTheDocument();
  await userEvent.click(screen.getByTestId("user-examples"));
  expect(screen.getByText("Illustrative projects: open")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(calls.filter((c) => c.method !== "GET").map((c) => [c.method, c.path, c.body])).toEqual([
    ["PATCH", "/admin/users/7", { examples_closed: false }],
    ["POST", "/admin/access-requests/4", { approve: true, value: undefined, note: "" }],
  ]);
});
