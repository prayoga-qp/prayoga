// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Freeze & Attach where the student looks, and the A7 stack-test findings: plots offer "Freeze & attach ▾" with the
// questions and send only the run, the view and its state (never an image); result values and table cells have a freeze
// icon; the toast has Undo; nothing outside a student's open copy. The dialog's figure previews and the table picker;
// typed numbers (value + unit) and the "must be frozen" questions.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { AnswerEntry, Question } from "../../lib/api";
import type { PropertyResult } from "../../lib/properties";
import { PropertyResultView } from "../properties/PropertyResultView";
import { AnswersPanel, unanswered } from "./Answers";
import { pickBody } from "./Freeze";
import { FreezeContext, FreezeRun, rangesFrom } from "./FreezeHere";
import { SLOW_TEST } from "../../testing";

vi.mock("../../components/Plot", () => ({ Plot: () => <div data-testid="plot" /> }));     // no Plotly in jsdom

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

const Q: Question[] = [{ id: "q1", number: 1, position: 1, text: "The gap?", kinds: ["number"], marks: null, version: 1, updated_at: "" },
  { id: "q2", number: 2, position: 2, text: "Plot the masses", kinds: ["figure"], marks: null, version: 1, updated_at: "" }];
const R = { format: "x", calculator: { id: "electronic.masses", title: "Masses", version: 1, family: "electronic" }, engine: "native",
  inputs: {}, model: { orbitals: 2 }, conventions: {}, seconds: 1, warnings: [], notes: [], data: {},
  summary: [["Band gap", "1.83 eV"], ["Spin", "up"]],
  views: [{ type: "table", title: "Masses", headers: ["band", "m"], rows: [[0, 0.45], [1, 0.6]] }] } as unknown as PropertyResult;

it("values and table cells: a freeze icon, the questions, only the place sent; the toast's Undo", async () => {
  const calls = serve({ "POST /questions/q1/attachments": () => ({ id: "f9", kind: "value" }), "DELETE /attachments/f9": () => ({ ok: true }) });
  wrap(<FreezeContext.Provider value={{ assignmentId: "a1", questions: Q }}>
    <FreezeRun jobId="runS" prefix="results[0]"><PropertyResultView r={R} /></FreezeRun></FreezeContext.Provider>);
  expect(screen.queryByTestId("freeze-summary-1")).toBeNull();                   // "up" is not a number
  await userEvent.click(screen.getByTestId("freeze-summary-0"));
  await userEvent.click(await screen.findByTestId("freeze-to-1"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ job_id: "runS", path: "results[0].summary[0]" }));
  await userEvent.click(await screen.findByTestId("freeze-undo"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/attachments/f9")).toBe(true));
  await waitFor(() => expect(screen.queryAllByTestId("freeze-to-1")).toHaveLength(0));   // the first menu closed
  await userEvent.click(screen.getByTestId("freeze-cell-1-1"));
  await userEvent.click(await screen.findByTestId("freeze-to-1"));
  await waitFor(() => expect(calls.filter((c) => c.method === "POST").at(-1)?.body)
    .toEqual({ job_id: "runS", table_id: "view:results[0]:0", row: 1, column: 1 }));
});

it("nothing to freeze outside a student's open copy, or without a finished run", () => {
  serve({});
  wrap(<PropertyResultView r={R} />);
  expect(screen.queryByTestId("freeze-summary-0")).toBeNull();
  document.body.innerHTML = "";
  wrap(<FreezeContext.Provider value={{ assignmentId: "a1", questions: Q }}><FreezeRun jobId={null} prefix="results[0]">
    <PropertyResultView r={R} /></FreezeRun></FreezeContext.Provider>);
  expect(screen.queryByTestId("freeze-summary-0")).toBeNull();
});

it("the view state from the plot: zoom ranges (an autorange clears them)", () => {
  let s = rangesFrom({ "xaxis.range[0]": 2, "xaxis.range[1]": 0.5 }, {});
  expect(s).toEqual({ x_range: [0.5, 2] });
  s = rangesFrom({ "yaxis.range": [-1, 1] }, s);
  expect(s).toEqual({ x_range: [0.5, 2], y_range: [-1, 1] });
  expect(rangesFrom({ "xaxis.autorange": true }, s)).toEqual({ y_range: [-1, 1] });
});

it("the dialog's picks become requests: a drawn figure, a file, a value, a table cell", () => {
  expect(pickBody("figure:figures/1_bands.png")).toEqual({ figure: "figures/1_bands.png" });
  expect(pickBody("file:f1")).toEqual({ file_id: "f1" });
  expect(pickBody("value:results[0].summary[0]")).toEqual({ path: "results[0].summary[0]" });
  expect(pickBody("cell:view:results[0]:2:5:1")).toEqual({ table_id: "view:results[0]:2", row: 5, column: 1 });
});

const entry = (over: Partial<AnswerEntry> = {}): AnswerEntry => ({ question: Q[0], text: "", value: "", unit: "", question_version: null,
  updated_at: null, attachments: [], history: [], ...over });

it("a number answer: value and unit (a non-number refused here), and the must-freeze rule", SLOW_TEST, async () => {
  const calls = serve({ "/assignments/a1/answers": () => [entry(), entry({ question: { ...Q[0], id: "q3", number: 3, require_frozen: true } })],
    "PUT /questions/q1/answer": (c) => ({ ...c.body, updated_at: "" }) });
  wrap(<AnswersPanel assignmentId="a1" editable />);
  const v = await screen.findByTestId("answer-value-1");
  await userEvent.type(v, "abc");
  await waitFor(() => expect(screen.getByText("A number, e.g. 32.3 or -1.2e-3")).toBeInTheDocument(), { timeout: 3000 });
  await userEvent.clear(v);
  await userEvent.type(v, "32.3");
  await userEvent.type(screen.getByTestId("answer-unit-1"), "µeV");
  await waitFor(() => expect(calls.filter((c) => c.method === "PUT").at(-1)?.body).toEqual({ value: "32.3", unit: "µeV" }), { timeout: 3000 });
  expect(within(screen.getByTestId("answer-3")).getByTestId("must-freeze-3")).toHaveTextContent("a typed number alone does not count");
  expect(unanswered([entry({ value: "32.3" }), entry({ question: { ...Q[0], number: 3, require_frozen: true }, value: "1.8" })])).toEqual([3]);
});

it("a plot: Freeze & attach ▾ sends the view and its state, no image", async () => {
  const calls = serve({ "POST /questions/q2/attachments": () => ({ id: "f8", kind: "figure" }) });
  const C = { ...R, views: [{ type: "curve", title: "DOS", x: { label: "E", values: [0, 1] }, series: [{ name: "total", values: [1, 2] }],
    y_label: "DOS" }] } as unknown as PropertyResult;
  wrap(<FreezeContext.Provider value={{ assignmentId: "a1", questions: Q }}>
    <FreezeRun jobId="runS" prefix="results[0]"><PropertyResultView r={C} /></FreezeRun></FreezeContext.Provider>);
  await userEvent.click(screen.getByTestId("freeze-plot"));
  await userEvent.click(await screen.findByTestId("freeze-to-2"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body)
    .toEqual({ job_id: "runS", view_id: "view:results[0]:0", view_state: {} }));
  expect(JSON.stringify(calls)).not.toContain("data:image");
});
