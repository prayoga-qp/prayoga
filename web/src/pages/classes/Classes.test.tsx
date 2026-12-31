// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A5: the class list (join, new class, asking to teach), a class page for the teacher and for a student
// (requests, TAs, removing, deleting a student's submissions with the count, grants, downloads, deletion rules), an
// assignment page for a student (start, submit, late) and for the staff (the students' table), the notes on a
// student's copy / a snapshot, and the note on hidden illustrative projects.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { vi } from "vitest";
import { ExamplesHiddenNote } from "../../components/Layout";
import type { AssignmentInfo, ClassInfo, ClassList } from "../../lib/api";
import { AssignmentNote } from "../ProjectDetail";
import { requestLabel } from "../admin/Admin";
import { AssignmentPage } from "./AssignmentPage";
import { ClassPage } from "./ClassPage";
import { Classes } from "./Classes";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

const ALL = ["view", "view_roster", "export", "approve_joins", "edit", "manage_tas", "remove_student", "delete_submissions",
  "grant", "manage_assignments", "delete", "start", "submit"] as const;
const can = (...yes: string[]) => Object.fromEntries(ALL.map((a) => [a, yes.includes(a)])) as ClassInfo["can"];
const TEACHER = can("view", "view_roster", "export", "approve_joins", "edit", "manage_tas", "remove_student",
  "delete_submissions", "grant", "manage_assignments", "delete");
const ME = { id: 1, role: "user", name: "Tina", usage: {}, limits: {}, overrides: {} };

function serve(routes: Record<string, (c: Call) => unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    const h = routes[`${c.method} ${c.path}`] ?? routes[c.path];
    if (!h) return json({ detail: "not found" }, 404);
    const out = h(c);
    return out instanceof Response ? out : json(out);
  }));
  return calls;
}

function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname}</div>;
}

function show(path: string) {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><Routes>
      <Route path="/classes" element={<><Classes /><Where /></>} />
      <Route path="/classes/:id" element={<><ClassPage /><Where /></>} />
      <Route path="/assignments/:id" element={<><AssignmentPage /><Where /></>} />
      <Route path="*" element={<Where />} />
    </Routes></MemoryRouter>
  </QueryClientProvider></MantineProvider>);
}

const klass = (over: Partial<ClassInfo> = {}): ClassInfo => ({
  id: "k1", title: "Nanoelectronics", term: "Spring 2027", status: "open", teacher: "Tina", teacher_id: 1,
  advanced: false, created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:00:00Z", my_role: "teacher",
  my_status: "active", can: TEACHER, students: 2, requests: 1, removed: 1, join_code: "ABCDEFGH", submissions_total: 3,
  assignments: [{ id: "a1", class_id: "k1", title: "Bands of MoS2", description: "", status: "open", due_at: null,
    created_at: "", updated_at: "", template: { id: "p1", name: "MoS2", product: "properties" }, copies: 2, submitted: 1, submissions: 3 }],
  members: [
    { user_id: 1, name: "Tina", email: "tina@example.org", role: "teacher", status: "active", message: "", requested_at: "", decided_at: null, removed_at: null, submissions: 0 },
    { user_id: 2, name: "Tom", email: "tom@example.org", role: "ta", status: "active", message: "", requested_at: "", decided_at: null, removed_at: null, submissions: 0 },
    { user_id: 3, name: "Sam", email: "sam@example.org", role: "student", status: "active", message: "", requested_at: "", decided_at: "2026-12-02T10:00:00Z", removed_at: null, submissions: 2 },
    { user_id: 4, name: "Rob", email: "rob@example.org", role: "student", status: "removed", message: "", requested_at: "", decided_at: null, removed_at: "2026-12-05T10:00:00Z", submissions: 1 },
    { user_id: 5, name: "Rita", email: "rita@example.org", role: "student", status: "requested", message: "roll 17", requested_at: "2026-12-06T10:00:00Z", decided_at: null, removed_at: null },
  ],
  grants: [
    { id: 9, user_id: 3, user: "Sam", example_id: "dft-hbn", example: "hBN (DFT)", reason: "research", class_id: "k1",
      class_title: "Nanoelectronics", granted_by: "Tina", granted_by_id: 1, granted_at: "2026-12-07T10:00:00Z",
      withdrawn_by: null, withdrawn_at: null, in_force: true },
    { id: 8, user_id: 2, user: "Tom", example_id: "dft-si", example: "Si (DFT)", reason: "TA prep", class_id: "k1",
      class_title: "Nanoelectronics", granted_by: "Admin", granted_by_id: 99, granted_at: "2026-12-06T10:00:00Z",
      withdrawn_by: null, withdrawn_at: null, in_force: true },
  ],
  ...over,
});

it("the class list: join with a code, ask to teach, or (a teacher) make a class", async () => {
  const list: ClassList = { classes: [klass({ my_role: "student", can: can("view", "start", "submit") })],
    requests: [{ class_id: "k2", title: "Other", term: "", teacher: "Dave", requested_at: "2026-12-01T10:00:00Z" }], can_teach: false };
  const calls = serve({ "/classes": () => list, "POST /classes/join": () => ({ title: "Nanoelectronics", status: "requested" }),
    "POST /me/access-requests": () => ({ id: 1 }) });
  show("/classes");
  expect(await screen.findByTestId("class-card")).toHaveTextContent("Nanoelectronics");
  expect(screen.getByTestId("my-requests")).toHaveTextContent("Other");
  expect(screen.queryByTestId("new-class")).toBeNull();
  await userEvent.click(screen.getByTestId("join-class"));
  await userEvent.type(await screen.findByTestId("join-code"), "abcd-efgh");
  await userEvent.type(screen.getByTestId("join-roll"), "23B0001");
  await userEvent.click(screen.getByTestId("join-send"));
  await waitFor(() => expect(calls.find((c) => c.path === "/classes/join")?.body)
    .toEqual({ code: "abcd-efgh", message: "", roll_number: "23B0001" }));
  await userEvent.click(screen.getByTestId("ask-to-teach"));
  await userEvent.type(await screen.findByTestId("teach-reason"), "Nanoelectronics labs");
  await userEvent.click(screen.getByTestId("teach-send"));
  await waitFor(() => expect(calls.find((c) => c.path === "/me/access-requests")?.body)
    .toEqual({ limit_key: "role.teacher", message: "Nanoelectronics labs" }));
});

it("a teacher's class: code, requests, TAs, students, deleting a student's submissions with the count", async () => {
  const calls = serve({ "/classes/k1": () => klass(), "/me": () => ME, "POST /classes/k1/requests/5/approve": () => ({}),
    "POST /classes/k1/tas": () => ({}), "DELETE /classes/k1/students/3/submissions": () => ({ ok: true, deleted: 2 }),
    "DELETE /classes/k1/members/3": () => ({ ok: true }) });
  show("/classes/k1?tab=people");
  expect(await screen.findByTestId("join-code-value")).toHaveTextContent("ABCD-EFGH");
  const reqs = await screen.findByTestId("join-requests");
  expect(reqs).toHaveTextContent("roll 17");
  await userEvent.click(within(reqs).getByTestId("approve-5"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/classes/k1/requests/5/approve")).toBe(true));
  await userEvent.type(screen.getByTestId("ta-who"), "tom2@example.org");
  await userEvent.click(screen.getByTestId("ta-add"));
  await waitFor(() => expect(calls.find((c) => c.path === "/classes/k1/tas")?.body).toEqual({ who: "tom2@example.org" }));
  const students = screen.getByTestId("students-table");
  expect(students).toHaveTextContent("student removed");
  expect(within(students).queryByTestId("remove-4")).toBeNull();                 // already removed
  await userEvent.click(within(students).getByTestId("remove-3"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/classes/k1/members/3")).toBe(true));
  await userEvent.click(within(students).getByTestId("delete-subs-3"));
  await userEvent.click(await screen.findByTestId("delete-subs-confirm"));
  await waitFor(() => expect(calls.find((c) => c.path === "/classes/k1/students/3/submissions")?.body).toEqual({ submissions: 2 }));
});

it("grants: make one (person, example, reason); withdraw only one's own", async () => {
  const calls = serve({ "/classes/k1": () => klass(), "/me": () => ME, "DELETE /grants/9": () => ({}),
    "/examples": () => [{ id: "dft-si", name: "Si (DFT)", product: "dft" }], "POST /classes/k1/grants": () => ({}) });
  show("/classes/k1?tab=grants");
  const table = await screen.findByTestId("grants-table");
  expect(await within(table).findByTestId("withdraw-9")).toBeInTheDocument();
  expect(within(table).queryByTestId("withdraw-8")).toBeNull();                  // the admin's grant, not hers
  await userEvent.click(within(table).getByTestId("withdraw-9"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/grants/9")).toBe(true));
  await userEvent.click(screen.getByTestId("new-grant"));
  await userEvent.click(await screen.findByTestId("grant-who"));
  await userEvent.click(await screen.findByRole("option", { name: "Sam (Student)", hidden: true }));
  await userEvent.click(screen.getByTestId("grant-example"));
  await userEvent.click(await screen.findByRole("option", { name: "Si (DFT)", hidden: true }));
  await userEvent.type(screen.getByTestId("grant-reason"), "her project");
  await userEvent.click(screen.getByTestId("grant-send"));
  await waitFor(() => expect(calls.find((c) => c.path === "/classes/k1/grants" && c.method === "POST")?.body)
    .toEqual({ user_id: 3, example_id: "dft-si", reason: "her project" }));
});

it("deleting: a teacher cannot delete a class with submissions; an admin types their number", async () => {
  serve({ "/classes/k1": () => klass(), "/me": () => ME });
  show("/classes/k1?tab=settings");
  expect(await screen.findByTestId("delete-blocked")).toHaveTextContent("3 submissions: close it instead");
  expect(screen.getByTestId("download-zip")).toBeInTheDocument();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  const calls = serve({ "/classes/k1": () => klass({ my_role: null }), "/me": () => ({ ...ME, id: 99, role: "admin" }),
    "DELETE /classes/k1": () => ({ ok: true }) });
  show("/classes/k1?tab=settings");
  await userEvent.click(await screen.findByTestId("class-delete"));
  expect(await screen.findByTestId("delete-warning")).toHaveTextContent("3 submissions");
  expect(screen.getByTestId("delete-confirm")).toBeDisabled();
  await userEvent.type(screen.getByTestId("delete-count"), "3");
  await userEvent.click(screen.getByTestId("delete-confirm"));
  await waitFor(() => expect(calls.find((c) => c.method === "DELETE")?.body).toEqual({ submissions: 3 }));
  await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/classes"));
});

it("a student's class: assignments only, and why the illustrative projects are hidden", async () => {
  serve({ "/classes/k1": () => klass({ my_role: "student", can: can("view", "start", "submit"), join_code: undefined,
    members: undefined, grants: undefined, assignments: [{ id: "a1", class_id: "k1", title: "Bands of MoS2", description: "",
      status: "open", due_at: null, created_at: "", updated_at: "", my_copy: null, my_submissions: [] }] }), "/me": () => ME });
  show("/classes/k1");
  expect(await screen.findByTestId("assignment-card")).toHaveTextContent("Not started");
  expect(screen.queryByRole("tab", { name: /People/ })).toBeNull();
  expect(screen.queryByTestId("join-code-card")).toBeNull();
  expect(screen.getByText(/illustrative projects and your copies of them are hidden/)).toBeInTheDocument();
});

it("the research study: nothing while it is off; the banner for students and a line for the staff when on", async () => {
  const student = klass({ my_role: "student", can: can("view", "start", "submit"), join_code: undefined, members: undefined,
    grants: undefined, assignments: [] });
  const calls = serve({ "/classes/k1": () => ({ ...student, study: null }), "/me": () => ME });
  show("/classes/k1");
  await screen.findByText("No assignments yet.");
  expect(screen.queryByTestId("consent-card")).toBeNull();
  expect(screen.queryByText(/research study/i)).toBeNull();
  expect(calls.some((c) => c.path.includes("consent"))).toBe(false);
  document.body.innerHTML = "";
  serve({ "/classes/k1": () => ({ ...student, study: "on" }), "/me": () => ME,
    "/classes/k1/consent": () => ({ status: "on", title: "Learning with PRAYOGA", text: "Approved wording.", approval: null,
      info_sheet: null, consented: false, chosen: false, updated_at: null }) });
  show("/classes/k1");
  expect(await screen.findByTestId("consent-card")).toHaveTextContent("Learning with PRAYOGA");
  document.body.innerHTML = "";
  const asked = serve({ "/classes/k1": () => klass({ study: null, study_requested_at: null }), "/me": () => ME,
    "POST /classes/k1/study-request": () => ({ requested_at: "2026-12-14T10:00:00Z" }) });
  show("/classes/k1");
  await userEvent.click(await screen.findByTestId("study-request"));
  await userEvent.type(screen.getByTestId("study-request-message"), "IEC study");
  await userEvent.click(screen.getByTestId("study-request-send"));
  await waitFor(() => expect(asked.find((c) => c.method === "POST")?.body).toEqual({ message: "IEC study" }));
  document.body.innerHTML = "";
  serve({ "/classes/k1": () => klass({ my_role: "ta", study: "paused" }), "/me": () => ME });
  show("/classes/k1");
  expect(await screen.findByTestId("study-staff-line")).toHaveTextContent("paused");
  expect(screen.queryByTestId("study-request")).toBeNull();
});

const assignment = (over: Partial<AssignmentInfo> = {}): AssignmentInfo => ({
  id: "a1", class_id: "k1", title: "Bands of MoS2", description: "Plot the bands.", status: "open",
  due_at: "2026-12-01T10:00:00Z", created_at: "", updated_at: "", ...over });

it("a student: Start opens the copy; Submit (late after the due date) sends the note", async () => {
  const student = klass({ my_role: "student", can: can("view", "start", "submit") });
  let started = false;
  const calls = serve({ "/classes/k1": () => student, "/me": () => ME,
    "/assignments/a1": () => assignment(started
      ? { my_copy: { id: "c1", name: "Bands of MoS2", product: "properties" },
          my_submissions: [{ id: 1, assignment_id: "a1", student_id: 3, project_id: "s1", from_project_id: "c1",
            submitted_at: "2026-12-02T10:00:00Z", late: true, due_at: "2026-12-01T10:00:00Z", note: "first",
            student_removed: false }] }
      : { my_copy: null, my_submissions: [] }),
    "POST /assignments/a1/start": () => { started = true; return { id: "c1" }; },
    "POST /assignments/a1/submit": () => ({ id: 2, late: true }) });
  show("/assignments/a1");
  await userEvent.click(await screen.findByTestId("start"));
  await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/projects/c1"));
  document.body.innerHTML = "";
  show("/assignments/a1");
  expect(await screen.findByTestId("open-copy")).toHaveAttribute("href", "/projects/c1");
  expect(screen.getByText("late")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Submission 1" })).toHaveAttribute("href", "/projects/s1");
  await userEvent.click(screen.getByTestId("submit"));
  expect(await screen.findByText(/due date has passed/)).toBeInTheDocument();
  await userEvent.type(screen.getByRole("textbox", { name: "Note (optional)" }), "second try");
  await userEvent.click(screen.getByTestId("submit-confirm"));
  await waitFor(() => expect(calls.find((c) => c.path === "/assignments/a1/submit")?.body).toEqual({ note: "second try" }));
});

it("the staff's assignment page: every student's copy, last calculation and submissions; removed students marked", async () => {
  serve({ "/classes/k1": () => klass(), "/me": () => ME,
    "/assignments/a1": () => assignment({ template: { id: "p1", name: "MoS2", product: "properties" }, submissions: 3,
      submitted: 2, students_total: 5,
      due_history: [{ at: "2026-11-29T08:00:00Z", by: "Tina", from: "2026-11-28T10:00:00Z", to: "2026-12-01T10:00:00Z" }],
      students: [
        { user_id: 3, name: "Sam", email: "sam@example.org", status: "active", copy: { id: "c1", updated_at: "", started_at: "" },
          last_job: { kind: "properties.electronic", status: "succeeded", at: "" },
          submissions: [{ id: 1, assignment_id: "a1", student_id: 3, project_id: "s1", from_project_id: "c1",
            submitted_at: "2026-11-27T10:00:00Z", late: false, due_at: "2026-11-28T10:00:00Z", note: "",
            student_removed: false }] },
        { user_id: 4, name: "Rob", email: "rob@example.org", status: "removed", copy: null, last_job: null,
          submissions: [{ id: 2, assignment_id: "a1", student_id: 4, project_id: "s2", from_project_id: null,
            submitted_at: "2026-12-01T09:00:00Z", late: false, due_at: "2026-12-01T10:00:00Z", note: "",
            student_removed: true }] },
        { user_id: 5, name: "nina@example.org", email: "nina@example.org", status: "active", copy: null, last_job: null,
          submissions: [] }] }) });
  show("/assignments/a1");
  const table = await screen.findByTestId("assignment-students");
  expect(within(table).getAllByRole("link", { name: "open" })[0]).toHaveAttribute("href", "/projects/c1");
  expect(table).toHaveTextContent("removed");
  expect(within(table).getByText("student removed")).toBeInTheDocument();
  expect(screen.queryByTestId("assignment-delete")).toBeNull();                 // submissions: the teacher closes it
  expect(screen.getByText(/can only be closed/)).toBeInTheDocument();
  // the due date moved after Sam submitted: judged against the date then; Rob's submission is not
  expect(within(table).getAllByTestId("submission-timing")).toHaveLength(1);
  expect(within(table).getByTestId("submission-timing")).toHaveTextContent(/^on time \(due date then: /);
  expect(screen.getByTestId("due-history")).toHaveTextContent("Tina");
  expect(screen.getByTestId("submitted-count")).toHaveTextContent("2 of 5 submitted");
  expect(within(table).getAllByText("nina@example.org")).toHaveLength(1);       // no name: the e-mail once
});

it("the notes: a student's copy, a snapshot, hidden illustrative projects", () => {
  const base = { id: "p", product: "dft", name: "x", settings: {}, created_at: "", updated_at: "", files: [], jobs: [] };
  render(<MantineProvider><MemoryRouter>
    <AssignmentNote project={{ ...base, assignment_id: "a1", frozen_at: null }} />
    <AssignmentNote project={{ ...base, assignment_id: "a1", frozen_at: "2026-12-02T10:00:00Z" }} />
    <AssignmentNote project={{ ...base }} />
    <ExamplesHiddenNote granted={["dft-hbn"]} />
  </MemoryRouter></MantineProvider>);
  expect(screen.getByTestId("assignment-copy-note")).toHaveTextContent("cannot be shared");
  expect(screen.getByTestId("snapshot-note")).toHaveTextContent("read-only");
  expect(screen.getAllByRole("link", { name: "the assignment" })[0]).toHaveAttribute("href", "/assignments/a1");
  expect(screen.getByTestId("examples-hidden")).toHaveTextContent("until the class closes (except 1 opened to you)");
  expect(requestLabel("role.teacher", {})).toBe("Teacher (make classes)");
});

it("the note for an account with illustrative projects closed", () => {
  render(<MantineProvider><ExamplesHiddenNote granted={[]} reasons={["account", "class"]} /></MantineProvider>);
  expect(screen.getByTestId("examples-hidden")).toHaveTextContent("closed for your account");
  expect(screen.getByTestId("examples-hidden")).toHaveTextContent("until an administrator opens them.");
});

it("Grant example… on a student's row and a TA's row: the person is chosen already", async () => {
  const calls = serve({ "/classes/k1": () => klass(), "/me": () => ME,
    "/examples": () => [{ id: "negf-zigzag-ribbon", name: "Zigzag-Ribbon", product: "negf" }], "POST /classes/k1/grants": () => ({}) });
  show("/classes/k1?tab=people");
  const students = await screen.findByTestId("students-table");
  expect(within(students).queryByTestId("grant-4")).toBeNull();                 // removed: no grant
  expect(screen.getByTestId("grant-2")).toBeInTheDocument();                    // the TA
  await userEvent.click(within(students).getByTestId("grant-3"));
  await userEvent.click(await screen.findByTestId("grant-example"));
  await userEvent.click(await screen.findByRole("option", { name: "Zigzag-Ribbon", hidden: true }));
  await userEvent.type(screen.getByTestId("grant-reason"), "his thesis");
  await userEvent.click(screen.getByTestId("grant-send"));
  await waitFor(() => expect(calls.find((c) => c.path === "/classes/k1/grants" && c.method === "POST")?.body)
    .toEqual({ user_id: 3, example_id: "negf-zigzag-ribbon", reason: "his thesis" }));
});

it("Grant example… on an education site: only what the class's group allows; none -> say so, no Grant", async () => {
  const exs = [{ id: "dft-hbn", name: "hBN", product: "dft" }, { id: "negf-zigzag-ribbon", name: "Zigzag-Ribbon", product: "negf" }];
  serve({ "/classes/k1": () => klass({ group: "IIT Bombay", grantable_examples: ["dft-hbn"] }), "/me": () => ME, "/examples": () => exs });
  show("/classes/k1?tab=people");
  await userEvent.click(await screen.findByTestId("grant-3"));
  await userEvent.click(await screen.findByTestId("grant-example"));
  expect(await screen.findByRole("option", { name: "hBN", hidden: true })).toBeInTheDocument();
  expect(screen.queryByRole("option", { name: "Zigzag-Ribbon", hidden: true })).toBeNull();
  expect(screen.queryByTestId("grant-none-opened")).toBeNull();
  cleanup();
  serve({ "/classes/k1": () => klass({ group: "IIT Bombay", grantable_examples: [] }), "/me": () => ME, "/examples": () => exs });
  show("/classes/k1?tab=people");
  await userEvent.click(await screen.findByTestId("grant-3"));
  expect(await screen.findByTestId("grant-none-opened")).toHaveTextContent(
    "IIT Bombay has not opened any illustrative projects yet: ask a group admin.");
  expect(screen.getByTestId("grant-send")).toBeDisabled();
});

it("grants made in this class: a status column", async () => {
  serve({ "/classes/k1": () => klass({ grants: [...(klass().grants ?? []).slice(0, 1), { ...klass().grants![1],
    withdrawn_by: "Admin", withdrawn_at: "2026-12-08T10:00:00Z", in_force: false }] }), "/me": () => ME });
  show("/classes/k1?tab=grants");
  const table = await screen.findByTestId("grants-table");
  expect(screen.getByText("Grants made in this class")).toBeInTheDocument();
  expect(within(table).getByText("in force")).toBeInTheDocument();
  expect(within(table).getByText("withdrawn")).toBeInTheDocument();
});

it("roll numbers: corrected in place by the staff; the marks sheet; the student's list of who looked", async () => {
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  const calls = serve({ "/classes/k1": () => klass(), "/me": () => ME, "PATCH /classes/k1/members/3": () => ({}),
    "/assignments/a1/marks.csv": () => "Roll number\n" });
  show("/classes/k1?tab=people");
  expect(await screen.findByTestId("roll-text-3")).toHaveTextContent("-");        // text until the pencil
  expect(screen.queryByTestId("roll-3")).toBeNull();
  await userEvent.click(screen.getByTestId("roll-edit-3"));
  expect(screen.getByTestId("roll-save-3")).toBeDisabled();                         // nothing changed yet
  await userEvent.type(screen.getByTestId("roll-3"), "23B0001");
  await userEvent.click(screen.getByTestId("roll-cancel-3"));                       // Cancel: nothing sent
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  await userEvent.click(screen.getByTestId("roll-edit-3"));
  await userEvent.type(screen.getByTestId("roll-3"), "23B0001");
  await userEvent.click(screen.getByTestId("roll-save-3"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ roll_number: "23B0001" }));
  expect(await screen.findByTestId("roll-saved-3")).toHaveTextContent("saved");
  click.mockRestore();
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
  serve({ "/classes/k1": () => klass({ my_role: "student", can: can("view", "start", "submit") }), "/me": () => ME,
    "/assignments/a1": () => assignment({ my_copy: { id: "c1", name: "Bands", product: "properties" }, my_submissions: [] }),
    "/assignments/a1/views": () => [{ at: "2026-12-12T10:00:00Z", who: "Tom", role: "TA", what: "open", project_id: "c1", submission: null },
      { at: "2026-12-12T11:00:00Z", who: "Tina", role: "teacher", what: "download", project_id: "s1", submission: 2 }] });
  show("/assignments/a1");
  await userEvent.click(await screen.findByTestId("my-views"));
  const t = await screen.findByTestId("views-table");
  expect(t).toHaveTextContent("Tom (TA)opened your copy");
  expect(t).toHaveTextContent("Tina (teacher)downloaded submission 2");
});

it("a teacher in two groups chooses the class's group (G3)", async () => {
  const calls = serve({ "/me": () => ME, "/classes": () => ({ classes: [], requests: [], can_teach: true,
    teaching_groups: [{ id: "g1", name: "IIT Bombay" }, { id: "g2", name: "Kapila lab" }] } satisfies ClassList),
    "POST /classes": () => ({ id: "k9" }) });
  show("/classes");
  await userEvent.click(await screen.findByTestId("new-class"));
  await userEvent.type(await screen.findByTestId("class-title"), "Lab course");
  expect(screen.getByTestId("class-create")).toBeDisabled();                         // the group first
  await userEvent.click(screen.getByTestId("class-group"));
  await userEvent.click(await screen.findByRole("option", { name: "Kapila lab", hidden: true }));
  await userEvent.click(screen.getByTestId("class-create"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ title: "Lab course", term: "", group_id: "g2" }));
});

it("a TA from another group: marked on the People tab; the class group's admin may remove them (G4)", async () => {
  const k = klass({ my_role: null, my_status: null, can: can("view", "view_roster", "export"), group: "Group A",
    group_admin: true, members: klass().members!.map((m) => (m.role === "ta" ? { ...m, outside_group: true } : m)) });
  const calls = serve({ "/classes/k1": () => k, "/me": () => ME, "DELETE /classes/k1/members/2": () => ({ ok: true }) });
  show("/classes/k1?tab=people");
  expect(await screen.findByTestId("outside-2")).toHaveTextContent("outside the group");
  await userEvent.click(screen.getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/classes/k1/members/2")).toBe(true));
});

it("the dialogs' due date: a date without a time is due at 23:59 (New assignment and Edit the assignment)", async () => {
  const { fireEvent } = await import("@testing-library/react");
  const calls = serve({ "/classes/k1": () => klass(), "/me": () => ME, "/projects": () => [{ id: "p1", name: "MoS2",
    product: "properties", my_role: "owner", created_at: "", updated_at: "" }],
    "POST /classes/k1/assignments": () => ({ id: "a2" }), "/assignments/a1": () => assignment(),
    "PATCH /assignments/a1": () => assignment() });
  show("/classes/k1");
  await userEvent.click(await screen.findByTestId("new-assignment"));
  await userEvent.type(screen.getByTestId("assignment-title"), "Bands");
  await userEvent.click(screen.getByTestId("assignment-template"));
  await userEvent.click(await screen.findByRole("option", { name: "MoS2 (properties)", hidden: true }));
  fireEvent.change(screen.getByTestId("due-date"), { target: { value: "2027-01-15" } });
  await userEvent.click(screen.getByTestId("assignment-create"));
  const local = (s: string) => new Date(s).toISOString();
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body.due_at).toBe(local("2027-01-15T23:59")));
  cleanup();
  show("/assignments/a1");
  await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
  fireEvent.change(await screen.findByTestId("due-time"), { target: { value: "" } });            // only a date
  fireEvent.change(screen.getByTestId("due-date"), { target: { value: "2027-02-01" } });
  await userEvent.click(screen.getByTestId("assignment-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body.due_at).toBe(local("2027-02-01T23:59")));
});

it("the way back to the class: Classes › <class> › <assignment> on the assignment page and a student's copy", async () => {
  serve({ "/classes/k1": () => klass(), "/me": () => ME, "/assignments/a1": () => assignment() });
  show("/assignments/a1");
  const crumbs = await screen.findByTestId("crumbs");
  expect(within(crumbs).getByRole("link", { name: "Classes" })).toHaveAttribute("href", "/classes");
  expect(within(crumbs).getByRole("link", { name: "Nanoelectronics" })).toHaveAttribute("href", "/classes/k1");
  cleanup();
  const base = { id: "p", product: "dft", name: "x", settings: {}, created_at: "", updated_at: "", files: [], jobs: [] };
  render(<MantineProvider><MemoryRouter>
    <AssignmentNote project={{ ...base, assignment_id: "a1", frozen_at: null, assignment_trail: { class_id: "k1",
      class_title: "Nanoelectronics", assignment_id: "a1", assignment_title: "Bands" } }} />
  </MemoryRouter></MantineProvider>);
  const note = screen.getByTestId("assignment-copy-note");
  expect(within(note).getByRole("link", { name: "Nanoelectronics" })).toHaveAttribute("href", "/classes/k1");
  expect(within(note).getByRole("link", { name: "“Bands”" })).toHaveAttribute("href", "/assignments/a1");
});
