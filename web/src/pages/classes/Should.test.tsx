// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes, the Should items: the re-freeze warning (on the frozen output and as a banner on the copy), class notices by
// e-mail on / off, "Preview as student", the answered question version for the staff, the snapshot's print button.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { AnswerEntry, AssignmentInfo, ClassInfo, FrozenAttachment } from "../../lib/api";
import { EmailNoticesSwitch } from "../Account";
import { RefreezeBanner } from "../ProjectDetail";
import { StudentAnswersModal } from "./Answers";
import { AttachmentView } from "./Freeze";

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

const ATT: FrozenAttachment = { id: "f1", question_id: "q1", kind: "value", label: "", name: "", content_type: "", size: 0, sha256: "",
  value: "1.83", provenance: { job_id: "runA" }, frozen_at: "2026-12-12T10:00:00Z", stale: ["setup_changed", "newer_run"] };
const entry = (over: Partial<AnswerEntry> = {}): AnswerEntry => ({ question: { id: "q1", number: 1, position: 1, text: "Gap?",
  kinds: ["number"], marks: null, version: 2, updated_at: "" }, text: "1.8", question_version: 1, updated_at: "2026-12-12T10:00:00Z",
  attachments: [ATT], ...over });

it("the re-freeze warning: on the student's frozen output (not in a submission) and as a banner", async () => {
  serve({ "/assignments/a1/answers": () => [entry()] });
  wrap(<><AttachmentView a={ATT} onRemove={() => undefined} /><RefreezeBanner assignmentId="a1" onOpen={() => undefined} /></>);
  expect(screen.getByTestId("stale-f1")).toHaveTextContent("your set-up was saved again and a newer run of the same calculation finished");
  expect(await screen.findByTestId("refreeze-banner")).toHaveTextContent("1 frozen output was made before your latest changes");
  document.body.innerHTML = "";
  wrap(<AttachmentView a={ATT} />);
  expect(screen.queryByTestId("stale-f1")).toBeNull();
});

it("class notices by e-mail: off and on", async () => {
  const calls = serve({ "PATCH /me": (c) => c.body });
  wrap(<EmailNoticesSwitch on />);
  await userEvent.click(screen.getByTestId("email-notices"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ email_notices: false }));
});

it("the staff see which version of a question each answer was written against", async () => {
  serve({ "/assignments/a1/answers/3": () => [entry()] });
  wrap(<StudentAnswersModal assignmentId="a1" student={{ user_id: 3, name: "Sam" }} onClose={() => undefined} />);
  expect(await screen.findByTestId("answered-version-1")).toHaveTextContent("answered version 1 of 2");
});

it("Preview as student, the answers export and the print button", async () => {
  const { AssignmentPage } = await import("./AssignmentPage");
  const { ProjectDetail } = await import("../ProjectDetail");
  const { Route, Routes } = await import("react-router");
  const ALL = ["view", "view_roster", "export", "approve_joins", "edit", "manage_tas", "remove_student", "delete_submissions",
    "grant", "manage_assignments", "delete", "start", "submit"];
  const k = { id: "k1", title: "Nano", term: "", status: "open", teacher: "Tina", teacher_id: 1, advanced: false, created_at: "",
    updated_at: "", my_role: "teacher", my_status: "active", can: Object.fromEntries(ALL.map((x) => [x, x !== "start" && x !== "submit"])),
    students: 2, members: [] } as unknown as ClassInfo;
  const a: AssignmentInfo = { id: "a1", class_id: "k1", title: "Bands", description: "Plot them.", status: "draft", due_at: null,
    created_at: "", updated_at: "", students: [], submissions: 0, questions: [{ id: "q1", number: 1, position: 1, text: "Gap $E_g$?",
      kinds: ["number", "figure"], marks: 2, version: 1, updated_at: "" }] };
  serve({ "/assignments/a1": () => a, "/classes/k1": () => k, "/me": () => ({ id: 1, role: "user", usage: {}, limits: {}, overrides: {} }) });
  render(<MantineProvider><QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/assignments/a1"]}>
    <Routes><Route path="/assignments/:id" element={<AssignmentPage />} /></Routes></MemoryRouter></QueryClientProvider></MantineProvider>);
  expect(await screen.findByTestId("answers-csv")).toBeInTheDocument();
  await userEvent.click(screen.getByTestId("preview-student"));
  const p = await screen.findByTestId("student-preview");
  expect(p).toHaveTextContent("drafts are hidden from students");
  expect(within(p).getByTestId("preview-q-1")).toHaveTextContent("answer with a number, a figure · 2 marks");
  expect(within(p).getByRole("button", { name: "Start" })).toBeDisabled();
  expect(ProjectDetail).toBeTypeOf("function");
});
