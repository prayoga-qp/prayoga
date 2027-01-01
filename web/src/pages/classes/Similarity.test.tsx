// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Similar answers (1.0.1): staff only; run the check (latest by default, all on request); the pairs sort; side by side
// with links to both snapshots; the same-value note; the teacher sets the class threshold, a TA doesn't see that field.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { AssignmentInfo, ClassInfo, SimilarityResult } from "../../lib/api";
import { SimilarAnswers } from "./Similarity";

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
const wrap = (el: React.ReactNode) => render(<MantineProvider><Notifications /><MemoryRouter>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{el}</QueryClientProvider></MemoryRouter></MantineProvider>);

const A = { id: "a1", title: "HW 1", questions: [{ id: "q1", number: 1, text: "Explain." }] } as unknown as AssignmentInfo;
const K = (role: "teacher" | "ta" | "student") => ({ id: "c1", my_role: role, can: { edit: role === "teacher" },
  similarity_threshold: null, similarity_containment: null, similarity_defaults: { threshold: 0.3, containment: 0.7 } }) as unknown as ClassInfo;
const side = (id: number, name: string, project: string) => ({ student_id: id, student: name, roll_number: `R${id}`, submission_id: 10 + id,
  submission: 1, latest: true, project_id: project, submitted_at: "2026-12-20T10:00:00Z", late: false, answer: `answer of ${name}` });
const R = (submissions: "latest" | "all"): SimilarityResult => ({ threshold: 0.3, containment: 0.7, common_share: 0.7, floor: 0.1,
  defaults: true, submissions, pairs: 3, flagged: 2, method: "m", note: "n", questions: [{ id: "q1", number: 1, text: "Explain.",
    compared: 3, skipped_short: 1, common_dropped: 14, common_share_of_answer: 0.35, common_heavy: true, flagged: 2, pairs: [
    { score: 0.35, containment: 0.5, shared: 12, same_values: [], flagged: true, flagged_by: ["score"], a: side(1, "Sam", "p1"), b: side(2, "Sue", "p2") },
    { score: 0.25, containment: 0.4, shared: 5, same_values: [], flagged: false, flagged_by: [], a: side(2, "Sue", "p2"), b: side(4, "Ann", "p4") },
    { score: 0.9, containment: 0.95, shared: 20, same_values: ["1.5"], flagged: true, flagged_by: ["score", "containment"],
      a: side(1, "Sam", "p1"), b: side(3, "Dave", "p3") }] }] });

it("students see nothing", () => {
  serve({});
  wrap(<SimilarAnswers a={A} k={K("student")} />);
  expect(screen.queryByTestId("similar-answers")).toBeNull();
});

it("staff: run, sort, side by side with snapshot links, the same-value note; all submissions on request", async () => {
  const calls = serve({ "/assignments/a1/similarity?submissions=latest": () => R("latest"), "/assignments/a1/similarity?submissions=all": () => R("all") });
  wrap(<SimilarAnswers a={A} k={K("ta")} />);
  expect(screen.queryByTestId("similar-threshold")).toBeNull();   // a TA doesn't set the class threshold
  await userEvent.click(screen.getByTestId("similar-run"));
  expect(await screen.findByTestId("similar-summary")).toHaveTextContent("2 flagged of 3 pairs listed (latest submissions; flagged at 30 %");
  expect(screen.getByTestId("similar-questions")).toHaveTextContent("14 common phrases left out");
  expect(screen.getByTestId("similar-common-1")).toHaveTextContent("on average 35 % of an answer");   // a lot: said so
  expect(screen.getByTestId("similar-row-0")).toHaveTextContent("Dave");      // flagged first, then the highest score
  expect(screen.getByTestId("similar-flag-0")).toHaveTextContent("similar + of the shorter");
  expect(screen.getByTestId("similar-row-0")).toHaveTextContent("same value 1.5 (not counted)");
  expect(screen.getByTestId("similar-row-1")).toHaveTextContent("Sue");
  expect(screen.getByTestId("similar-row-2")).toHaveTextContent("Ann");       // listed, not flagged
  expect(screen.queryByTestId("similar-flag-2")).toBeNull();
  await userEvent.click(screen.getByTestId("similar-sort-score"));
  expect(screen.getByTestId("similar-row-0")).toHaveTextContent("Dave");
  await userEvent.click(screen.getByTestId("similar-sort-score"));            // ascending: the lowest first
  expect(screen.getByTestId("similar-row-0")).toHaveTextContent("Ann");
  await userEvent.click(screen.getByTestId("similar-sort-flagged"));          // back to flagged first
  expect(screen.getByTestId("similar-row-0")).toHaveTextContent("Dave");
  await userEvent.click(screen.getByTestId("similar-open-0"));
  const grid = await screen.findByTestId("similar-side-by-side");
  expect(within(grid).getByText("answer of Sam")).toBeInTheDocument();
  expect(within(grid).getByText("answer of Dave")).toBeInTheDocument();
  expect(screen.getByTestId("similar-snapshot-13")).toHaveAttribute("href", "/projects/p3");
  await userEvent.keyboard("{Escape}");
  await userEvent.click(screen.getByText("All submissions"));
  await userEvent.click(screen.getByTestId("similar-run"));
  await vi.waitFor(() => expect(screen.getByTestId("similar-summary")).toHaveTextContent("(all submissions;"));
  expect(calls.map((c) => c.path)).toContain("/assignments/a1/similarity?submissions=all");
});

it("the teacher sets the class's two thresholds", async () => {
  const calls = serve({ "PATCH /classes/c1": () => ({}) });
  wrap(<SimilarAnswers a={A} k={K("teacher")} />);
  expect(screen.getByText(/Flagged at 30 % similar or 70 % of the shorter answer \(the defaults, to be calibrated in the pilot\)/)).toBeInTheDocument();
  const box = screen.getByTestId("similar-threshold");
  await userEvent.clear(box); await userEvent.type(box, "25");
  const c = screen.getByTestId("similar-containment");
  await userEvent.clear(c); await userEvent.type(c, "60");
  await userEvent.click(screen.getByTestId("similar-threshold-save"));
  await vi.waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ similarity_threshold: 0.25, similarity_containment: 0.6 }));
});
