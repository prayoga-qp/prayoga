// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The research study (a per-class switch, 14 Dec 2026): the student's banner (approval, information sheet, wording;
// unticked; tick and withdraw; paused: only withdrawing), the Study page of coordinators and admins (a new study, a
// document with the approval's particulars, the wording; the coordinator's class: switch on only with nothing missing,
// choices with pseudonyms, Release with a confirmation), and who may open it.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import { ConsentCard, StudyPage, toBase64 } from "./Study";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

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
function show(path: string, el: React.ReactNode) {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><Routes><Route path="/study" element={el} /><Route path="/study/:id" element={el} />
      <Route path="*" element={el} /></Routes></MemoryRouter></QueryClientProvider></MantineProvider>);
}
const ME = { id: 9, role: "user", name: "Cora", is_study_coordinator: true, usage: {}, limits: {}, overrides: {} };
const APPROVAL = { id: "d1", kind: "approval", name: "approval.pdf", size: 10, sha256: "x", uploaded_at: "2026-12-14T10:00:00Z",
  url: "/api/classes/k1/study/documents/d1", committee: "IIT Bombay IEC", approval_number: "IITB-IEC-2026-117",
  valid_from: "2026-12-01", valid_until: "2027-11-30", pi: "B. Muralidharan", institution: "IIT Bombay" };
const SHEET = { id: "d2", kind: "info_sheet", name: "information.pdf", size: 10, sha256: "y", uploaded_at: "", url: "/api/classes/k1/study/documents/d2" };
const consent = (over = {}) => ({ status: "on", title: "Learning with PRAYOGA", text: "Approved wording.", approval: APPROVAL,
  info_sheet: SHEET, consented: false, chosen: false, updated_at: null, ...over });

it("the student's banner: the approval and the sheet, the wording, unticked; ticked and withdrawn", async () => {
  let consented = false;
  const calls = serve({ "/classes/k1/consent": () => consent({ consented }),
    "PUT /classes/k1/consent": (c) => { consented = c.body.consented; return consent({ consented, chosen: true, updated_at: "2026-12-14T10:00:00Z" }); } });
  show("/", <ConsentCard classId="k1" />);
  const box = await screen.findByTestId("consent-box");
  expect(screen.getByTestId("consent-card")).toHaveTextContent("Research study: Learning with PRAYOGA");
  expect(screen.getByTestId("study-approval")).toHaveTextContent("IIT Bombay IEC · approval IITB-IEC-2026-117 · valid 2026-12-01 to 2027-11-30");
  expect(screen.getByTestId("study-info-sheet")).toBeInTheDocument();
  expect(screen.getByTestId("consent-text")).toHaveTextContent("Approved wording.");
  expect(screen.getByText(/no effect on your grades/)).toBeInTheDocument();
  expect(box).not.toBeChecked();
  await userEvent.click(box);
  await waitFor(() => expect(screen.getByTestId("consent-box")).toBeChecked());
  await userEvent.click(screen.getByTestId("consent-box"));
  await waitFor(() => expect(calls.filter((c) => c.method === "PUT").map((c) => c.body)).toEqual([{ consented: true }, { consented: false }]));
});

it("paused: no new consent, but withdrawing still works", async () => {
  serve({ "/classes/k1/consent": () => consent({ status: "paused" }) });
  show("/", <ConsentCard classId="k1" />);
  expect(await screen.findByTestId("consent-box")).toBeDisabled();
  expect(screen.getByTestId("study-paused")).toBeInTheDocument();
  document.body.innerHTML = "";
  serve({ "/classes/k1/consent": () => consent({ status: "paused", consented: true, chosen: true }) });
  show("/", <ConsentCard classId="k1" />);
  expect(await screen.findByTestId("consent-box")).not.toBeDisabled();
});

const STUDY = { id: "s1", title: "Learning with PRAYOGA", text: "", created_at: "", status: "no approval", paused_at: null,
  legacy: false, approval: null, documents: [], coordinators: [], consents: { given: 0, withdrawn: 0 },
  classes: [{ id: "k1", title: "Nano", term: "", teacher: "Tina", arm: "PRAYOGA", on: false, requested_at: null, coordinators: [] }] };

// (polish-0021: was one test of ~1 s here and 20.3 s in a loaded Windows run; split in two, and the long values pasted
// rather than typed key by key)
const STUDY_ROUTES = (calls_: { [k: string]: (c: Call) => unknown } = {}) => ({ "/me": () => ME, "/study/classes": () => [],
  "/study/studies": () => [STUDY], "POST /study/studies": () => STUDY, "POST /study/studies/s1/documents": () => STUDY,
  "PATCH /study/studies/s1": () => STUDY, ...calls_ });
async function fill(testId: string, value: string) {
  await userEvent.click(screen.getByTestId(testId));
  await userEvent.paste(value);
}

it("studies: a new study and its wording", async () => {
  const calls = serve(STUDY_ROUTES());
  show("/study", <StudyPage />);
  await userEvent.click(await screen.findByTestId("study-new"));
  await fill("study-new-title", "Pre/post");
  await userEvent.click(screen.getByTestId("study-new-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ title: "Pre/post" }));
  expect(screen.getByTestId("study-status")).toHaveTextContent("no approval yet");
  await fill("study-wording", "IEC wording");
  await userEvent.click(screen.getByTestId("study-wording-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ text: "IEC wording" }));
});

it("studies: a document with the approval's particulars", async () => {
  const calls = serve(STUDY_ROUTES());
  show("/study/s/s1", <StudyPage />);
  await userEvent.click(await screen.findByTestId("study-add-document"));
  const file = new File(["%PDF-1.4 x"], "approval.pdf", { type: "application/pdf" });
  await userEvent.upload(document.querySelector('input[type="file"]') as HTMLInputElement, file);
  expect(screen.getByTestId("doc-save")).toBeDisabled();                      // the particulars first
  for (const [k, v] of [["committee", "IIT Bombay IEC"], ["approval_number", "IITB-IEC-2026-117"], ["pi", "B. Muralidharan"],
    ["institution", "IIT Bombay"], ["valid_from", "2026-12-01"], ["valid_until", "2027-11-30"]]) {
    await fill(`doc-${k}`, v);
  }
  await userEvent.click(screen.getByTestId("doc-save"));
  await waitFor(() => expect(calls.find((c) => c.path === "/study/studies/s1/documents")?.body).toEqual({ kind: "approval",
    name: "approval.pdf", content_b64: btoa("%PDF-1.4 x"), committee: "IIT Bombay IEC", approval_number: "IITB-IEC-2026-117",
    valid_from: "2026-12-01", valid_until: "2027-11-30", pi: "B. Muralidharan", institution: "IIT Bombay" }));
});

it("the coordinator's class: on only with nothing missing; choices with pseudonyms; release after a confirmation", async () => {
  const row = { id: "k1", title: "Nano", term: "Spring 2027", status: "closed", teacher: "Tina", students: 2, consented: 1, chosen: 2,
    released_at: null, closed_at: null, study_id: "s1", study_title: "Learning with PRAYOGA", arm: "PRAYOGA", on: false,
    study_status: "off", requested_at: "2026-12-14T09:00:00Z", missing: ["the participant information sheet (PDF)"],
    study_state: "valid", legacy: false, coordinators: [{ id: 9, name: "Cora" }] };
  let missing = row.missing;
  const calls = serve({ "/me": () => ME, "/study/studies": () => [STUDY],
    "/study/classes/k1": () => ({ ...row, missing, students_list: [
      { user_id: 3, name: "Sam", roll_number: "23B0001", status: "active", consented: true, chosen: true, pseudonym: "S-ABC234", updated_at: "" },
      { user_id: 4, name: "Sue", roll_number: "", status: "active", consented: false, chosen: true, pseudonym: "S-XYZ789", updated_at: "" }] }),
    "/study/classes/k1/settings": () => ({ ...row, missing }),
    "PATCH /study/classes/k1": (c) => ({ ...row, missing, arm: c.body.arm ?? row.arm, on: !!c.body.on }),
    "POST /study/classes/k1/release": () => ({ ...row, released_at: "2026-12-13T10:00:00Z" }) });
  show("/study/k1", <StudyPage />);
  const t = await screen.findByTestId("study-students");
  expect(within(t).getByText("S-ABC234")).toBeInTheDocument();
  expect(t).toHaveTextContent("withdrawn / no");
  expect(await screen.findByTestId("class-study-missing")).toHaveTextContent("information sheet");
  await userEvent.click(screen.getByTestId("class-study-on"));                // says what is missing, sends nothing
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  missing = [];
  await userEvent.clear(screen.getByTestId("class-study-arm"));
  await userEvent.type(screen.getByTestId("class-study-arm"), "comparison");
  await userEvent.click(screen.getByTestId("class-study-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ study_id: "s1", arm: "comparison" }));
  await waitFor(() => expect(screen.queryByTestId("class-study-missing")).toBeNull());
  await userEvent.click(screen.getByTestId("class-study-on"));
  await waitFor(() => expect(calls.filter((c) => c.method === "PATCH").at(-1)?.body).toEqual({ on: true }));
  await userEvent.click(screen.getByTestId("study-release"));
  await userEvent.click(await screen.findByTestId("study-release-confirm"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/study/classes/k1/release")).toBe(true));
});

it("who may open the Study page: coordinators and admins", async () => {
  serve({ "/me": () => ({ ...ME, is_study_coordinator: false }), "/study/classes": () => [] });
  show("/study", <StudyPage />);
  expect(await screen.findByText("Study coordinators and administrators only.")).toBeInTheDocument();
  document.body.innerHTML = "";
  const calls = serve({ "/me": () => ({ ...ME, is_study_coordinator: false, role: "admin" }), "/study/studies": () => [] });
  show("/study", <StudyPage />);
  expect(await screen.findByText("No studies yet.")).toBeInTheDocument();
  expect(calls.some((c) => c.path === "/study/classes")).toBe(false);        // an admin coordinates no class
});

it("base64 of a file, in chunks", async () => {
  expect(await toBase64(new Blob(["%PDF-1.4"]))).toBe(btoa("%PDF-1.4"));
});

const VALID = { ...STUDY, status: "valid", approval: APPROVAL, consents: { given: 3, withdrawn: 1 },
  coordinators: [{ id: 9, name: "Cora" }],
  documents: [APPROVAL, { ...SHEET, url: "/api/study/studies/s1/documents/d2" },
    { ...SHEET, id: "d0", name: "old.pdf", withdrawn_at: "2026-12-14T08:00:00Z", withdrawn_reason: "replaced by information.pdf" }] };

it("a study for an admin: coordinators added by e-mail, a document withdrawn with a reason, pause", async () => {
  const calls = serve({ "/me": () => ({ ...ME, role: "admin", is_study_coordinator: false }), "/study/studies": () => [VALID],
    "POST /study/studies/s1/coordinators": () => VALID, "POST /study/studies/s1/documents/d2/withdraw": () => VALID,
    "POST /study/studies/s1/pause": () => VALID });
  show("/study", <StudyPage />);
  expect(await screen.findByTestId("study-consents")).toHaveTextContent("3 given, 1 withdrawn");
  expect(screen.getByTestId("study-coordinators")).toHaveTextContent("Cora");
  expect(screen.getByTestId("study-doc-d0")).toHaveTextContent("withdrawn");
  expect(screen.queryByTestId("doc-withdraw-d0")).toBeNull();                 // a withdrawn one stays as it is
  await userEvent.type(screen.getByTestId("study-coordinator-who"), "cora@example.org");
  await userEvent.click(screen.getByTestId("study-coordinator-add"));
  await waitFor(() => expect(calls.find((c) => c.path === "/study/studies/s1/coordinators")?.body).toEqual({ who: "cora@example.org" }));
  await userEvent.click(screen.getByTestId("doc-withdraw-d2"));
  expect(await screen.findByTestId("doc-withdraw-confirm")).toBeDisabled();  // a reason first
  await userEvent.type(screen.getByTestId("doc-withdraw-reason"), "wrong version");
  await userEvent.click(screen.getByTestId("doc-withdraw-confirm"));
  await waitFor(() => expect(calls.find((c) => c.path.endsWith("/withdraw"))?.body).toEqual({ reason: "wrong version" }));
  await userEvent.click(screen.getByTestId("study-pause"));
  await waitFor(() => expect(calls.find((c) => c.path.endsWith("/pause"))?.body).toEqual({ paused: true }));
  await userEvent.click(screen.getByTestId("coordinator-remove-9"));                // removing asks first
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
  await userEvent.click(await screen.findByTestId("coordinator-remove-confirm"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/study/studies/s1/coordinators/9")).toBe(true));
});

it("a coordinator does not add coordinators; a study from before 0019 says what to do", async () => {
  serve({ "/me": () => ME, "/study/classes": () => [], "/study/studies": () => [{ ...VALID, legacy: true, title: "Test Class study (from before 0019)" }] });
  show("/study", <StudyPage />);
  expect(await screen.findByTestId("study-legacy")).toHaveTextContent("run a new study in a new class");
  expect(screen.queryByTestId("study-coordinator-add")).toBeNull();
});
