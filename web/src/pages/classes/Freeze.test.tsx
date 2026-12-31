// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A7b: Freeze & Attach - choose a finished run, then a figure, table or number of it; the frozen output on the
// answer with where it came from; Remove while open; read-only in a submission.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { AnswerEntry, FrozenAttachment } from "../../lib/api";
import { AttachmentView, FreezeArea } from "./Freeze";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

function serve(routes: Record<string, (c: Call) => unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    const h = routes[`${c.method} ${c.path}`] ?? routes[c.path];
    return h ? json(h(c)) : json({ detail: "not found" }, 404);
  }));
  return calls;
}
const wrap = (el: React.ReactNode) => render(<MantineProvider><Notifications />
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{el}</MemoryRouter>
  </QueryClientProvider></MantineProvider>);

const VALUE: FrozenAttachment = { id: "f1", question_id: "q1", kind: "value", label: "Gap", name: "", content_type: "", size: 0,
  sha256: "abcdef0123456789abcdef", value: "1.83", frozen_at: "2026-12-12T10:00:00Z",
  provenance: { job_id: "runA12345", kind: "properties.electronic", params: { nk: 40 }, finished_at: "2026-12-10T09:03:00Z", path: "gap_eV" } };
const entry = (over: Partial<AnswerEntry> = {}): AnswerEntry => ({ question: { id: "q1", number: 1, position: 1, text: "Gap?",
  kinds: ["number", "figure"], marks: null, version: 1, updated_at: "" }, text: "", question_version: null, updated_at: null,
  attachments: [], ...over });

it("Freeze & Attach: a run, then a number of it, with a label", async () => {
  const calls = serve({
    "/assignments/a1/freezable": () => ({ runs: [{ id: "runA12345", kind: "properties.electronic", finished_at: "2026-12-10T09:03:00Z" }] }),
    "/assignments/a1/freezable?job_id=runA12345": () => ({ figures: [], files: [{ file_id: "file1", name: "bands.png", kind: "figure", size: 2000 }],
      quantities: [{ path: "gap_eV", label: "Gap", value: 1.83, unit: "eV", calculation: "" }], advanced: [], tables: [] }),
    "POST /questions/q1/attachments": () => VALUE,
  });
  wrap(<FreezeArea assignmentId="a1" e={entry()} editable />);
  await userEvent.click(screen.getByTestId("freeze-1"));
  await userEvent.click(await screen.findByTestId("freeze-run"));
  await userEvent.click(await screen.findByRole("option", { name: /runA1234/, hidden: true }));
  await userEvent.click(await screen.findByTestId("pick-value-gap_eV"));
  expect(screen.getByTestId("pick-file-bands.png")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Label (optional)"), "Gap");
  await userEvent.click(screen.getByTestId("freeze-confirm"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ job_id: "runA12345", path: "gap_eV", label: "Gap" }));
});

it("a frozen value with where it came from; Remove while open; nothing to freeze for a text-only question", async () => {
  const calls = serve({ "DELETE /attachments/f1": () => ({ ok: true }) });
  wrap(<>
    <FreezeArea assignmentId="a1" e={entry({ attachments: [VALUE] })} editable />
    <FreezeArea assignmentId="a1" e={entry({ question: { ...entry().question, id: "q2", number: 2, kinds: ["text"] } })} editable />
  </>);
  expect(screen.getByTestId("value-f1")).toHaveTextContent("1.83");
  await userEvent.click(screen.getByTestId("provenance-f1"));
  expect(await screen.findByText("gap_eV")).toBeInTheDocument();
  expect(screen.getByText(/SHA-256 abcdef0123456789/)).toBeInTheDocument();
  expect(screen.queryByTestId("freeze-2")).toBeNull();
  await userEvent.click(screen.getByTestId("unfreeze-f1"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/attachments/f1")).toBe(true));
});

it("in a submission: read-only (no Remove)", () => {
  serve({});
  wrap(<AttachmentView a={VALUE} />);
  expect(within(screen.getByTestId("attachment-f1")).queryByText("Remove")).toBeNull();
});
