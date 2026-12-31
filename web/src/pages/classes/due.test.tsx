// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A5b, due dates: the relative wording, the class card's "Next due", a student's and the staff's assignment
// rows on the class page, Home's "Due soon", and the submission judged against the due date of its time.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import type { AssignmentInfo, ClassInfo } from "../../lib/api";
import { ClassPage } from "./ClassPage";
import { Classes } from "./Classes";
import { DueSoon, dueRelative, personLabel, submissionTiming } from "./due";

const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

function serve(routes: Record<string, () => unknown>) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const h = routes[url.replace(/^\/api/, "")];
    return h ? json(h()) : new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
  }));
}

function show(path: string, el: React.ReactNode) {
  render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><Routes><Route path="*" element={el} />
      <Route path="/classes/:id" element={<ClassPage />} /></Routes></MemoryRouter>
  </QueryClientProvider></MantineProvider>);
}

const inDays = (d: number) => new Date(Date.now() + d * 86_400_000).toISOString();
const ALL = ["view", "view_roster", "export", "approve_joins", "edit", "manage_tas", "remove_student", "delete_submissions",
  "grant", "manage_assignments", "delete", "start", "submit"] as const;
const can = (...yes: string[]) => Object.fromEntries(ALL.map((a) => [a, yes.includes(a)])) as ClassInfo["can"];
const ME = { id: 3, role: "user", name: "Sam", usage: {}, limits: {}, overrides: {} };
const klass = (over: Partial<ClassInfo>): ClassInfo => ({
  id: "k1", title: "Nanoelectronics", term: "Spring 2027", status: "open", teacher: "Tina", teacher_id: 1, advanced: false,
  created_at: "", updated_at: "", my_role: "student", my_status: "active", can: can("view", "start", "submit"),
  students: 4, ...over });
const asg = (over: Partial<AssignmentInfo>): AssignmentInfo => ({
  id: "a1", class_id: "k1", title: "Bands", description: "", status: "open", due_at: null, created_at: "",
  updated_at: "", ...over });

it("the wording: due in N days, due today, overdue", () => {
  const now = new Date(2026, 11, 13, 9, 0);
  expect(dueRelative(new Date(2026, 11, 16, 17, 0).toISOString(), now)).toEqual({ text: "due in 3 days" });
  expect(dueRelative(new Date(2026, 11, 14, 8, 0).toISOString(), now)).toEqual({ text: "due in 1 day" });
  expect(dueRelative(new Date(2026, 11, 13, 23, 0).toISOString(), now)).toEqual({ text: "due today", color: "orange" });
  expect(dueRelative(new Date(2026, 11, 13, 8, 0).toISOString(), now)).toEqual({ text: "overdue", color: "red" });
  // the due date a submission was judged against
  expect(submissionTiming({ late: false, due_at: "2026-12-01T10:00:00Z" }, "2026-12-01T10:00:00.000Z")).toBe("on time");
  expect(submissionTiming({ late: true, due_at: "2026-12-01T10:00:00Z" }, "2026-12-01T10:00:00Z")).toBe("late");
  expect(submissionTiming({ late: false, due_at: "2026-12-01T10:00:00Z" }, "2026-12-08T10:00:00Z"))
    .toMatch(/^on time \(due date then: .*2026/);
  expect(personLabel("sam@example.org", "sam@example.org")).toEqual({ main: "sam@example.org", sub: null });
  expect(personLabel("", "sam@example.org")).toEqual({ main: "sam@example.org", sub: null });
  expect(personLabel("Sam", "sam@example.org")).toEqual({ main: "Sam", sub: "sam@example.org" });
});

it("the class card: Next due, overdue in red", async () => {
  serve({ "/classes": () => ({ classes: [
    klass({ next_due: { assignment_id: "a1", title: "Bands", due_at: inDays(-1), overdue: true } }),
    klass({ id: "k2", title: "Quantum", next_due: null }),
  ], requests: [], can_teach: false }), "/me": () => ME });
  show("/classes", <Classes />);
  const line = await screen.findByTestId("class-next-due");
  expect(line).toHaveTextContent("Next due: Bands");
  expect(line).toHaveTextContent("Overdue");
  expect(screen.getAllByTestId("class-next-due")).toHaveLength(1);
});

it("a student's rows: the due date and how far off; submitted (late marked)", async () => {
  serve({ "/me": () => ME, "/classes/k1": () => klass({ assignments: [
    asg({ id: "a1", title: "Bands", due_at: inDays(3.5), my_copy: null, my_submissions: [] }),
    asg({ id: "a2", title: "Chern", due_at: inDays(-2), my_copy: null, my_submissions: [] }),
    asg({ id: "a3", title: "NEGF", due_at: inDays(-5), my_copy: { id: "c3", name: "NEGF", product: "negf" },
      my_submissions: [{ id: 1, assignment_id: "a3", student_id: 3, project_id: "s1", from_project_id: "c3",
        submitted_at: inDays(-4), late: true, due_at: inDays(-5), note: "", student_removed: false }] }),
  ] }) });
  show("/classes/k1", null);
  const cards = await screen.findAllByTestId("assignment-card");
  expect(within(cards[0]).getByTestId("assignment-due")).toHaveTextContent(/due in [34] days/);
  expect(within(cards[1]).getByTestId("assignment-due")).toHaveTextContent("overdue");
  expect(within(cards[2]).getByTestId("assignment-mine")).toHaveTextContent(/submitted .*\(late\)/);
  expect(within(cards[2]).getByTestId("assignment-due")).not.toHaveTextContent("overdue");   // submitted: no alarm
});

it("the staff's rows: the due date and N of M submitted", async () => {
  serve({ "/me": () => ({ ...ME, id: 1 }), "/classes/k1": () => klass({ my_role: "teacher",
    can: can("view", "view_roster", "manage_assignments"), assignments: [
      asg({ due_at: inDays(2), copies: 3, submitted: 2, submissions: 2, students_total: 4,
        template: { id: "p1", name: "MoS2", product: "properties" } })] }) });
  show("/classes/k1", null);
  const card = await screen.findByTestId("assignment-card");
  expect(within(card).getByTestId("assignment-due")).toHaveTextContent(/^Due /);
  expect(within(card).getByTestId("assignment-count")).toHaveTextContent("2 of 4 submitted");
});

it("Home's Due soon: the student's next 7 days, overdue in red", async () => {
  serve({ "/me/due?days=7": () => [
    { assignment_id: "a2", title: "Chern", class_id: "k1", class_title: "Nanoelectronics", due_at: inDays(-1), overdue: true },
    { assignment_id: "a1", title: "Bands", class_id: "k1", class_title: "Nanoelectronics", due_at: inDays(2.5), overdue: false },
  ] });
  show("/", <DueSoon />);
  const box = await screen.findByTestId("due-soon");
  expect(within(box).getByRole("link", { name: "Chern" })).toHaveAttribute("href", "/assignments/a2");
  expect(box).toHaveTextContent("overdue");
  expect(box).toHaveTextContent(/due in [23] days/);
});

it("Home's Due soon: nothing due, nothing shown", async () => {
  serve({ "/me/due?days=7": () => [] });
  show("/", <><DueSoon /><div data-testid="end" /></>);
  await screen.findByTestId("end");
  await act(async () => { await new Promise((r) => setTimeout(r, 20)); });     // the query answers inside act()
  expect(screen.queryByTestId("due-soon")).toBeNull();
});

describe("the due date as a date and a time (19 Dec)", () => {
  it("a date alone means 23:59; a time alone is refused; clearing the date clears the due date", async () => {
    const { DueInput } = await import("./due");
    const { MantineProvider } = await import("@mantine/core");
    const { render, screen, fireEvent } = await import("@testing-library/react");
    const seen: string[] = [];
    const ok: boolean[] = [];
    render(<MantineProvider><DueInput value="" onChange={(v) => seen.push(v)} onValid={(v) => ok.push(v)} /></MantineProvider>);
    fireEvent.change(screen.getByTestId("due-date"), { target: { value: "2027-01-15" } });
    expect(seen.at(-1)).toBe("2027-01-15T23:59");
    expect(screen.getByTestId("due-input")).toHaveTextContent("23:59 if left empty");
    fireEvent.change(screen.getByTestId("due-time"), { target: { value: "10:30" } });
    expect(seen.at(-1)).toBe("2027-01-15T10:30");
    fireEvent.change(screen.getByTestId("due-date"), { target: { value: "" } });
    expect(seen.at(-1)).toBe("");
    expect(ok.at(-1)).toBe(false);                                           // a time without a date
    expect(screen.getByTestId("due-input")).toHaveTextContent("add a date");
  });
});
